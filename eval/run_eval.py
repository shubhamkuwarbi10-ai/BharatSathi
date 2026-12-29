"""Run the checker on the synthetic cases and print the metrics.

From the project root:
  python eval/run_eval.py                        # dev split, gold demands, provider from .env
  python eval/run_eval.py --provider offline --limit 5
  python eval/run_eval.py --mode full            # the provider also splits the complaints
  python eval/run_eval.py --split test           # held-out: final numbers only, never tune on it
                                                 # (not clean for --provider anthropic: see DECISIONS.md)

mode gold: the gold demand texts go to the label step, so labelling is scored apart from splitting.
mode full: the provider splits too. Predicted demands are paired with gold demands by shared
content words; every gold demand is scored, and one with no partner counts as wrong (and, if gold
calls it evasive, as shown Addressed in the safety metric: the worst case for the citizen).
An extra predicted demand shown Addressed that shares words (or an official synonym, as the app
matches them) with an evasive gold demand also counts as shown Addressed for that demand: the
citizen sees it as answered. Any other extra shown Addressed in a case with an evasive gold demand
is listed and keeps metric 2 from OK (the pairing is a heuristic).
--cases-dir pointing at a folder named "test" (or holding a case marked "split": "test") is the
test split, whatever --split says.
"""
import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

# Let "python eval/run_eval.py" import the backend package from the project root.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.checker import check_case  # noqa: E402
# Shared with the command-line checker, so both tools count rules and the test split the same way.
from backend.cli import is_held_out, label_rule_changed  # noqa: E402
# find_sentence splits with backend.hindi_text.report_sentences: metric 1b uses the app's own sentences.
from backend.evidence import find_sentence  # noqa: E402
from backend.hindi_text import content_words, mentions, normalise, report_sentences, stem  # noqa: E402
from backend.providers import Provider, get_provider, provider_model  # noqa: E402
from backend.rules import TYPE_NOTE, shown_label  # noqa: E402
from backend.schemas import LABELS  # noqa: E402

RESULTS_DIR = ROOT / "eval" / "results"
EVASIVE = ("Deflected", "Promised later", "Unverified")  # gold labels that are not a real answer
EVASIVE_LIMIT_PCT = 5.0  # target: under 5% of evasive demands shown as Addressed
NO_EVIDENCE = "Evidence not found"
ERROR = "Error"  # "shown" value for demands of a case where the provider failed
NOT_SPLIT = "(not found by splitter)"  # full mode: no predicted demand pairs with this gold demand
NO_JUDGEMENT = (ERROR, NOT_SPLIT)  # the system gave no label: wrong in 1/1b/7 (2-5: see compute_metrics)
NO_ANSWER = "Provider returned no answer for this demand."
SHOWN_VALUES = LABELS + (NO_EVIDENCE, ERROR, NOT_SPLIT)
SHORT = {"Addressed": "Addr", "Deflected": "Defl", "Promised later": "Later",
         "Unverified": "Unver", NO_EVIDENCE: "NoEvid", ERROR: "Error", NOT_SPLIT: "NoSplit"}
MIN_SHARED_WORDS = 1  # full mode: a gold/predicted pair must share at least this many content words
# The test set was read while the Claude prompt was written (docs/DECISIONS.md), so for these
# providers a test score is NOT a held-out number. The offline rules were tuned on dev only.
TEST_SEEN_BY = ("anthropic",)


# ---------- loading ----------

def load_cases(cases_dir) -> list[dict]:
    """Read every *.json case file in a folder, sorted by file name."""
    cases = []
    for path in sorted(Path(cases_dir).glob("*.json")):
        # utf-8-sig also accepts files saved with a BOM (Notepad, PowerShell).
        try:
            case = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}: not valid JSON ({exc})") from exc
        missing = [k for k in ("id", "complaint", "report", "gold_demands") if k not in case]
        if missing:
            raise ValueError(f"{path.name}: missing keys {missing}")
        for g in case["gold_demands"]:
            # Catch typos like "Promised Later" here, not as a silently wrong metric.
            if g.get("label") not in LABELS or g.get("type") not in ("information", "action"):
                raise ValueError(f"{path.name}: bad gold label/type in {g}")
        cases.append(case)
    return cases


# ---------- statistics ----------

def binomial_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p).

    Each term is computed in log space (math.lgamma), so a huge binomial coefficient is never
    turned into a float (math.comb overflowed a float above n of about 1030). Every term is <= 1,
    so exp() can only underflow to 0, which is harmless. Tested up to n = 100000."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    log_p, log_q, log_n = math.log(p), math.log1p(-p), math.lgamma(n + 1)
    total = math.fsum(math.exp(log_n - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_p + (n - i) * log_q)
                      for i in range(min(k, n) + 1))
    return min(total, 1.0)


def clopper_pearson_upper(k: int, n: int, confidence: float = 0.95) -> Optional[float]:
    """Exact one-sided upper bound for a rate seen as k out of n (Clopper-Pearson).

    It is the true rate p at which k or fewer hits would happen only 5% of the time.
    P(X <= k) falls as p grows, so bisection finds it.
    """
    if n <= 0:
        return None
    if k >= n:
        return 1.0
    alpha = 1 - confidence
    lo, hi = k / n, 1.0  # at p = k/n, P(X <= k) >= 0.5 > alpha, so the bound lies above k/n
    for _ in range(60):  # 2^-60: far finer than the 0.1% we print
        mid = (lo + hi) / 2
        if binomial_cdf(k, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def bound_pct(upper: Optional[float]) -> Optional[float]:
    """The upper bound in %, rounded UP to 0.1%. It is both printed and used for the verdict,
    so the report can never print "5.0%" next to OK (0/59 has a true bound of 4.95%)."""
    return None if upper is None else math.ceil(upper * 1000) / 10


def bound_text(upper: Optional[float]) -> str:
    pct = bound_pct(upper)
    return "n/a" if pct is None else f"{pct:.1f}%"


def rate_bp(c: dict, round_up: bool) -> int:
    """n/d in hundredths of a percent (basis points), rounded towards the WORSE side: down for
    a rate where higher is better (accuracy), up for an error rate. Integer maths, no float edge.
    The same number is printed and compared with the target, so a verdict always agrees with
    the printed rate (never "85.0%" next to MISSED, or "5.0%" next to NOT PROVEN)."""
    whole, rest = divmod(10000 * c["n"], c["d"])
    return whole + (1 if round_up and rest else 0)


def rate_text(c: dict, round_up: bool) -> str:
    """'n/d = 84.95%' for a rate that decides a verdict (see rate_bp)."""
    if not c["d"]:
        return f"{c['n']}/{c['d']} = n/a"
    bp = rate_bp(c, round_up)
    return f"{c['n']}/{c['d']} = {bp // 100}.{bp % 100:02d}%"


def evasive_verdict(k: int, n: int, covered: bool = True, extra_addressed: bool = False) -> str:
    """A low rate on few cases proves little, so OK needs the printed 95% upper bound under 5%.
    covered=False: some evasive demands could not be scored (provider error), so never OK.
    extra_addressed=True: an extra predicted card shown Addressed sits in a case with an evasive
    gold demand (matched by words or not): it may be that demand reworded, and the pairing is only
    a heuristic, so the eval cannot vouch for the case: never OK."""
    if not n:
        return "n/a"
    if bound_pct(clopper_pearson_upper(k, n)) < EVASIVE_LIMIT_PCT:
        if not covered:
            return "NOT PROVEN (coverage below 100%)"
        return "NOT PROVEN (extra demand shown Addressed)" if extra_addressed else "OK"
    # The printed point estimate (rounded up to 0.01%) decides, so the words match the number.
    return "NOT PROVEN (too few cases)" if rate_bp({"n": k, "d": n}, True) < EVASIVE_LIMIT_PCT * 100 else "MISSED"


# ---------- full mode: pair predicted demands with gold demands ----------

def _stems(text: str) -> set[str]:
    return {stem(w) for w in content_words(text)}


def may_be_reworded(gold_text: str, extra_text: str) -> bool:
    """Could an extra predicted demand be this gold demand reworded? Shared word stems, or the
    app's own synonym-aware match (hindi_text.mentions) in either direction: "पानी की सप्लाई" and
    "जलापूर्ति का विवरण" share no stem, but the app treats पानी and जलापूर्ति as the same thing."""
    return (len(_stems(gold_text) & _stems(extra_text)) >= MIN_SHARED_WORDS
            or mentions(gold_text, extra_text) or mentions(extra_text, gold_text))


def align_demands(gold_texts: list[str], predicted_texts: list[str]) -> dict[int, tuple[int, int]]:
    """Pair gold and predicted demands by shared content words: {gold i: (predicted j, shared)}.

    Greedy, best pairs first: most shared word stems, then the tighter match (shared share of
    all their words), then the closer position. Each demand is used once, and a pair must share
    at least MIN_SHARED_WORDS words, so position alone never pairs two unrelated demands.
    """
    gold_words = [_stems(t) for t in gold_texts]
    pred_words = [_stems(t) for t in predicted_texts]
    candidates = []
    for gi, gw in enumerate(gold_words):
        for pi, pw in enumerate(pred_words):
            shared = len(gw & pw)
            if shared >= MIN_SHARED_WORDS:
                candidates.append((-shared, -shared / len(gw | pw), abs(gi - pi), gi, pi, shared))
    match, used = {}, set()
    for *_, gi, pi, shared in sorted(candidates):
        if gi not in match and pi not in used:
            match[gi] = (pi, shared)
            used.add(pi)
    return match


# ---------- scoring one case ----------

def _blank(quote: Optional[str]) -> bool:
    return not normalise(quote or "")


def quotes_agree(gold_quote: Optional[str], system_quote: Optional[str]) -> Optional[bool]:
    """ROUGH proxy, used only for metric 5: one normalised quote contains the other, or they
    share at least half the words of the longer quote. None when either quote is missing."""
    a, b = normalise(gold_quote or ""), normalise(system_quote or "")
    if not a or not b:
        return None
    if f" {a} " in f" {b} " or f" {b} " in f" {a} ":
        return True
    wa, wb = set(a.split()), set(b.split())
    return len(wa & wb) >= 0.5 * max(len(wa), len(wb))


def _spans(words: list[str], part: list[str]) -> list[tuple[int, int]]:
    """Every (start, end) word position where the word list `part` occurs in `words`."""
    size = len(part)
    return [(i, i + size) for i in range(len(words) - size + 1) if words[i:i + size] == part]


def quote_supports_gold(gold_quote: Optional[str], system_quote: Optional[str], report: str) -> bool:
    """Metric 1b: does the system point at the same evidence as gold? Both null ("not mentioned"),
    or, inside one report sentence, the system quote's words overlap the gold quote's words.

    Same sentence is not enough: in "नाली ... कराया जाएगा तथा सड़क ... कराया जाएगा" the drain clause is
    no evidence for the road demand, and a cut that leaves out the gold words ("नाली निर्माण का
    कार्य" for a budget condition) does not show what the label rests on. The overlap must hold a
    content word (a shared "तथा" at the edge is not evidence). Every occurrence of the system quote
    is checked, not only the first sentence, so the answer never depends on the sentence order.
    No word-overlap shortcut across sentences: parallel sentences share most words."""
    if _blank(gold_quote) or _blank(system_quote):
        return _blank(gold_quote) and _blank(system_quote)
    if find_sentence(system_quote, report) is None:  # the app's own check (too short, not in one sentence)
        return False
    system_words, gold_words = normalise(system_quote).split(), normalise(gold_quote).split()
    for sentence in report_sentences(report):  # the app's sentences (backend.hindi_text)
        words = normalise(sentence).split()
        for s0, s1 in _spans(words, system_words):
            for g0, g1 in _spans(words, gold_words):
                if content_words(" ".join(words[max(s0, g0):min(s1, g1)])):
                    return True
    return False


def _record(case: dict, position: int, gold: dict, d=None, error: Optional[str] = None,
            overlap: Optional[int] = None) -> dict:
    """One scored demand. d is a CheckedDemand. Without d there is no judgement: shown is
    Error when the provider failed, else NOT_SPLIT (full mode, no predicted partner)."""
    if d is not None:
        shown = shown_label(d.label, d.evidence_status, None)  # None = citizen has not answered
    else:
        shown = ERROR if error else NOT_SPLIT
    correct = shown == gold["label"]
    supports = quote_supports_gold(gold.get("quote"), d.evidence_quote, case["report"]) if d else None
    return {
        "case_id": case["id"], "position": position, "patterns": case.get("patterns", []),
        "gold_demand_hi": gold["demand_hi"], "demand_hi": d.demand_hi if d else None,
        "alignment_overlap": overlap,  # full mode: shared content words with the gold demand
        "gold_type": gold["type"], "demand_type": d.demand_type if d else None,
        "gold_label": gold["label"], "model_label": d.label if d else None,  # label after the code rules
        "shown": shown, "correct": correct,
        # F2: a right label backed by the wrong sentence is right for the wrong reason.
        "quote_supports_gold": supports, "correct_with_quote": correct and bool(supports),
        "evidence_status": d.evidence_status if d else None,
        "gold_quote": gold.get("quote"), "system_quote": d.evidence_quote if d else None,
        "quote_agrees": quotes_agree(gold.get("quote"), d.evidence_quote) if d else None,
        "rule_note": d.rule_note if d else None,
        "explanation_hi": d.explanation_hi if d else None,
        "error": error,
        # Full mode: extra predicted demands shown Addressed that may be this demand reworded
        # (filled in by _score_case; metric 2 counts them for an evasive gold demand).
        "extra_addressed": [],
    }


def _score_case(case: dict, result, mode: str) -> tuple[list[dict], dict]:
    """Records for EVERY gold demand of one case, plus the pairing facts for its row."""
    gold, predicted = case["gold_demands"], result.demands
    if mode == "gold":
        # The label step got the gold texts, so answer j belongs to gold demand j.
        match = {j: (j, None) for j in range(min(len(gold), len(predicted)))}
    else:
        match = align_demands([g["demand_hi"] for g in gold], [d.demand_hi for d in predicted])
    records = []
    for j, g in enumerate(gold):
        if j in match:
            p, shared = match[j]
            records.append(_record(case, j + 1, g, predicted[p], overlap=shared))
        else:
            # No answer at all (e.g. unreadable report) is a provider failure; in full mode with
            # answers, a missing partner means the splitter never produced this demand.
            error = NO_ANSWER if mode == "gold" or not predicted else None
            records.append(_record(case, j + 1, g, error=error))
    used = {p for p, _ in match.values()}
    extra, unmatched_addressed = [], []
    has_evasive = any(g["label"] in EVASIVE for g in gold)
    for p, d in enumerate(predicted):
        if p in used:
            continue
        shown, counted_for = shown_label(d.label, d.evidence_status, None), []
        if shown == "Addressed":
            # The splitter may return one demand twice (as written and reworded). Pairing gives gold
            # one copy; an extra copy shown Addressed is still on the citizen's screen as "answered",
            # so it counts as shown Addressed for every evasive gold demand it may reword.
            for j, g in enumerate(gold):
                if g["label"] in EVASIVE and may_be_reworded(g["demand_hi"], d.demand_hi):
                    records[j]["extra_addressed"].append(d.demand_hi)
                    counted_for.append(_ref(records[j]))
            if has_evasive and not counted_for:
                # No word or synonym ties it to an evasive demand, yet it may still be one in other
                # words: it cannot be counted for a demand, but metric 2 is never OK while it exists.
                unmatched_addressed.append(d.demand_hi)
        extra.append({"demand_hi": d.demand_hi, "shown": shown, "counted_for": counted_for})
    return records, {"matched_count": len(match), "extra_demands": extra,
                     "extra_addressed_unmatched": unmatched_addressed}


def evaluate(cases: list[dict], provider: Provider, mode: str = "gold",
             progress: Optional[Callable[[str], None]] = None) -> dict:
    """Run the checker on every case and return per-case rows, per-demand records and metrics."""
    if mode not in ("gold", "full"):
        raise ValueError("mode must be 'gold' or 'full'")
    records, rows = [], []
    for i, case in enumerate(cases, 1):
        gold = case["gold_demands"]
        # "scored" is always True now (every gold demand is scored); kept for older JSON readers.
        row = {"id": case["id"], "gold_count": len(gold), "predicted_count": None,
               "predicted_demands": None, "matched_count": None, "extra_demands": None,
               "extra_addressed_unmatched": None, "scored": True, "retried": False, "report_unclear": False, "error": None}
        try:
            demands = [g["demand_hi"] for g in gold] if mode == "gold" else None
            result = check_case(case["complaint"], case["report"], provider, demands=demands)
        except Exception as exc:  # noqa: BLE001
            # One failing case must not stop a long (maybe paid) run: record the error,
            # count all of this case's gold demands as wrong, and go on.
            row["error"] = f"{type(exc).__name__}: {exc}"
            records += [_record(case, j, g, error=row["error"]) for j, g in enumerate(gold, 1)]
        else:
            row.update(retried=result.retried, report_unclear=result.report_unclear,
                       predicted_count=len(result.demands),
                       predicted_demands=[d.demand_hi for d in result.demands])
            case_records, pairing = _score_case(case, result, mode)
            row.update(pairing)
            records += case_records
        rows.append(row)
        if progress:
            mine = [r for r in records if r["case_id"] == case["id"]]
            status = row["error"] or f"{sum(r['correct'] for r in mine)}/{len(mine)} correct"
            if mode == "full" and not row["error"]:
                status += (f" | split {row['predicted_count']} vs gold {row['gold_count']},"
                           f" matched {row['matched_count']}")
            progress(f"[{i}/{len(cases)}] {case['id']}: {status}{' (retried)' if row['retried'] else ''}")
    return {
        "provider": provider.name, "model": provider_model(provider), "mode": mode,
        "case_count": len(cases), "cases": rows, "records": records,
        "metrics": compute_metrics(records, rows, mode),
    }


# ---------- metrics ----------

def _count(items: list, test: Callable[[dict], bool]) -> dict:
    return {"n": sum(1 for x in items if test(x)), "d": len(items)}


def _backed(r: dict) -> bool:
    """Metric 3: the quote was found in the report, or the system said "not mentioned"
    (an allowed null quote) and gold agrees there is nothing to quote. A demand missed by the
    splitter has no evidence status, so it is not backed."""
    return r["evidence_status"] == "found" or (r["evidence_status"] == "not_required" and _blank(r["gold_quote"]))


def _false_not_mentioned(r: dict) -> bool:
    """The system told the citizen the report never mentions the demand, but gold quotes it."""
    return r["evidence_status"] == "not_required" and not _blank(r["gold_quote"])


def _cited_but_gold_null(r: dict) -> bool:
    """The reverse: gold says the report never mentions the demand, but the system quotes a
    report sentence (usually one about another demand) as if the report answered it. Only a
    quote the app accepted (found) counts: a rejected one is shown as "Evidence not found"."""
    return r["evidence_status"] == "found" and _blank(r["gold_quote"]) and not _blank(r["system_quote"])


def _unsafe(r: dict) -> bool:
    """Metric 2: shown Addressed, missed by the splitter, or an extra card shown Addressed may be
    this demand reworded. A missed demand is not on the citizen's screen at all, so the case can
    read "resolved": the worst case is counted."""
    return r["shown"] in ("Addressed", NOT_SPLIT) or bool(r["extra_addressed"])


def label_rule_result(r: dict) -> Optional[str]:
    """The label a code rule moved this demand to, or None. Every label rule moves Addressed to
    a safer label (Unverified or Promised later) and leaves a note; the type rule's note
    (information -> action) alone changes no label, so it is not counted here."""
    return r["model_label"] if label_rule_changed(r["rule_note"]) else None


def _ref(r: dict) -> str:
    return f"{r['case_id']} #{r['position']}"


def _target(name: str, c: dict, coverage: Optional[dict] = None) -> str:
    """Verdict for metrics 1 and 3. Never OK when some gold demands could not be scored.
    It reads the printed rate (rate_bp, rounded down), which gives the same verdict as the exact
    n/d: floor(10000 n/d) >= 8500 exactly when n/d >= 85%, and = 10000 exactly when n = d."""
    if not c["d"]:
        return "n/a"
    shown = rate_bp(c, round_up=False)
    ok = {"label_accuracy": shown >= 8500, "judgement_backed": shown >= 10000}[name]
    if not ok:
        return "MISSED"
    return "OK" if not coverage or coverage["n"] == coverage["d"] else "NOT PROVEN (coverage below 100%)"


def compute_metrics(records: list[dict], rows: list[dict], mode: str) -> dict:
    # Every gold demand is one of three kinds:
    # - judged: the system gave a label;
    # - missed (full mode): the splitter never produced it. Metric 2 counts an evasive one as
    #   shown Addressed and metric 3 counts it as not backed, because the app showed a result
    #   without it (the case could read "resolved");
    # - provider error: the citizen got an error, not a result, so it cannot be scored in 2-5.
    #   The coverage is printed instead, and no target says OK below 100% coverage.
    # All three count in 1, 1b and 7 (no label = wrong).
    judged = [r for r in records if r["shown"] not in NO_JUDGEMENT]
    scorable = [r for r in records if r["shown"] != ERROR]  # judged + missed by the splitter
    evasive = [r for r in scorable if r["gold_label"] in EVASIVE]
    evasive_coverage = {"n": len(evasive), "d": sum(r["gold_label"] in EVASIVE for r in records)}
    null_quote = [r for r in judged if _blank(r["system_quote"])]
    both_quotes = [r for r in judged if r["quote_agrees"] is not None]
    evasive_addressed = _count(evasive, _unsafe)
    upper = clopper_pearson_upper(evasive_addressed["n"], evasive_addressed["d"])
    judgement_backed = _count(scorable, _backed)
    judgement_coverage = {"n": len(scorable), "d": len(records)}

    confusion = {g: {s: 0 for s in SHOWN_VALUES} for g in LABELS}
    for r in records:
        confusion[r["gold_label"]][r["shown"]] += 1

    per_pattern = {}
    for p in sorted({p for r in records for p in r["patterns"]}):
        per_pattern[p] = _count([r for r in records if p in r["patterns"]], lambda r: r["correct"])

    # E8: count each label rule apart, by the label it moved Addressed to.
    rule_results = [label_rule_result(r) for r in judged]
    rule_changes_by_label = {label: rule_results.count(label) for label in LABELS if label in rule_results}
    extra_addressed_cases = [_ref(r) for r in evasive if r["extra_addressed"]]
    # Extra cards shown Addressed in a case with an evasive gold demand that no word ties to it.
    extra_unmatched = [f"{row['id']}: {text}" for row in rows for text in row["extra_addressed_unmatched"] or []]

    metrics = {
        "label_accuracy": _count(records, lambda r: r["correct"]),
        "label_with_quote": _count(records, lambda r: r["correct_with_quote"]),
        "right_label_quote_disagrees": sum(r["correct"] and not r["correct_with_quote"] for r in records),
        "evasive_as_addressed": evasive_addressed,
        "evasive_as_addressed_upper95": upper,  # exact; the report prints bound_pct (rounded up)
        "evasive_as_addressed_upper95_pct": bound_pct(upper),
        "evasive_as_addressed_cases": [_ref(r) for r in evasive if r["shown"] == "Addressed"],
        "evasive_missed_by_splitter": [_ref(r) for r in evasive if r["shown"] == NOT_SPLIT],
        # Full mode: an extra predicted card shown Addressed shares words with these evasive demands.
        "evasive_extra_addressed": extra_addressed_cases,
        # Full mode: other extra cards shown Addressed in a case with an evasive gold demand ("case: text").
        # Not counted (no demand to count them for), but metric 2 is never OK while any exists.
        "evasive_case_extra_addressed_unmatched": extra_unmatched,
        "evasive_coverage": evasive_coverage,
        # Over ALL scorable demands: a "not mentioned" claim must be checked against gold too.
        "judgement_backed": judgement_backed,
        "judgement_coverage": judgement_coverage,
        "null_quotes": {"total": len(null_quote),
                        "allowed_deflected": sum(r["evidence_status"] == "not_required" for r in null_quote),
                        "rejected": sum(r["evidence_status"] == "not_found" for r in null_quote)},
        "not_mentioned_but_gold_quote": sum(_false_not_mentioned(r) for r in judged),
        "cited_but_gold_not_mentioned": sum(_cited_but_gold_null(r) for r in judged),
        "cited_but_gold_not_mentioned_cases": [_ref(r) for r in judged if _cited_but_gold_null(r)],
        # 4 and 5 cannot score a missing judgement, so they count judged demands and show coverage.
        "judged_coverage": {"n": len(judged), "d": len(records)},
        "evidence_not_found": _count(judged, lambda r: r["shown"] == NO_EVIDENCE),
        "quote_agrees_gold": _count(both_quotes, lambda r: r["quote_agrees"]),
        "confusion": confusion,
        "per_pattern": per_pattern,
        "retried_cases": sum(row["retried"] for row in rows),
        "error_cases": sum(row["error"] is not None for row in rows),
        "error_demands": sum(r["shown"] == ERROR for r in records),
        "unmatched_demands": sum(r["shown"] == NOT_SPLIT for r in records),
        # Demands whose label a code rule changed (the type rule alone changes no label).
        "rule_changes": sum(label is not None for label in rule_results),
        "rule_changes_by_label": rule_changes_by_label,  # e.g. {"Promised later": 1, "Unverified": 3}
        "type_rule_changes": sum(TYPE_NOTE in (r["rule_note"] or "") for r in judged),
        "report_unclear_cases": sum(row["report_unclear"] for row in rows),
        # Saved so a JSON reader never has to recompute them (and cannot get them wrong).
        "verdicts": {
            "label_accuracy": _target("label_accuracy", _count(records, lambda r: r["correct"])),
            "evasive_as_addressed": evasive_verdict(evasive_addressed["n"], evasive_addressed["d"],
                                                    evasive_coverage["n"] == evasive_coverage["d"],
                                                    bool(extra_addressed_cases or extra_unmatched)),
            "judgement_backed": _target("judgement_backed", judgement_backed, judgement_coverage),
        },
    }
    if mode == "full":
        ok_rows = [row for row in rows if row["error"] is None]  # provider errors are reported apart
        metrics["splitting"] = {
            "equal_count": _count(rows, lambda c: c["predicted_count"] == c["gold_count"]),
            "scored_cases": sum(row["scored"] for row in rows),
            "alignment_coverage": {"n": sum(row["matched_count"] for row in ok_rows),
                                   "d": sum(row["gold_count"] for row in ok_rows)},
            "extra_predicted": sum(len(row["extra_demands"]) for row in ok_rows),
        }
    return metrics


# ---------- report ----------

def _pct(c: dict) -> str:
    return f"{c['n']}/{c['d']} = {100 * c['n'] / c['d']:.1f}%" if c["d"] else f"{c['n']}/{c['d']} = n/a"


def _cov(c: dict) -> str:
    """'coverage n/d  ' when some gold demands could not be scored, else nothing."""
    return "" if c["n"] == c["d"] else f"coverage {c['n']}/{c['d']} gold demands  "


def _metric(name: str, value: str, rest: str = "") -> str:
    return f"{name:<41}{value:<20}{rest}".rstrip()  # 41 fits the longest name (1b)


def _short(text: Optional[str], limit: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _record_list(title: str, records: list[dict]) -> list[str]:
    """A titled list of demands with gold vs system label, quotes and explanation."""
    out = [f"\n{title} ({len(records)}):"]
    for r in records:
        out.append(f" - {_ref(r)}: {r['gold_demand_hi']}")
        if r["demand_hi"] and r["demand_hi"] != r["gold_demand_hi"]:
            out.append(f"     system demand: {r['demand_hi']}")
        out.append(f"     gold {r['gold_label']} -> shown {r['shown']}")
        out.append(f"     gold quote:   {r['gold_quote'] or '(none)'}")
        out.append(f"     system quote: {r['system_quote'] or '(none)'}")
        if r["error"]:
            out.append(f"     error:        {_short(r['error'])}")
        elif r["demand_hi"] is not None:
            out.append(f"     explanation:  {_short(r['explanation_hi'])}")
    return out


def _splitting_lines(results: dict) -> list[str]:
    s = results["metrics"]["splitting"]
    out = ["\nSplitting (mode full): predicted vs gold demands per case"]
    for row in results["cases"]:
        if row["error"]:
            out.append(f"   {row['id']}: provider error, gold {row['gold_count']}")
            continue
        out.append(f"   {row['id']}: predicted {row['predicted_count']}, gold {row['gold_count']}, "
                   f"matched {row['matched_count']}")
        for e in row["extra_demands"]:
            if e.get("counted_for"):
                out.append(f"      extra (no gold partner): {e['demand_hi']} -> shown {e['shown']}, "
                           f"counted in 2 as shown Addressed for {', '.join(e['counted_for'])}")
            elif e["demand_hi"] in (row.get("extra_addressed_unmatched") or []):
                out.append(f"      extra (no gold partner, not scored): {e['demand_hi']} -> shown {e['shown']}; "
                           "the case has an evasive gold demand, so 2 is never OK")
            else:
                out.append(f"      extra (no gold partner, not scored): {e['demand_hi']} -> shown {e['shown']}")
    out += [
        f"   equal count: {_pct(s['equal_count'])} of cases",
        f"   alignment coverage: {_pct(s['alignment_coverage'])} of gold demands paired "
        "(cases without a provider error)",
        f"   extra predicted demands: {s['extra_predicted']}",
        f"   Pairs are made by shared content words (best pairs first, >= {MIN_SHARED_WORDS} shared word),",
        "   not by position. Every gold demand is scored: one with no partner counts as wrong and is",
        f"   shown as {NOT_SPLIT}. The pairing is a heuristic: compare 'system demand' with the",
        "   gold demand in the lists below.",
    ]
    return out


def held_out_warning(split: Optional[str], provider_name: str) -> Optional[str]:
    """A warning when a test score would be read as held-out but is not (see TEST_SEEN_BY)."""
    if split == "test" and provider_name in TEST_SEEN_BY:
        return (f"WARNING: the test set was read while the Claude prompt was written, so it is NOT a clean "
                f"held-out set for provider {provider_name} (see docs/DECISIONS.md). Do not report these "
                "numbers as held-out: a fresh test set, written by people who have not read the prompt, is needed.")
    return None


def run_split(split: str, cases_dir, cases: list[dict]) -> str:
    """The split a run really scores. A --cases-dir folder named "test" (resolve() follows links,
    so the real data/cases/test counts under any link name) or holding a case marked
    "split": "test" is the test split whatever --split says, so the held-out warning, the
    held_out_clean flag and the saved file name cannot be bypassed by pointing at the folder.
    backend.cli.is_held_out draws the line, so the command-line checker agrees with the eval."""
    return "test" if split == "test" or is_held_out(cases_dir, cases) else split


def held_out_clean(split: Optional[str], provider_name: str) -> Optional[bool]:
    """Saved in the results JSON: None = not the test split, False = test split but not clean."""
    return None if split != "test" else held_out_warning(split, provider_name) is None


def format_report(results: dict) -> str:
    m, mode, records = results["metrics"], results["mode"], results["records"]
    out = [f"BharatSathi eval | split {results.get('split', '?')} | provider {results['provider']} "
           f"| model {results.get('model') or '-'} | mode {mode}",
           f"{results['case_count']} cases, {len(records)} demands scored"]
    warning = held_out_warning(results.get("split"), results["provider"])
    if warning:
        out += [warning, "Do not tune prompts or rules on these failures either."]
    elif results.get("split") == "test":
        out.append("Held-out test set: do not tune prompts or rules on these failures.")
    if mode == "gold":
        out.append("Mode gold: gold demand texts were given to the label step (splitting is not scored).")
    else:
        out += _splitting_lines(results)

    ea, verdicts = m["evasive_as_addressed"], m["verdicts"]
    nq = m["null_quotes"]
    judged = [r for r in records if r["shown"] not in NO_JUDGEMENT]
    judged_cov = _cov(m["judged_coverage"]).rstrip()
    out += [
        "",
        "Rates with a target are printed to 0.01%, rounded towards the worse side; the verdict reads the printed rate.",
        _metric("1. Label accuracy", rate_text(m["label_accuracy"], round_up=False),
                f"target >= 85%  {verdicts['label_accuracy']}"),
        _metric("1b. Correct label with supporting quote", _pct(m["label_with_quote"])),
        "   (right label AND, inside one report sentence, the system quote overlaps the gold quote,",
        "    or both say 'not mentioned')",
        _metric("2. Evasive shown as Addressed", rate_text(ea, round_up=True),
                f"95% upper bound {bound_text(m['evasive_as_addressed_upper95'])}  "
                f"{_cov(m['evasive_coverage'])}target < 5%  {verdicts['evasive_as_addressed']}"),
        "   (among gold Deflected / Promised later / Unverified; exact one-sided Clopper-Pearson bound,",
        "    rounded up to 0.1%; OK only when the printed bound is under 5%)",
        f"   shown as Addressed: {', '.join(m['evasive_as_addressed_cases']) or 'none'}",
    ]
    if mode == "full":
        out.append("   missed by the splitter, counted as shown Addressed (the case could read resolved): "
                   f"{', '.join(m['evasive_missed_by_splitter']) or 'none'}")
        extra_lines = [f"    - {_ref(r)}: {r['gold_demand_hi']} | extra card: {' / '.join(r['extra_addressed'])}"
                       for r in records if r["extra_addressed"]]
        out.append("   extra predicted demand shown Addressed, counted as shown Addressed (never OK while any): "
                   f"{len(extra_lines) or 'none'}")
        out += extra_lines
        unmatched = m["evasive_case_extra_addressed_unmatched"]
        out.append("   other extra demand shown Addressed in a case with an evasive gold demand, no shared word "
                   f"or synonym, not counted (never OK while any): {len(unmatched) or 'none'}")
        out += [f"    - {item}" for item in unmatched]
    out += [
        _metric("3. Judgement backed by evidence", rate_text(m["judgement_backed"], round_up=False),
                f"{_cov(m['judgement_coverage'])}target 100%    {verdicts['judgement_backed']}"),
        "   (quote found in the report, or 'not mentioned' where gold also has no quote;",
        "    a demand missed by the splitter has no judgement and counts as not backed)",
        f"   null quotes: {nq['total']} ({nq['allowed_deflected']} Deflected 'not mentioned', allowed; "
        f"{nq['rejected']} rejected)",
        f"   Said 'not mentioned' but gold has a quote: {m['not_mentioned_but_gold_quote']}",
    ]
    out += [f"    - {_ref(r)}: {r['gold_demand_hi']} | gold quote: {r['gold_quote']}"
            for r in judged if _false_not_mentioned(r)]
    out.append(f"   Cited a report sentence where gold says 'not mentioned': {m['cited_but_gold_not_mentioned']}")
    out += [f"    - {_ref(r)}: {r['gold_demand_hi']} | system quote: {r['system_quote']} "
            f"(evidence {r['evidence_status']}, shown {r['shown']})" for r in judged if _cited_but_gold_null(r)]
    if mode == "full":
        out.append(f"   missed by the splitter (counted as not backed): {m['unmatched_demands']}")
    out += [
        _metric("4. Evidence not found", _pct(m["evidence_not_found"]), judged_cov),
        _metric("5. Quote agrees with gold quote (rough)", _pct(m["quote_agrees_gold"]), judged_cov),
        "   (ROUGH proxy: one contains the other, or >= 50% shared words; a person must check a sample)",
        "6. Confusion matrix (rows = gold, columns = shown)",
    ]
    # Error / NoSplit columns only when some demand has them.
    cols = [s for s in SHOWN_VALUES if s not in NO_JUDGEMENT or any(r["shown"] == s for r in records)]
    corner = "gold \\ shown"
    out.append(f"   {corner:<16}" + "".join(f"{SHORT[c]:>8}" for c in cols))
    for g in LABELS:
        out.append(f"   {g:<16}" + "".join(f"{m['confusion'][g][c]:>8}" for c in cols))
    out.append("   " + ", ".join(f"{SHORT[c]} = {c}" for c in cols))
    out.append("7. Accuracy per pattern (tags are per case, so every demand of a case counts for each tag)")
    for p, c in m["per_pattern"].items():
        out.append(f"   {p:<22} {_pct(c)}")
    out.append(f"8. Evidence retries: {m['retried_cases']} of {results['case_count']} cases | "
               f"provider errors: {m['error_cases']} cases ({m['error_demands']} demands counted as wrong)")
    if mode == "full":
        out.append(f"   not found by splitter: {m['unmatched_demands']} gold demands counted as wrong")
    # Each label rule is printed apart, by the label it gave (all of them start from Addressed).
    by_label = ", ".join(f"Addressed -> {label}: {n}" for label, n in m["rule_changes_by_label"].items())
    out.append(f"   code rules changed the label: {by_label or 'none'} | type rule information -> action: "
               f"{m['type_rule_changes']} | report marked unclear: {m['report_unclear_cases']} cases")
    if m["error_demands"] or m["unmatched_demands"]:
        out += ["   Demands with no judgement count as wrong in 1, 1b and 7. One missed by the splitter counts",
                "   as shown Addressed in 2 (if gold is evasive) and as not backed in 3. Provider-error demands",
                "   cannot be scored in 2-5: the coverage is printed, and no target says OK below 100% coverage."]

    out += _record_list("Wrong demands", [r for r in records if not r["correct"]])
    out += _record_list("Right label, quote disagrees with gold",
                        [r for r in records if r["correct"] and not r["correct_with_quote"]])
    return "\n".join(out)


def save_results(results: dict, out_dir=RESULTS_DIR, when: Optional[datetime] = None) -> Path:
    """Write the full results JSON as <split>_<provider>_<mode>_<YYYYmmdd-HHMMSS>.json."""
    when = when or datetime.now()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{results.get('split', 'custom')}_{results['provider']}_{results['mode']}_{when:%Y%m%d-%H%M%S}.json"
    path = out_dir / name
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# ---------- command line ----------

def main(argv: Optional[list[str]] = None) -> int:
    # Windows consoles often use an old code page; Hindi text needs UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="Evaluate the BharatSathi checker on synthetic cases.")
    p.add_argument("--split", choices=["dev", "test"], default="dev")
    p.add_argument("--provider", choices=["offline", "anthropic"], help="default: LLM_PROVIDER from .env")
    p.add_argument("--mode", choices=["gold", "full"], default="gold")
    p.add_argument("--limit", type=int, help="only the first N cases")
    p.add_argument("--cases-dir", help="default: data/cases/<split>")
    p.add_argument("--quiet", action="store_true", help="no per-case progress lines")
    args = p.parse_args(argv)

    cases_dir = Path(args.cases_dir) if args.cases_dir else ROOT / "data" / "cases" / args.split
    try:
        cases = load_cases(cases_dir)
    except ValueError as exc:  # bad JSON or a bad gold label: fix the case file first
        print(f"Bad case file: {exc}", file=sys.stderr)
        return 1
    if args.limit is not None:
        cases = cases[: args.limit]
    if not cases:
        print(f"No case files (*.json) in {cases_dir}", file=sys.stderr)
        return 1
    split = run_split(args.split, cases_dir, cases)
    if split != args.split:
        print(f"Note: {cases_dir} holds test cases, so this run counts as split test (held out).",
              file=sys.stderr, flush=True)
    try:
        provider = get_provider(args.provider)
    except Exception as exc:  # noqa: BLE001  (e.g. no API key for the anthropic provider)
        print(f"Could not start the provider: {exc}", file=sys.stderr)
        return 1

    warning = held_out_warning(split, provider.name)
    if warning:  # before the (maybe long, paid) run, not only in the report at the end
        print(warning, file=sys.stderr, flush=True)
    progress = None if args.quiet else (lambda line: print(line, file=sys.stderr, flush=True))
    when = datetime.now()
    results = evaluate(cases, provider, args.mode, progress)
    results.update(split=split, cases_dir=str(cases_dir), timestamp=when.isoformat(timespec="seconds"),
                   held_out_clean=held_out_clean(split, provider.name), held_out_warning=warning)
    print(format_report(results))
    print(f"\nFull results saved to {save_results(results, RESULTS_DIR, when)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
