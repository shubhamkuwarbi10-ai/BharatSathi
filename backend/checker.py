"""The core check: complaint + report -> labelled demands with verified evidence.

Steps:
1. split the complaint into demands (skipped when the eval passes gold demands),
2. ask the provider to label each demand with a quote from the report,
3. check every answer in code: right demand, quote really in one report sentence,
   and for Addressed / Unverified a sentence that is about this demand,
4. retry once for the answers that fail; if the retry fails too, keep the first answer
   and mark it "evidence not found",
5. apply the code rules: a work-done claim is never Addressed without the citizen, whether
   the demand is an action or a question about work ("मरम्मत कब होगी?"), and a vague promise
   ("शीघ्र कराया जाएगा", no date) is never Addressed either. A last safety net reads the whole
   report for an information answer still shown Addressed (rules.claim_on_subject).
"""
import logging
from typing import Optional

from .evidence import find_sentence, normalise
from .hindi_text import demand_type as keyword_demand_type
from .hindi_text import claims_partial_work, is_vague_future, mentions, rule_context
from .providers.base import Provider, ProviderError
from .rules import (CONFIRM_NOTE, TYPE_NOTE, UNVERIFIED_NEXT_STEP, UNVERIFIED_NOTE, action_texts, claim_on_subject,
                    enforce_claim_rule, enforce_future_rule, enforce_unverified_rule, needs_relevant_quote,
                    neutral_explanation, null_quote_allowed, rule_texts, safe_demand_type, says_solved,
                    work_claim_in_quote)
from .schemas import CheckedDemand, CheckResult, LabelledDemand, LabelOutput

log = logging.getLogger(__name__)

# Shown to the citizen (HTTP 502), so simple Hindi with something they can do; the technical
# reason goes to the server log instead.
WRONG_DEMANDS_MSG = "जाँच ठीक से पूरी नहीं हो सकी। थोड़ी देर बाद फिर कोशिश करें।"
NO_DEMANDS_MSG = "शिकायत में कोई माँग नहीं मिली। शिकायत का पाठ जाँचें।"
UNCLEAR_HI = "रिपोर्ट का पाठ साफ़ नहीं पढ़ा जा सका, इसलिए इस माँग की जाँच नहीं हो सकी।"
UNCLEAR_NEXT_HI = "रिपोर्ट का पूरा और साफ़ पाठ दोबारा पेस्ट करें।"


def _unclear_entries(demands: list[str]) -> list[LabelledDemand]:
    """One placeholder per demand for an unreadable report, so no demand is ever dropped."""
    return [LabelledDemand(id=i, demand_hi=text, demand_type=keyword_demand_type(text), label="Deflected",
                           evidence_quote=None, explanation_hi=UNCLEAR_HI, next_step_hi=UNCLEAR_NEXT_HI)
            for i, text in enumerate(demands, 1)]


def evidence_status(demand: LabelledDemand, report: str) -> str:
    """found / not_required / not_found for one labelled demand."""
    if not normalise(demand.evidence_quote or ""):
        return "not_required" if null_quote_allowed(demand.label) else "not_found"
    sentence = find_sentence(demand.evidence_quote, report)
    if sentence is None:
        return "not_found"
    if needs_relevant_quote(demand.label) and not mentions(demand.demand_hi, sentence):
        return "not_found"  # the quote is real but about another demand
    return "found"


def _align(out: LabelOutput, demands: list[str]) -> LabelOutput:
    """Make sure answer i belongs to demand i; put the input demand text back.

    A model may reorder answers or slightly re-word a demand. Re-wording is fine
    (we restore the original text); answers that clearly belong to another demand
    are re-ordered, and anything else unclear raises ProviderError.
    """
    n = len(demands)
    if out.report_unclear and not out.demands:
        # "Unreadable report" with no entries: keep every demand (shown as evidence not found).
        out = LabelOutput(demands=_unclear_entries(demands), report_unclear=True)
    if sorted(d.id for d in out.demands) != list(range(1, n + 1)):
        log.warning("provider answered ids %s for %d demands", sorted(d.id for d in out.demands), n)
        raise ProviderError(WRONG_DEMANDS_MSG)
    wanted = [normalise(t) for t in demands]
    fixed = []
    for d in sorted(out.demands, key=lambda d: d.id):
        text = normalise(d.demand_hi)
        if text != wanted[d.id - 1] and text in wanted:
            # The answer is about another demand: move it there (all must move consistently).
            d = d.model_copy(update={"id": wanted.index(text) + 1})
        fixed.append(d)
    if sorted(d.id for d in fixed) != list(range(1, n + 1)):
        log.warning("provider answers could not be matched to the %d demands (texts point to other demands)", n)
        raise ProviderError(WRONG_DEMANDS_MSG)
    fixed.sort(key=lambda d: d.id)
    return LabelOutput(
        demands=[d.model_copy(update={"demand_hi": demands[d.id - 1]}) for d in fixed],
        report_unclear=out.report_unclear,
    )


def _retry_hint(bad: list[LabelledDemand]) -> str:
    lines = [f"- id {d.id}: label {d.label}, quote {d.evidence_quote!r}" for d in bad]
    return (
        "Your previous answer had evidence quotes that failed the check: they are not word for word "
        "inside ONE sentence of the report, or (for Addressed / Unverified) the sentence is not about this demand:\n"
        + "\n".join(lines)
        + "\nFor these ids, copy an exact phrase of at least 2 words from the one report sentence about this demand. "
        "If the report does not mention the demand at all, use label Deflected with evidence_quote null."
    )


def _usable_retry(d: LabelledDemand, demands: list[str], bad_ids: set) -> bool:
    """A retry answer is used only for a failed id, and only if it is not clearly
    written for another demand (a retry may answer just the failed ids)."""
    if d.id not in bad_ids:
        return False
    wanted = [normalise(t) for t in demands]
    text = normalise(d.demand_hi)
    return text == wanted[d.id - 1] or text not in wanted


def _retry(provider: Provider, complaint, report, demands, first: LabelOutput, bad_ids: set) -> LabelOutput:
    """Ask again only for the failed answers; keep the first answers if the retry fails."""
    bad = [d for d in first.demands if d.id in bad_ids]
    try:
        second = provider.label_demands(complaint, report, demands, retry_hint=_retry_hint(bad))
    except ProviderError:
        return first  # timeout, rate limit: the bad ids stay "not found"
    by_id = {d.id: d.model_copy(update={"demand_hi": demands[d.id - 1]})
             for d in second.demands if _usable_retry(d, demands, bad_ids)}
    merged = []
    for d in first.demands:
        new = by_id.get(d.id)
        if new is not None and d.demand_type == "action":
            new = new.model_copy(update={"demand_type": "action"})  # a retry may not soften the type
        merged.append(new or d)
    return LabelOutput(demands=merged, report_unclear=first.report_unclear)


def check_case(
    complaint: str, report: str, provider: Provider, demands: Optional[list[str]] = None
) -> CheckResult:
    if demands is None:
        demands = provider.split_demands(complaint)
    demands = [d.strip() for d in demands or [] if d and d.strip()]
    if not demands:
        raise ProviderError(NO_DEMANDS_MSG)

    out = _align(provider.label_demands(complaint, report, demands), demands)

    retried = False
    bad_ids = {d.id for d in out.demands if evidence_status(d, report) == "not_found"}
    if bad_ids and not out.report_unclear:
        retried = True
        out = _retry(provider, complaint, report, demands, out, bad_ids)

    checked = [_check_one(d, demands, report, out.report_unclear) for d in out.demands]
    return CheckResult(demands=checked, report_unclear=out.report_unclear, provider=provider.name, retried=retried)


def _check_one(d: LabelledDemand, demands: list[str], report: str, unclear: bool) -> CheckedDemand:
    """Evidence status and code rules for one labelled demand (step 5 of the module docstring)."""
    dtype, type_note = safe_demand_type(d.demand_type, d.demand_hi)
    d = d.model_copy(update={"demand_type": dtype})
    # An unreadable report proves nothing, whatever the provider said.
    status = "not_found" if unclear else evidence_status(d, report)
    sentence = find_sentence(d.evidence_quote, report) if status == "found" else None
    others = [t for i, t in enumerate(demands, 1) if i != d.id]
    label, label_note, work_claim, quote, context = d.label, None, False, d.evidence_quote, None
    if sentence:  # rules that read the report sentence behind the answer
        # The rules also read a neighbour cut off at an unknown short form ("सहा. अभियंता द्वारा ...").
        context = rule_context(sentence, report)
        label, label_note = enforce_claim_rule(label, context)  # completed work: Unverified
        if not label_note:  # a vague promise: Promised later. The claim goes first: when one sentence reports
            # work done and another job "बजट मिलने पर", the completed work is the more specific signal.
            label, label_note = enforce_future_rule(label, context, quote)
        if not label_note and label == "Addressed" and claims_partial_work(context):
            # Only part of the work is reported done ("गली का खड़ंजा अंशतः बिछा दिया गया है"): the rest is
            # not, and the weakest part decides. claims_work_done does not count it, so this keeps it from
            # Addressed; rule_texts below gives the neutral texts, never "the work is done".
            label, label_note = "Unverified", CONFIRM_NOTE
        if label == "Unverified":  # the claim rule's Unverified or the model's own: is the claim THIS answer?
            work_claim = work_claim_in_quote(context, quote, d.demand_hi, others)
        if work_claim and dtype == "information":
            dtype = "action"  # the answer itself is work done, so this is now about work
            if not label_note:
                type_note = TYPE_NOTE  # the model's own Unverified: only the type (and buttons) change
    if not label_note:
        label, label_note = enforce_unverified_rule(dtype, label)  # action + Addressed: Unverified
    if label == "Addressed" and dtype == "information" and sentence:
        # Safety net: the quote claims no work, but another clause may claim this very work.
        hit = claim_on_subject(report, d.demand_hi, others)
        if hit:
            clause, own = hit
            label, label_note = "Unverified", UNVERIFIED_NOTE
            if own:  # "the work is done" IS the answer: a work demand, and the claim is the quote
                dtype, work_claim = "action", True
                moved = d.model_copy(update={"evidence_quote": clause, "label": label})
                quote = clause if evidence_status(moved, report) == "found" else quote
    d = d.model_copy(update={"demand_type": dtype, "label": label, "evidence_quote": quote})
    if label_note and sentence:
        # A rule changed the label on verified evidence: the provider's texts were written for the
        # old label. Without verified evidence (not_found) the card shows a fixed not-found text,
        # so only the neutral type-rule note is kept and nothing is said about the report.
        label_note, explanation, next_step = rule_texts(label, dtype, work_claim)
        d = d.model_copy(update={"explanation_hi": explanation, "next_step_hi": next_step})
    elif type_note:
        # The code made it a work demand but no label rule replaced the texts: they were written for an
        # information demand ("'हाँ, मिली' चुनें") while the screen shows 'हाँ हुआ' / 'नहीं हुआ'.
        if sentence:
            explanation, next_step = action_texts(label, work_claim, is_vague_future(context, quote))
            d = d.model_copy(update={"explanation_hi": explanation, "next_step_hi": next_step})
        else:  # not found: the card shows a fixed text in place of the explanation, so only the next step
            d = d.model_copy(update={"next_step_hi": UNCLEAR_NEXT_HI if unclear else UNVERIFIED_NEXT_STEP})
    if says_solved(d.explanation_hi):
        # Never "solved" in the app's own words before the citizen's हाँ (the screen shows the
        # explanation next to a neutral chip): the fixed text for the final label instead.
        d = d.model_copy(update={"explanation_hi": neutral_explanation(label, dtype, work_claim)})
    note = " ".join(n for n in (type_note, label_note) if n) or None
    return CheckedDemand(**d.model_dump(), evidence_status=status, rule_note=note)
