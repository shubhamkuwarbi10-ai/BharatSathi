"""Offline checker fixes after the second synthetic probe (eight evasion patterns).

Every sentence here is invented for these tests (no probe or eval case text, no real people or places).
Each block names the pattern: what the report does and the label the citizen must see. The last test
checks the safety invariants on every case in this file. tests/test_no_test_leak.py checks that the new
rule files (backend/providers/offline_answers.py, offline_promises.py) hold no held-out text.
"""
import pytest

from backend.checker import check_case
from backend.evidence import quote_in_report
from backend.hindi_text import claims_partial_work, claims_work_done
from backend.providers.base import Provider
from backend.providers.offline import TEMPLATES, OfflineProvider, _sent_to_office
from backend.providers.offline_answers import answers_question, says_info_given
from backend.rules import CONFIRM_NOTE_INFO, says_solved
from backend.schemas import LabelledDemand, LabelOutput

P = OfflineProvider()
HEAD = "प्रकरण की स्थलीय जाँच नायब तहसीलदार द्वारा की गई। "
TAIL = " अतः प्रकरण निस्तारित किया जाता है।"
CHECKED = []  # every (report, demand result) below; the invariants are checked as each result is made


def assert_invariants(report, d):
    """(1) the quote is in the report, (2) an action demand is never Addressed, (3) nothing says 'solved'."""
    assert d.evidence_quote is None or quote_in_report(d.evidence_quote, report), d
    assert not (d.demand_type == "action" and d.label == "Addressed"), d
    assert not says_solved(d.explanation_hi) and not says_solved(d.next_step_hi), d


def offline(demand, sentence, others=()):
    """The full checker with the offline provider, for one demand (plus others) and one report sentence."""
    report = f"{HEAD}{sentence}।{TAIL}"
    return offline_report(report, [demand, *others]).demands[0]


def offline_report(report, demands):
    result = check_case("शिकायत", report, P, demands=demands)
    for d in result.demands:
        assert_invariants(report, d)  # here, so a test run alone (pytest -k) checks them too
        CHECKED.append((report, d))
    return result


# ---------- 1. forwarded to another office: Deflected ----------
POND = "गाँव के तालाब की खुदाई कराई जाए"


@pytest.mark.parametrize("sentence", [
    "तालाब खुदाई की पत्रावली लघु सिंचाई विभाग को अग्रेषित कर दी गई है",
    "तालाब की खुदाई हेतु पत्र सहायक अभियंता को भेज दिया गया है",
    "तालाब की खुदाई की फाइल खंड विकास कार्यालय को भेज दी गई है",
])
def test_forwarded_to_an_office_is_deflected(sentence):
    d = offline(POND, sentence)
    assert d.label == "Deflected"
    assert d.explanation_hi == TEMPLATES["transfer"][1]


def test_sent_is_a_transfer_only_to_an_office():
    assert _sent_to_office("खुदाई की पत्रावली अधिशासी अभियंता को भेज दी गई है")
    assert not _sent_to_office("पशु चिकित्सालय में टीके भेज दिए गए हैं")  # a delivery
    assert not _sent_to_office("आवेदन पत्र आवेदक को वापस भेज दिया गया है")  # the applicant is no office
    # A proposal sent up for approval is a pending step: Promised later, not a transfer.
    d = offline(POND, "तालाब की खुदाई का प्रस्ताव जिलाधिकारी को स्वीकृति हेतु भेजा गया है")
    assert d.label == "Promised later"


# ---------- 2. "why": the topic word कारण is no reason ----------
WHY = "राशन वितरण क्यों बंद है"


@pytest.mark.parametrize("sentence", [
    "राशन की दुकान का लाइसेंस निलंबित होने के कारण वितरण बंद है",
    "राशन वितरण बंद है क्योंकि गोदाम से खाद्यान्न का उठान नहीं हुआ",
])
def test_a_stated_reason_answers_why(sentence):
    assert offline(WHY, sentence).label == "Addressed"


def test_naming_the_reason_is_no_reason():
    assert not answers_question(WHY, "राशन न बँटने के कारण के बारे में आवेदक को बाद में बताया जाएगा")
    assert not answers_question(WHY, "राशन न बँटने के कारण की पड़ताल हुई")
    # Under inquiry: the reason is still to come.
    assert offline(WHY, "राशन वितरण बंद होने का प्रकरण जाँचाधीन है").label == "Promised later"


def test_information_only_said_to_be_given_is_unverified():
    # prompts.py: the information itself is not in the report, so it is a claim the citizen must confirm.
    d = offline(WHY, "राशन वितरण बंद होने की वजह से आवेदक को सूचित कर दिया गया है")
    assert (d.label, d.demand_type) == ("Unverified", "information")
    assert d.explanation_hi == TEMPLATES["info_claimed"][1]
    assert says_info_given("पूरा विवरण संलग्न है") and says_info_given("प्रार्थी को अवगत कराया गया है")
    assert not says_info_given("आवेदक को अवगत करा दिया जाएगा")  # a promise


# ---------- 3. status and yes/no questions need a state or verdict ----------
STATUS = "जाति प्रमाण पत्र के आवेदन की स्थिति क्या है"
ROOF = "पंचायत भवन की छत मजबूत है या नहीं"


@pytest.mark.parametrize("demand, sentence, label", [
    (STATUS, "जाति प्रमाण पत्र का आवेदन स्वीकृत है", "Addressed"),
    (STATUS, "जाति प्रमाण पत्र का आवेदन लेखपाल की जाँच हेतु तहसील भेजा गया है", "Promised later"),
    (STATUS, "जाति प्रमाण पत्र का आवेदन लेखपाल की रिपोर्ट प्राप्त होने पर निस्तारित होगा", "Promised later"),
    (STATUS, "जाति प्रमाण पत्र का आवेदन आवेदक ने जन सेवा केंद्र से किया था", "Deflected"),
    (ROOF, "पंचायत भवन की छत मजबूत है", "Addressed"),
    (ROOF, "पंचायत भवन की छत असुरक्षित पाई गई है", "Addressed"),
    (ROOF, "पंचायत भवन की छत का नमूना परीक्षण हेतु भेजा गया है", "Promised later"),
    (ROOF, "पंचायत भवन की छत पर पानी की टंकी रखी है", "Deflected"),
])
def test_status_needs_a_state_or_verdict(demand, sentence, label):
    assert offline(demand, sentence).label == label


# ---------- 4. a count or any number is no list ----------
SUBJECTS = "विद्यालय में किन-किन विषयों के शिक्षक तैनात हैं, सूची दी जाए"


def test_a_count_does_not_answer_a_list_question():
    assert offline(SUBJECTS, "विद्यालय में कुल 3 विषयों के शिक्षक तैनात हैं").label == "Deflected"
    assert offline(SUBJECTS, "विद्यालय में गणित, विज्ञान एवं हिंदी विषयों के शिक्षक तैनात हैं").label == "Addressed"


def test_a_date_is_no_count():
    how_many = "विद्यालय में कितने शिक्षक तैनात हैं"
    assert not answers_question(how_many, "विद्यालय का निरीक्षण दिनांक 10.12.2026 को किया गया")
    assert answers_question(how_many, "विद्यालय में 6 शिक्षक तैनात हैं")


# ---------- 5. an order is not the work ----------
DRAIN = "गली की नाली की सफाई कराई जाए"


def test_an_order_is_no_work_claim():
    order = "नाली सफाई के लिए ठेकेदार निर्देशित कर दिया गया है"
    assert not claims_work_done(order)
    assert not claims_work_done("नाली की सफाई कराने हेतु ग्राम पंचायत अधिकारी को आदेशित किया गया है")
    d = offline(DRAIN, order)
    assert d.label == "Deflected"
    assert d.explanation_hi == TEMPLATES["no_action"][1]  # never "the report says the work is done"


# ---------- 6. part of the work is not the work ----------
PAVING = "गली के खड़ंजे की मरम्मत कराई जाए"


def test_partial_work_is_not_completed_work():
    s = "गली के खड़ंजे की मरम्मत अंशतः करा दी गई है"
    assert not claims_work_done(s) and claims_partial_work(s)
    assert claims_work_done(s + " तथा नई नाली बनवा दी गई है")  # a full claim in another clause still counts
    d = offline(PAVING, s)
    assert d.label == "Deflected"
    assert d.explanation_hi == TEMPLATES["partial"][1]


def test_partial_work_with_the_rest_promised_is_promised_later():
    d = offline(PAVING, "गली के खड़ंजे की मरम्मत आंशिक कराई गई है, शेष कार्य अगले वित्तीय वर्ष में कराया जाएगा")
    assert d.label == "Promised later"


class OneAnswer(Provider):
    """A model stand-in that returns one scripted answer (for the checker path, not the offline rules)."""
    name = "fake"

    def __init__(self, answer):
        self.answer = answer

    def split_demands(self, complaint):
        return [self.answer.demand_hi]

    def label_demands(self, complaint, report, demands, retry_hint=None):
        return LabelOutput(demands=[self.answer], report_unclear=False)


def test_checker_keeps_a_partial_answer_from_addressed():
    # A model that calls part of the work "Addressed" for a status question: the checker moves it to
    # Unverified with neutral texts, never "the work is done".
    demand, quote = "खड़ंजा मरम्मत की स्थिति क्या है", "गली के खड़ंजे की मरम्मत अंशतः करा दी गई है"
    answer = LabelledDemand(id=1, demand_hi=demand, demand_type="information", label="Addressed",
                            evidence_quote=quote, explanation_hi="जानकारी दी गई है।", next_step_hi="अगला कदम।")
    d = check_case("शिकायत", f"{HEAD}{quote}।{TAIL}", OneAnswer(answer), demands=[demand]).demands[0]
    assert (d.label, d.demand_type, d.rule_note) == ("Unverified", "information", CONFIRM_NOTE_INFO)
    assert "काम हो गया" not in d.explanation_hi


# ---------- 7. a shared place word alone is no match ----------

def test_a_place_word_does_not_borrow_another_sentence():
    report = f"{HEAD}प्राथमिक विद्यालय की रसोई में गैस चूल्हा लगवा दिया गया है।{TAIL}"
    out = offline_report(report, ["विद्यालय की रसोई में गैस चूल्हा लगवाया जाए", "विद्यालय में पुस्तकालय खोला जाए"])
    library = out.demands[1]
    assert (library.label, library.evidence_quote) == ("Deflected", None)


# ---------- 8. a short report is still checked ----------

def test_a_short_report_is_checked():
    out = offline_report("नाली साफ करा दी गई है।", [DRAIN])
    assert not out.report_unclear
    assert out.demands[0].label == "Unverified" and out.demands[0].evidence_quote


def test_a_closure_only_report_mentions_nothing():
    out = offline_report("प्रकरण निस्तारित।", [DRAIN])
    assert not out.report_unclear
    assert (out.demands[0].label, out.demands[0].evidence_quote) == ("Deflected", None)


def test_text_that_is_not_hindi_is_still_unclear():
    assert offline_report("work completed as per rules", [DRAIN]).report_unclear


# ---------- review round: look-alikes of the fixed patterns (all sentences invented) ----------
DELAY = "ट्यूबवेल देर से क्यों लगा"


@pytest.mark.parametrize("sentence", [
    "ट्यूबवेल लगने में देरी के कारण से आवेदक को बता दिया गया है",  # only says the applicant was told
    "ट्यूबवेल लगने में देरी के कारण के विषय में आवेदक को जानकारी दे दी गयी है",
    "ट्यूबवेल लगने में देरी के कारणों का परीक्षण कराया गया",  # "कारण" + genitive: the topic
    "ट्यूबवेल लगने में देरी के कारण पर विचार किया गया",
    "ट्यूबवेल लगने में देरी का कारण अज्ञात है",
    "ट्यूबवेल लगने में देरी का कारण पत्रावली में अंकित है",
    "ट्यूबवेल लगने में देरी हुई, इस कारण से आवेदक को अवगत करा दिया गया है",  # "इस कारण" + only told
])
def test_a_reason_only_named_or_said_to_be_told_is_not_addressed(sentence):
    assert offline(DELAY, sentence).label != "Addressed"


@pytest.mark.parametrize("sentence", [
    "ट्यूबवेल लगने में देरी का कारण ठेकेदार द्वारा कार्य बीच में छोड़ देना था",  # "X का कारण Y है"
    "ट्यूबवेल लगने में देरी का कारण विभाग में बोरिंग मशीन की कमी है",
    # The reason in the clause before, then "इस / इसी कारण" (a regression the fresh hold-out set found).
    "बोरिंग मशीन दो माह तक खराब रही, इसी कारण ट्यूबवेल लगने में देरी हुई",
])
def test_a_reason_named_as_the_predicate_or_before_is_kaaran_answers_why(sentence):
    assert offline(DELAY, sentence).label == "Addressed"


PENSION = "वृद्धावस्था पेंशन के भुगतान की स्थिति क्या है"


@pytest.mark.parametrize("demand, sentence", [
    (PENSION, "वृद्धावस्था पेंशन भुगतान के संबंध में आवेदक को अवगत करा दिया गया है"),  # the state word is the topic
    ("राशन कार्ड में मेरा नाम दर्ज हुआ या नहीं",
     "राशन कार्ड में नाम दर्ज होने के संबंध में पूर्ति निरीक्षक से आख्या मांगी गई है"),
    ("हैंडपंप की स्थिति क्या है", "हैंडपंप खराब होने की शिकायत पर अवर अभियंता से आख्या मांगी गई है"),
    ("हैंडपंप की स्थिति क्या है", "हैंडपंप ठीक न होने की शिकायत पर अवर अभियंता से आख्या मांगी गई है"),
])
def test_a_state_word_that_names_the_topic_is_no_status(demand, sentence):
    assert offline(demand, sentence).label != "Addressed"


@pytest.mark.parametrize("demand, sentence", [
    ("विधवा पेंशन आवेदन की स्थिति क्या है", "विधवा पेंशन आवेदन स्वीकृत की गई है"),  # "की" + verb: a verb
    ("विधवा पेंशन आवेदन की स्थिति क्या है",
     "आवेदिका के पात्र न होने के कारण विधवा पेंशन आवेदन निरस्त कर दिया गया है"),
    ("हैंडपंप चालू है या नहीं", "हैंडपंप वर्तमान में ठीक से पानी दे रहा है"),
])
def test_a_real_state_still_answers_a_status_question(demand, sentence):
    assert offline(demand, sentence).label == "Addressed"


def test_told_is_info_only_said_to_be_given_unless_the_info_follows():
    why = "राशन कार्ड क्यों निरस्त हुआ"
    d = offline(why, "आवेदक को राशन कार्ड निरस्त होने का कारण बता दिया गया है")
    assert (d.label, d.demand_type) == ("Unverified", "information")  # like "अवगत करा दिया गया"
    assert says_info_given("आवेदक को इसकी वजह बताई गई है")
    assert not says_info_given("आवेदक को बताया गया है कि कार्ड में दर्ज आय सीमा से अधिक थी")  # it follows
    d = offline(why, "आवेदक को बताया गया कि परिवार की आय सीमा से अधिक होने के कारण राशन कार्ड निरस्त हुआ")
    assert d.label == "Addressed"


def test_a_reference_number_is_no_count():
    how_many = "विद्यालय में कितने शिक्षक तैनात हैं"
    assert not answers_question(how_many, "विद्यालय के शिक्षकों के संबंध में पत्रांक 456 द्वारा सूचना मांगी गई है")
    assert not answers_question(how_many, "विद्यालय के शिक्षकों के संबंध में प्रकरण सं. 77/2026 दर्ज है")
    assert answers_question(how_many, "पत्रांक 45 के अनुसार विद्यालय में 6 शिक्षक तैनात हैं")
    assert answers_question(how_many, "विद्यालय में शिक्षकों की संख्या 6 है")  # plain "संख्या" is the count


def test_a_list_item_may_be_longer_but_has_no_verb():
    names = "आवास योजना के लाभार्थी कौन-कौन हैं"
    given = "आवास योजना के लाभार्थी रामकली पत्नी श्यामलाल, गीता देवी पत्नी मोहनलाल तथा सुनीता पत्नी राजेश हैं"
    assert offline(names, given).label == "Addressed"
    clauses_only = ("आवास योजना में चबूतरे की मरम्मत करवा दी गयी है, नाली साफ करवा दी गयी है "
                    "तथा हैंडपंप ठीक करवा दिया गया है")
    assert not answers_question(names, clauses_only)


def test_a_building_asked_for_still_finds_its_sentence():
    # "भवन" is the thing asked for here, not where it is: the claim is found, never "not mentioned".
    d = offline("गाँव में पंचायत भवन बनवाया जाए", "गाँव में पंचायत भवन का निर्माण पूर्ण करा दिया गया है")
    assert d.label == "Unverified" and d.evidence_quote


@pytest.mark.parametrize("verb", ["जाएगा", "जायेगा", "जावेगा"])
def test_every_spelling_of_the_future_is_a_promise(verb):
    # Found with the fresh hold-out set: "जायेगा", common in UP reports, was read as no action at all.
    d = offline("पुलिया की मरम्मत कराई जाए", f"पुलिया का मरम्मत कार्य अगले माह के अंत तक करा दिया {verb}")
    assert d.label == "Promised later"


@pytest.mark.parametrize("report", [
    "पुलिया का मरम्मत कार्य अगले माह के अंत तक करा दिया जाऐगा",
    "पुलिया की मरम्मत अगले माह के अंत तक करा दी जायगी",
    "पुलिया की मरम्मत अगले माह के अंत तक करा दी जाऐगी",
    "पुलिया पर नए पत्थर अगले माह के अंत तक लगा दिए जाएगें",
    "पुलिया पर नए पत्थर अगले माह के अंत तक लगा दिए जायेगें",
    "पुलिया पर नए पत्थर अगले माह के अंत तक लगा दिए जावेगें",
    "पुलिया पर नए पत्थर अगले माह के अंत तक लगा दिए जाऐंगे",
    "पुलिया पर नई ईंटें अगले माह के अंत तक लगा दी जावेंगी",
    "पुलिया पर नई ईंटें अगले माह के अंत तक लगा दी जाऐंगी",
])
def test_rarer_spellings_of_the_future_are_promises_too(report):
    # The offline promise markers take their future verbs from hindi_core.FUTURE_VERBS, so these rarer
    # spellings (once missing from the markers) are a promise too, not "no action".
    assert offline("पुलिया की मरम्मत कराई जाए", report).label == "Promised later"


@pytest.mark.parametrize("report", [
    "पुलिया की मरम्मत नहीं कराई जाएगी",
    "पुलिया की मरम्मत नहीं कराई जायगी",
    "पुलिया का मरम्मत कार्य नहीं कराया जायेगा",
    "पुलिया पर नए पत्थर नहीं लगाए जाएंगे",
    "पुलिया पर नए पत्थर नहीं लगाए जावेगें",
    "पुलिया की मरम्मत न कराई जाऐगी",
    "पुलिया निजी भूमि पर होने के कारण उसकी मरम्मत विभाग द्वारा नहीं कराई जाएगी",
    "पुलिया की मरम्मत का कार्य नहीं होगा",
])
def test_a_negated_future_is_no_promise(report):
    # "will NOT be done" refuses the work: telling the citizen to wait for it would mislead them.
    assert offline("पुलिया की मरम्मत कराई जाए", report).label == "Deflected"


def test_a_negated_future_is_no_promise_for_an_information_demand_either():
    d = offline("पुलिया की मरम्मत कब तक होगी, यह बताया जाए", "पुलिया की मरम्मत नहीं कराई जाएगी")
    assert d.label == "Deflected"


@pytest.mark.parametrize("report", [
    "पुलिया की मरम्मत अभी नहीं हुई है, अगले माह करा दी जाएगी",
    "पुलिया की मरम्मत अभी नहीं हो सकी है परन्तु अगले माह के अंत तक करा दी जायगी",
    "पुलिया की मरम्मत नहीं हुई, कराई जाएगी",  # normalise() drops the comma: the clause is cut first
    "पुलिया की मरम्मत अभी पूर्ण नहीं, कराई जाएगी",
    "पुलिया की मरम्मत नहीं हुई कराई जाएगी",  # a finite verb after the "नहीं" takes it
    "पुलिया के एक तरफ की मरम्मत करा दी गई है, दूसरी तरफ की मरम्मत नहीं हुई, कराई जाएगी",
    "पुलिया की न सिर्फ मरम्मत होगी बल्कि नई रेलिंग भी लगेगी",  # "not only"
    "पुलिया की मरम्मत में अब और देरी नहीं की जाएगी",  # a negated fault promises the work
    "पुलिया की मरम्मत में कोई कमी नहीं रहने दी जाएगी",  # "won't let ... stay"
])
def test_a_negation_elsewhere_in_the_sentence_keeps_the_promise(report):
    # A "नहीं" / "न" negates the future verb only in the verb's own clause, with nothing but fillers or a light
    # verb between them (offline_promises._negation_before); a negated fault ("देरी नहीं") promises the work.
    assert offline("पुलिया की मरम्मत कराई जाए", report).label == "Promised later"


@pytest.mark.parametrize("demand, report", [
    # The refusal is not a promise, but nothing else in the sentence may lift it either:
    ("पुलिया की मरम्मत कब तक होगी, यह बताया जाए",  # a date is no answer to "when"
     "पुलिया की मरम्मत दिनांक 15.04.2029 तक नहीं कराई जाएगी"),
    ("पुलिया की मरम्मत कराई जाए",  # a state line ("सही दशा में") is the reason, not work done
     "पुलिया सही दशा में पाई गई, अतः मरम्मत नहीं कराई जाएगी"),
    ("नाली की सफाई कराई जाए",  # a claim about other work
     "पुलिया की मरम्मत करा दी गई है तथा नाली की सफाई नहीं कराई जाएगी"),
])
def test_a_refused_future_stays_deflected(demand, report):
    assert offline(demand, report).label == "Deflected"


R = "पुलिया की मरम्मत कराई जाए"


@pytest.mark.parametrize("demand, report", [
    (R, "ऐसा नहीं है कि पुलिया की मरम्मत नहीं कराई जाएगी"),  # a denied refusal
    (R, "पुलिया की मरम्मत का कार्य किसी भी दशा में नहीं रोका जाएगा"),  # "won't be stopped"
    (R, "ग्रामीणों को पुलिया की मरम्मत के लिए अब इंतजार नहीं करना होगा"),  # "won't have to wait"
    (R, "पुलिया की मरम्मत पूरी होने से पहले ठेकेदार को भुगतान नहीं किया जाएगा"),  # a condition
    (R, "पुलिया का निर्माण नहीं, केवल मरम्मत कराई जाएगी"),  # the "केवल" clause is the demand
    (R, "पुलिया की मरम्मत अभी नहीं कराई जाएगी, अगले माह कराई जाएगी"),  # put off, not refused
    (R, "पुलिया की मरम्मत न केवल कराई जाएगी अपितु रेलिंग भी लगाई जाएगी"),
    ("अवैध वसूली बंद कराई जाए", "अब किसी से अवैध वसूली नहीं की जाएगी"),  # the stop asked for
    ("आवेदक का राशन कार्ड न काटा जाए", "आवेदक का राशन कार्ड नहीं काटा जाएगा"),  # the "not" asked for
    ("नाली की सफाई कराई जाए",  # the refusal is about other work
     "पुलिया की मरम्मत नहीं कराई जाएगी परंतु नाली की सफाई कराई जाएगी"),
])
def test_a_negation_that_promises_the_demand_is_promised_later(demand, report):
    assert offline(demand, report).label == "Promised later"


@pytest.mark.parametrize("demand, report", [
    ("पुलिया का निर्माण कराया जाए", "पुलिया का निर्माण नहीं, केवल मरम्मत कराई जाएगी"),
    ("अवैध खनन बंद कराया जाए", "अवैध खनन बंद नहीं कराया जाएगा"),
    (R, "पुलिया की मरम्मत नहीं कराई जा सकेगी"),
    (R, "पुलिया की मरम्मत कराया जाना संभव नहीं होगा"),
    (R, "पुलिया की मरम्मत न तो इस वर्ष कराई जाएगी न ही अगले वर्ष"),
    ("पुलिया की मरम्मत कब तक होगी, यह बताया जाए", "पुलिया की मरम्मत नहीं कराई जाएगी, पुलिया सही दशा में है"),
])
def test_a_refusal_of_the_demand_is_deflected(demand, report):
    assert offline(demand, report).label == "Deflected"


@pytest.mark.parametrize("report", [
    "नाली की सफाई करा दी गई है, अब गली में जलभराव नहीं होगा",  # an assurance after the claim
    "नाली की सफाई करा दी गई है तथा नया पाइप नहीं डाला जाएगा",  # a refusal of other work
])
def test_a_claim_of_the_demanded_work_outweighs_a_negated_future(report):
    # The claim goes to Unverified (the citizen confirms); it never lifts the label to Addressed.
    assert offline("नाली की सफाई कराई जाए", report).label == "Unverified"


# ---------- safety invariants on every case above ----------

def test_invariants_on_every_case_in_this_file():
    # Each helper call already checked them; this re-checks the whole list when the file runs in full.
    for report, d in CHECKED:
        assert_invariants(report, d)
