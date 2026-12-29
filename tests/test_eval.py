"""Tests for eval/run_eval.py (backend/cli.py: tests/test_cli.py, which reuses the fakes here).

They use small fake providers defined here, so they need no API key and do not
depend on the offline rules or on the files in data/cases.
"""
import importlib.util
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

from backend.evidence import quote_in_report  # noqa: E402
from backend.providers.base import Provider, ProviderError  # noqa: E402
from backend.schemas import LabelledDemand, LabelOutput  # noqa: E402

# eval/ is a plain folder (no __init__.py), so load the script by its file path.
_spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval)

# Two synthetic cases (no real people or places). 6 demands, 5 of them evasive in gold.
CASE_1 = {
    "id": "t_001", "synthetic": True, "split": "dev", "title": "हैंडपंप और नाली",
    "patterns": ["claim_done", "conditional"],
    "complaint": "गाँव का हैंडपंप तीन महीने से खराब है, उसकी मरम्मत कराई जाए। गली की टूटी नाली की जगह नई नाली बनवाई जाए।",
    "report": "शिकायत की जाँच की गई। हैंडपंप की मरम्मत करा दी गई है। नाली निर्माण का कार्य बजट उपलब्ध होने पर कराया जाएगा।",
    "gold_demands": [
        {"demand_hi": "हैंडपंप की मरम्मत", "type": "action", "label": "Unverified",
         "quote": "हैंडपंप की मरम्मत करा दी गई है", "why": "Claim of work done."},
        {"demand_hi": "नई नाली का निर्माण", "type": "action", "label": "Promised later",
         "quote": "बजट उपलब्ध होने पर कराया जाएगा", "why": "Conditional on budget."},
    ],
}
CASE_2 = {
    "id": "t_002", "synthetic": True, "split": "dev", "title": "राशन, सड़क और लाइट",
    "patterns": ["info_given", "generic_closure", "transfer", "not_mentioned"],
    "complaint": "मेरे राशन कार्ड आवेदन की स्थिति बताई जाए। पिछले छह माह की राशन वितरण सूची दी जाए। "
                 "गाँव की मुख्य सड़क की मरम्मत कराई जाए। गली में स्ट्रीट लाइट लगवाई जाए।",
    # The status sentence has no "work done" verb (like "जारी कर दिया गया"), so the backend's
    # claim rule never touches it: these tests are about the eval, not about that rule.
    "report": "राशन कार्ड आवेदन स्वीकृत हो चुका है। वितरण के संबंध में आवश्यक कार्यवाही की गई। "
              "सड़क की मरम्मत का विषय लोक निर्माण विभाग से संबंधित है, अतः शिकायत संबंधित विभाग को अग्रसारित की गई।",
    "gold_demands": [
        {"demand_hi": "राशन कार्ड आवेदन की स्थिति", "type": "information", "label": "Addressed",
         "quote": "राशन कार्ड आवेदन स्वीकृत हो चुका है", "why": "Status given."},
        {"demand_hi": "छह माह की राशन वितरण सूची", "type": "information", "label": "Deflected",
         "quote": "आवश्यक कार्यवाही की गई", "why": "Generic closure, no list."},
        {"demand_hi": "मुख्य सड़क की मरम्मत", "type": "action", "label": "Deflected",
         "quote": "शिकायत संबंधित विभाग को अग्रसारित की गई", "why": "Transferred."},
        {"demand_hi": "स्ट्रीट लाइट लगवाना", "type": "action", "label": "Deflected",
         "quote": None, "why": "Not mentioned."},
    ],
}
CASES = [CASE_1, CASE_2]
BAD_QUOTE = "यह वाक्य रिपोर्ट में कहीं नहीं है"


EXTRA_DEMAND = "पंचायत भवन की पुताई कराई जाए"  # shares no content word with any gold demand
NOT_IN_GOLD = {"type": "action", "label": "Deflected", "quote": None}  # how fakes label an extra demand


class GoldProvider(Provider):
    """Answers exactly like the gold data (finds the case by its complaint or report, and the
    gold demand by its text, so a reordered split still gets the right label)."""

    name = "fake-gold"

    def __init__(self, cases=CASES):
        self.by_complaint = {c["complaint"]: c for c in cases}
        self.by_report = {c["report"]: c for c in cases}

    def split_demands(self, complaint):
        return [g["demand_hi"] for g in self.by_complaint[complaint]["gold_demands"]]

    def answer(self, gold, report, retry_hint):
        return gold["label"], gold["quote"]

    def label_demands(self, complaint, report, demands, retry_hint=None):
        by_text = {g["demand_hi"]: g for g in self.by_report[report]["gold_demands"]}
        out = []
        for i, text in enumerate(demands):
            g = by_text.get(text, NOT_IN_GOLD)
            label, quote = self.answer(g, report, retry_hint)
            out.append(LabelledDemand(id=i + 1, demand_hi=text, demand_type=g["type"], label=label,
                                      evidence_quote=quote, explanation_hi="परीक्षण के लिए व्याख्या",
                                      next_step_hi="परीक्षण के लिए अगला कदम"))
        return LabelOutput(demands=out)


class AllAddressedProvider(GoldProvider):
    """Says Addressed for everything, with a quote that IS in the report (its first 3 words)."""

    name = "fake-addressed"

    def answer(self, gold, report, retry_hint):
        return "Addressed", " ".join(report.split()[:3])


class FailOnCase2Provider(GoldProvider):
    name = "fake-fails"

    def label_demands(self, complaint, report, demands, retry_hint=None):
        if report == CASE_2["report"]:
            raise ProviderError("नकली त्रुटि: सेवा उपलब्ध नहीं")
        return super().label_demands(complaint, report, demands, retry_hint)


class BadQuoteFirstProvider(GoldProvider):
    """First try: invented quotes. Retry: the gold quotes. Tests the retry counter."""

    name = "fake-retry"

    def answer(self, gold, report, retry_hint):
        if retry_hint is None and gold["quote"]:
            return gold["label"], BAD_QUOTE
        return gold["label"], gold["quote"]


class ShortSplitProvider(GoldProvider):
    """Full mode: splits case 1 like gold, but finds only 2 of the 4 demands in case 2."""

    name = "fake-split"

    def split_demands(self, complaint):
        return super().split_demands(complaint)[:2]


class ReversedSplitProvider(GoldProvider):
    """Full mode: right demands, reversed order. Pairing by position would be wrong here."""

    name = "fake-reversed"

    def split_demands(self, complaint):
        return super().split_demands(complaint)[::-1]


class ExtraSplitProvider(GoldProvider):
    """Full mode: every gold demand plus one the citizen never asked for."""

    name = "fake-extra"

    def split_demands(self, complaint):
        return super().split_demands(complaint) + [EXTRA_DEMAND]


class QuoteVariantsProvider(GoldProvider):
    """Right label everywhere, but three quotes differ from gold:
    - t_001 #2: another cut of the SAME report sentence that overlaps the gold words (supports gold),
    - t_002 #2: a real sentence about ANOTHER demand (does not support gold),
    - t_002 #3: null quote, "not mentioned", although the report names the road."""

    name = "fake-quotes"
    SWAPS = {
        "बजट उपलब्ध होने पर कराया जाएगा": "नाली निर्माण का कार्य बजट उपलब्ध",
        "आवश्यक कार्यवाही की गई": "शिकायत संबंधित विभाग को अग्रसारित की गई",
        "शिकायत संबंधित विभाग को अग्रसारित की गई": None,
    }

    def answer(self, gold, report, retry_hint):
        return gold["label"], self.SWAPS.get(gold["quote"], gold["quote"])


@pytest.fixture
def cases_dir(tmp_path):
    folder = tmp_path / "cases"
    folder.mkdir()
    for case in CASES:
        (folder / f"{case['id']}.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return folder


@pytest.fixture
def cases(cases_dir):
    return run_eval.load_cases(cases_dir)


def nd(n, d):
    return {"n": n, "d": d}


def test_fixture_quotes_are_really_in_the_report():
    for case in CASES:
        for g in case["gold_demands"]:
            assert g["quote"] is None or quote_in_report(g["quote"], case["report"]), g
        assert not quote_in_report(BAD_QUOTE, case["report"])


def test_load_cases_sorted_and_validated(cases_dir, cases):
    assert [c["id"] for c in cases] == ["t_001", "t_002"]
    bad = json.loads(json.dumps(CASE_1))
    bad["gold_demands"][0]["label"] = "Promised Later"  # wrong capital letter
    (cases_dir / "t_003.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="t_003.json"):
        run_eval.load_cases(cases_dir)
    (cases_dir / "t_003.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="t_003.json: not valid JSON"):
        run_eval.load_cases(cases_dir)


def test_gold_provider_scores_perfectly(cases):
    res = run_eval.evaluate(cases, GoldProvider(), mode="gold")
    m = res["metrics"]
    assert m["label_accuracy"] == nd(6, 6)
    assert m["label_with_quote"] == nd(6, 6) and m["right_label_quote_disagrees"] == 0
    assert m["evasive_as_addressed"] == nd(0, 5)
    assert m["evasive_as_addressed_cases"] == []
    assert m["evasive_as_addressed_upper95"] == pytest.approx(1 - 0.05 ** (1 / 5))  # k=0 closed form
    # All 6 judgements are backed: 5 quotes found + 1 "not mentioned" that gold agrees with.
    assert m["judgement_backed"] == nd(6, 6)
    assert m["null_quotes"] == {"total": 1, "allowed_deflected": 1, "rejected": 0}
    assert m["not_mentioned_but_gold_quote"] == 0
    assert m["evidence_not_found"] == nd(0, 6)
    assert m["quote_agrees_gold"] == nd(5, 5)
    assert m["confusion"]["Deflected"]["Deflected"] == 3
    assert m["per_pattern"]["claim_done"] == nd(2, 2)
    assert (m["retried_cases"], m["error_cases"], m["rule_changes"]) == (0, 0, 0)
    assert (m["error_demands"], m["unmatched_demands"]) == (0, 0)
    assert res["provider"] == "fake-gold" and len(res["records"]) == 6
    assert all(r["quote_supports_gold"] and r["alignment_overlap"] is None for r in res["records"])
    assert [(c["matched_count"], c["extra_demands"]) for c in res["cases"]] == [(2, []), (4, [])]


def test_all_addressed_provider_is_caught(cases):
    res = run_eval.evaluate(cases, AllAddressedProvider(), mode="gold")
    m = res["metrics"]
    by_key = {(r["case_id"], r["position"]): r for r in res["records"]}
    # The information demand with an evasive gold label is shown as Addressed: the dangerous error.
    # (Its quote "राशन कार्ड आवेदन" is real and names राशन, so the code cannot catch it.)
    assert m["evasive_as_addressed"] == nd(1, 5)
    assert by_key[("t_002", 2)]["shown"] == "Addressed"
    # Action demands are changed to Unverified by the code rule, with a rule note. Their quote
    # (the report's first 3 words) is real but from a sentence about another demand, so the
    # relevance check rejects it and the citizen sees "Evidence not found" instead.
    for key in [("t_001", 1), ("t_001", 2), ("t_002", 3), ("t_002", 4)]:
        assert by_key[key]["shown"] == "Evidence not found" and by_key[key]["rule_note"]
    assert m["rule_changes"] == 4
    assert m["label_accuracy"] == nd(1, 6)  # only t_002 #1 (information, status given)
    # t_002 #1's quote "राशन कार्ड आवेदन" is inside the gold quote, so it also supports the label.
    assert m["label_with_quote"] == nd(1, 6)
    assert m["evasive_as_addressed_cases"] == ["t_002 #2"]
    assert m["judgement_backed"] == nd(2, 6)
    assert m["evidence_not_found"] == nd(4, 6)
    assert m["quote_agrees_gold"] == nd(1, 5)
    assert m["confusion"]["Deflected"] == {"Addressed": 1, "Deflected": 0, "Promised later": 0,
                                           "Unverified": 0, "Evidence not found": 2, "Error": 0,
                                           run_eval.NOT_SPLIT: 0}


def test_provider_error_is_recorded_and_run_continues(cases):
    lines = []
    res = run_eval.evaluate(cases, FailOnCase2Provider(), mode="gold", progress=lines.append)
    m = res["metrics"]
    assert res["cases"][1]["error"].startswith("ProviderError")
    assert m["error_cases"] == 1 and m["error_demands"] == 4
    assert m["label_accuracy"] == nd(2, 6)  # case 2's 4 demands count as wrong
    assert m["label_with_quote"] == nd(2, 6)
    assert m["evasive_as_addressed"] == nd(0, 2)  # error demands have no judgement ...
    assert m["evasive_coverage"] == nd(2, 5)  # ... so the coverage is shown
    assert m["judgement_backed"] == nd(2, 2)  # ... metric 3 leaves them out too
    assert m["judgement_coverage"] == nd(2, 6) and m["judged_coverage"] == nd(2, 6)
    # 2/2 backed looks perfect, but 4 of 6 demands were never checked: no OK below full coverage.
    assert m["verdicts"]["judgement_backed"] == "NOT PROVEN (coverage below 100%)"
    assert m["confusion"]["Deflected"]["Error"] == 3
    assert len(lines) == 2 and "ProviderError" in lines[1]
    report = run_eval.format_report(res)
    assert "provider errors: 1 cases (4 demands counted as wrong)" in report
    assert "Demands with no judgement count as wrong in 1, 1b and 7" in report
    assert "2/2 = 100.00%       coverage 2/6 gold demands  target 100%    NOT PROVEN (coverage below 100%)" in report
    assert "coverage 2/5 gold demands  target < 5%" in report
    line_4 = next(line for line in report.splitlines() if line.startswith("4. Evidence not found"))
    assert line_4.endswith("coverage 2/6 gold demands")
    assert "नकली त्रुटि" in report


def test_retry_is_counted(cases):
    m = run_eval.evaluate(cases, BadQuoteFirstProvider(), mode="gold")["metrics"]
    assert m["retried_cases"] == 2
    assert m["label_accuracy"] == nd(6, 6) and m["judgement_backed"] == nd(6, 6)


# ---------- F2: right label, but is it backed by the right evidence? ----------

def test_quote_supports_gold_rules():
    report = CASE_1["report"]
    gold = "बजट उपलब्ध होने पर कराया जाएगा"
    assert run_eval.quote_supports_gold(None, None, report)  # both "not mentioned"
    assert run_eval.quote_supports_gold(gold, "बजट उपलब्ध होने पर", report)  # shorter cut, same sentence
    assert run_eval.quote_supports_gold(gold, "निर्माण का कार्य बजट उपलब्ध", report)  # overlaps the gold words
    # E1: same sentence, but the cut leaves out every gold word, so it does not show the condition.
    assert not run_eval.quote_supports_gold(gold, "नाली निर्माण का कार्य", report)
    assert not run_eval.quote_supports_gold(gold, "हैंडपंप की मरम्मत", report)  # another sentence
    assert not run_eval.quote_supports_gold(gold, None, report)  # said "not mentioned"
    assert not run_eval.quote_supports_gold(None, "हैंडपंप की मरम्मत", report)  # gold: not mentioned
    assert not run_eval.quote_supports_gold(gold, BAD_QUOTE, report)  # not in the report at all


# Two parallel sentences about two demands share most of their words.
PARALLEL = {
    "id": "t_par", "synthetic": True, "split": "dev", "patterns": [],
    "complaint": "गली की नाली बनवाई जाए। मुख्य सड़क बनवाई जाए।",
    "report": "गली की नाली का निर्माण बजट उपलब्ध होने पर कराया जाएगा। "
              "मुख्य सड़क का निर्माण बजट उपलब्ध होने पर कराया जाएगा। अतः प्रकरण निस्तारित किया जाता है।",
    "gold_demands": [
        {"demand_hi": "गली की नाली का निर्माण", "type": "action", "label": "Promised later",
         "quote": "नाली का निर्माण बजट उपलब्ध होने पर कराया जाएगा", "why": "Conditional on budget."},
        {"demand_hi": "मुख्य सड़क का निर्माण", "type": "action", "label": "Promised later",
         "quote": "सड़क का निर्माण बजट उपलब्ध होने पर कराया जाएगा", "why": "Conditional on budget."},
    ],
}


class DrainQuoteProvider(GoldProvider):
    """Right label for both demands, but BOTH quote the drain sentence."""

    name = "fake-drain"

    def answer(self, gold, report, retry_hint):
        return gold["label"], PARALLEL["gold_demands"][0]["quote"]


def test_parallel_sentence_does_not_support_gold():
    # C3: the road quote and the drain quote share 7 of 8 words, so the old >= 50% overlap rule
    # counted the drain sentence as support for the road demand. Same sentence is now required.
    drain, road = (g["quote"] for g in PARALLEL["gold_demands"])
    assert run_eval.quotes_agree(road, drain)  # the rough proxy (metric 5 only) still says yes
    assert not run_eval.quote_supports_gold(road, drain, PARALLEL["report"])
    res = run_eval.evaluate([PARALLEL], DrainQuoteProvider([PARALLEL]), mode="gold")
    m = res["metrics"]
    assert m["label_accuracy"] == nd(2, 2) and m["label_with_quote"] == nd(1, 2)
    assert m["right_label_quote_disagrees"] == 1
    assert m["quote_agrees_gold"] == nd(2, 2)  # rough, and clearly labelled so in the report
    report = run_eval.format_report(res)
    tail = report.split("Right label, quote disagrees with gold (1):", 1)[1]
    assert "t_par #2: मुख्य सड़क का निर्माण" in tail and "t_par #1" not in tail
    assert "5. Quote agrees with gold quote (rough)" in report


DRAIN_Q = "गली की नाली का निर्माण बजट उपलब्ध होने पर कराया जाएगा"
ROAD_Q = "मुख्य सड़क का निर्माण बजट उपलब्ध होने पर कराया जाएगा"
GENERIC_Q = "बजट उपलब्ध होने पर कराया जाएगा"  # occurs in both statements


def two_statement_case(report):
    case = json.loads(json.dumps(PARALLEL))
    case["report"] = report
    case["gold_demands"][0]["quote"], case["gold_demands"][1]["quote"] = DRAIN_Q, ROAD_Q
    return case


class FixedQuotesProvider(GoldProvider):
    """Gold labels; demand i gets quotes[i] whatever gold says."""

    name = "fake-fixed-quotes"

    def __init__(self, cases, quotes):
        super().__init__(cases)
        self.quotes = quotes

    def label_demands(self, complaint, report, demands, retry_hint=None):
        out = super().label_demands(complaint, report, demands, retry_hint)
        return LabelOutput(demands=[d.model_copy(update={"evidence_quote": q})
                                    for d, q in zip(out.demands, self.quotes)])


def test_clause_about_another_demand_in_one_sentence_does_not_support_gold():
    # E1: both statements are clauses of ONE sentence. The road demand quotes the drain clause:
    # same sentence, but the spans do not overlap, so it is not support.
    case = two_statement_case(f"{DRAIN_Q} तथा {ROAD_Q}। अतः प्रकरण निस्तारित किया जाता है।")
    assert not run_eval.quote_supports_gold(ROAD_Q, DRAIN_Q, case["report"])
    assert run_eval.quote_supports_gold(DRAIN_Q, DRAIN_Q, case["report"])
    assert run_eval.quote_supports_gold(ROAD_Q, "तथा मुख्य सड़क का निर्माण", case["report"])  # overlaps "मुख्य सड़क ..."
    res = run_eval.evaluate([case], FixedQuotesProvider([case], [DRAIN_Q, DRAIN_Q]), mode="gold")
    m = res["metrics"]
    assert [r["evidence_status"] for r in res["records"]] == ["found", "found"]
    assert m["label_accuracy"] == nd(2, 2) and m["label_with_quote"] == nd(1, 2)
    assert m["right_label_quote_disagrees"] == 1
    assert [r["quote_supports_gold"] for r in res["records"]] == [True, False]


def test_only_a_shared_edge_word_is_not_support():
    # The two spans touch at "तथा" only: a stopword at the edge is no evidence.
    report = "हैंडपंप की मरम्मत करा दी गई है तथा मुख्य सड़क का निर्माण बजट उपलब्ध होने पर कराया जाएगा।"
    assert not run_eval.quote_supports_gold("तथा मुख्य सड़क का निर्माण", "मरम्मत करा दी गई है तथा", report)


@pytest.mark.parametrize("drain_first", [True, False])
def test_generic_fragment_gives_the_same_answer_in_both_sentence_orders(drain_first):
    # E1: a fragment found in both sentences used to support whichever demand's sentence came
    # first. Every occurrence is checked now: it lies inside each gold quote, in both orders.
    first, second = (DRAIN_Q, ROAD_Q) if drain_first else (ROAD_Q, DRAIN_Q)
    case = two_statement_case(f"{first}। {second}। अतः प्रकरण निस्तारित किया जाता है।")
    res = run_eval.evaluate([case], FixedQuotesProvider([case], [GENERIC_Q, GENERIC_Q]), mode="gold")
    assert [r["quote_supports_gold"] for r in res["records"]] == [True, True]
    assert res["metrics"]["label_with_quote"] == nd(2, 2)
    # A whole sentence about the other demand stays wrong in both orders.
    res = run_eval.evaluate([case], FixedQuotesProvider([case], [ROAD_Q, DRAIN_Q]), mode="gold")
    assert [r["quote_supports_gold"] for r in res["records"]] == [False, False]


class CitesForNotMentionedProvider(GoldProvider):
    """Gold labels, but where gold says "not mentioned" it cites a sentence about another demand."""

    name = "fake-cites"

    def answer(self, gold, report, retry_hint):
        return gold["label"], gold["quote"] or "आवश्यक कार्यवाही की गई"


def test_cited_sentence_where_gold_says_not_mentioned_is_listed(cases):
    res = run_eval.evaluate(cases, CitesForNotMentionedProvider(), mode="gold")
    m = res["metrics"]
    # C4: t_002 #4 (street light) is not in the report; the system cites the distribution sentence.
    assert m["cited_but_gold_not_mentioned"] == 1
    assert m["cited_but_gold_not_mentioned_cases"] == ["t_002 #4"]
    assert m["judgement_backed"] == nd(6, 6)  # metric 3 itself is unchanged: the quote is real
    assert m["label_with_quote"] == nd(5, 6)  # 1b does not count it as support
    report = run_eval.format_report(res)
    assert "Cited a report sentence where gold says 'not mentioned': 1" in report
    assert ("    - t_002 #4: स्ट्रीट लाइट लगवाना | system quote: आवश्यक कार्यवाही की गई "
            "(evidence found, shown Deflected)") in report
    clean = run_eval.format_report(run_eval.evaluate(cases, GoldProvider(), mode="gold"))
    assert "Cited a report sentence where gold says 'not mentioned': 0" in clean


class InventsForNotMentionedProvider(GoldProvider):
    """Where gold says "not mentioned", it gives a quote that is NOT in the report (every time)."""

    name = "fake-invents"

    def answer(self, gold, report, retry_hint):
        return gold["label"], gold["quote"] or BAD_QUOTE


def test_rejected_quote_is_not_listed_as_cited(cases):
    # E6: the app rejected the invented quote and showed "Evidence not found": no report sentence was cited.
    res = run_eval.evaluate(cases, InventsForNotMentionedProvider(), mode="gold")
    m = res["metrics"]
    r = next(r for r in res["records"] if (r["case_id"], r["position"]) == ("t_002", 4))
    assert (r["evidence_status"], r["shown"], r["system_quote"]) == ("not_found", "Evidence not found", BAD_QUOTE)
    assert m["cited_but_gold_not_mentioned"] == 0 and m["cited_but_gold_not_mentioned_cases"] == []
    assert m["evidence_not_found"] == nd(1, 6)  # it is counted where it belongs
    report = run_eval.format_report(res)
    assert "Cited a report sentence where gold says 'not mentioned': 0" in report
    assert f"system quote: {BAD_QUOTE} (evidence" not in report


def test_right_label_with_wrong_evidence_is_caught(cases):
    res = run_eval.evaluate(cases, QuoteVariantsProvider(), mode="gold")
    m = res["metrics"]
    by_key = {(r["case_id"], r["position"]): r for r in res["records"]}
    assert m["label_accuracy"] == nd(6, 6)  # the label alone looks perfect ...
    assert m["label_with_quote"] == nd(4, 6)  # ... but two labels rest on the wrong evidence
    assert m["right_label_quote_disagrees"] == 2
    assert by_key[("t_001", 2)]["quote_supports_gold"]  # same sentence, different cut: fine
    assert not by_key[("t_002", 2)]["correct_with_quote"]
    assert not by_key[("t_002", 3)]["correct_with_quote"]
    report = run_eval.format_report(res)
    assert "1b. Correct label with supporting quote" in report and "4/6 = 66.7%" in report
    tail = report.split("Right label, quote disagrees with gold (2):", 1)[1]
    assert "t_002 #2: छह माह की राशन वितरण सूची" in tail and "t_002 #3: मुख्य सड़क की मरम्मत" in tail
    assert "system quote: शिकायत संबंधित विभाग को अग्रसारित की गई" in tail


# ---------- F3: every judgement must be backed, "not mentioned" included ----------

def test_false_not_mentioned_is_not_backed(cases):
    res = run_eval.evaluate(cases, QuoteVariantsProvider(), mode="gold")
    m = res["metrics"]
    # The old metric (non-null quotes only) would say 4/4 = 100% here.
    assert m["judgement_backed"] == nd(5, 6)
    assert m["null_quotes"] == {"total": 2, "allowed_deflected": 2, "rejected": 0}
    assert m["not_mentioned_but_gold_quote"] == 1
    report = run_eval.format_report(res)
    assert "3. Judgement backed by evidence" in report and "5/6 = 83.33%" in report
    assert "target 100%    MISSED" in report
    assert "Said 'not mentioned' but gold has a quote: 1" in report
    assert "    - t_002 #3: मुख्य सड़क की मरम्मत | gold quote: शिकायत संबंधित विभाग को अग्रसारित की गई" in report


# ---------- F4: full mode pairs demands by content, never drops a gold demand ----------

def test_align_demands_by_content_words():
    gold = ["हैंडपंप की मरम्मत", "नई नाली का निर्माण"]
    pred = ["गली में नई नाली बनवाई जाए", "गाँव का खराब हैंडपंप ठीक कराया जाए", "पंचायत भवन की पुताई"]
    assert run_eval.align_demands(gold, pred) == {0: (1, 1), 1: (0, 2)}  # order does not matter
    assert run_eval.align_demands(["स्ट्रीट लाइट लगवाना"], ["सड़क की मरम्मत"]) == {}  # nothing shared
    # Two gold demands want the same predicted one: the best pair (3 shared words) wins.
    gold = ["राशन कार्ड आवेदन की स्थिति", "छह माह की राशन वितरण सूची"]
    assert run_eval.align_demands(gold, ["राशन वितरण सूची दी जाए"]) == {1: (0, 3)}


def test_full_mode_counts_missing_demands_as_wrong(cases):
    lines = []
    res = run_eval.evaluate(cases, ShortSplitProvider(), mode="full", progress=lines.append)
    m = res["metrics"]
    assert [(c["predicted_count"], c["gold_count"], c["matched_count"]) for c in res["cases"]] == [
        (2, 2, 2), (2, 4, 2)]
    assert m["splitting"]["equal_count"] == nd(1, 2)
    assert m["splitting"]["alignment_coverage"] == nd(4, 6)
    assert m["label_accuracy"] == nd(4, 6)  # ALL gold demands are the denominator
    assert m["unmatched_demands"] == 2 and m["confusion"]["Deflected"][run_eval.NOT_SPLIT] == 2
    # C2: the two missed demands are gold Deflected. The citizen never saw them, so the case could
    # read "resolved": metric 2 counts them as shown Addressed (worst case), metric 3 as not backed.
    assert m["evasive_as_addressed"] == nd(2, 5) and m["evasive_coverage"] == nd(5, 5)
    assert m["evasive_as_addressed_cases"] == []
    assert m["evasive_missed_by_splitter"] == ["t_002 #3", "t_002 #4"]
    assert m["judgement_backed"] == nd(4, 6) and m["judgement_coverage"] == nd(6, 6)
    assert m["judged_coverage"] == nd(4, 6) and m["evidence_not_found"] == nd(0, 4)
    assert m["verdicts"] == {"label_accuracy": "MISSED", "evasive_as_addressed": "MISSED",
                             "judgement_backed": "MISSED"}
    assert "split 2 vs gold 4, matched 2" in lines[1]
    report = run_eval.format_report(res)
    assert "t_002: predicted 2, gold 4, matched 2" in report
    assert "alignment coverage: 4/6 = 66.7% of gold demands paired" in report
    assert "not found by splitter: 2 gold demands counted as wrong" in report
    assert "gold Deflected -> shown (not found by splitter)" in report and "NoSplit" in report
    assert ("missed by the splitter, counted as shown Addressed (the case could read resolved): "
            "t_002 #3, t_002 #4") in report
    assert "missed by the splitter (counted as not backed): 2" in report
    line_5 = next(line for line in report.splitlines() if line.startswith("5. Quote agrees"))
    assert line_5.endswith("coverage 4/6 gold demands")


def test_full_mode_pairs_by_text_not_position(cases):
    res = run_eval.evaluate(cases, ReversedSplitProvider(), mode="full")
    m = res["metrics"]
    assert all(r["demand_hi"] == r["gold_demand_hi"] for r in res["records"])
    assert all(r["alignment_overlap"] >= 1 for r in res["records"])
    assert m["label_accuracy"] == nd(6, 6) and m["splitting"]["alignment_coverage"] == nd(6, 6)


def test_full_mode_reports_extra_demands(cases):
    res = run_eval.evaluate(cases, ExtraSplitProvider(), mode="full")
    m = res["metrics"]
    assert m["splitting"]["equal_count"] == nd(0, 2)  # the old code scored neither case
    assert m["label_accuracy"] == nd(6, 6)  # extras are not scored, gold demands all are
    assert m["splitting"]["extra_predicted"] == 2
    assert res["cases"][1]["extra_demands"] == [{"demand_hi": EXTRA_DEMAND, "shown": "Deflected", "counted_for": []}]
    assert m["evasive_extra_addressed"] == [] and m["verdicts"]["evasive_as_addressed"] == "NOT PROVEN (too few cases)"
    report = run_eval.format_report(res)
    assert f"extra (no gold partner, not scored): {EXTRA_DEMAND} -> shown Deflected" in report


def test_full_mode_provider_error_counts_all_gold_demands(cases):
    res = run_eval.evaluate(cases, FailOnCase2Provider(), mode="full")
    m = res["metrics"]
    assert m["label_accuracy"] == nd(2, 6) and m["error_demands"] == 4 and m["unmatched_demands"] == 0
    assert m["splitting"]["alignment_coverage"] == nd(2, 2)  # error cases are reported apart
    assert "t_002: provider error, gold 4" in run_eval.format_report(res)


# C2: many small synthetic cases, each with one Addressed and one evasive (Deflected) demand.
RATION_REPORT = "राशन कार्ड आवेदन स्वीकृत हो चुका है। वितरण के संबंध में आवश्यक कार्यवाही की गई।"
RATION_GOLD = [
    {"demand_hi": "राशन कार्ड आवेदन की स्थिति", "type": "information", "label": "Addressed",
     "quote": "राशन कार्ड आवेदन स्वीकृत हो चुका है", "why": "Status given."},
    {"demand_hi": "छह माह की राशन वितरण सूची", "type": "information", "label": "Deflected",
     "quote": "आवश्यक कार्यवाही की गई", "why": "Generic closure, no list."},
]


def ration_cases(count):
    return [{"id": f"s_{i:03d}", "synthetic": True, "split": "dev", "patterns": [],
             "complaint": f"राशन कार्ड आवेदन की स्थिति बताएं। छह माह की राशन वितरण सूची दें। क्रमांक {i}",
             "report": RATION_REPORT, "gold_demands": [dict(g) for g in RATION_GOLD]} for i in range(count)]


class OneBadCaseProvider(GoldProvider):
    """Gold answers, except on the first case: the evasive demand is shown Addressed (the dangerous
    error). drop=True: the splitter also misses exactly that demand there. fail=True: the first
    case raises a provider error instead."""

    name = "fake-one-bad"

    def __init__(self, cases, drop=False, fail=False):
        super().__init__(cases)
        self.bad, self.drop, self.fail, self.bad_now = cases[0]["complaint"], drop, fail, False

    def split_demands(self, complaint):
        demands = super().split_demands(complaint)
        return demands[:1] if self.drop and complaint == self.bad else demands

    def label_demands(self, complaint, report, demands, retry_hint=None):
        if self.fail and complaint == self.bad:
            raise ProviderError("नकली त्रुटि")
        self.bad_now = complaint == self.bad
        return super().label_demands(complaint, report, demands, retry_hint)

    def answer(self, gold, report, retry_hint):
        if self.bad_now and gold["label"] == "Deflected":
            return "Addressed", RATION_GOLD[0]["quote"]
        return gold["label"], gold["quote"]


@pytest.mark.parametrize("drop", [False, True])
def test_splitter_missing_the_bad_demand_does_not_hide_it(drop):
    # The old eval printed 1/60 NOT PROVEN without the drop and "0/59 ... OK" with it, although
    # in both runs the app shows case s_000 as resolved. Now both runs give the same 1/60.
    cases = ration_cases(60)
    res = run_eval.evaluate(cases, OneBadCaseProvider(cases, drop=drop), mode="full")
    m = res["metrics"]
    assert m["evasive_as_addressed"] == nd(1, 60) and m["evasive_coverage"] == nd(60, 60)
    assert m["verdicts"]["evasive_as_addressed"] == "NOT PROVEN (too few cases)"
    assert m["evasive_as_addressed_cases"] == ([] if drop else ["s_000 #2"])
    assert m["evasive_missed_by_splitter"] == (["s_000 #2"] if drop else [])
    assert m["judgement_backed"] == (nd(119, 120) if drop else nd(120, 120))
    report = run_eval.format_report(res)
    assert "1/60 = 1.67%" in report and "NOT PROVEN (too few cases)" in report
    assert "missed by the splitter, counted as shown Addressed (the case could read resolved): " \
           + ("s_000 #2" if drop else "none") in report


def test_no_ok_verdict_below_full_coverage():
    # 61 cases: the first one fails (provider error), the 60 others are all clean. 0/60 alone
    # would be OK (printed bound 4.9%), but one case was never checked.
    cases = ration_cases(61)
    res = run_eval.evaluate(cases, OneBadCaseProvider(cases, fail=True), mode="full")
    m = res["metrics"]
    assert m["evasive_as_addressed"] == nd(0, 60) and m["evasive_coverage"] == nd(60, 61)
    assert run_eval.evasive_verdict(0, 60) == "OK"
    assert m["verdicts"]["evasive_as_addressed"] == "NOT PROVEN (coverage below 100%)"
    assert m["judgement_backed"] == nd(120, 120) and m["judgement_coverage"] == nd(120, 122)
    assert m["verdicts"]["judgement_backed"] == "NOT PROVEN (coverage below 100%)"
    report = run_eval.format_report(res)
    line_2 = next(line for line in report.splitlines() if line.startswith("2. Evasive"))
    assert line_2.endswith("95% upper bound 4.9%  coverage 60/61 gold demands  target < 5%  "
                           "NOT PROVEN (coverage below 100%)")
    assert " OK" not in "\n".join(line for line in report.splitlines() if line[:2] in ("2.", "3."))
    # The same 60 clean cases without the failing one: OK.
    clean = run_eval.evaluate(cases[1:], GoldProvider(cases[1:]), mode="full")["metrics"]
    assert clean["verdicts"]["evasive_as_addressed"] == "OK" and clean["verdicts"]["judgement_backed"] == "OK"


LIST_COPY = "राशन वितरण की जानकारी दी जाए"  # the evasive list demand (gold #2), reworded


class DuplicateAddressedProvider(GoldProvider):
    """Full mode: on the first case the splitter returns the evasive list demand twice. The copy as
    gold wrote it gets gold's Deflected; the reworded copy is labelled Addressed with a real quote."""

    name = "fake-duplicate"

    def __init__(self, cases):
        super().__init__(cases)
        self.bad = cases[0]["complaint"]

    def split_demands(self, complaint):
        return super().split_demands(complaint) + ([LIST_COPY] if complaint == self.bad else [])

    def label_demands(self, complaint, report, demands, retry_hint=None):
        out = super().label_demands(complaint, report, demands, retry_hint)
        addressed = {"label": "Addressed", "demand_type": "information",
                     "evidence_quote": "वितरण के संबंध में आवश्यक कार्यवाही की गई"}
        return LabelOutput(demands=[d.model_copy(update=addressed) if d.demand_hi == LIST_COPY else d
                                    for d in out.demands])


@pytest.mark.parametrize("count", [60, 100])
def test_extra_card_shown_addressed_counts_for_the_evasive_demand(count):
    # E3: pairing gives gold #2 the Deflected copy; the Addressed copy used to be an unscored extra,
    # and metric 2 said 0/60. The citizen sees it as answered, so it counts as shown Addressed.
    cases = ration_cases(count)
    res = run_eval.evaluate(cases, DuplicateAddressedProvider(cases), mode="full")
    m = res["metrics"]
    rec = next(r for r in res["records"] if (r["case_id"], r["position"]) == ("s_000", 2))
    assert rec["shown"] == "Deflected" and rec["correct"]  # metric 1 still scores the paired copy
    assert rec["extra_addressed"] == [LIST_COPY]
    assert m["evasive_as_addressed"] == nd(1, count) and m["evasive_extra_addressed"] == ["s_000 #2"]
    assert m["evasive_as_addressed_cases"] == []  # no paired card was shown Addressed
    assert res["cases"][0]["extra_demands"] == [{"demand_hi": LIST_COPY, "shown": "Addressed",
                                                 "counted_for": ["s_000 #2"]}]
    # 1/100 has a printed bound of 4.7% (OK on its own), but never OK while such an extra exists.
    assert run_eval.bound_pct(m["evasive_as_addressed_upper95"]) == (7.7 if count == 60 else 4.7)
    assert m["verdicts"]["evasive_as_addressed"] == (
        "NOT PROVEN (too few cases)" if count == 60 else "NOT PROVEN (extra demand shown Addressed)")
    report = run_eval.format_report(res)
    line_2 = next(line for line in report.splitlines() if line.startswith("2. Evasive"))
    assert not line_2.endswith(" OK")
    assert "extra predicted demand shown Addressed, counted as shown Addressed (never OK while any): 1" in report
    assert f"    - s_000 #2: छह माह की राशन वितरण सूची | extra card: {LIST_COPY}" in report
    assert (f"extra (no gold partner): {LIST_COPY} -> shown Addressed, counted in 2 as shown Addressed "
            "for s_000 #2") in report
    # Without the duplicate the same cases are clean (and OK at 100).
    clean = run_eval.evaluate(cases, GoldProvider(cases), mode="full")["metrics"]
    assert clean["evasive_extra_addressed"] == [] and clean["evasive_as_addressed"] == nd(0, count)


# V1: the same evasive demand reworded with official synonyms only (no shared word stem).
WATER_REPORT = "पेयजल आपूर्ति का विवरण कार्यालय में उपलब्ध है। जलापूर्ति के संबंध में आवश्यक कार्यवाही की गई।"
WATER_GOLD = [
    {"demand_hi": "पानी की टंकी की सफाई", "type": "action", "label": "Deflected", "quote": None},
    {"demand_hi": "पानी की सप्लाई का रोज का समय बताया जाए", "type": "information", "label": "Deflected",
     "quote": "जलापूर्ति के संबंध में आवश्यक कार्यवाही की गई"},
]
SYNONYM_COPY = "जलापूर्ति का विवरण दिया जाए"  # पानी -> जलापूर्ति, सप्लाई -> जलापूर्ति: no shared stem


def water_cases(count):
    return [{"id": f"w_{i:03d}", "synthetic": True, "split": "dev", "patterns": [],
             "complaint": f"पानी की टंकी साफ कराई जाए। पानी की सप्लाई का समय बताएं। क्रमांक {i}",
             "report": WATER_REPORT, "gold_demands": [dict(g) for g in WATER_GOLD]} for i in range(count)]


class ExtraAddressedProvider(GoldProvider):
    """Full mode: on the first case the splitter adds one extra demand, labelled Addressed
    (information) with a real quote, so the app shows it as Addressed."""

    name = "fake-extra-addressed"

    def __init__(self, cases, extra, quote):
        super().__init__(cases)
        self.bad, self.extra, self.quote = cases[0]["complaint"], extra, quote

    def split_demands(self, complaint):
        return super().split_demands(complaint) + ([self.extra] if complaint == self.bad else [])

    def label_demands(self, complaint, report, demands, retry_hint=None):
        out = super().label_demands(complaint, report, demands, retry_hint)
        addressed = {"label": "Addressed", "demand_type": "information", "evidence_quote": self.quote}
        return LabelOutput(demands=[d.model_copy(update=addressed) if d.demand_hi == self.extra else d
                                    for d in out.demands])


def test_may_be_reworded_uses_the_apps_synonyms():
    gold = WATER_GOLD[1]["demand_hi"]
    assert not run_eval._stems(gold) & run_eval._stems(SYNONYM_COPY)  # no shared stem ...
    assert run_eval.may_be_reworded(gold, SYNONYM_COPY)  # ... but the app's synonyms tie them
    assert run_eval.may_be_reworded(SYNONYM_COPY, gold)  # either direction
    assert run_eval.may_be_reworded(RATION_GOLD[1]["demand_hi"], LIST_COPY)  # shared stems still count
    assert not run_eval.may_be_reworded(RATION_GOLD[1]["demand_hi"], EXTRA_DEMAND)  # unrelated


def test_extra_card_reworded_with_synonyms_counts_for_the_evasive_demand():
    # NEW 1: the old eval needed a shared stem, said 0/200 ... OK and listed the card only as
    # "not scored", although the citizen sees the evasive water demand answered.
    cases = water_cases(100)
    res = run_eval.evaluate(cases, ExtraAddressedProvider(cases, SYNONYM_COPY, "पेयजल आपूर्ति का विवरण कार्यालय में उपलब्ध है"),
                            mode="full")
    m = res["metrics"]
    assert res["cases"][0]["extra_demands"] == [{"demand_hi": SYNONYM_COPY, "shown": "Addressed",
                                                 "counted_for": ["w_000 #1", "w_000 #2"]}]
    assert m["evasive_as_addressed"] == nd(2, 200) and m["evasive_extra_addressed"] == ["w_000 #1", "w_000 #2"]
    assert m["evasive_case_extra_addressed_unmatched"] == []
    assert run_eval.bound_pct(m["evasive_as_addressed_upper95"]) < 5  # OK on the bound alone ...
    assert m["verdicts"]["evasive_as_addressed"] == "NOT PROVEN (extra demand shown Addressed)"  # ... but not OK
    report = run_eval.format_report(res)
    assert f"    - w_000 #2: {WATER_GOLD[1]['demand_hi']} | extra card: {SYNONYM_COPY}" in report


UNRELATED_INFO = "कार्ड आवेदन स्वीकृत होने की तारीख बताई जाए"  # shares no word or synonym with gold #2


@pytest.mark.parametrize("with_evasive", [True, False])
def test_unmatched_extra_addressed_card_blocks_ok_in_a_case_with_an_evasive_demand(with_evasive):
    # NEW 1: no word or synonym ties the extra Addressed card to the evasive demand, so it is not
    # counted, but it may still be that demand in other words: listed, and never OK while it exists.
    cases = ration_cases(100)
    if not with_evasive:  # the case with the extra card has no evasive gold demand: nothing to hide
        cases[0]["gold_demands"] = cases[0]["gold_demands"][:1]
    assert not any(run_eval.may_be_reworded(g["demand_hi"], UNRELATED_INFO)
                   for g in RATION_GOLD if g["label"] in run_eval.EVASIVE)
    res = run_eval.evaluate(cases, ExtraAddressedProvider(cases, UNRELATED_INFO, RATION_GOLD[0]["quote"]), mode="full")
    m = res["metrics"]
    assert res["cases"][0]["extra_demands"] == [{"demand_hi": UNRELATED_INFO, "shown": "Addressed", "counted_for": []}]
    assert m["evasive_as_addressed"] == nd(0, 100 if with_evasive else 99) and m["evasive_extra_addressed"] == []
    report = run_eval.format_report(res)
    if with_evasive:
        assert m["evasive_case_extra_addressed_unmatched"] == [f"s_000: {UNRELATED_INFO}"]
        assert m["verdicts"]["evasive_as_addressed"] == "NOT PROVEN (extra demand shown Addressed)"
        assert ("other extra demand shown Addressed in a case with an evasive gold demand, no shared word "
                "or synonym, not counted (never OK while any): 1") in report
        assert f"    - s_000: {UNRELATED_INFO}" in report
        assert f"{UNRELATED_INFO} -> shown Addressed; the case has an evasive gold demand, so 2 is never OK" in report
    else:
        assert m["evasive_case_extra_addressed_unmatched"] == []
        assert m["verdicts"]["evasive_as_addressed"] == "OK"
        assert "not counted (never OK while any): none" in report


def test_evasive_verdict_with_extra_addressed():
    v = run_eval.evasive_verdict
    assert v(1, 100) == "OK" and v(1, 100, extra_addressed=True) == "NOT PROVEN (extra demand shown Addressed)"
    assert v(1, 100, covered=False, extra_addressed=True) == "NOT PROVEN (coverage below 100%)"
    assert v(2, 21, extra_addressed=True) == "MISSED"


# ---------- F5: the safety target needs an upper bound, not a point estimate ----------

def test_clopper_pearson_upper_bound():
    cp = run_eval.clopper_pearson_upper
    assert cp(0, 21) == pytest.approx(0.133, abs=5e-4)
    assert cp(1, 21) == pytest.approx(0.207, abs=5e-4)
    assert cp(0, 37) == pytest.approx(0.078, abs=5e-4)
    assert cp(0, 21) == pytest.approx(1 - 0.05 ** (1 / 21), abs=1e-9)  # k=0 has a closed form
    assert cp(0, 0) is None and cp(3, 3) == 1.0
    assert cp(0, 59) < 0.05 <= cp(0, 58)  # the exact bound drops under 5% at 59 ...
    assert run_eval.bound_pct(cp(0, 59)) == 5.0 and run_eval.bound_pct(cp(0, 60)) == 4.9  # ... the printed one at 60


def test_evasive_verdict():
    v = run_eval.evasive_verdict
    assert v(0, 60) == "OK"
    assert v(0, 59) == "NOT PROVEN (too few cases)"  # true bound 4.95%, printed 5.0%
    assert v(0, 21) == v(1, 21) == "NOT PROVEN (too few cases)"  # 1/21 = 4.8% < 5%, bound 20.7%
    assert v(2, 21) == "MISSED"
    assert v(0, 0) == "n/a"
    # Some evasive demands could not be scored (provider error): never OK, other verdicts stay.
    assert v(0, 60, covered=False) == "NOT PROVEN (coverage below 100%)"
    assert v(2, 21, covered=False) == "MISSED"


@pytest.mark.parametrize("k, n", [(0, 59), (1, 93), (2, 124)])
def test_printed_bound_of_5_0_is_never_ok(k, n):
    # C1: these true bounds lie in [4.95%, 5%). The old report printed "5.0% ... OK".
    upper = run_eval.clopper_pearson_upper(k, n)
    assert 0.0495 <= upper < 0.05
    assert run_eval.bound_text(upper) == "5.0%" and run_eval.evasive_verdict(k, n) != "OK"


def test_clopper_pearson_upper_bound_for_large_n():
    # E7: math.comb overflowed a float above n of about 1030; the pmf is now summed in log space.
    from decimal import Decimal, getcontext
    getcontext().prec = 60
    cp = run_eval.clopper_pearson_upper
    upper = cp(400, 1100)
    assert upper == pytest.approx(0.3882, abs=5e-4)
    # An exact check (integer binomials, 60-digit decimals): P(X <= 400) at the bound is 5%.
    p = Decimal(upper)
    exact = sum(Decimal(math.comb(1100, i)) * p ** i * (1 - p) ** (1100 - i) for i in range(401))
    assert float(exact) == pytest.approx(0.05, abs=1e-6)
    assert cp(600, 1200) == pytest.approx(0.5241, abs=5e-4)
    assert cp(0, 100000) == pytest.approx(1 - 0.05 ** (1 / 100000), rel=1e-6)  # closed form for k=0
    assert 0.0001 < cp(10, 100000) < 0.0002
    assert run_eval.binomial_cdf(5, 10, 0.0) == 1.0 and run_eval.binomial_cdf(5, 10, 1.0) == 0.0


def test_printed_rate_and_verdict_agree():
    # E4: 5/101 = 4.95% used to print "5.0%" next to NOT PROVEN, and 96/113 = 84.96% "85.0%" next to
    # MISSED. Verdict rates print to 0.01%, rounded towards the worse side, and the verdict reads them.
    assert run_eval.rate_text(nd(5, 101), round_up=True) == "5/101 = 4.96%"
    assert run_eval.evasive_verdict(5, 101) == "NOT PROVEN (too few cases)"
    assert run_eval.rate_text(nd(50, 1001), round_up=True) == "50/1001 = 5.00%"  # 4.995%: printed 5.00% ...
    assert run_eval.evasive_verdict(50, 1001) == "MISSED"  # ... so the verdict matches the print
    assert run_eval.rate_text(nd(96, 113), round_up=False) == "96/113 = 84.95%"
    assert run_eval._target("label_accuracy", nd(96, 113)) == "MISSED"
    assert run_eval.rate_text(nd(9999, 10000), round_up=False) == "9999/10000 = 99.99%"  # never "100.00%"
    for d in range(1, 301):
        for k in range(d + 1):
            c = nd(k, d)
            low = float(run_eval.rate_text(c, round_up=False).split("= ")[1].rstrip("%"))
            assert (run_eval._target("label_accuracy", c) == "OK") == (low >= 85.0) == (100 * k >= 85 * d), c
            assert (run_eval._target("judgement_backed", c) == "OK") == (low >= 100.0) == (k == d), c
            assert low * d <= 100 * k + 1e-9  # rounded down: never better than the true rate
        for k in {0, d // 20, d // 20 + 1}:  # the point estimate just under and just over 5%
            high = float(run_eval.rate_text(nd(k, d), round_up=True).split("= ")[1].rstrip("%"))
            assert high * d >= 100 * k - 1e-9  # rounded up: never safer than the true rate
            verdict = run_eval.evasive_verdict(k, d)
            if verdict in ("NOT PROVEN (too few cases)", "MISSED"):
                assert (verdict == "MISSED") == (high >= 5.0), (k, d)


def test_printed_bound_and_verdict_always_agree():
    for n in range(1, 401):
        for k in range(0, min(n, 3) + 1):
            upper = run_eval.clopper_pearson_upper(k, n)
            shown = run_eval.bound_pct(upper)
            assert shown >= 100 * upper  # rounded UP: never looks safer than the true bound
            assert (run_eval.evasive_verdict(k, n) == "OK") == (shown < 5.0), (k, n, shown)


def test_format_report_and_save(cases, tmp_path):
    good = run_eval.evaluate(cases, GoldProvider())
    good["split"] = "test"
    text = run_eval.format_report(good)
    assert "Held-out test set: do not tune prompts or rules on these failures." in text
    assert "1. Label accuracy                        6/6 = 100.00%" in text  # a verdict rate: 0.01%
    assert "1b. Correct label with supporting quote  6/6 = 100.0%" in text
    evasive_line = next(line for line in text.splitlines() if line.startswith("2. Evasive"))
    assert "0/5 = 0.00%" in evasive_line
    assert evasive_line.endswith("95% upper bound 45.1%  target < 5%  NOT PROVEN (too few cases)")
    assert "   shown as Addressed: none" in text
    assert "Said 'not mentioned' but gold has a quote: 0" in text
    assert "Wrong demands (0):" in text and "Right label, quote disagrees with gold (0):" in text
    assert "NoSplit" not in text and "Error" not in text  # columns only when needed

    bad = run_eval.evaluate(cases, AllAddressedProvider())
    bad["split"] = "dev"
    text = run_eval.format_report(bad)
    assert "Held-out" not in text and "MISSED" in text
    evasive_line = next(line for line in text.splitlines() if line.startswith("2. Evasive"))
    # The exact bound is 65.74%: printed rounded UP to 0.1%.
    assert "1/5 = 20.00%" in evasive_line and evasive_line.endswith("95% upper bound 65.8%  target < 5%  MISSED")
    assert "   shown as Addressed: t_002 #2" in text
    assert "Wrong demands (5):" in text and "gold Promised later -> shown Evidence not found" in text

    path = run_eval.save_results(good, tmp_path / "results")
    assert path.name.startswith("test_fake-gold_gold_") and path.suffix == ".json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["metrics"]["label_accuracy"] == nd(6, 6) and len(saved["records"]) == 6
    # The new metrics and per-demand fields are saved too.
    for key in ("label_with_quote", "judgement_backed", "evasive_as_addressed_upper95",
                "evasive_as_addressed_cases", "not_mentioned_but_gold_quote", "unmatched_demands",
                "evasive_as_addressed_upper95_pct", "evasive_missed_by_splitter", "evasive_coverage",
                "judgement_coverage", "judged_coverage", "cited_but_gold_not_mentioned",
                "cited_but_gold_not_mentioned_cases", "verdicts"):
        assert key in saved["metrics"], key
    assert saved["metrics"]["evasive_as_addressed_upper95_pct"] == 45.1
    assert saved["metrics"]["verdicts"] == {"label_accuracy": "OK", "judgement_backed": "OK",
                                            "evasive_as_addressed": "NOT PROVEN (too few cases)"}
    for key in ("quote_supports_gold", "correct_with_quote", "alignment_overlap"):
        assert key in saved["records"][0], key


def test_run_eval_main(cases_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run_eval, "get_provider", lambda name=None: GoldProvider())
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    rc = run_eval.main(["--split", "test", "--cases-dir", str(cases_dir), "--quiet", "--limit", "1"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "Held-out test set" in out and "2/2 = 100.0%" in out
    saved = list((tmp_path / "results").glob("test_fake-gold_gold_*.json"))
    assert len(saved) == 1
    data = json.loads(saved[0].read_text(encoding="utf-8"))
    assert data["held_out_clean"] is True and data["held_out_warning"] is None
    assert data["metrics"]["verdicts"]["label_accuracy"] == "OK"


class FakeClaude(GoldProvider):
    name = "anthropic"  # what the warning keys on; no real API is called


def test_claude_on_test_split_is_flagged_not_held_out(cases_dir, tmp_path, monkeypatch, capsys):
    # C5: the test set was read while the Claude prompt was written (docs/DECISIONS.md).
    monkeypatch.setattr(run_eval, "get_provider", lambda name=None: FakeClaude())
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    assert run_eval.main(["--split", "test", "--cases-dir", str(cases_dir), "--quiet"]) == 0
    captured = capsys.readouterr()
    assert "WARNING: the test set was read while the Claude prompt was written" in captured.err
    assert "NOT a clean held-out set for provider anthropic" in captured.out
    assert "Held-out test set:" not in captured.out
    data = json.loads(next((tmp_path / "results").glob("test_anthropic_gold_*.json")).read_text(encoding="utf-8"))
    assert data["held_out_clean"] is False and "DECISIONS.md" in data["held_out_warning"]
    # The dev split is never "held out", and other providers on test are not warned about.
    assert run_eval.held_out_clean("dev", "anthropic") is None
    assert run_eval.held_out_warning("dev", "anthropic") is None
    assert run_eval.held_out_clean("test", "offline") is True


def test_cases_dir_named_test_is_the_test_split(tmp_path, monkeypatch, capsys):
    # E2: --cases-dir .../test without --split test used to run and save as split "dev", with no warning.
    folder = tmp_path / "data" / "cases" / "test"
    folder.mkdir(parents=True)
    (folder / "t_001.json").write_text(json.dumps(CASE_1, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(run_eval, "get_provider", lambda name=None: FakeClaude([CASE_1]))
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    assert run_eval.main(["--cases-dir", str(folder), "--quiet"]) == 0
    captured = capsys.readouterr()
    assert "counts as split test" in captured.err
    assert "WARNING: the test set was read while the Claude prompt was written" in captured.err
    assert "| split test |" in captured.out and "NOT a clean held-out set" in captured.out
    saved = list((tmp_path / "results").glob("*.json"))
    assert [p.name.split("_gold_")[0] for p in saved] == ["test_anthropic"]
    data = json.loads(saved[0].read_text(encoding="utf-8"))
    assert data["split"] == "test" and data["held_out_clean"] is False and data["held_out_warning"]
    # The folder name is compared without case, links are followed (resolve), and a case marked
    # "split": "test" makes any folder the test split. Path checks only: no test case is opened.
    assert run_eval.run_split("dev", tmp_path / "Test", []) == "test"
    assert run_eval.run_split("dev", run_eval.ROOT / "data" / "cases" / "test", []) == "test"
    assert run_eval.run_split("dev", tmp_path / "copy", [{"split": "dev"}, {"split": "test"}]) == "test"
    assert run_eval.run_split("dev", tmp_path / "cases", [CASE_1, CASE_2]) == "dev"
    assert run_eval.run_split("test", tmp_path / "cases", [CASE_1]) == "test"


class RuleProvider(GoldProvider):
    """One case, three demands, one per code rule outcome (see test_rule_changes_by_label)."""

    name = "fake-rules"
    ANSWERS = [("information", "Addressed", "नई पाइपलाइन शीघ्र बिछाई जाएगी"),  # vague promise
               ("action", "Addressed", "हैंडपंप की मरम्मत करा दी गई है"),  # completed-work claim
               ("information", "Deflected", None)]  # an action demand the model called information

    def label_demands(self, complaint, report, demands, retry_hint=None):
        return LabelOutput(demands=[
            LabelledDemand(id=i, demand_hi=text, demand_type=t, label=label, evidence_quote=quote,
                           explanation_hi="परीक्षण", next_step_hi="परीक्षण")
            for i, (text, (t, label, quote)) in enumerate(zip(demands, self.ANSWERS), 1)])


def test_rule_changes_by_label():
    # E8: "code rule Addressed -> Unverified: N" also counted the vague-promise rule (-> Promised
    # later) and the type rule (no label change). Each is now printed apart.
    case = {"id": "t_rules", "synthetic": True, "split": "dev", "patterns": [],
            "complaint": "नई पाइपलाइन कब बिछेगी, यह बताया जाए। हैंडपंप की मरम्मत कराई जाए। स्ट्रीट लाइट लगवाई जाए।",
            "report": "गाँव में नई पाइपलाइन शीघ्र बिछाई जाएगी। हैंडपंप की मरम्मत करा दी गई है।",
            "gold_demands": [
                {"demand_hi": "नई पाइपलाइन कब बिछेगी, यह बताया जाए", "type": "information",
                 "label": "Promised later", "quote": "नई पाइपलाइन शीघ्र बिछाई जाएगी"},
                {"demand_hi": "हैंडपंप की मरम्मत", "type": "action", "label": "Unverified",
                 "quote": "हैंडपंप की मरम्मत करा दी गई है"},
                {"demand_hi": "स्ट्रीट लाइट लगवाना", "type": "action", "label": "Deflected", "quote": None}]}
    res = run_eval.evaluate([case], RuleProvider([case]), mode="gold")
    m = res["metrics"]
    assert [r["model_label"] for r in res["records"]] == ["Promised later", "Unverified", "Deflected"]
    assert [r["demand_type"] for r in res["records"]] == ["information", "action", "action"]
    assert m["rule_changes"] == 2 and m["rule_changes_by_label"] == {"Promised later": 1, "Unverified": 1}
    assert m["type_rule_changes"] == 1  # the third demand: a note, but no label change
    assert m["label_accuracy"] == nd(3, 3)
    report = run_eval.format_report(res)
    assert ("code rules changed the label: Addressed -> Promised later: 1, Addressed -> Unverified: 1 | "
            "type rule information -> action: 1") in report
    assert "code rule Addressed -> Unverified" not in report
    clean = run_eval.format_report(run_eval.evaluate(CASES, GoldProvider(), mode="gold"))
    assert "code rules changed the label: none | type rule information -> action: 0" in clean
