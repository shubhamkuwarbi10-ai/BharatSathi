"""Tests for the offline rule-based provider (no AI, no network, no API key).

Every complaint and report here is synthetic. The last tests run the full checker
on every dev case. They never read data/cases/test (the held-out set).
"""
import json
import re
from pathlib import Path

import pytest

from backend.checker import UNCLEAR_HI, UNCLEAR_NEXT_HI, check_case
from backend.evidence import quote_in_report
from backend.providers.base import ProviderError
from backend.providers.offline import TEMPLATES, OfflineProvider, _make, demand_type
from backend.rules import case_status, shown_label
from backend.schemas import FeedbackInput, FeedbackItem

ROOT = Path(__file__).resolve().parent.parent
DEV_CASES = sorted((ROOT / "data" / "cases" / "dev").glob("*.json"))
P = OfflineProvider()

# One synthetic report: a header, one sentence per demand, a generic line, a closure line.
REPORT = (
    "प्रकरण की जाँच अवर अभियंता द्वारा की गई। "
    "ग्राम के हैंडपंप की मरम्मत दिनांक 10.12.2026 को करा दी गई है। "
    "पक्की नाली का निर्माण प्रस्तावित है, बजट प्राप्त होने पर कार्य कराया जाएगा। "
    "पुलिया का निर्माण ग्रामीण अभियंत्रण विभाग के क्षेत्राधिकार में आता है, अतः प्रकरण संबंधित विभाग को प्रेषित कर दिया गया है। "
    "विद्यालय में कुल 4 शिक्षक तैनात हैं। "
    "शिकायत के अन्य बिंदुओं पर नियमानुसार आवश्यक कार्यवाही कर दी गई है। "
    "अतः प्रकरण निस्तारित किया जाता है।"
)


def label_one(report: str, demand: str, others=()):
    out = P.label_demands("शिकायत", report, [demand, *others])
    return out.demands[0]


# ---------- basics ----------

def test_name_and_no_ocr():
    assert P.name == "offline"
    assert P.supports_ocr is False
    with pytest.raises(ProviderError):
        P.extract_text(b"not an image", "image/png")


# ---------- split_demands ----------

def test_split_keeps_requests_and_drops_background():
    complaint = (
        "महोदय, हमारे गाँव में बहुत परेशानी है। कृपया हैंडपंप की मरम्मत तुरंत कराई जाए। "
        "गाँव की नाली साफ कराई जाए तथा सड़क पर पड़ा मलबा हटवाया जाए। "
        "विद्यालय में कितने शिक्षक हैं, यह भी बताया जाए।"
    )
    demands = P.split_demands(complaint)
    assert len(demands) == 4
    assert demands[0] == "हैंडपंप की मरम्मत तुरंत कराई जाए"  # filler "कृपया" trimmed
    assert "नाली" in demands[1] and "मलबा" not in demands[1]  # split at "तथा"
    assert "मलबा" in demands[2]
    assert "शिक्षक" in demands[3]  # "यह भी बताया जाए" alone would mean nothing
    assert not any("परेशानी" in d or "कृपया" in d for d in demands)


def test_split_does_not_cut_one_request_at_a_connector():
    assert P.split_demands("बुखार और खाँसी की दवा उपलब्ध कराई जाए।") == ["बुखार और खाँसी की दवा उपलब्ध कराई जाए"]


def test_split_keeps_dates_whole():
    demands = P.split_demands("दिनांक 05.11.2026 को दिया गया आवेदन स्वीकार किया जाए।")
    assert demands == ["दिनांक 05.11.2026 को दिया गया आवेदन स्वीकार किया जाए"]


def test_split_falls_back_to_whole_complaint():
    complaint = "हमारे गाँव का हैंडपंप दो महीने से खराब है।"
    assert P.split_demands(complaint) == [complaint]
    assert P.split_demands("   ") == []


# ---------- demand type ----------

@pytest.mark.parametrize("demand, expected", [
    ("हैंडपंप की मरम्मत", "action"),
    ("नाली की सफाई", "action"),
    ("एम्बुलेंस का समय पर आना", "action"),  # "समय पर" means on time, not "tell me the time"
    ("विद्यालय में कितने शिक्षक तैनात हैं", "information"),
    ("पेंशन रुकने का कारण", "information"),
    ("आवेदन की स्थिति बताई जाए", "information"),
    ("उपकेंद्र खुलने का समय", "information"),
    ("मजरा योजना में शामिल है या नहीं", "information"),
])
def test_demand_type(demand, expected):
    assert demand_type(demand) == expected


# ---------- label paths ----------

def test_each_label_path_and_quotes_are_in_report():
    demands = ["हैंडपंप की मरम्मत", "पक्की नाली का निर्माण", "टूटी पुलिया का निर्माण",
               "विद्यालय में कितने शिक्षक तैनात हैं", "कोटेदार द्वारा कम राशन देने की शिकायत"]
    out = P.label_demands("शिकायत", REPORT, demands)
    got = [(d.label, d.demand_type) for d in out.demands]
    assert got == [("Unverified", "action"), ("Promised later", "action"), ("Deflected", "action"),
                   ("Addressed", "information"), ("Deflected", "action")]
    assert "हैंडपंप" in out.demands[0].evidence_quote
    assert "प्रेषित" in out.demands[2].evidence_quote
    # Neutral wording for a transfer: what the report says, without blaming the office.
    assert "से जुड़ी है" in out.demands[2].explanation_hi and "डाल रही" not in out.demands[2].explanation_hi
    # The ration demand is never named, so the generic "other points" line is the evidence.
    assert "अन्य बिंदुओं" in out.demands[4].evidence_quote
    for d in out.demands:
        assert quote_in_report(d.evidence_quote, REPORT)
        assert not d.evidence_quote.endswith("।")
    assert out.report_unclear is False


def test_not_mentioned_gives_null_quote():
    report = ("प्रकरण की जाँच की गई। ग्राम के हैंडपंप की मरम्मत दिनांक 10.12.2026 को करा दी गई है। "
              "अतः प्रकरण निस्तारित किया जाता है।")
    result = check_case("शिकायत", report, P, demands=["हैंडपंप की मरम्मत", "बिजली के ढीले तार कसवाना"])
    wires = result.demands[1]
    assert wires.label == "Deflected"
    assert wires.evidence_quote is None
    assert wires.evidence_status == "not_required"
    assert "ज़िक्र नहीं" in wires.explanation_hi


def test_short_generic_line_is_the_quote_for_an_unnamed_demand():
    report = ("प्रकरण की जाँच की गई। ग्राम के हैंडपंप की मरम्मत दिनांक 10.12.2026 को करा दी गई है। "
              "शिकायत पर आवश्यक कार्यवाही कर दी गई है।")
    d = label_one(report, "बिजली के ढीले तार कसवाना")
    assert d.label == "Deflected"
    assert d.evidence_quote == "शिकायत पर आवश्यक कार्यवाही कर दी गई है"


def test_information_without_the_fact_is_deflected():
    report = ("प्रकरण की जाँच की गई। मार्ग की मरम्मत हेतु नियमानुसार धनराशि स्वीकृत है। "
              "अतः प्रकरण निस्तारित किया जाता है।")
    d = label_one(report, "सड़क मरम्मत के लिए कितनी धनराशि मंजूर हुई")
    assert (d.demand_type, d.label) == ("information", "Deflected")  # no amount is given


def test_information_with_the_fact_is_addressed():
    report = ("प्रकरण की जाँच की गई। मार्ग की मरम्मत हेतु 12 लाख रुपये की धनराशि स्वीकृत है। "
              "अतः प्रकरण निस्तारित किया जाता है।")
    assert label_one(report, "सड़क मरम्मत के लिए कितनी धनराशि मंजूर हुई").label == "Addressed"


def test_partial_work_weakest_wins():
    report = ("नगर पालिका द्वारा स्थलीय निरीक्षण किया गया। गली की 10 में से 6 स्ट्रीट लाइटें ठीक करा दी गई हैं "
              "तथा शेष लाइटों हेतु सामग्री क्रय की प्रक्रिया प्रगति पर है।")
    assert label_one(report, "गली की स्ट्रीट लाइटें ठीक कराना").label == "Promised later"


def test_one_sentence_about_two_demands_keeps_them_apart():
    report = "हैंडपंप की मरम्मत करा दी गई है और नाली का कार्य प्रस्तावित है जिसे बजट मिलने पर कराया जाएगा"
    out = P.label_demands("शिकायत", report, ["हैंडपंप की मरम्मत", "नाली की सफाई"])
    assert [d.label for d in out.demands] == ["Unverified", "Promised later"]


def test_closure_words_in_a_claim_sentence_do_not_hide_the_claim():
    report = ("प्रकरण की जाँच की गई। विद्यालय के पास लगे हैंडपंप की मरम्मत करा दी गई है, "
              "अतः प्रकरण निस्तारित किया जाता है।")
    assert label_one(report, "हैंडपंप की मरम्मत").label == "Unverified"


def test_in_progress_and_survey_list_wording():
    report = ("प्रकरण की जाँच की गई। लाभार्थी का नाम सर्वे सूची में क्रमांक 142 पर अंकित है। "
              "खड़ंजा मरम्मत का कार्य ग्राम पंचायत निधि से कराया जाना है।")
    out = P.label_demands("शिकायत", report, ["सूची में नाम का क्रमांक", "टूटे खड़ंजे की मरम्मत"])
    assert [d.label for d in out.demands] == ["Addressed", "Promised later"]


def test_rejection_and_gayi_spelling():
    report = ("जाँच में आवेदक अपात्र पाया गया, अतः पेंशन का आवेदन निरस्त कर दिया गया है। "
              "मोहल्ले की नाली की सफाई दिनांक 13.11.2026 को करा दी गयी है।")  # an invented date
    out = P.label_demands("शिकायत", report, ["वृद्धावस्था पेंशन चालू की जाए", "नाली की सफाई"])
    assert [d.label for d in out.demands] == ["Deflected", "Unverified"]
    assert "नामंज़ूर" in out.demands[0].explanation_hi


def test_report_unclear():
    out = P.label_demands("शिकायत", "ok done", ["हैंडपंप की मरम्मत", "नाली की सफाई"])
    assert out.report_unclear is True
    assert [d.id for d in out.demands] == [1, 2]
    assert all(d.label == "Deflected" and d.evidence_quote is None for d in out.demands)


def test_ids_texts_and_retry_hint():
    demands = ["हैंडपंप की मरम्मत", "पक्की नाली का निर्माण", "विद्यालय में कितने शिक्षक तैनात हैं"]
    first = P.label_demands("शिकायत", REPORT, demands)
    again = P.label_demands("शिकायत", REPORT, demands, retry_hint="id 2: quote not in report")
    assert [d.id for d in first.demands] == [1, 2, 3]
    assert [d.demand_hi for d in first.demands] == demands
    assert first == again  # deterministic rules: the retry hint changes nothing


def test_explanations_are_short_simple_hindi():
    out = P.label_demands("शिकायत", REPORT, ["हैंडपंप की मरम्मत", "पक्की नाली का निर्माण", "टूटी पुलिया",
                                             "विद्यालय में कितने शिक्षक तैनात हैं", "बिजली के तार"])
    for d in out.demands:
        for text in (d.explanation_hi, d.next_step_hi):
            assert re.search(r"[\u0900-\u097f]", text)
            assert 1 <= text.count("।") <= 2  # one or two sentences


# ---------- feedback ----------

def test_feedback_contains_each_demand():
    items = [
        FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label="Disputed",
                     evidence_quote="हैंडपंप की मरम्मत करा दी गई है।", answer="no", note="हैंडपंप अब भी खराब है"),
        FeedbackItem(demand_hi="पक्की नाली का निर्माण", final_label="Promised later",
                     evidence_quote="बजट प्राप्त होने पर कार्य कराया जाएगा"),
        FeedbackItem(demand_hi="बिजली के ढीले तार", final_label="Deflected"),
        FeedbackItem(demand_hi="पुलिया का निर्माण", final_label="Deflected", evidence_quote="संबंधित विभाग को प्रेषित"),
        FeedbackItem(demand_hi="गली की सफाई", final_label="Unverified", evidence_quote="सफाई करा दी गई है", answer="unknown"),
        FeedbackItem(demand_hi="शिक्षकों की संख्या", final_label="Addressed", evidence_quote="कुल 4 शिक्षक", answer="yes"),
    ]
    draft = P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=items))
    for item in items:
        assert item.demand_hi in draft
    assert "रिपोर्ट में लिखा है कि 'हैंडपंप की मरम्मत करा दी गई है', परंतु यह काम अभी तक नहीं हुआ है।" in draft
    assert "हैंडपंप अब भी खराब है" in draft
    assert "बिंदु 1, 2, 3, 4, 5" in draft  # the reopen request lists every unresolved demand
    assert draft.strip().endswith("धन्यवाद।")


def test_feedback_when_everything_is_resolved():
    items = [FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label="Addressed", answer="yes")]
    draft = P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=items))
    assert "हैंडपंप की मरम्मत" in draft and "दोबारा खोली" not in draft
    assert draft.strip().endswith("धन्यवाद।")


def test_disputed_without_a_verified_quote_never_says_the_report_claimed_it():
    # not_found + "no" is Disputed, but the report may never have claimed the work: the draft
    # (pasted on the official portal) must not put words in the report's mouth.
    items = [FeedbackItem(demand_hi="नई नाली बनवाई जाए", final_label="Disputed", answer="no")]
    draft = P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=items))
    assert "रिपोर्ट के अनुसार" not in draft and "हो गया है" not in draft
    assert "रिपोर्ट में इस माँग पर साफ़ जवाब नहीं मिला, और यह काम अभी तक नहीं हुआ है।" in draft


@pytest.mark.parametrize("label", ["Unverified", "Promised later"])
def test_labels_that_need_a_quote_fall_back_to_no_clear_answer(label):
    items = [FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label=label)]
    draft = P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=items))
    assert "रिपोर्ट में लिखा है" not in draft and "साफ़ जवाब नहीं मिला" in draft


def test_information_demands_get_information_wording():
    items = [
        FeedbackItem(demand_hi="पेंशन रुकने का कारण बताया जाए", demand_type="information", final_label="Disputed",
                     evidence_quote="पेंशन सत्यापन लंबित होने के कारण रुकी है", answer="no"),
        FeedbackItem(demand_hi="लाभार्थियों की सूची दी जाए", demand_type="information", final_label="Deflected"),
    ]
    draft = P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=items))
    assert "काम" not in draft  # no "the work was not done" for a question
    assert "परंतु यह जानकारी सही या पूरी नहीं है।" in draft
    assert "माँगी गई जानकारी दी जाए" in draft


def test_feedback_with_no_items_thanks_nobody():
    draft = P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=[]))
    assert "आभार" not in draft


def _draft(*items):
    return P.draft_feedback(FeedbackInput(complaint="शिकायत", report=REPORT, items=list(items)))


@pytest.mark.parametrize("quote", [None, "शिकायत के अन्य बिंदुओं पर नियमानुसार आवश्यक कार्यवाही कर दी गई है"])
def test_information_yes_never_says_what_the_report_contains(quote):
    # "हाँ हुआ" on an information demand the report deflected (or never mentioned): the citizen's
    # answer is the evidence, so the draft must not claim the REPORT gave the information.
    item = FeedbackItem(demand_hi="लाभार्थियों की सूची दी जाए", demand_type="information",
                        final_label="Addressed", evidence_quote=quote, answer="yes")
    draft = _draft(item)
    assert "रिपोर्ट में" not in draft
    assert "लाभार्थियों की सूची दी जाए: माँगी गई जानकारी मिल गई है।" in draft


def test_information_promised_later_does_not_say_the_information_is_missing():
    quote = "गाँव में नई पाइपलाइन दिनांक 20.01.2027 तक बिछा दी जाएगी"
    item = FeedbackItem(demand_hi="नई पाइपलाइन कब बिछेगी", demand_type="information",
                        final_label="Promised later", evidence_quote=quote)
    draft = _draft(item)
    assert f"रिपोर्ट में लिखा है कि '{quote}'। इस पर पूरी और पक्की जानकारी दी जाए।" in draft
    assert "नहीं दी गई" not in draft and "काम" not in draft


def test_promise_with_a_date_asks_to_keep_that_date():
    quote = "गाँव के हैंडपंप की मरम्मत दिनांक 15.02.2027 तक करा दी जाएगी"
    draft = _draft(FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label="Promised later", evidence_quote=quote))
    assert f"रिपोर्ट में लिखा है कि '{quote}', यानी यह काम अभी बाकी है। इसे बताई गई तारीख तक पूरा कराया जाए।" in draft
    assert "पक्की तारीख बताई जाए" not in draft  # the report already gave one


def test_promise_without_a_date_asks_for_a_firm_date():
    quote = "बजट प्राप्त होने पर कार्य कराया जाएगा"
    draft = _draft(FeedbackItem(demand_hi="पक्की नाली का निर्माण", final_label="Promised later", evidence_quote=quote))
    assert "यानी यह काम अभी बाकी है। काम पूरा होने की पक्की तारीख बताई जाए" in draft


def test_report_typed_with_pipes_for_the_danda():
    # Some people type "|" for "।": every quote must stay inside one "|" sentence.
    report = ("प्रकरण की जाँच अवर अभियंता द्वारा की गई | ग्राम के हैंडपंप की मरम्मत दिनांक 10.12.2026 को करा दी गई है | "
              "पक्की नाली का निर्माण बजट प्राप्त होने पर कराया जाएगा | अतः प्रकरण निस्तारित किया जाता है |")
    result = check_case("शिकायत", report, P, demands=["हैंडपंप की मरम्मत", "पक्की नाली का निर्माण"])
    assert [(d.label, d.evidence_status) for d in result.demands] == [("Unverified", "found"), ("Promised later", "found")]
    assert result.retried is False
    for d in result.demands:
        assert "|" not in d.evidence_quote and quote_in_report(d.evidence_quote, report)
    assert "नाली" not in result.demands[0].evidence_quote and "हैंडपंप" not in result.demands[1].evidence_quote


def test_status_answer_that_also_informs_the_complainant_stays_addressed():
    # "अवगत करा दिया गया" (the complainant was told) is not work done; the status is the answer.
    report = ("प्रकरण की जाँच की गई। शिकायतकर्ता को अवगत करा दिया गया है कि उनका पेंशन आवेदन दिनांक 11.01.2027 "
              "को स्वीकृत हो चुका है। अतः प्रकरण निस्तारित किया जाता है।")
    d = check_case("शिकायत", report, P, demands=["पेंशन आवेदन की स्थिति क्या है"]).demands[0]
    assert (d.demand_type, d.label, d.evidence_status, d.rule_note) == ("information", "Addressed", "found", None)


@pytest.mark.parametrize("verb", ["कराई गई है", "करवाई गई है", "कर दी गई है"])
def test_offline_work_claim_on_a_when_question_is_not_resolved(verb):
    report = f"प्रकरण की स्थलीय जाँच की गई। सड़क की मरम्मत दिनांक 12.11.2026 को {verb}। अतः प्रकरण निस्तारित किया जाता है।"
    d = check_case("शिकायत", report, P, demands=["बताया जाए कि सड़क की मरम्मत कब होगी"]).demands[0]
    assert (d.demand_type, d.label, d.evidence_status) == ("action", "Unverified", "found")


CLAIM = "सड़क की मरम्मत करा दी गई है"


@pytest.mark.parametrize("demand", ["सड़क की मरम्मत की स्थिति क्या है", "क्या सड़क की मरम्मत होगी"])
@pytest.mark.parametrize("mention", ["शिकायतकर्ता द्वारा ग्राम की सड़क की मरम्मत कराने हेतु शिकायत की गई है",
                                     "सड़क की मरम्मत हेतु शिकायतकर्ता का आवेदन प्राप्त हुआ"])
@pytest.mark.parametrize("claim_first", [False, True])
def test_a_claim_sentence_wins_over_a_mere_mention_in_either_order(demand, mention, claim_first):
    # Two sentences tie for an information demand: the claim (Unverified) must win, never the mention.
    first, second = (CLAIM, mention) if claim_first else (mention, CLAIM)
    report = f"{first}। स्थलीय जाँच की गई। {second}। अतः प्रकरण निस्तारित किया जाता है।"
    d = check_case("शिकायत", report, P, demands=[demand]).demands[0]
    assert (d.demand_type, d.label, d.evidence_quote) == ("action", "Unverified", CLAIM)
    assert shown_label(d.label, d.evidence_status, None) != "Addressed"  # the card does not look done
    assert case_status(True, [shown_label(d.label, d.evidence_status, None)], [None]) == "disposed"


def test_offline_quote_is_not_cut_at_an_abbreviation():
    report = "प्रकरण की जाँच की गई। सड़क की मरम्मत ग्रा. पं. द्वारा करा दी गई है। अतः प्रकरण निस्तारित किया जाता है।"
    d = check_case("शिकायत", report, P, demands=["सड़क की मरम्मत कराई जाए"]).demands[0]
    assert (d.label, d.evidence_quote) == ("Unverified", "सड़क की मरम्मत ग्रा. पं. द्वारा करा दी गई है")


def test_reference_date_is_not_the_promised_date_in_feedback():
    # "शिकायत दिनांक ... के क्रम में" is the complaint's date, not a deadline: ask for a firm date.
    report = ("शिकायत दिनांक 05.12.2026 के क्रम में अवगत कराना है कि गली में पक्की नाली का निर्माण बजट उपलब्ध होने पर "
              "कराया जाएगा।")
    d = check_case("शिकायत", report, P, demands=["गली में पक्की नाली बनवाई जाए"]).demands[0]
    assert d.label == "Promised later"
    draft = _draft(FeedbackItem(demand_hi=d.demand_hi, demand_type=d.demand_type, final_label=d.label,
                                evidence_quote=d.evidence_quote))
    assert "काम पूरा होने की पक्की तारीख बताई जाए" in draft and "बताई गई तारीख तक" not in draft


@pytest.mark.parametrize("when", ["15 फरवरी 2027 तक", "15 फ़रवरी, 2027 तक", "१५ फरवरी २०२७ तक"])
def test_promise_with_a_date_in_words_asks_to_keep_that_date(when):
    quote = f"गाँव के हैंडपंप की मरम्मत {when} करा दी जाएगी"
    draft = _draft(FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label="Promised later", evidence_quote=quote))
    assert "इसे बताई गई तारीख तक पूरा कराया जाए।" in draft and "पक्की तारीख बताई जाए" not in draft


def test_information_unverified_with_a_quote_does_not_say_the_information_is_missing():
    # G2: the quote gives the status; only its confirmation is missing.
    quote = "शिकायतकर्ता का पेंशन आवेदन दिनांक 03.02.2027 को स्वीकृत हो चुका है"
    item = FeedbackItem(demand_hi="पेंशन आवेदन की स्थिति बताई जाए", demand_type="information",
                        final_label="Unverified", evidence_quote=quote, answer="unknown")
    draft = _draft(item)
    assert f"रिपोर्ट में लिखा है कि '{quote}'। इस जानकारी की पुष्टि अभी नहीं हो सकी है" in draft
    assert not any(w in draft for w in ("नहीं लिखी", "नहीं दी गई", "नहीं मिली", "काम"))


def test_a_start_date_asks_to_start_then_and_to_name_the_finish_date():
    # G3: "दिनांक ... से" says when the work starts, nothing about when it ends.
    quote = "नाली निर्माण का कार्य दिनांक 01.04.2027 से प्रारंभ कराया जाएगा"
    draft = _draft(FeedbackItem(demand_hi="पक्की नाली का निर्माण", final_label="Promised later", evidence_quote=quote))
    assert "इसे बताई गई तारीख से शुरू कराया जाए और पूरा होने की पक्की तारीख बताई जाए।" in draft
    assert "बताई गई तारीख तक" not in draft


@pytest.mark.parametrize("sentence", [
    "दिनांक 10.12.2026 को प्राप्त शिकायत के क्रम में नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "शिकायत दिनांक 05.12.2026 से लंबित है, नई पाइपलाइन शीघ्र बिछाई जाएगी",
    "दिनांक 10.12.2026 को किए गए स्थलीय निरीक्षण में पाया गया कि नई पाइपलाइन शीघ्र बिछाई जाएगी",
])
def test_a_reference_date_never_becomes_the_deadline_in_the_draft(sentence):
    # G3: the label and the draft read the same per-clause date.
    report = f"प्रकरण की जाँच की गई। {sentence}। अतः प्रकरण निस्तारित किया जाता है।"
    d = check_case("शिकायत", report, P, demands=["नई पाइपलाइन बिछाई जाए"]).demands[0]
    assert d.label == "Promised later"
    draft = _draft(FeedbackItem(demand_hi=d.demand_hi, demand_type=d.demand_type, final_label=d.label,
                                evidence_quote=d.evidence_quote))
    assert "काम पूरा होने की पक्की तारीख बताई जाए" in draft and "बताई गई तारीख" not in draft


# ---------- information demands: their own buttons, never "काम" ----------
WORK_WORDING = ("हाँ हुआ", "नहीं हुआ", "काम")


@pytest.mark.parametrize("reason", sorted(set(TEMPLATES) - {"done_claim"}))  # a claim makes it an action demand
def test_information_templates_have_no_work_wording(reason):
    d = _make(1, "आवेदन की स्थिति क्या है", "information", reason, None)
    for text in (d.explanation_hi, d.next_step_hi):
        assert not any(w in text for w in WORK_WORDING), (reason, text)
        assert 1 <= text.count("।") <= 2
    assert "'हाँ हुआ'" not in d.next_step_hi and "'नहीं हुआ'" not in d.next_step_hi
    for text in (UNCLEAR_HI, UNCLEAR_NEXT_HI):  # the checker's unreadable-report texts
        assert not any(w in text for w in WORK_WORDING)


def test_transfer_of_an_information_demand_asks_for_the_information_again():
    report = ("प्रकरण की जाँच की गई। पेयजल की जाँच रिपोर्ट की जानकारी जल निगम कार्यालय से प्राप्त करें। "
              "अतः प्रकरण निस्तारित किया जाता है।")
    d = check_case("शिकायत", report, P, demands=["पानी की जाँच रिपोर्ट की जानकारी दी जाए"]).demands[0]
    assert (d.demand_type, d.label) == ("information", "Deflected")
    assert "'हाँ, मिली'" in d.next_step_hi and not any(w in d.explanation_hi + d.next_step_hi for w in WORK_WORDING)


# ---------- every dev case through the real checker ----------

def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


@pytest.mark.parametrize("path", DEV_CASES, ids=[p.stem for p in DEV_CASES])
def test_dev_case_runs_and_quotes_are_found(path):
    case = _load(path)
    gold = [g["demand_hi"] for g in case["gold_demands"]]
    result = check_case(case["complaint"], case["report"], P, demands=gold)
    assert [d.demand_hi for d in result.demands] == gold
    assert result.provider == "offline"
    for d in result.demands:
        if d.evidence_quote is not None:
            assert quote_in_report(d.evidence_quote, case["report"]), d.evidence_quote
        assert d.evidence_status != "not_found"
    # Full mode: the provider also splits the complaint.
    assert check_case(case["complaint"], case["report"], P).demands


@pytest.mark.parametrize("path", DEV_CASES, ids=[p.stem for p in DEV_CASES])
def test_dev_information_demands_never_get_work_wording(path):
    case = _load(path)
    for demands in ([g["demand_hi"] for g in case["gold_demands"]], None):  # gold mode and full mode
        for d in check_case(case["complaint"], case["report"], P, demands=demands).demands:
            if d.demand_type == "information":
                for text in (d.explanation_hi, d.next_step_hi):
                    assert not any(w in text for w in WORK_WORDING), (d.demand_hi, text)


# The portal text says a demand is done, and thanks the office, only on the citizen's own "हाँ"
# (the same gate as rules.case_status): the report alone is never enough.
DONE_QUOTE = "गाँव के हैंडपंप की मरम्मत करा दी गई है"


@pytest.mark.parametrize("answer", [None, "unknown"])
@pytest.mark.parametrize("dtype", ["action", "information"])
def test_addressed_without_yes_is_neither_called_done_nor_thanked(answer, dtype):
    item = FeedbackItem(demand_hi="हैंडपंप की मरम्मत", demand_type=dtype, final_label="Addressed",
                        evidence_quote=DONE_QUOTE, answer=answer)
    draft = _draft(item)
    assert f"रिपोर्ट में लिखा है कि '{DONE_QUOTE}'। इसकी पुष्टि अभी मेरी ओर से नहीं हो सकी है।" in draft
    assert not any(w in draft for w in ("यह काम हो गया है", "मिल गई है", "आभार", "दोबारा खोली"))


def test_addressed_without_yes_and_without_a_quote_asks_for_a_clear_answer():
    item = FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label="Addressed", answer="unknown")
    draft = _draft(item)
    assert "रिपोर्ट में इस माँग पर साफ़ जवाब नहीं मिला।" in draft and "बिंदु 1 पर शिकायत दोबारा खोली जाए" in draft
    assert "हो गया" not in draft and "आभार" not in draft


def test_thanks_only_when_every_demand_is_confirmed():
    yes = FeedbackItem(demand_hi="हैंडपंप की मरम्मत", final_label="Addressed", evidence_quote=DONE_QUOTE, answer="yes")
    unsure = FeedbackItem(demand_hi="नाली की सफ़ाई", final_label="Addressed", evidence_quote=DONE_QUOTE, answer="unknown")
    assert "सभी बिंदुओं पर कार्यवाही के लिए आभार।" in _draft(yes)
    mixed = _draft(yes, unsure)
    assert "1. हैंडपंप की मरम्मत: यह काम हो गया है।" in mixed
    assert "आभार" not in mixed and "दोबारा खोली" not in mixed


@pytest.mark.parametrize("dtype", ["action", "information"])
def test_deflected_line_never_says_only_or_not_given(dtype):
    # Another report sentence may say more about the demand: no "केवल", no "जानकारी नहीं दी गई".
    quote = "प्रकरण संबंधित विभाग को प्रेषित कर दिया गया है"
    draft = _draft(FeedbackItem(demand_hi="हैंडपंप की मरम्मत", demand_type=dtype, final_label="Deflected",
                                evidence_quote=quote))
    assert f"रिपोर्ट में लिखा है कि '{quote}', लेकिन इस माँग पर साफ़ जवाब नहीं मिला।" in draft
    assert "केवल" not in draft and "नहीं दी गई" not in draft and "नहीं बताई गई" not in draft


@pytest.mark.parametrize("quote, wanted", [
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 से पूर्व पूर्ण करा दिया जाएगा", "इसे बताई गई तारीख तक पूरा कराया जाए।"),
    ("नाली निर्माण का कार्य दिनांक 01.04.2027 तक प्रारंभ करा दिया जाएगा", "पूरा होने की पक्की तारीख बताई जाए।"),
    ("दिनांक 10.12.2026 को जारी आदेश के क्रम में नाली का निर्माण कराया जाएगा", "काम पूरा होने की पक्की तारीख बताई जाए"),
])
def test_feedback_reads_deadlines_start_dates_and_order_dates(quote, wanted):
    draft = _draft(FeedbackItem(demand_hi="पक्की नाली का निर्माण", final_label="Promised later", evidence_quote=quote))
    assert wanted in draft
