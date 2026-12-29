"""Independent tests for the core: evidence.py, rules.py, checker.py, the Hindi text helpers (backend.hindi_text)
and schemas.py; some safety fixes also run through the offline provider.

No test calls a real API: FakeProvider returns scripted answers.

Tests marked with @bug(...) (xfail, strict=True) show a real bug or risk found in
review. They fail today on purpose. When the lead fixes the bug the test passes,
and strict=True reports that as "XPASS(strict)": then delete the @bug mark.
"""
import datetime
import logging
import re

import pytest
from pydantic import ValidationError

from backend.checker import WRONG_DEMANDS_MSG, check_case
from backend.evidence import MIN_QUOTE_WORDS, find_sentence, normalise, quote_in_report
from backend.hindi_text import (claims_work_done, clauses, demand_type, is_future, is_vague_future, promise_date_kind,
                                promised_date, report_sentences, rule_context)
from backend.providers.base import Provider, ProviderError
from backend.providers.offline import OfflineProvider
from backend.rules import (CONFIRM_EXPLANATION, CONFIRM_NEXT_STEP, CONFIRM_NEXT_STEP_INFO, CONFIRM_NOTE,
                           CONFIRM_NOTE_INFO, PROMISED_EXPLANATION, PROMISED_NEXT_STEP_INFO, PROMISED_NOTE,
                           TYPE_NOTE, UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP, UNVERIFIED_NOTE, case_status,
                           enforce_unverified_rule, final_label, null_quote_allowed, rule_texts, shown_label)
from backend.schemas import LABELS, FeedbackInput, FeedbackItem, LabelledDemand, LabelOutput


def bug(reason):
    """Mark a test that shows a known bug or risk in the core code (see module docstring)."""
    return pytest.mark.xfail(strict=True, reason=reason)


# ------------------------------------------------------------------ synthetic data
# Synthetic case only: no real people, places, phone numbers or ids.
COMPLAINT = (
    "हमारे गाँव का हैंडपंप खराब है, उसकी मरम्मत कराई जाए। "
    "गली की नाली टूटी है, नई नाली बनवाई जाए। "
    "पिछले वर्ष स्वीकृत सड़कों की सूची दी जाए।"
)
REPORT = (
    "आख्या: प्रकरण की स्थलीय जाँच की गई।\n"
    "हैंडपंप की मरम्मत करा दी गई है।\n"
    "नाली निर्माण हेतु बजट उपलब्ध होने पर कार्य कराया जाएगा।\n"
    "स्वीकृत सड़कों की सूची संलग्न है: सड़क संख्या 1 और सड़क संख्या 2।\n"
    "अन्य बिंदुओं पर आवश्यक कार्यवाही की गई है।"
)
DEMANDS = ["हैंडपंप की मरम्मत कराई जाए", "नई नाली बनवाई जाए", "स्वीकृत सड़कों की सूची दी जाए"]
TYPES = ["action", "action", "information"]

Q_PUMP = "हैंडपंप की मरम्मत करा दी गई है"  # in REPORT, about demand 1
Q_DRAIN = "बजट उपलब्ध होने पर कार्य कराया जाएगा"  # in REPORT, about demand 2
Q_LIST = "स्वीकृत सड़कों की सूची संलग्न है"  # in REPORT, about demand 3
Q_GENERIC = "आवश्यक कार्यवाही की गई है"  # in REPORT, names no demand (generic closure)
Q_FAKE = "नई नाली बनवा दी गई है"  # NOT in REPORT: a made-up quote


def make(id, label, quote, dtype=None, text=None):
    """One LabelledDemand as a provider would return it."""
    known = 1 <= id <= len(DEMANDS)
    return LabelledDemand(
        id=id,
        demand_hi=text or (DEMANDS[id - 1] if known else "माँग"),
        demand_type=dtype or (TYPES[id - 1] if known else "action"),
        label=label,
        evidence_quote=quote,
        explanation_hi="सरल हिंदी में विवरण।",
        next_step_hi="अगला कदम।",
    )


def output(*demands, unclear=False):
    return LabelOutput(demands=list(demands), report_unclear=unclear)


def good_output():
    return output(make(1, "Unverified", Q_PUMP), make(2, "Promised later", Q_DRAIN), make(3, "Addressed", Q_LIST))


class FakeProvider(Provider):
    """Returns scripted LabelOutputs in order instead of calling a model, and records each call."""

    name = "fake"

    def __init__(self, *outputs, split=None):
        self.outputs = list(outputs)  # one LabelOutput per label_demands() call
        self.split = DEMANDS if split is None else split
        self.hints = []  # retry_hint of every label_demands() call, in order

    def split_demands(self, complaint):
        return list(self.split)

    def label_demands(self, complaint, report, demands, retry_hint=None):
        self.hints.append(retry_hint)
        assert self.outputs, "label_demands() was called more often than the test scripted"
        return self.outputs.pop(0)


def run(*outputs, report=REPORT, demands=None, split=None):
    provider = FakeProvider(*outputs, split=split)
    return check_case(COMPLAINT, report, provider, demands=demands), provider


# ------------------------------------------------------------------ evidence.normalise
@pytest.mark.parametrize(
    "a, b",
    [
        pytest.param("कार्य पूर्ण हुआ।", "कार्य पूर्ण हुआ", id="danda"),
        pytest.param("कार्य पूर्ण हुआ॥", "कार्य पूर्ण हुआ", id="double-danda"),
        pytest.param("कार्य पूर्ण हुआ |", "कार्य पूर्ण हुआ", id="pipe-typed-as-danda"),
        pytest.param("मर\u200bम्मत", "मरम्मत", id="zero-width-space"),
        pytest.param("मर\u200cम्मत", "मरम्मत", id="zwnj"),
        pytest.param("मर\u200dम्मत", "मरम्मत", id="zwj"),
        pytest.param("\ufeffमरम्मत\u2060", "मरम्मत", id="bom-and-word-joiner"),
        pytest.param("\u095c", "\u0921\u093c", id="precomposed-vs-decomposed-nukta"),
        pytest.param("सड़क", "सडक", id="nukta-dropped"),
        pytest.param("\u0929", "\u0928", id="nukta-letter-that-nfc-keeps-composed"),
        pytest.param("पहुँच गया", "पहुंच गया", id="chandrabindu-vs-anusvara"),
        pytest.param("  मरम्मत   करा\n\nदी\tगई \r\n", "मरम्मत करा दी गई", id="extra-spaces-and-newlines"),
        pytest.param("मरम्मत\u00a0करा", "मरम्मत करा", id="no-break-space"),
        pytest.param('"मरम्मत करा दी गई"', "मरम्मत करा दी गई", id="ascii-double-quotes"),
        pytest.param("'मरम्मत करा दी गई'", "मरम्मत करा दी गई", id="ascii-single-quotes"),
        pytest.param("\u201cमरम्मत करा दी गई\u201d", "मरम्मत करा दी गई", id="curly-double-quotes"),
        pytest.param("\u2018मरम्मत करा दी गई\u2019", "मरम्मत करा दी गई", id="curly-single-quotes"),
        pytest.param("ग्राम-पंचायत, (ब्लॉक) \u2014 क्षेत्र", "ग्राम पंचायत ब्लॉक क्षेत्र", id="hyphen-comma-brackets-dash"),
    ],
)
def test_normalise_treats_variants_as_equal(a, b):
    assert normalise(a) == normalise(b)


def test_normalise_exact_output():
    assert normalise("  \u201cहैंडपंप की मरम्मत करा दी गई है।\u201d  ") == "हैंडपंप की मरम्मत करा दी गई है"
    assert normalise("\u095c") == "\u0921"  # nukta removed, base letter kept
    assert normalise("पहुँच") == "पहुंच"  # chandrabindu becomes anusvara
    assert normalise(None) == normalise("") == normalise(" ।॥ ") == ""


def test_normalise_is_idempotent_and_keeps_words_apart():
    once = normalise(REPORT)
    assert normalise(once) == once
    # Normalising must not join separate words or drop real letters.
    assert normalise("करा दी") != normalise("करादी")
    assert normalise("मरम्मत") != normalise("मरम्मतें")


# Spelling and encoding variants of a correct quote. normalise() handles the first five; the half nasal
# (सम्बन्धित vs संबंधित) is still missed (xfail): the safe side (no wrong label), but it costs a retry and
# shows "ऐप पक्का नहीं कर पाया".
@pytest.mark.parametrize(
    "quote, report",
    [
        pytest.param("हैंडपंप की मरम्मत…", Q_PUMP + "।", id="ellipsis-U+2026"),
        pytest.param(Q_PUMP, "हैंडपंप की मरम्\u00adमत करा दी गई है", id="soft-hyphen-from-pdf-copy"),
        pytest.param(Q_PUMP, "हैंडपंप की\u200e मरम्मत करा दी गई है", id="left-to-right-mark"),
        pytest.param("दिनांक 15.06.2026 को", "दिनांक १५.०६.२०२६ को कार्य हुआ", id="devanagari-digits"),
        pytest.param("पत्र सं. 45 दिनांक", "पत्र सं॰ 45 दिनांक", id="abbreviation-sign-U+0970"),
        pytest.param("संबंधित विभाग को", "सम्बन्धित विभाग को भेजा गया", id="half-nasal-vs-anusvara", marks=bug(
            "Half nasal + consonant (सम्बन्धित) vs anusvara (संबंधित) is the most common Hindi spelling "
            "variant and is not normalised. Fix: map nasal consonant + virama before a consonant to anusvara.")),
    ],
)
def test_normalise_handles_common_variants(quote, report):
    assert quote_in_report(quote, report)


# ------------------------------------------------------------------ evidence.quote_in_report
def test_quote_exact_match_is_found():
    assert quote_in_report(Q_PUMP, REPORT)


@pytest.mark.parametrize(
    "quote",
    [
        "हैंडपंप की मरम्मत करा दी गई है।",  # danda at the end
        "हैंडपंप की मरम्मत, करा दी गई है.",  # comma and full stop added
        "\u201cहैंडपंप की मरम्मत करा दी गई है\u201d",  # wrapped in quote marks
        "हैंडपंप  की\nमरम्मत करा दी गई है",  # extra space and a newline
    ],
)
def test_quote_with_punctuation_or_spacing_differences_is_found(quote):
    assert quote_in_report(quote, REPORT)


@pytest.mark.parametrize(
    "quote",
    [
        "पंप की मरम्मत करा दी गई है",  # starts inside हैंडपंप
        "हैंडपंप की मरम्मत करा दी ग",  # ends inside गई
        "हैंडपंप की मरम्म",  # ends inside मरम्मत
    ],
)
def test_quote_starting_or_ending_inside_a_word_is_rejected(quote):
    assert not quote_in_report(quote, REPORT)


@pytest.mark.parametrize("quote", ["हैंडपंप", "मरम्मत।", "  \u201cहैंडपंप\u201d  "])
def test_one_word_quote_is_rejected(quote):
    assert MIN_QUOTE_WORDS == 2
    assert not quote_in_report(quote, REPORT)


@pytest.mark.parametrize("quote", [None, "", "   ", "।", "\u200b"])
def test_missing_or_empty_quote_is_rejected(quote):
    assert not quote_in_report(quote, REPORT)


def test_quote_spanning_a_line_break_in_the_report_is_found():
    report = "जाँच में पाया गया कि हैंडपंप की\nमरम्मत करा दी गई है।"
    assert quote_in_report(Q_PUMP, report)


def test_quote_with_other_nukta_form_than_report_is_found():
    report = "स्वीकृत स\u095cकों की सूची संलग्न है।"  # precomposed ड़ (U+095C)
    assert quote_in_report("स्वीकृत स\u0921\u093cकों की सूची", report)  # decomposed ड + nukta


def test_made_up_quote_empty_report_and_too_long_quote_are_rejected():
    assert not quote_in_report(Q_FAKE, REPORT)
    assert not quote_in_report(Q_PUMP, "")
    assert not quote_in_report(Q_PUMP, None)
    assert not quote_in_report(REPORT + " और भी", REPORT)


def test_very_long_report_finds_quote_at_start_and_end():
    filler = "ग्राम पंचायत स्तर पर नियमित निरीक्षण किया जाता है। " * 5000  # about 250 KB
    report = "प्रारंभिक जाँच पूर्ण की गई। " + filler + Q_PUMP + "।"
    assert quote_in_report("प्रारंभिक जाँच पूर्ण की गई", report)
    assert quote_in_report(Q_PUMP, report)
    assert not quote_in_report(Q_FAKE, report)


@pytest.mark.parametrize("quote", ["की गई", "गई है"])
def test_quote_of_only_function_words_is_rejected(quote):
    assert not quote_in_report(quote, REPORT)


# ------------------------------------------------------------------ rules
def test_action_addressed_becomes_unverified_with_note():
    label, note = enforce_unverified_rule("action", "Addressed")
    assert label == "Unverified" and note


@pytest.mark.parametrize(
    "dtype, label",
    [(t, l) for t in ("action", "information") for l in LABELS if (t, l) != ("action", "Addressed")],
)
def test_other_type_label_pairs_are_unchanged(dtype, label):
    assert enforce_unverified_rule(dtype, label) == (label, None)


@pytest.mark.parametrize("label", LABELS)
def test_only_deflected_may_have_a_null_quote(label):
    assert null_quote_allowed(label) is (label == "Deflected")


# The table in docs/DECISIONS.md, written out cell by cell.
DECISIONS_TABLE = {
    ("Unverified", "yes"): "Addressed", ("Unverified", "no"): "Disputed", ("Unverified", "unknown"): "Unverified",
    ("Addressed", "yes"): "Addressed", ("Addressed", "no"): "Disputed", ("Addressed", "unknown"): "Addressed",
    ("Deflected", "yes"): "Addressed", ("Deflected", "no"): "Deflected", ("Deflected", "unknown"): "Deflected",
    ("Promised later", "yes"): "Addressed", ("Promised later", "no"): "Promised later",
    ("Promised later", "unknown"): "Promised later",
}


def test_decisions_table_covers_every_label_and_answer():
    assert set(DECISIONS_TABLE) == {(l, a) for l in LABELS for a in ("yes", "no", "unknown")}


@pytest.mark.parametrize("label, answer", sorted(DECISIONS_TABLE))
def test_final_label_matches_decisions_table(label, answer):
    assert final_label(label, answer) == DECISIONS_TABLE[(label, answer)]


@pytest.mark.parametrize("label", LABELS)
def test_final_label_without_answer_is_the_model_label(label):
    assert final_label(label, None) == label


@pytest.mark.parametrize("label, answer", sorted(DECISIONS_TABLE))
@pytest.mark.parametrize("status", ["found", "not_required"])
def test_shown_label_with_valid_evidence_is_the_final_label(label, answer, status):
    assert shown_label(label, status, answer) == DECISIONS_TABLE[(label, answer)]


@pytest.mark.parametrize("label", LABELS)
def test_shown_label_hides_label_without_evidence(label):
    assert shown_label(label, "not_found", None) == "Evidence not found"
    assert shown_label(label, "not_found", "unknown") == "Evidence not found"
    assert shown_label(label, "not_found", "yes") == "Addressed"  # the citizen's yes is evidence


@pytest.mark.parametrize("label", ["Unverified", "Addressed"])
def test_shown_label_no_answer_without_evidence_is_disputed(label):
    assert shown_label(label, "not_found", "no") == "Disputed"


@pytest.mark.parametrize("label", ["Deflected", "Promised later"])
def test_no_answer_does_not_revive_an_unproven_label(label):
    assert shown_label(label, "not_found", "no") in ("Disputed", "Evidence not found")


def test_case_status_pending_without_report():
    assert case_status(False, [], []) == "pending"
    assert case_status(False, ["Addressed"], ["yes"]) == "pending"


def test_case_status_resolved_only_when_the_citizen_said_yes_on_every_demand():
    # G1: the keyword rules cannot know every Hindi verb form, so only the citizen can close a case.
    assert case_status(True, ["Addressed", "Addressed"], ["yes", "yes"]) == "resolved"
    assert case_status(True, ["Addressed", "Addressed"], [None, None]) == "disposed"  # Addressed alone: not yet
    assert case_status(True, ["Addressed", "Addressed"], ["yes", None]) == "disposed"  # one demand unanswered
    assert case_status(True, ["Addressed", "Addressed"], ["yes", "unknown"]) == "disposed"  # "पता नहीं"
    assert case_status(True, ["Addressed", "Addressed"], ["yes"]) == "disposed"  # an answer missing
    assert case_status(True, ["Addressed", "Addressed"], ["yes", "no"]) == "disputed"
    assert case_status(True, ["Addressed"], ["yes"]) == "resolved"


def test_case_status_disposed_and_disputed():
    assert case_status(True, ["Addressed", "Unverified"], [None, None]) == "disposed"
    assert case_status(True, ["Addressed", "Evidence not found"], [None, None]) == "disposed"
    assert case_status(True, ["Addressed", "Disputed"], ["yes", "no"]) == "disputed"
    assert case_status(True, (label for label in ["Deflected"]), iter(["no"])) == "disputed"  # any iterable


def test_case_status_only_unknown_answers_dispute_nothing():
    # "पता नहीं" for every demand: the citizen disputed nothing, so the case stays disposed.
    assert case_status(True, ["Unverified", "Deflected"], ["unknown", "unknown"]) == "disposed"


def test_case_status_empty_demand_list_is_never_resolved():
    assert case_status(True, [], []) == "disposed"


# ------------------------------------------------------------------ schemas
@pytest.mark.parametrize("bad", [{"label": "Disputed"}, {"label": "addressed"}, {"label": "Done"},
                                 {"demand_type": "Action"}])
def test_schema_rejects_labels_and_types_outside_the_allowed_values(bad):
    fields = make(1, "Unverified", Q_PUMP).model_dump() | bad
    with pytest.raises(ValidationError):
        LabelledDemand(**fields)


def test_unvalidated_unknown_label_never_reaches_the_result():
    # A provider that skips validation (model_construct) must not sneak a 5th label through.
    rogue = LabelledDemand.model_construct(**(make(1, "Unverified", Q_PUMP).model_dump() | {"label": "Done"}))
    with pytest.raises((ProviderError, ValidationError)):
        run(LabelOutput.model_construct(demands=[rogue], report_unclear=False), demands=[DEMANDS[0]])


# ------------------------------------------------------------------ checker.check_case
def test_good_first_try_has_no_retry():
    result, provider = run(good_output())
    assert provider.hints == [None]  # called once, without a retry hint
    assert result.retried is False and result.report_unclear is False and result.provider == "fake"
    assert [d.id for d in result.demands] == [1, 2, 3]
    assert [d.label for d in result.demands] == ["Unverified", "Promised later", "Addressed"]
    assert all(d.evidence_status == "found" and d.rule_note is None for d in result.demands)


def test_bad_quote_fixed_on_retry_and_good_answers_kept():
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Promised later", Q_FAKE), make(3, "Addressed", Q_LIST))
    # The retry also changes ids 1 and 3; those changes must be ignored.
    retry = output(make(1, "Deflected", None), make(2, "Promised later", Q_DRAIN), make(3, "Deflected", Q_GENERIC))
    result, provider = run(first, retry)
    assert result.retried is True and len(provider.hints) == 2 and provider.hints[0] is None
    hint = provider.hints[1]
    assert "id 2:" in hint and Q_FAKE in hint and "id 1:" not in hint and "id 3:" not in hint
    d1, d2, d3 = result.demands
    assert (d1.label, d1.evidence_quote) == ("Unverified", Q_PUMP)
    assert (d2.label, d2.evidence_quote, d2.evidence_status) == ("Promised later", Q_DRAIN, "found")
    assert (d3.label, d3.evidence_quote) == ("Addressed", Q_LIST)


def test_quote_still_bad_after_retry_is_not_found_and_retried_only_once():
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Promised later", Q_FAKE), make(3, "Addressed", Q_LIST))
    result, provider = run(first, first)
    assert len(provider.hints) == 2  # one retry, never a second one
    d2 = result.demands[1]
    assert result.retried is True and d2.evidence_status == "not_found"
    assert shown_label(d2.label, d2.evidence_status, None) == "Evidence not found"


def test_null_quote_is_not_required_for_deflected():
    result, provider = run(output(make(1, "Unverified", Q_PUMP), make(2, "Deflected", None), make(3, "Addressed", Q_LIST)))
    assert provider.hints == [None] and result.retried is False
    assert result.demands[1].evidence_status == "not_required"


@pytest.mark.parametrize("label, quote", [("Unverified", None), ("Unverified", "   "),
                                          ("Promised later", None), ("Addressed", None)])
def test_null_quote_with_other_labels_is_not_found_and_triggers_retry(label, quote):
    first = output(make(1, "Unverified", Q_PUMP), make(2, label, quote), make(3, "Addressed", Q_LIST))
    result, provider = run(first, first)
    assert result.retried is True and len(provider.hints) == 2
    assert result.demands[1].evidence_status == "not_found"


def test_action_addressed_becomes_unverified_in_check_case():
    result, _ = run(output(make(1, "Addressed", Q_PUMP), make(2, "Promised later", Q_DRAIN), make(3, "Addressed", Q_LIST)))
    d1 = result.demands[0]
    assert (d1.demand_type, d1.label, d1.evidence_status) == ("action", "Unverified", "found")
    assert d1.rule_note


def test_information_addressed_stays_addressed():
    result, _ = run(good_output())
    d3 = result.demands[2]
    assert (d3.demand_type, d3.label, d3.rule_note) == ("information", "Addressed", None)


def test_rule_also_applies_to_answers_taken_from_the_retry():
    first = output(make(1, "Unverified", Q_FAKE))
    retry = output(make(1, "Addressed", Q_PUMP))  # action demand, Addressed on the retry
    result, _ = run(first, retry, demands=[DEMANDS[0]])
    assert result.demands[0].label == "Unverified" and result.demands[0].rule_note


@pytest.mark.parametrize("ids", [[1, 2], [1, 2, 3, 4], [0, 1, 2], [1, 1, 2], []])
def test_wrong_ids_raise_provider_error(ids):
    with pytest.raises(ProviderError):
        run(output(*[make(i, "Deflected", None) for i in ids]))


def test_answers_in_a_different_list_order_are_put_back_in_order():
    # Every answer carries the right id and demand text, only the list order differs: that is fine.
    result, _ = run(output(make(3, "Addressed", Q_LIST), make(2, "Promised later", Q_DRAIN), make(1, "Unverified", Q_PUMP)))
    assert [d.id for d in result.demands] == [1, 2, 3]
    assert [d.evidence_quote for d in result.demands] == [Q_PUMP, Q_DRAIN, Q_LIST]


def test_empty_split_raises_provider_error_without_labelling():
    provider = FakeProvider(split=[])
    with pytest.raises(ProviderError):
        check_case(COMPLAINT, REPORT, provider)
    assert provider.hints == []  # label_demands() never called


def test_empty_gold_demand_list_raises_provider_error():
    with pytest.raises(ProviderError):
        run(demands=[])


def test_gold_demands_skip_the_split_step():
    provider = FakeProvider(good_output())
    provider.split_demands = lambda complaint: pytest.fail("split_demands() must not be called")
    assert len(check_case(COMPLAINT, REPORT, provider, demands=DEMANDS).demands) == 3


def test_report_unclear_skips_the_retry():
    unclear = output(make(1, "Unverified", Q_FAKE), make(2, "Promised later", Q_DRAIN),
                     make(3, "Addressed", Q_LIST), unclear=True)
    result, provider = run(unclear)
    assert provider.hints == [None] and result.retried is False and result.report_unclear is True
    assert result.demands[0].evidence_status == "not_found"


def test_retry_with_missing_or_unknown_ids_keeps_the_first_answer():
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Promised later", Q_FAKE), make(3, "Addressed", Q_LIST))
    retry = output(make(1, "Unverified", Q_PUMP), make(7, "Deflected", None))  # no id 2, unknown id 7
    result, _ = run(first, retry)
    assert [d.id for d in result.demands] == [1, 2, 3]
    assert (result.demands[1].evidence_quote, result.demands[1].evidence_status) == (Q_FAKE, "not_found")


def test_retry_may_change_a_bad_quote_to_not_mentioned_deflected():
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Unverified", Q_FAKE), make(3, "Addressed", Q_LIST))
    result, _ = run(first, output(make(2, "Deflected", None)))
    assert (result.demands[1].label, result.demands[1].evidence_status) == ("Deflected", "not_required")


def test_check_case_on_a_very_long_report():
    long_report = REPORT + "\n" + "ग्राम पंचायत स्तर पर नियमित निरीक्षण किया जाता है। " * 5000
    result, provider = run(good_output(), report=long_report)
    assert provider.hints == [None] and all(d.evidence_status == "found" for d in result.demands)


def test_end_to_end_labels_answers_and_status():
    result, _ = run(good_output())
    shown = [shown_label(d.label, d.evidence_status, None) for d in result.demands]
    assert shown == ["Unverified", "Promised later", "Addressed"]
    assert case_status(True, shown, [None, None, None]) == "disposed"
    answers = ["yes", "no", "unknown"]
    shown = [shown_label(d.label, d.evidence_status, a) for d, a in zip(result.demands, answers)]
    assert shown == ["Addressed", "Promised later", "Addressed"]
    assert case_status(True, shown, answers) == "disputed"


# ------------------------------------------------------------------ adversarial: bugs found in review, now fixed
# Kept as regression tests. Tests that expect a retry give the fake provider a second (still bad)
# answer, so the retry never runs out of scripted answers.

def test_quote_about_a_different_demand_is_not_trusted():
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Unverified", "मरम्मत करा दी गई है"),
                   make(3, "Addressed", Q_LIST))
    result, _ = run(first, first)
    assert result.demands[1].evidence_status != "found"


def test_quote_stitched_across_two_sentences_is_not_trusted():
    stitched = "करा दी गई है। नाली निर्माण"
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Unverified", stitched), make(3, "Addressed", Q_LIST))
    result, _ = run(first, first)
    assert result.demands[1].evidence_status != "found"


def test_quote_equal_to_whole_report_is_not_trusted():
    first = output(make(1, "Unverified", REPORT), make(2, "Unverified", REPORT), make(3, "Addressed", REPORT))
    result, _ = run(first, first)
    assert all(d.evidence_status != "found" for d in result.demands)


def test_generic_closure_quote_cannot_resolve_an_information_demand():
    first = output(make(1, "Addressed", Q_GENERIC, dtype="information", text=DEMANDS[2]))
    result, _ = run(first, first, demands=[DEMANDS[2]])
    d = result.demands[0]
    assert shown_label(d.label, d.evidence_status, None) != "Addressed"  # the card does not look done


def test_work_done_claim_on_demand_mislabelled_information_is_not_addressed():
    first = output(make(1, "Addressed", Q_PUMP, dtype="information"))
    result, _ = run(first, first, demands=[DEMANDS[0]])
    assert result.demands[0].label != "Addressed"


def test_retry_cannot_flip_an_action_demand_to_information_addressed():
    first = output(make(1, "Unverified", Q_FAKE, dtype="action"))
    retry = output(make(1, "Addressed", Q_PUMP, dtype="information"))
    result, _ = run(first, retry, demands=[DEMANDS[0]])
    assert (result.demands[0].demand_type, result.demands[0].label) == ("action", "Unverified")


def test_answers_for_the_wrong_demand_are_detected():
    swapped = output(make(1, "Promised later", Q_DRAIN, text=DEMANDS[1]),
                     make(2, "Unverified", Q_PUMP, text=DEMANDS[0]), make(3, "Addressed", Q_LIST))
    try:
        result, _ = run(swapped)
    except ProviderError:
        return  # refusing the answer is a correct fix
    quotes = {d.demand_hi: d.evidence_quote for d in result.demands}
    assert [d.demand_hi for d in result.demands] == DEMANDS
    assert quotes[DEMANDS[0]] == Q_PUMP and quotes[DEMANDS[1]] == Q_DRAIN


def test_retry_answer_for_a_different_demand_is_not_used():
    first = output(make(1, "Unverified", Q_PUMP), make(2, "Promised later", Q_FAKE), make(3, "Addressed", Q_LIST))
    shifted = output(make(2, "Unverified", Q_PUMP, text=DEMANDS[0]), make(3, "Promised later", Q_DRAIN, text=DEMANDS[1]))
    try:
        result, _ = run(first, shifted)
    except ProviderError:
        return
    d2 = result.demands[1]
    assert d2.demand_hi == DEMANDS[1] and d2.evidence_quote != Q_PUMP


def test_report_unclear_cannot_drop_demands():
    try:
        result, _ = run(output(make(3, "Addressed", Q_LIST), unclear=True))
    except ProviderError:
        return
    assert [d.id for d in result.demands] == [1, 2, 3]


def test_blank_demands_from_split_are_rejected():
    blank = output(make(1, "Deflected", None, text=" "), make(2, "Deflected", None, text=" "))
    with pytest.raises(ProviderError):
        run(blank, split=["  ", ""])


# ------------------------------------------------------------------ fixes after the second review

def test_report_unclear_with_no_entries_keeps_every_demand():
    result, _ = run(output(unclear=True))
    assert [d.demand_hi for d in result.demands] == DEMANDS
    assert all(d.evidence_status == "not_found" and d.evidence_quote is None for d in result.demands)


def test_work_claim_cannot_answer_a_question_about_work():
    # "When will the road be repaired?" answered with "it was got repaired" is a claim, not information.
    report = "गाँव की सड़क की मरम्मत दिनांक 12.11.2026 को करा दी गई है।"
    demand = ["बताया जाए कि सड़क की मरम्मत कब होगी"]
    quote = "सड़क की मरम्मत दिनांक 12.11.2026 को करा दी गई है"
    out = output(make(1, "Addressed", quote, dtype="information", text=demand[0]))
    result, _ = run(out, report=report, demands=demand)
    d = result.demands[0]
    # Answered with work done, it becomes a work demand: feedback then says "काम नहीं हुआ".
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found") and d.rule_note
    # The provider's explanation was written for Addressed; the code replaces it.
    assert d.explanation_hi == UNVERIFIED_EXPLANATION and d.next_step_hi == UNVERIFIED_NEXT_STEP


def test_unverified_rule_also_replaces_the_old_explanation():
    result, _ = run(output(make(1, "Addressed", Q_PUMP), make(2, "Promised later", Q_DRAIN), make(3, "Addressed", Q_LIST)))
    d1, _, d3 = result.demands
    assert d1.label == "Unverified" and d1.explanation_hi == UNVERIFIED_EXPLANATION
    assert d3.label == "Addressed" and d3.explanation_hi == "सरल हिंदी में विवरण।"  # untouched when no rule fired


def test_information_fact_without_a_work_claim_stays_addressed():
    # Invented wording (G13): a sanctioned file is paper work, not work on the ground.
    report = "प्रार्थी की पेंशन फाइल दिनांक 03.02.2027 को स्वीकृत की जा चुकी है।"
    demand = ["पेंशन फाइल की स्थिति बताई जाए"]
    quote = "पेंशन फाइल दिनांक 03.02.2027 को स्वीकृत की जा चुकी है"
    out = output(make(1, "Addressed", quote, dtype="information", text=demand[0]))
    result, _ = run(out, report=report, demands=demand)
    assert result.demands[0].label == "Addressed" and result.demands[0].rule_note is None


@pytest.mark.parametrize(
    "report, expected",
    [
        pytest.param("निस्तारण आख्या। हैंडपंप ठीक करा दिया गया है. नाली बनेगी.",
                     ["निस्तारण आख्या", "हैंडपंप ठीक करा दिया गया है", "नाली बनेगी"], id="danda-heading-and-full-stops"),
        pytest.param("पत्र सं. 45 दि. 15.12.2026 द्वारा सूचित किया गया।",
                     ["पत्र सं. 45 दि. 15.12.2026 द्वारा सूचित किया गया"], id="abbreviations-are-not-ends"),
        pytest.param("दूरी 2 कि.मी. है। कार्य दिनांक 18.12.2026. को पूर्ण हुआ",
                     ["दूरी 2 कि.मी. है", "कार्य दिनांक 18.12.2026", "को पूर्ण हुआ"], id="date-before-full-stop-ends"),
        pytest.param("हैंडपंप की [?] करा दी गई है। क्या नाली बनेगी? हाँ",
                     ["हैंडपंप की [?] करा दी गई है", "क्या नाली बनेगी", "हाँ"], id="ocr-mark-is-not-a-question"),
        pytest.param("हैंडपंप ठीक है | नाली बनेगी |", ["हैंडपंप ठीक है", "नाली बनेगी"], id="pipe-as-danda"),
    ],
)
def test_report_sentences(report, expected):
    assert report_sentences(report) == expected


def test_quote_stitched_across_full_stops_in_a_danda_report_is_rejected():
    report = "निस्तारण आख्या। हैंडपंप ठीक करा दिया गया है. नाली निर्माण बजट मिलने पर होगा."
    assert not quote_in_report("करा दिया गया है. नाली निर्माण", report)


# ------------------------------------------------------------------ fixes after the third review
# All sentences are synthetic. Dates are invented.

def wrap(sentence):
    return f"प्रकरण की स्थलीय जाँच की गई। {sentence}। अतः प्रकरण निस्तारित किया जाता है।"


def check_one(sentence, demand, quote, label="Addressed", dtype="information"):
    """check_case for one demand whose report has a header, the given sentence and a closing line."""
    report = wrap(sentence)
    out = output(make(1, label, quote, dtype=dtype, text=demand))
    result, _ = run(out, out, report=report, demands=[demand])  # second answer only used by a retry
    return result.demands[0]


ROAD_WHEN = "बताया जाए कि सड़क की मरम्मत कब होगी"
PIPE_WHEN = "नई पाइपलाइन कब बिछेगी, यह बताया जाए"


def test_promise_with_a_date_for_a_when_question_stays_addressed():
    # "करा दी जाएगी" is a promise, not work done; with a specific date it answers "कब" (DECISIONS.md).
    sentence = "परीक्षण पूर्ण होने के उपरांत दिनांक 15.02.2027 तक नियमित जलापूर्ति प्रारंभ करा दी जाएगी"
    d = check_one(sentence, "नलों में पानी की सप्लाई कब से शुरू होगी, यह बताया जाए",
                  "दिनांक 15.02.2027 तक नियमित जलापूर्ति प्रारंभ करा दी जाएगी")
    assert (d.demand_type, d.label, d.evidence_status, d.rule_note) == ("information", "Addressed", "found", None)
    assert d.explanation_hi == "सरल हिंदी में विवरण।"  # the model's text is kept


def test_informing_the_complainant_is_not_a_work_claim():
    sentence = "शिकायतकर्ता को अवगत करा दिया गया है कि उनका पेंशन आवेदन दिनांक 11.01.2027 को स्वीकृत हो चुका है"
    d = check_one(sentence, "पेंशन आवेदन की स्थिति क्या है", sentence)
    assert (d.demand_type, d.label, d.rule_note) == ("information", "Addressed", None)


@pytest.mark.parametrize("verb", ["कराई गई है", "करवाई गई है", "कर दी गई है", "करवाया गया है",
                                  "का कार्य कराया गया है", "की जा चुकी है", "करायी गयी है", "करादी गई है",
                                  "का कार्य पूर्ण हो गया है"])
def test_completed_work_on_a_question_needs_the_citizen(verb):
    sentence = f"गाँव की सड़क की मरम्मत {verb}"
    d = check_one(sentence, ROAD_WHEN, sentence)
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found")
    assert d.rule_note == UNVERIFIED_NOTE
    assert (d.explanation_hi, d.next_step_hi) == (UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP)


@pytest.mark.parametrize("sentence", [
    "दवाएं उपकेंद्र पर उपलब्ध करा दी जाएगी", "दवाएं उपकेंद्र पर उपलब्ध करा दी जायेगी",
    "दवाएं उपकेंद्र पर उपलब्ध करा दी जाएंगी", "दवाएं उपकेंद्र पर उपलब्ध करा दी जाएँगी",
    "दवाएं उपकेंद्र पर उपलब्ध करा दी जाएँगे", "नाली की सफाई करा दिया जाए", "मरम्मत का कार्य कराया जाएगा",
    "मरम्मत का कार्य कराया जा रहा है", "शिकायतकर्ता को अवगत करा दिया गया है",
    "शिकायतकर्ता को सूचित कर दिया गया है", "शिकायतकर्ता को कार्यवाही से अवगत कराया गया",
    "सड़क की मरम्मत अभी नहीं कराई गई है",  # a negation
    "मार्ग का निर्माण वर्ष 2024 में कराया गया था",  # history, answers "किस साल बनी?" (dev_014)
])
def test_claims_work_done_ignores_promises_informing_negation_and_history(sentence):
    assert not claims_work_done(sentence)


@pytest.mark.parametrize("sentence", ["हैंडपंप की मरम्मत करा दी है", "नाली की सफाई करवा दी गई थी",
                                      "मरम्मत करा दी जा चुकी है", "कार्य पूर्ण कराया गया है",
                                      "मरम्मत का काम पूर्ण किया गया है", "सड़क की मरम्मत करा दी गई, अतः"])
def test_claims_work_done_catches_other_completed_forms(sentence):
    assert claims_work_done(sentence)


@pytest.mark.parametrize("sentence", ["गाँव में नई पाइपलाइन शीघ्र बिछाई जाएगी",
                                      "गाँव में नई पाइपलाइन बजट उपलब्ध होने पर बिछाई जायेगी"])
def test_addressed_on_a_vague_promise_becomes_promised_later(sentence):
    # A mistaken or injected Addressed on a promise without a date must not resolve the case.
    d = check_one(sentence, PIPE_WHEN, sentence)
    assert (d.demand_type, d.label, d.evidence_status) == ("information", "Promised later", "found")
    assert d.rule_note == PROMISED_NOTE
    # An information demand: its own button names ('हाँ, मिली'), never the work buttons.
    assert (d.explanation_hi, d.next_step_hi) == (PROMISED_EXPLANATION, PROMISED_NEXT_STEP_INFO)
    assert shown_label(d.label, d.evidence_status, None) != "Addressed"  # the card does not look done


@pytest.mark.parametrize("date", ["20.01.2027", "20/01/2027", "20-01-2027", "२०.०१.२०२७"])
def test_a_promise_with_a_specific_date_is_not_vague(date):
    sentence = f"गाँव में नई पाइपलाइन दिनांक {date} तक बिछा दी जाएगी"
    assert promised_date(sentence) and not is_vague_future(sentence)
    d = check_one(sentence, PIPE_WHEN, sentence)
    assert (d.label, d.rule_note) == ("Addressed", None)


def test_action_addressed_on_a_vague_promise_becomes_promised_later_not_unverified():
    # Promised later is the weaker (safer) label, and "the report says the work is done" would be false.
    result, _ = run(output(make(1, "Addressed", Q_DRAIN, text=DEMANDS[1])), demands=[DEMANDS[1]])
    d = result.demands[0]
    assert (d.demand_type, d.label, d.rule_note) == ("action", "Promised later", PROMISED_NOTE)


def test_type_rule_alone_gets_a_neutral_explanation():
    # The model calls a count "information", but the demand has no information word, so the code
    # treats it as work. The sentence claims no work done, so the citizen is not told that it does.
    report = "प्रकरण की जाँच की गई। विद्यालय में कुल 4 शिक्षक तैनात हैं। अतः प्रकरण निस्तारित किया जाता है।"
    demand = "विद्यालय में तैनात शिक्षकों की संख्या"
    out = output(make(1, "Addressed", "विद्यालय में कुल 4 शिक्षक तैनात हैं", dtype="information", text=demand))
    d = run(out, report=report, demands=[demand])[0].demands[0]
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found")
    assert d.rule_note == f"{TYPE_NOTE} {CONFIRM_NOTE}"
    assert (d.explanation_hi, d.next_step_hi) == (CONFIRM_EXPLANATION, CONFIRM_NEXT_STEP)


def test_type_rule_on_a_work_claim_keeps_the_work_done_text():
    d = run(output(make(1, "Addressed", Q_PUMP)), demands=[DEMANDS[0]])[0].demands[0]
    assert (d.label, d.rule_note, d.explanation_hi) == ("Unverified", UNVERIFIED_NOTE, UNVERIFIED_EXPLANATION)


@pytest.mark.parametrize("demand", ["विद्यालय में शिक्षकों की संख्या बताई जाए", "स्वीकृत सड़कों के नाम बताए जाएं",
                                    "हैंडपंप की मरम्मत कराकर की गई कार्यवाही बताई जाए"])
def test_other_forms_of_bataya_jaye_are_not_information_markers(demand):
    # Removed on purpose: "मरम्मत कराकर की गई कार्यवाही बताई जाए" asks for work, and "action" is the safe side.
    assert demand_type(demand) == "action"


def test_an_id_number_does_not_make_a_work_request_information():
    # "संख्या" is deliberately not an information word: here it is an ID inside a work request.
    assert demand_type("वार्ड संख्या 3 में स्ट्रीट लाइट लगवाई जाए") == "action"


@pytest.mark.parametrize("dtype, note", [("action", CONFIRM_NOTE), ("information", f"{TYPE_NOTE} {CONFIRM_NOTE}")])
def test_not_found_evidence_never_says_the_report_claims_work(dtype, note):
    report = "शिकायत की जाँच की गई। आवश्यक कार्यवाही की गई। अतः प्रकरण निस्तारित किया जाता है।"
    first = output(make(1, "Addressed", "हैंडपंप नया लगवा दिया गया है", dtype=dtype, text=DEMANDS[0]))
    d = run(first, first, report=report, demands=[DEMANDS[0]])[0].demands[0]
    assert (d.label, d.evidence_status) == ("Unverified", "not_found")
    assert shown_label(d.label, d.evidence_status, None) == "Evidence not found"
    assert d.rule_note == note and "रिपोर्ट में काम होने" not in d.rule_note
    assert d.explanation_hi == "सरल हिंदी में विवरण।"  # not replaced: the card shows a fixed not-found text


def test_wrong_demands_message_is_simple_hindi_and_the_reason_is_logged(caplog):
    assert not re.search(r"[A-Za-z]", WRONG_DEMANDS_MSG)
    with caplog.at_level(logging.WARNING, logger="backend.checker"):
        with pytest.raises(ProviderError) as err:
            run(output(make(1, "Deflected", None), make(2, "Deflected", None)))
    assert str(err.value) == WRONG_DEMANDS_MSG
    assert "provider answered ids [1, 2] for 3 demands" in caplog.text


@pytest.mark.parametrize(
    "report, expected",
    [
        pytest.param("हैंडपंप ठीक करा दी गई है... नाली बनेगी.", ["हैंडपंप ठीक करा दी गई है", "नाली बनेगी"],
                     id="ellipsis-ends"),
        pytest.param("हैंडपंप ठीक करा दी गई है.. नाली बनेगी", ["हैंडपंप ठीक करा दी गई है", "नाली बनेगी"],
                     id="two-dots-end"),
        pytest.param("हैंडपंप ठीक करा दी गई है...नाली बनेगी", ["हैंडपंप ठीक करा दी गई है", "नाली बनेगी"],
                     id="glued-ellipsis-ends"),
        pytest.param("हैंडपंप ठीक करा दी गई है…नाली बनेगी", ["हैंडपंप ठीक करा दी गई है", "नाली बनेगी"],
                     id="glued-ellipsis-character-ends"),
        pytest.param("हैंडपंप ठीक करा दी गई है..नाली बनेगी", ["हैंडपंप ठीक करा दी गई है", "नाली बनेगी"],
                     id="glued-two-dots-end"),
        pytest.param("हैंडपंप ठीक करा दी गई है… नाली बनेगी…", ["हैंडपंप ठीक करा दी गई है", "नाली बनेगी"],
                     id="ellipsis-character-ends"),
        pytest.param("हैंडपंप ठीक करा दी गई है (दिनांक 18.12.2026). नाली बनेगी.",
                     ["हैंडपंप ठीक करा दी गई है (दिनांक 18.12.2026)", "नाली बनेगी"], id="bracketed-date-ends"),
        pytest.param("ग्राम पंचायत द्वारा रु. 45,000 की लागत से मरम्मत करा दी गई है। अतः प्रकरण निस्तारित किया जाता है।",
                     ["ग्राम पंचायत द्वारा रु. 45,000 की लागत से मरम्मत करा दी गई है",
                      "अतः प्रकरण निस्तारित किया जाता है"], id="rupee"),
        pytest.param("मा. उच्च न्यायालय में वाद विचाराधीन है। पैमाइश बाद में होगी।",
                     ["मा. उच्च न्यायालय में वाद विचाराधीन है", "पैमाइश बाद में होगी"], id="honourable"),
        pytest.param("प्रा. वि. बेलवा में शिक्षक की तैनाती कर दी गई है।",
                     ["प्रा. वि. बेलवा में शिक्षक की तैनाती कर दी गई है"], id="primary-school"),
        pytest.param("ग्रा. पं. सचिव द्वारा नाली की सफाई करा दी गई है।",
                     ["ग्रा. पं. सचिव द्वारा नाली की सफाई करा दी गई है"], id="gram-panchayat"),
        pytest.param("उ.प्र. शासन के आदेश से कार्य हुआ. अगला वाक्य.", ["उ.प्र. शासन के आदेश से कार्य हुआ", "अगला वाक्य"],
                     id="dotted-abbreviation"),
        pytest.param("कुल शिक्षक 5. विद्यालय खुला है.", ["कुल शिक्षक 5", "विद्यालय खुला है"], id="number-ends"),
        pytest.param("दूरी १८.१२.२०२६. नाली बनेगी.", ["दूरी १८.१२.२०२६", "नाली बनेगी"], id="devanagari-date-ends"),
    ],
)
def test_report_sentences_abbreviations_and_ellipses(report, expected):
    assert report_sentences(report) == expected


@pytest.mark.parametrize("glue", ["... ", ".. ", "… ", " (दिनांक 18.12.2026). ", "...", "..", "…", "…."])
def test_ellipsis_or_bracketed_date_never_merges_two_sentences(glue):
    # With and without a space after the ellipsis ("है...नाली"): the prompt says both end a sentence.
    report = f"हैंडपंप की मरम्मत करा दी गई है{glue}नाली निर्माण हेतु बजट उपलब्ध होने पर कार्य कराया जाएगा."
    for quote in ["करा दी गई है नाली निर्माण", Q_PUMP]:  # stitched, and a pump sentence for the drain
        first = output(make(1, "Unverified", quote, text=DEMANDS[1]))
        assert run(first, first, report=report, demands=[DEMANDS[1]])[0].demands[0].evidence_status == "not_found"


@pytest.mark.parametrize("report, quote, demand", [
    ("ग्राम पंचायत द्वारा रु. 45,000 की लागत से हैंडपंप की मरम्मत करा दी गई है। अतः प्रकरण निस्तारित किया जाता है।",
     "रु. 45,000 की लागत से हैंडपंप की मरम्मत करा दी गई है", "हैंडपंप की मरम्मत कराई जाए"),
    ("प्रा. वि. बेलवा में शिक्षक की तैनाती कर दी गई है। अतः प्रकरण निस्तारित किया जाता है।",
     "प्रा. वि. बेलवा में शिक्षक की तैनाती कर दी गई है", "विद्यालय में शिक्षक की तैनाती की जाए"),
    ("ग्रा. पं. सचिव द्वारा नाली की सफाई करा दी गई है। अतः प्रकरण निस्तारित किया जाता है।",
     "ग्रा. पं. सचिव द्वारा नाली की सफाई करा दी गई है", "नाली की सफाई कराई जाए"),
])
def test_quote_across_a_common_abbreviation_is_found(report, quote, demand):
    result, provider = run(output(make(1, "Unverified", quote, text=demand)), report=report, demands=[demand])
    assert result.demands[0].evidence_status == "found" and provider.hints == [None]


# ------------------------------------------------------------------ fixes after the fourth review
# All sentences are synthetic. Each safety fix is checked on the fake-provider path (a model that
# says information / Addressed) and on the default offline path.

STATUS_Q = "सड़क की मरम्मत की स्थिति क्या है"
STATUS_INFO_Q = "आवेदन की स्थिति क्या है"


def offline_one(sentence, demand):
    report = wrap(sentence)
    return check_case("शिकायत", report, OfflineProvider(), demands=[demand]).demands[0]


def resolved(d):
    """Does the card show the demand as met before the citizen answers? Before G1 that alone closed the
    case; now only "yes" on every demand does, but a card that looks done is still the risk we test."""
    return shown_label(d.label, d.evidence_status, None) == "Addressed"


def assert_work_claim_needs_the_citizen(sentence, demand=STATUS_Q, quote=None):
    """A completed-work claim on a question: Unverified with the work texts, never resolved."""
    d = check_one(sentence, demand, quote or sentence)
    assert (d.demand_type, d.label, d.evidence_status, d.rule_note) == ("action", "Unverified", "found", UNVERIFIED_NOTE)
    assert (d.explanation_hi, d.next_step_hi) == (UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP)
    o = offline_one(sentence, demand)
    assert not resolved(o) and (o.demand_type, o.label) == ("action", "Unverified"), (o.label, o.evidence_quote)


# K1: a work participle ("मरम्मत कराकर") with a COMPLETED main verb is a claim, even an informing verb.
@pytest.mark.parametrize("sentence", [
    "सड़क की मरम्मत कराकर शिकायतकर्ता को अवगत करा दिया गया है",
    "सड़क की मरम्मत करवाकर शिकायतकर्ता को सूचित कर दिया गया है",
    "सड़क की मरम्मत कराके शिकायतकर्ता को अवगत कराया गया",
    "सड़क का निर्माण करके शिकायतकर्ता को अवगत करा दिया है",
])
def test_work_participle_with_a_completed_main_verb_is_a_claim(sentence):
    assert claims_work_done(sentence)
    assert_work_claim_needs_the_citizen(sentence)


@pytest.mark.parametrize("sentence", [
    "सड़क की मरम्मत कराकर शिकायतकर्ता को अवगत करा दिया जाएगा",   # a promise
    "सड़क की मरम्मत कराकर शिकायतकर्ता को अवगत कराया जा रहा है",   # not completed
    "सड़क की मरम्मत कराकर भुगतान किया जाएगा तथा शिकायतकर्ता को अवगत करा दिया गया है",  # other main verb
    "प्रकरण की जाँच करके शिकायतकर्ता को अवगत करा दिया गया है",     # an inspection, not work
])
def test_work_participle_without_a_completed_main_verb_is_no_claim(sentence):
    assert not claims_work_done(sentence)


# K3: other completed forms, plurals, "हो गया" after a work noun, causatives and misspellings.
@pytest.mark.parametrize("sentence", [
    "सड़क की मरम्मत करा ली गई है", "सड़क की मरम्मत करा लिया गया है", "सड़क की मरम्मत करवा ली गई है",
    "सड़क की मरम्मत कर ली गई है", "सड़कों की मरम्मत करा दी गईं", "सड़कों की मरम्मत कराई गईं",
    "सड़कों की मरम्मत करा दी गये हैं", "सड़क की मरम्मत हो गई है", "सड़क की मरम्मत हो चुकी है",
    "सड़क की मरम्मत का कार्य हो गया है", "सड़क का निर्माण हो चुका है", "सड़क की मरम्मत का कार्य पूरा हो गया है",
    "सड़क की मरम्मत का कार्य संपन्न हो गया है", "सड़क की मरम्मत संपन्न करा दी गई है",
    "सड़क पर स्ट्रीट लाइट लगा दी गई है", "सड़क पर स्ट्रीट लाइट लगवा दी गई है", "सड़क दोबारा बनवा दी गई है",
    "सड़क के किनारे पाइपलाइन बिछा दी गई है", "सड़क के किनारे पाइपलाइन बिछवा दी गई है",
    "सड़क की नाली ठीक करा दी गई है", "सड़क की मरम्मत करा दि गई है", "सड़क की मरम्मत कराइ गई है",
    # History needs a named year; with a date alone both past forms are claims, alike.
    "सड़क की मरम्मत दिनांक 12.11.2026 को कराई गई थी", "सड़क की मरम्मत दिनांक 12.11.2026 को कराया गया था",
    "सड़क की मरम्मत दिनांक 12.11.2026 को करा दी गई थी",
])
def test_more_completed_forms_are_claims(sentence):
    assert claims_work_done(sentence)
    assert_work_claim_needs_the_citizen(sentence)


@pytest.mark.parametrize("sentence", ["मार्ग का निर्माण वर्ष 2024 में कराया गया था",
                                      "मार्ग का निर्माण वर्ष 2024 में करा दिया गया था",
                                      "मार्ग का निर्माण सन 2019 में हो गया था"])
def test_history_with_a_named_year_is_no_claim_whatever_the_verb_form(sentence):
    # dev_014 #3 ("किस साल बनी?") is answered by such a sentence; the exception needs the year AND "था".
    assert not claims_work_done(sentence)
    assert claims_work_done(sentence.replace(" था", " है"))


# K9a: paper work and the inspection of the complaint are not work on the ground.
@pytest.mark.parametrize("sentence", [
    "प्रकरण की जाँच कराई गई तथा पाया गया कि आवेदन स्वीकृत है",
    "आवेदन जिला कार्यालय को अग्रसारित कर दिया गया है",
    "आवेदन पर विचार कर प्रकरण निस्तारित कर दिया गया है",
    "आवेदन की स्थिति शिकायतकर्ता को स्पष्ट कर दी गई है",
    "आवेदन शुल्क कोषागार में जमा करा दिया गया है",
    "आवेदन का सत्यापन करा दिया गया है",
])
def test_paper_work_and_inspections_are_no_claim(sentence):
    assert not claims_work_done(sentence)
    d = check_one(sentence, STATUS_INFO_Q, sentence)
    assert (d.demand_type, d.label, d.rule_note) == ("information", "Addressed", None)


def test_a_test_the_citizen_asked_for_is_still_work():
    # Only the complaint's own inspection is exempt: "पानी की जाँच" may be the asked-for work.
    assert claims_work_done("गाँव के पानी की जाँच कराई गई है")
    d = check_one("गाँव के पानी की जाँच कराई गई है", "क्या पानी की जाँच होगी", "गाँव के पानी की जाँच कराई गई है")
    assert d.label == "Unverified" and not resolved(d)


# K9b: a claim about ANOTHER demand still blocks Addressed, but keeps the type and the neutral texts.
MIXED_REPORT = ("प्रकरण की जाँच की गई। गाँव के हैंडपंप की मरम्मत करा दी गई है तथा शिकायतकर्ता का पेंशन आवेदन दिनांक "
                "03.02.2027 को स्वीकृत हो चुका है। अतः प्रकरण निस्तारित किया जाता है।")
MIXED_DEMANDS = ["गाँव के हैंडपंप की मरम्मत कराई जाए", "पेंशन आवेदन की स्थिति बताई जाए"]


@pytest.mark.parametrize("offline", [False, True])
def test_claim_about_another_demand_keeps_the_information_type_and_neutral_texts(offline):
    pension = "शिकायतकर्ता का पेंशन आवेदन दिनांक 03.02.2027 को स्वीकृत हो चुका है"
    first = output(make(1, "Unverified", "गाँव के हैंडपंप की मरम्मत करा दी गई है", text=MIXED_DEMANDS[0]),
                   make(2, "Addressed", pension, dtype="information", text=MIXED_DEMANDS[1]))
    provider = OfflineProvider() if offline else FakeProvider(first)
    d = check_case("शिकायत", MIXED_REPORT, provider, demands=MIXED_DEMANDS).demands[1]
    assert (d.demand_type, d.label, d.evidence_status) == ("information", "Unverified", "found")
    assert (d.rule_note, d.explanation_hi, d.next_step_hi) == (CONFIRM_NOTE_INFO, CONFIRM_EXPLANATION,
                                                               CONFIRM_NEXT_STEP_INFO)
    assert not resolved(d)


# K4: a chain of dotted short forms is one sentence, and a cut after a short form cannot hide a claim.
@pytest.mark.parametrize("sentence", [
    "सड़क की मरम्मत ग्रा. वि. अ. द्वारा करा दी गई है", "सड़क की मरम्मत लो. नि. वि. द्वारा करा दी गई है",
    "सड़क की मरम्मत जे. ई. द्वारा करा दी गई है", "सड़क की मरम्मत एस. डी. एम. द्वारा करा दी गई है",
    "सड़क की मरम्मत अधि. अभि. द्वारा करा दी गई है", "सड़क की मरम्मत न. पा. द्वारा करा दी गई है",
    "सड़क की मरम्मत खं. वि. अ. के निर्देश पर करा दी गई है", "सड़क की मरम्मत अधि. अभियंता द्वारा करा दी गई है",
    "सड़क की मरम्मत क. अभि. द्वारा करा दी गई है", "सड़क की मरम्मत ए. ई. द्वारा करा दी गई है",
])
def test_spaced_abbreviations_do_not_split_or_hide_a_claim(sentence):
    assert report_sentences(f"{sentence}। अतः प्रकरण निस्तारित किया जाता है।") == [sentence, "अतः प्रकरण निस्तारित किया जाता है"]
    assert_work_claim_needs_the_citizen(sentence)
    assert_work_claim_needs_the_citizen(sentence, demand="क्या सड़क की मरम्मत होगी")


def test_a_sentence_final_word_still_ends_the_sentence_before_a_dotted_form():
    assert report_sentences("सड़क की मरम्मत करा दी गई. जे. ई. द्वारा जाँच की गई.") == [
        "सड़क की मरम्मत करा दी गई", "जे. ई. द्वारा जाँच की गई"]


def test_rules_read_across_a_cut_after_an_unlisted_short_form():
    # "सहा." (सहायक) is not listed and stands alone, so the sentence is cut there. The quote check
    # stays per piece, but the claim rule reads both pieces.
    sentence = "सड़क की मरम्मत सहा. अभियंता द्वारा करा दी गई है"
    report = wrap(sentence)
    assert report_sentences(report)[1:3] == ["सड़क की मरम्मत सहा", "अभियंता द्वारा करा दी गई है"]
    assert rule_context("सड़क की मरम्मत सहा", report) == "सड़क की मरम्मत सहा. अभियंता द्वारा करा दी गई है"
    assert rule_context("प्रकरण की स्थलीय जाँच की गई", report) == "प्रकरण की स्थलीय जाँच की गई"
    d = check_one(sentence, STATUS_Q, "सड़क की मरम्मत सहा")
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found") and not resolved(d)
    assert not resolved(offline_one(sentence, STATUS_Q))


# K6: the date must belong to the quoted promise.
@pytest.mark.parametrize("join", [", ", " तथा ", "...", "…", "। "])
def test_a_date_in_another_clause_does_not_rescue_a_vague_promise(join):
    vague = "पाइपलाइन बिछाने का कार्य शीघ्र कराया जाएगा"
    sentence = f"गाँव में {vague}{join}नल कनेक्शन दिनांक 15.02.2027 तक दिए जाएंगे"
    d = check_one(sentence, PIPE_WHEN, vague)
    assert (d.label, d.evidence_status, d.rule_note) == ("Promised later", "found", PROMISED_NOTE)
    assert not resolved(d)
    if join in (", ", " तथा "):  # one sentence: quoting all of it does not help either
        assert check_one(sentence, PIPE_WHEN, sentence).label == "Promised later"
        dated = check_one(sentence, "नल कनेक्शन कब मिलेगा, यह बताया जाए", "नल कनेक्शन दिनांक 15.02.2027 तक दिए जाएंगे")
        assert (dated.label, dated.rule_note) == ("Addressed", None)  # the quoted promise has its own date


# K7: one promised-date helper; only "date + तक/को/से" in a promise counts; conditions alone are no promise.
@pytest.mark.parametrize("sentence, has_date", [
    ("आधार सुधार शिविर दिनांक 18 मार्च 2027 को लगाया जाएगा", True),
    ("नियमित जलापूर्ति 15 फरवरी, 2027 तक प्रारंभ करा दी जाएगी", True),
    ("नियमित जलापूर्ति १५ फ़रवरी २०२७ तक प्रारंभ करा दी जायेगी", True),
    ("नियमित जलापूर्ति दिनांक 15.02.2027 से प्रारंभ करा दी जाएगी", True),
    ("नई पाइपलाइन दिनांक 20.01.2027 तक बिछाई जानी है", True),
    ("शिकायत दिनांक 05.12.2026 के क्रम में नाली का निर्माण बजट उपलब्ध होने पर कराया जाएगा", False),  # a reference
    ("सड़क की मरम्मत दिनांक 12.11.2026 को करा दी गई है", False),  # no promise at all
])
def test_promised_date(sentence, has_date):
    assert bool(promised_date(sentence)) is has_date


@pytest.mark.parametrize("sentence, demand", [
    ("स्थलीय निरीक्षण करने पर पाया गया कि हैंडपंप चालू है", "क्या गाँव का हैंडपंप चालू है"),
    ("शिकायत प्राप्त होने पर जाँच की गई, आवेदन स्वीकृत है", STATUS_INFO_Q),
    ("आधार सुधार शिविर दिनांक 18 मार्च 2027 को लगाया जाएगा", "आधार शिविर कब लगेगा, यह बताया जाए"),
    ("नियमित जलापूर्ति 15 फरवरी, 2027 तक प्रारंभ करा दी जाएगी", "पानी की सप्लाई कब से शुरू होगी, यह बताया जाए"),
])
def test_correct_answers_are_not_called_vague_promises(sentence, demand):
    d = check_one(sentence, demand, sentence)
    assert (d.demand_type, d.label, d.rule_note) == ("information", "Addressed", None)


@pytest.mark.parametrize("sentence", [
    "नई पाइपलाइन शीघ्र बिछाई जावेगी", "नई पाइपलाइन शीघ्र बिछाई जायगी", "नई पाइपलाइन शीघ्र बिछाई जाऐगी",
    "नई पाइपलाइन शीघ्र बिछाई जाएगें", "नई पाइपलाइन शीघ्र बिछाई जायेंगी", "नई पाइपलाइन का कार्य शीघ्र प्रारंभ होगा",
    "नई पाइपलाइन बिछाया जाना प्रस्तावित है", "शिकायत दिनांक 10.12.2026 के क्रम में नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "नई पाइपलाइन बिछाने का कार्य कराया जाना है",
])
def test_other_spellings_of_a_vague_promise_are_promised_later(sentence):
    d = check_one(sentence, PIPE_WHEN, sentence)
    assert (d.label, d.rule_note) == ("Promised later", PROMISED_NOTE) and not resolved(d)


# K8: a work participle keeps a demand an action demand, so "बताई जाए" cannot resolve a work request.
def test_work_request_with_a_participle_is_never_resolved_as_information():
    demand = "हैंडपंप की मरम्मत कराकर की गई कार्यवाही बताई जाए"
    report = ("प्रकरण की जाँच की गई। हैंडपंप की मरम्मत हेतु जल निगम को निर्देशित किया गया है। "
              "अतः प्रकरण निस्तारित किया जाता है।")
    quote = "हैंडपंप की मरम्मत हेतु जल निगम को निर्देशित किया गया है"
    d = run(output(make(1, "Addressed", quote, dtype="information", text=demand)), report=report, demands=[demand])[0].demands[0]
    assert (d.demand_type, d.label) == ("action", "Unverified") and d.rule_note.startswith(TYPE_NOTE)
    assert not resolved(d)
    o = check_case("शिकायत", report, OfflineProvider(), demands=[demand]).demands[0]
    assert o.demand_type == "action" and not resolved(o)
    assert demand_type("हैंडपंप की मरम्मत कराकर इसकी जानकारी दी जाए") == "action"
    assert demand_type("हैंडपंप की मरम्मत की जानकारी दी जाए") == "information"  # no participle: unchanged


# K10: information demands get their own buttons and never "काम" wording.
WORK_WORDING = ("हाँ हुआ", "नहीं हुआ", "काम")


@pytest.mark.parametrize("label", ["Unverified", "Promised later"])
@pytest.mark.parametrize("work_claim", [False, True])
def test_rule_texts_for_information_demands_use_the_information_buttons(label, work_claim):
    note, explanation, next_step = rule_texts(label, "information", work_claim)
    for text in (note, explanation, next_step):
        assert not any(w in text for w in WORK_WORDING), text
    assert "'हाँ, मिली'" in next_step
    action = rule_texts(label, "action", work_claim)
    assert "'हाँ हुआ'" in action[2]  # action demands keep their own buttons


def test_rule_texts_in_check_case_for_an_information_demand_name_its_buttons():
    d = check_one("गाँव में नई पाइपलाइन शीघ्र बिछाई जाएगी", PIPE_WHEN, "गाँव में नई पाइपलाइन शीघ्र बिछाई जाएगी")
    assert d.demand_type == "information" and d.next_step_hi == PROMISED_NEXT_STEP_INFO
    assert CONFIRM_NEXT_STEP != CONFIRM_NEXT_STEP_INFO and "ऊपर दी है" not in CONFIRM_NEXT_STEP


# ------------------------------------------------------------------ fixes after the fifth review (G1-G13)
# All sentences are synthetic. G1 (case_status) is tested above with the other case_status tests.

def test_g1_a_check_result_alone_never_resolves_a_case():
    # Every demand Addressed by the check: the case stays disposed until the citizen says "हाँ" on each.
    d = check_one("विद्यालय में कुल 4 शिक्षक तैनात हैं", "विद्यालय में कितने शिक्षक हैं", "विद्यालय में कुल 4 शिक्षक तैनात हैं")
    assert d.label == "Addressed"
    shown = [shown_label(d.label, d.evidence_status, None)]
    assert case_status(True, shown, [None]) == "disposed"
    assert case_status(True, [shown_label(d.label, d.evidence_status, "yes")], ["yes"]) == "resolved"


# G2: an information answer made Unverified by a claim elsewhere in its sentence: the draft for the
# portal never says the information is missing (the quote gives it).
@pytest.mark.parametrize("offline", [False, True])
def test_g2_information_unverified_draft_never_says_the_information_is_missing(offline):
    pension = "शिकायतकर्ता का पेंशन आवेदन दिनांक 03.02.2027 को स्वीकृत हो चुका है"
    first = output(make(1, "Unverified", "गाँव के हैंडपंप की मरम्मत करा दी गई है", text=MIXED_DEMANDS[0]),
                   make(2, "Addressed", pension, dtype="information", text=MIXED_DEMANDS[1]))
    provider = OfflineProvider() if offline else FakeProvider(first)
    d = check_case("शिकायत", MIXED_REPORT, provider, demands=MIXED_DEMANDS).demands[1]
    assert (d.demand_type, d.label) == ("information", "Unverified")
    item = FeedbackItem(demand_hi=d.demand_hi, demand_type=d.demand_type, evidence_quote=d.evidence_quote,
                        final_label=shown_label(d.label, d.evidence_status, "unknown"), answer="unknown")
    draft = OfflineProvider().draft_feedback(FeedbackInput(complaint="शिकायत", report=MIXED_REPORT, items=[item]))
    assert "इस जानकारी की पुष्टि अभी नहीं हो सकी है" in draft
    assert not any(w in draft for w in ("नहीं लिखी", "नहीं दी गई", "नहीं मिली"))


# G3: only a date that the clause's own promise follows is a promised date.
@pytest.mark.parametrize("sentence", [
    "दिनांक 10.12.2026 को किए गए स्थलीय निरीक्षण में पाया गया कि नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "दिनांक 10.12.2026 को प्राप्त शिकायत के क्रम में नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "दिनांक 10.12.2026 को स्थलीय निरीक्षण कर नई पाइपलाइन बजट उपलब्ध होने पर बिछाई जाएगी",
    "शिकायत दिनांक 05.12.2026 से लंबित है, नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "दिनांक 10.12.2026 तक प्राप्त शिकायतों के क्रम में नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "दिनांक 05.12.2026 से लंबित नई पाइपलाइन का कार्य शीघ्र कराया जाएगा",
])
def test_g3_a_reference_or_past_date_is_not_a_promised_date(sentence):
    assert promised_date(sentence) is None and promise_date_kind(sentence) is None
    d = check_one(sentence, PIPE_WHEN, sentence)
    assert (d.label, d.rule_note) == ("Promised later", PROMISED_NOTE)


@pytest.mark.parametrize("sentence, kind", [
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 से प्रारंभ कराया जाएगा", "from"),
    ("हैंडपंप की मरम्मत 15 फरवरी तक करा दी जाएगी", "by"),
    ("नई पाइपलाइन फरवरी 2027 तक बिछाई जाएगी", "by"),
    ("आधार सुधार शिविर दिनांक 18 मार्च 2027 को लगाया जाएगा", "by"),
    ("पाइपलाइन बिछाने का कार्य शीघ्र कराया जाएगा", None),
    # "से पूर्व" / "से पहले" = before that date: a finish date, not a start date.
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 से पूर्व पूर्ण करा दिया जाएगा", "by"),
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 से पहले पूरा कर दिया जाएगा", "by"),
    # A promise only to START the work names no finish date, whatever the postposition.
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 तक प्रारंभ करा दिया जाएगा", "from"),
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 को शुरू किया जाएगा", "from"),
    ("दिनांक 01.04.2027 तक नाली का निर्माण कार्य प्रारंभ करा दिया जाएगा", "from"),
    # ...but starting the outcome itself (the supply) is the finish.
    ("दिनांक 01.04.2027 तक नियमित जलापूर्ति प्रारंभ करा दी जाएगी", "by"),
    # A start date and a finish date in one clause: the office is held to the finish date.
    ("नाली निर्माण दिनांक 01.04.2027 से प्रारंभ कर दिनांक 30.04.2027 तक पूर्ण कर दिया जाएगा", "by"),
])
def test_g3_promise_date_kind(sentence, kind):
    assert promise_date_kind(sentence) == kind


@pytest.mark.parametrize("sentence", [
    "दिनांक 10.12.2026 को जारी आदेश के क्रम में नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "दिनांक 10.12.2026 को आयोजित बैठक में लिए गए निर्णय के अनुसार नई पाइपलाइन बिछाई जाएगी",
    "शासनादेश दिनांक 10.12.2026 को पारित निर्णय के अनुसार नई पाइपलाइन बिछाई जाएगी",
    "दिनांक 10.12.2026 को प्रेषित पत्र के अनुपालन में नई पाइपलाइन बिछाई जाएगी",
])
def test_a_letter_order_or_meeting_date_is_not_a_promised_date(sentence):
    assert promised_date(sentence) is None and promise_date_kind(sentence) is None
    assert is_vague_future(sentence)


@pytest.mark.parametrize("sentence", ["नई पाइपलाइन 15 फरवरी तक बिछाई जाएगी", "नई पाइपलाइन फरवरी 2027 तक बिछाई जाएगी",
                                      "नई पाइपलाइन दिनांक 01.04.2027 से बिछाई जाएगी"])
def test_g3_a_day_month_a_month_year_or_a_start_date_answers_when(sentence):
    # A "से" date is a date for the label rule (it answers "कब से?"); only the draft treats it apart.
    assert not is_vague_future(sentence)
    d = check_one(sentence, PIPE_WHEN, sentence)
    assert (d.label, d.rule_note) == ("Addressed", None)


# G4a: an information answer still Addressed, while another sentence claims this very work.
K2_REPORTS = [
    "शिकायतकर्ता द्वारा सड़क की मरम्मत की स्थिति जानने हेतु आवेदन दिया गया। सड़क की मरम्मत करा दी गई है। "
    "अतः प्रकरण निस्तारित किया जाता है।",
    "सड़क की मरम्मत करा दी गई है। सड़क की मरम्मत की स्थिति संतोषजनक पाई गई। अतः प्रकरण निस्तारित किया जाता है।",
]


@pytest.mark.parametrize("report", K2_REPORTS)
@pytest.mark.parametrize("offline", [False, True])
def test_g4_a_claim_on_the_demands_own_subject_elsewhere_makes_it_work(report, offline):
    other = next(s for s in report_sentences(report) if "स्थिति" in s)  # the sentence that claims nothing
    first = output(make(1, "Addressed", other, dtype="information", text=STATUS_Q))
    provider = OfflineProvider() if offline else FakeProvider(first, first)
    d = check_case("शिकायत", report, provider, demands=[STATUS_Q]).demands[0]
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found")
    assert d.evidence_quote == "सड़क की मरम्मत करा दी गई है"  # the claim is now the quote
    assert (d.explanation_hi, d.next_step_hi) == (UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP)


@pytest.mark.parametrize("offline", [False, True])
def test_g4_a_claim_on_a_related_subject_gives_the_neutral_information_texts(offline):
    # The claim covers "सड़क" and "मरम्मत" but not "खर्च": Unverified, still an information demand.
    report = ("प्रकरण की जाँच की गई। सड़क की मरम्मत करा दी गई है। सड़क की मरम्मत पर 2 लाख रुपये व्यय हुए। "
              "अतः प्रकरण निस्तारित किया जाता है।")
    demand, quote = "सड़क की मरम्मत पर कितना खर्च हुआ", "सड़क की मरम्मत पर 2 लाख रुपये व्यय हुए"
    first = output(make(1, "Addressed", quote, dtype="information", text=demand))
    provider = OfflineProvider() if offline else FakeProvider(first, first)
    d = check_case("शिकायत", report, provider, demands=[demand]).demands[0]
    assert (d.demand_type, d.label, d.evidence_quote) == ("information", "Unverified", quote)
    assert (d.rule_note, d.explanation_hi, d.next_step_hi) == (CONFIRM_NOTE_INFO, CONFIRM_EXPLANATION,
                                                               CONFIRM_NEXT_STEP_INFO)


def test_g4_one_shared_word_is_not_enough():
    report = ("प्रकरण की जाँच की गई। गाँव में सड़क की मरम्मत करा दी गई है। पंचायत भवन की मरम्मत पर 2 लाख रुपये "
              "व्यय हुए। अतः प्रकरण निस्तारित किया जाता है।")
    demand, quote = "पंचायत भवन की मरम्मत पर कितना खर्च हुआ", "पंचायत भवन की मरम्मत पर 2 लाख रुपये व्यय हुए"
    first = output(make(1, "Addressed", quote, dtype="information", text=demand))
    d = check_case("शिकायत", report, FakeProvider(first, first), demands=[demand]).demands[0]
    assert (d.demand_type, d.label, d.rule_note) == ("information", "Addressed", None)


def test_g4b_a_models_information_unverified_on_a_work_claim_becomes_action():
    sentence = "गाँव की सड़क की मरम्मत करा दी गई है"
    d = check_one(sentence, ROAD_WHEN, sentence, label="Unverified")
    assert (d.demand_type, d.label) == ("action", "Unverified") and d.rule_note.startswith(TYPE_NOTE)
    assert "'हाँ हुआ'" in d.next_step_hi and "मिली" not in d.next_step_hi


# G5: when the code makes a demand "action", the information next step ("हाँ, मिली") is always replaced.
INFO_NEXT = "जानकारी सही और पूरी लगे तो ऐप में 'हाँ, मिली' चुनें, नहीं तो 'नहीं मिली' चुनें।"
WORK_DEMAND = "हैंडपंप की मरम्मत कराकर इसकी जानकारी दी जाए"


@pytest.mark.parametrize("label, sentence", [
    ("Deflected", "हैंडपंप के संबंध में आवश्यक कार्यवाही हेतु जल निगम को निर्देशित किया गया है"),
    ("Unverified", "शिकायतकर्ता को हैंडपंप की स्थिति से अवगत करा दिया गया है"),
    ("Promised later", "हैंडपंप की मरम्मत बजट उपलब्ध होने पर कराई जाएगी"),
    ("Promised later", "हैंडपंप की मरम्मत दिनांक 15.02.2027 तक कराई जाएगी"),
])
@pytest.mark.parametrize("found", [True, False])
def test_g5_a_type_switch_always_replaces_the_information_next_step(label, sentence, found):
    quote = sentence if found else "यह वाक्य रिपोर्ट में कहीं नहीं है"
    out = output(make(1, label, quote, dtype="information", text=WORK_DEMAND).model_copy(
        update={"next_step_hi": INFO_NEXT}))
    d = run(out, out, report=wrap(sentence), demands=[WORK_DEMAND])[0].demands[0]
    assert d.demand_type == "action" and (d.evidence_status == "found") is found
    assert "हाँ, मिली" not in d.next_step_hi and "नहीं मिली" not in d.next_step_hi


@pytest.mark.parametrize("offline", [False, True])
def test_g5_information_rule_texts_in_check_case_never_use_work_wording(offline):
    vague = "गाँव में नई पाइपलाइन शीघ्र बिछाई जाएगी"
    pension = "शिकायतकर्ता का पेंशन आवेदन दिनांक 03.02.2027 को स्वीकृत हो चुका है"
    cases = [(wrap(vague), [PIPE_WHEN], output(make(1, "Addressed", vague, dtype="information", text=PIPE_WHEN))),
             (MIXED_REPORT, MIXED_DEMANDS,  # the pension answer of the mixed report (a claim about demand 1)
              output(make(1, "Unverified", "गाँव के हैंडपंप की मरम्मत करा दी गई है", text=MIXED_DEMANDS[0]),
                     make(2, "Addressed", pension, dtype="information", text=MIXED_DEMANDS[1])))]
    for report, demands, first in cases:
        provider = OfflineProvider() if offline else FakeProvider(first, first)
        d = check_case("शिकायत", report, provider, demands=demands).demands[-1]
        assert d.demand_type == "information" and d.label != "Addressed"
        assert not any(w in d.explanation_hi + d.next_step_hi for w in WORK_WORDING), (d.explanation_hi, d.next_step_hi)


# G6: a full stop after a title that does not end a sentence is a soft cut: the rules read on.
@pytest.mark.parametrize("title", ["J.E.", "S.D.M.", "जिलाधि.", "अधिशा. अभि.", "प्रधानाध्या."])
def test_g6_a_soft_cut_after_a_title_never_hides_the_claim(title):
    sentence = f"सड़क की मरम्मत {title} द्वारा करा दी गई है"
    piece = report_sentences(wrap(sentence))[1]  # the quote checker still sees the piece before the cut
    d = check_one(sentence, STATUS_Q, piece)
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found")
    o = offline_one(sentence, STATUS_Q)
    assert o.demand_type == "action" and not resolved(o)


# G7: a sentence-final word ends the sentence even before a dotted title; the chain rule only looks back.
@pytest.mark.parametrize("report, first", [
    ("हैंडपंप की मरम्मत हो चुकी. जे. ई. द्वारा नाली की सफाई बजट उपलब्ध होने पर कराई जाएगी।", "हैंडपंप की मरम्मत हो चुकी"),
    ("नाली निर्माण कार्य शुरू नहीं हो सका. एस. डी. एम. द्वारा सड़क की मरम्मत करा दी गई है।", "नाली निर्माण कार्य शुरू नहीं हो सका"),
    ("आवेदक को सूचना दे दी जाती. लो. नि. वि. द्वारा सड़क की मरम्मत करा दी गई है।", "आवेदक को सूचना दे दी जाती"),
])
def test_g7_a_sentence_final_word_ends_the_sentence_before_a_dotted_title(report, first):
    sentences = report_sentences(report)
    assert len(sentences) == 2 and sentences[0] == first
    assert find_sentence(f"{first.split()[-2]} {first.split()[-1]} {sentences[1].split()[0]}", report) is None


# G8: more clause breaks, a cut after every future verb, and other future forms.
@pytest.mark.parametrize("join", [" व ", " - ", ": ", " साथ ही ", " जबकि ", " किंतु ", " एवम् ", " परंतु ",
                                  " लेकिन ", " "])
def test_g8_more_clause_breaks_keep_a_vague_promise_vague(join):
    vague = "पाइपलाइन बिछाने का कार्य शीघ्र कराया जाएगा"
    sentence = f"गाँव में {vague}{join}नल कनेक्शन दिनांक 15.02.2027 तक दिए जाएंगे"
    assert len(clauses(sentence)) >= 2
    d = check_one(sentence, PIPE_WHEN, vague)
    assert (d.label, d.rule_note) == ("Promised later", PROMISED_NOTE)


@pytest.mark.parametrize("sentence", ["नई पाइपलाइन बजट उपलब्ध होने पर बिछाई जा सकेगी",
                                      "विभाग शीघ्र ही नई पाइपलाइन बिछवाएगा", "नई पाइपलाइन शीघ्र बिछेगी",
                                      "नई पाइपलाइन बिछाने का कार्य पूर्ण होगा"])
def test_g8_other_future_forms_are_promises(sentence):
    assert is_future(sentence)
    d = check_one(sentence, PIPE_WHEN, sentence)
    assert (d.label, d.rule_note) == ("Promised later", PROMISED_NOTE)


def test_g8_ability_and_scheme_names_are_no_promise():
    assert not is_future("आवेदक पोर्टल पर आवेदन कर सकेगा")
    assert not is_future("मनरेगा के अंतर्गत कार्य हुआ")


# G9: more participle forms; an order to do the work is no claim; demand typing uses the same forms.
@pytest.mark.parametrize("sentence", [
    "हैंडपंप रिबोर कराकर शिकायतकर्ता को अवगत करा दिया गया है",
    "ट्रांसफार्मर बदलवाकर शिकायतकर्ता को अवगत करा दिया गया है",
    "नाली साफ कराकर शिकायतकर्ता को अवगत करा दिया गया है",
    "हैंडपंप सही कराकर शिकायतकर्ता को सूचित कर दिया गया है",
    "सड़क की मरम्मत करा कर शिकायतकर्ता को अवगत करा दिया गया है",
    "सड़क की मरम्मत कराई जाकर शिकायतकर्ता को अवगत करा दिया गया है",
    "सड़क की मरम्मत कराने के पश्चात शिकायतकर्ता को अवगत करा दिया गया है",
    "सड़क की मरम्मत कराये जाने के उपरांत शिकायतकर्ता को अवगत करा दिया गया है",
    "गली में स्ट्रीट लाइट लगवा कर शिकायतकर्ता को अवगत करा दिया गया है",
])
def test_g9_more_participle_forms_are_claims(sentence):
    assert claims_work_done(sentence)


@pytest.mark.parametrize("sentence", [
    "नाली की सफाई कराकर शिकायतकर्ता को अवगत कराने हेतु ग्राम पंचायत अधिकारी को निर्देशित किया गया है",
    "हैंडपंप की मरम्मत कराकर आख्या प्रस्तुत करने हेतु अवर अभियंता को निर्देशित किया गया है",
    "सड़क की मरम्मत कराकर आख्या देने के लिए अवर अभियंता को आदेशित किया गया है",
    "प्रकरण की जाँच कराकर शिकायतकर्ता को अवगत करा दिया गया है",
    "आवेदक को कार्यालय बुलवाकर स्थिति से अवगत करा दिया गया है",
])
def test_g9_an_order_or_paper_work_participle_is_no_claim(sentence):
    assert not claims_work_done(sentence)


@pytest.mark.parametrize("demand", [
    "हैंडपंप की मरम्मत करा कर इसकी जानकारी दी जाए", "हैंडपंप की मरम्मत करवा कर की गई कार्यवाही की जानकारी दी जाए",
    "हैंडपंप रिबोर कराकर इसकी जानकारी दी जाए", "हैंडपंप को बदलवाकर इसकी सूचना दी जाए",
    "हैंडपंप की मरम्मत कराने के बाद इसकी जानकारी दी जाए",
    "हैंडपंप की मरम्मत कराई जाए तथा इसकी सूचना दी जाए",  # a work request joined to a request for news
])
def test_g9_a_work_request_with_news_is_an_action_demand(demand):
    assert demand_type(demand) == "action"
    sentence = "हैंडपंप की मरम्मत हेतु जल निगम को निर्देशित किया गया है"
    d = check_one(sentence, demand, sentence)
    assert d.demand_type == "action" and not resolved(d)
    assert not resolved(offline_one(sentence, demand))


@pytest.mark.parametrize("demand", ["जानकारी उपलब्ध कराई जाए", "मरम्मत की स्थिति बताई जाए",
                                    "की गई कार्यवाही की जानकारी दी जाए"])
def test_g9_a_plain_request_for_news_stays_information(demand):
    assert demand_type(demand) == "information"


# G10: simple passives after a work noun, and placing / replacing only next to a physical object.
@pytest.mark.parametrize("sentence", [
    "सड़क की मरम्मत की गई है", "गली में नाली का निर्माण किया गया है", "सड़क की मरम्मत दिनांक 12.11.2026 को की गई है",
    "नाली की सफाई की गयी", "गली में स्ट्रीट लाइट लगाई गई है", "जला ट्रांसफार्मर बदला गया है",
    "रास्ते से बिजली का पोल हटाया गया है", "हैंडपंप ठीक हो गया है", "नाली साफ हो गई है",
    "गाँव की जलापूर्ति बहाल हो चुकी है",
])
def test_g10_simple_passives_and_states_are_claims(sentence):
    assert claims_work_done(sentence)


@pytest.mark.parametrize("sentence", [
    "सफाई कर्मी की ड्यूटी सोमवार को लगाई गई है", "सफाई कर्मचारी की ड्यूटी नाली पर लगाई गई है",
    "गाँव में आधार शिविर लगाया गया था", "अध्यापक की तैनाती बदली गई है",
    "सड़क की मरम्मत हेतु कार्यवाही की गई है", "नाली की सफाई की जाँच की गई है",
    "सड़क की मरम्मत नहीं की गई है",
])
def test_g10_duty_rosters_and_paper_work_are_no_claim(sentence):
    assert not claims_work_done(sentence)


def test_g10_a_duty_answer_stays_addressed():
    sentence = "सफाई कर्मी की ड्यूटी सोमवार और गुरुवार को लगाई गई है"
    d = check_one(sentence, "सफाई कर्मी की ड्यूटी किन दिनों में लगी है", sentence)
    assert (d.demand_type, d.label, d.rule_note) == ("information", "Addressed", None)


# G11: history only for a year that is already over, named right before the verb (with "था").
def test_g11_history_needs_a_past_year_right_before_the_verb():
    y = datetime.date.today().year
    assert claims_work_done(f"सड़क की मरम्मत वर्ष {y} में करा दी गई थी")  # this year's work
    assert claims_work_done(f"सड़क की मरम्मत वित्तीय वर्ष {y - 1}-{y % 100:02d} में करा दी गई थी")  # ends this year
    assert claims_work_done(f"वर्ष {y - 2} में सड़क की मरम्मत करा दी गई थी")  # the year is not before the verb
    assert not claims_work_done(f"सड़क की मरम्मत वर्ष {y - 2} में की गई थी")
    assert not claims_work_done(f"सड़क की मरम्मत वित्तीय वर्ष {y - 2}-{(y - 1) % 100:02d} में करा दी गई थी")


# G12: the complaint's own inspection with an agent or an adjective, and more paper words.
@pytest.mark.parametrize("sentence", [
    "प्रकरण की गहन जाँच कराई गई तथा पाया गया कि आवेदन स्वीकृत है",
    "प्रकरण की जाँच तहसीलदार द्वारा कराई गई, आवेदन स्वीकृत है",
    "मामले की जाँच उप जिलाधिकारी से कराई गई, आवेदन स्वीकृत है",
    "आवेदन उच्चाधिकारियों को अग्रेषित कर दिया गया है", "आवेदन पत्र स्वीकार कर लिया गया है",
    "आवेदन को पोर्टल पर अपलोड कर दिया गया है", "आवेदक का आवेदन दर्ज कर लिया गया है",
    "आवेदन पोर्टल पर पंजीकृत कर दिया गया है", "आवेदन कार्ययोजना में सम्मिलित कर लिया गया है",
    "आवेदन सूची में शामिल कर लिया गया है",
])
def test_g12_more_paper_work_and_inspections_are_no_claim(sentence):
    assert not claims_work_done(sentence)
    d = check_one(sentence, STATUS_INFO_Q, sentence)
    assert (d.demand_type, d.label, d.rule_note) == ("information", "Addressed", None)


def test_g12_a_test_by_an_officer_is_still_work():
    assert claims_work_done("पानी की जाँच तहसीलदार द्वारा कराई गई है")  # no case word: the asked-for test
