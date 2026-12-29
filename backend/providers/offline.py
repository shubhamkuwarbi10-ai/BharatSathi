"""Offline rule-based checker: no AI, no internet, no API key.

It is (a) the baseline the Claude provider must beat in the eval and (b) what runs
the demo when no key is set. Every rule is a plain Hindi keyword list below, so you
can read a wrong label, find the keyword that caused it, and change the list.
All markers match WHOLE words or phrases after backend.evidence.normalise(), so
"जाए" does not match inside "जाएगा" and "अधीन" does not match inside "विचाराधीन".
"""
import re
from typing import Optional

# Word matching (stopwords, synonyms, information words) is shared with the evidence check in
# backend/hindi_text.py, and the suffix list is in backend/hindi_core.py: edit those lists there.
# Whether a sentence GIVES the asked information (a list, a reason, a state ...) is in offline_answers.py.
from ..evidence import find_sentence
from ..hindi_text import claims_partial_work, claims_work_done, clauses, same_word
from ..hindi_text import content_words as _content_words
from ..hindi_text import demand_type  # also imported from here by tests
from ..hindi_text import has_phrase as _has
from ..hindi_text import mentions as _mentions
from ..hindi_text import normalise, promise_date_kind, report_sentences
from ..hindi_text import word_in as _word_in
from ..rules import (DEFLECTED_NEXT_STEP, UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP, WEAKEST_FIRST,
                     claim_on_subject)
from ..schemas import FeedbackInput, FeedbackItem, LabelledDemand, LabelOutput
from .base import Provider
from .offline_answers import answers_question, says_info_given

# ---------- keyword lists: edit these to change the rules ----------

# A complaint sentence with one of these is a request; the others are background.
REQUEST_MARKERS = ("जाए", "जाएं", "कराया जाए", "की जाए", "किया जाए", "दिया जाए", "दिलाई जाए",
                   "बताया जाए", "जानकारी", "चाहिए", "करें", "करवाएं", "कराएं", "दिलाएं", "बताएं",
                   "अनुरोध", "निवेदन", "मांग", "कार्रवाई हो", "कार्यवाही हो")
# Polite words that add nothing to a demand; removed from the demand phrase.
FILLER = ("कृपया", "महोदय", "महोदया", "श्रीमान", "सादर", "अनुरोध है कि", "निवेदन है कि", "प्रार्थना है कि")
# Words that join two requests in one sentence ("नाली साफ कराई जाए तथा सड़क बनवाई जाए").
CONNECTORS = ("तथा", "साथ ही", "एवं", "और")
# If the request clause contains one of these it points back ("उसे ठीक किया जाए"), so keep the whole sentence.
REFERENCE_WORDS = ("उसे", "इसे", "इन्हें", "उन्हें", "उसकी", "उसके", "उसका", "इसकी", "इसके", "इसका",
                   "उन", "इन", "वहाँ", "यहाँ", "यह", "वह", "इनकी", "उनकी")
# The report sends the demand elsewhere, says it is outside its control, or rejects it.
DEFLECT_MARKERS = ("अधीन", "क्षेत्राधिकार", "अधिकार क्षेत्र", "नियंत्रण में नहीं", "संबंधित विभाग",
                   "अन्य विभाग", "प्रेषित", "हस्तांतरित", "अग्रसारित", "अग्रेषित", "संपर्क करें", "से प्राप्त करें",
                   "प्रस्तुत करने हेतु", "वाद प्रस्तुत", "आवेदन करने हेतु", "आवेदन करें", "सलाह दी गई",
                   "पोर्टल पर उपलब्ध", "वेबसाइट पर उपलब्ध", "न्यायालय में विचाराधीन")
# "भेज दिया गया / भेजा गया" is a transfer only when an office or officer word stands just before "को"
# ("... अवर अभियंता को भेज दिया गया है"): a bare "भेज दिया" can be a real delivery ("दवाएं भेज दी गई हैं").
OFFICE_WORDS = ("कार्यालय", "विभाग", "अधिकारी", "उच्चाधिकारी", "अभियंता", "निरीक्षक", "सचिव", "प्रधान",
                "उपजिलाधिकारी", "जिलाधिकारी", "तहसीलदार", "लेखपाल", "खंड", "उपखंड", "मुख्यालय", "निदेशालय",
                "निगम", "प्राधिकरण", "शाखा", "समिति", "थाना", "थानाध्यक्ष", "आयोग", "पालिका", "परिषद", "पंचायत")
# ...but a proposal or a demand sent UP for approval or money is a pending step, not a transfer
# ("प्रस्ताव उच्चाधिकारियों को स्वीकृति हेतु भेजा गया है"). It is Promised later only when a PROMISE_MARKERS
# word names the step (प्रस्ताव, स्वीकृति, बजट); otherwise ("आगणन ... को भेजा गया") it stays Deflected, no work.
SENT_UP_WORDS = ("प्रस्ताव", "स्वीकृति", "अनुमोदन", "मांग", "आगणन", "बजट", "धनराशि")
# The request was refused or the complaint called false. For an action demand that is
# no answer (Deflected); for an information demand it can be the answer ("आवेदन निरस्त है").
REJECT_MARKERS = ("निरस्त", "अपात्र", "अस्वीकृत", "निराधार", "असत्य")
# Generic lines that name nothing ("आवश्यक कार्यवाही की गई"). "निस्तारित" is not here: a
# closure-only line is skipped (see _is_closure) and "...करा दी गई है, अतः प्रकरण निस्तारित" is a claim.
GENERIC_MARKERS = ("आवश्यक कार्यवाही", "नियमानुसार कार्यवाही", "आवश्यक निर्देश", "समुचित कार्यवाही",
                   "अन्य बिंदुओं", "शेष बिंदुओं", "अन्य बिन्दुओं", "शेष बिन्दुओं")
# Lines about "the other points"; with short generic lines, the quote for a demand the report never names.
OTHER_POINTS = ("अन्य बिंदुओं", "शेष बिंदुओं", "अन्य बिन्दुओं", "शेष बिन्दुओं", "अन्य बिंदु", "शेष बिंदु")
# Future, conditional or still-in-progress action. Bare "के उपरांत" and "सर्वे" are left out:
# "निरीक्षण के उपरांत" is the past and "सर्वे सूची" is just a list name. Reports spell the future
# "जाएगा" and "जायेगा" (also "जावेगा"): the common spellings are here; hindi_core.FUTURE_VERBS also has
# जायगी, जाऐगा, जाऐगी, जाएगें, जायेगें, which these markers do not list.
PROMISE_MARKERS = ("प्रस्तावित", "प्रस्ताव", "बजट", "धनराशि उपलब्ध", "धनराशि प्राप्त", "स्वीकृति",
                   "होने के उपरांत", "होने पर", "होते ही", "करने पर", "जाएगा", "जाएगी", "जाएंगे",
                   "जाएंगी", "जायेगा", "जायेगी", "जायेंगे", "जायेंगी", "जावेगा", "जावेगी", "जावेंगे",
                   "जायगा", "होगा", "होगी", "होंगे", "करेगा", "करेगी", "करेंगे", "जाना है",
                   "जा रहा है", "जा रही है", "जा रहे हैं", "प्रगति पर", "प्रचलित", "सर्वे के उपरांत",
                   "सर्वे के बाद", "सर्वेक्षण के उपरांत", "शीघ्र", "यथाशीघ्र", "लंबित", "प्रक्रियाधीन",
                   "विचाराधीन", "जाँचाधीन", "प्रतीक्षित", "कार्ययोजना", "चल रहा है", "चल रही है", "आगामी")
# Sent for a test: the result is still to come ("मिट्टी का नमूना परीक्षण हेतु भेजा जा चुका है"), so a promise.
_SENT_FOR_TEST = re.compile(r"(?<!\S)(?:जांच|परीक्षण|विश्लेषण) (?:हेतु|के लिए|के लिये)(?: \S+){0,5}? "
                            r"(?:भेज|भेजा|भेजी|भेजे)(?!\S)")
# The report claims the work is done (hindi_text.claims_work_done, which knows orders, informing and paper
# work are not work), or says the problem is gone now. Never Addressed: the citizen must confirm it.
# A state is read clause by clause, and not in a clause that only orders the work ("... खोलने हेतु
# निर्देशित कर दिया गया है"): an order is not the work.
STATE_DONE = ("संतुष्ट", "स्थापित", "बहाल", "सुनिश्चित", "पाया गया", "पाई गई", "पायी गयी", "पाए गए",
              "क्रियाशील", "चालू है", "चालू हैं", "उपलब्ध है", "उपलब्ध हैं", "कार्य पूर्ण है")
ORDER_MARKERS = ("निर्देशित", "आदेशित", "निर्देश दिए", "निर्देश दिये", "निर्देश दिया", "निर्देश दे दिए")
# Only part of the work is said to be done: "नाली की सफाई अंशतः कर दी गई" (also hindi_text.claims_partial_work).
PARTIAL_MARKERS = ("आंशिक", "अंशतः", "अंशत")
# Vague words: an information demand answered only with these is not answered.
VAGUE_MARKERS = ("नियमानुसार", "यथासमय", "आवश्यकतानुसार", "समयानुसार")
# Institution and place words say where, not what: a demand the report never names must not borrow another
# demand's sentence through one of them alone ("विद्यालय की रसोई ..." for "विद्यालय में पुस्तकालय खोला जाए").
# "भवन" (building) is not here: it is often the thing asked for ("पंचायत भवन बनवाया जाए"). A demand whose
# content words are all place words is about that place, so the rule is skipped for it (_best_sentences).
PLACE_WORDS = ("विद्यालय", "चिकित्सालय", "पंचायत", "कार्यालय", "केंद्र", "केन्द्र", "परिसर", "प्राथमिक",
               "माध्यमिक", "उच्च", "सरकारी", "सामुदायिक", "सार्वजनिक", "ब्लॉक", "तहसील", "थाना", "जनपद", "जिला",
               "नगर")

# First sentence of most reports ("... द्वारा प्रकरण की जाँच की गई"): who inspected, never evidence.
HEADER_ENDINGS = ("द्वारा की गई", "द्वारा कराई गई", "द्वारा किया गया", "निरीक्षण किया गया",
                  "जाँच की गई", "जाँच कराई गई")

# ---------- explanation templates, one per reason ----------

_ASK_AGAIN = DEFLECTED_NEXT_STEP
# reason -> (label, explanation_hi, next_step_hi)
TEMPLATES = {
    "answered": ("Addressed", "रिपोर्ट में आपकी माँगी गई जानकारी दी गई है।",
                 "रिपोर्ट में लिखी जानकारी ऊपर दी है (सुनें बटन से सुन सकते हैं)। सही लगे तो 'हाँ हुआ' चुनें, "
                 "गलत या अधूरी लगे तो 'नहीं हुआ' चुनें।"),
    "done_claim": ("Unverified", UNVERIFIED_EXPLANATION, UNVERIFIED_NEXT_STEP),
    "later": ("Promised later", "रिपोर्ट कहती है कि यह काम आगे होगा, अभी हुआ नहीं है।",
              "रिपोर्ट में लिखी तारीख या शर्त ऊपर दी है, उसे याद रखें। उसके बाद भी काम न हो तो फ़ीडबैक में लिखें।"),
    # Neutral wording: say what the report says, without blaming the office.
    "transfer": ("Deflected", "रिपोर्ट के अनुसार यह माँग किसी दूसरे दफ़्तर या विभाग से जुड़ी है। यहाँ कोई काम नहीं बताया गया।",
                 _ASK_AGAIN),
    "rejected": ("Deflected", "रिपोर्ट के अनुसार आपकी माँग नामंज़ूर कर दी गई है या शिकायत को गलत बताया गया है।",
                 "अगर आप इससे सहमत नहीं हैं तो 'नहीं हुआ' चुनें और फ़ीडबैक में सही बात लिखें।"),
    "generic": ("Deflected", "रिपोर्ट में इस माँग का नाम नहीं है, बस 'आवश्यक कार्यवाही' जैसी आम बात लिखी है।", _ASK_AGAIN),
    "no_action": ("Deflected", "रिपोर्ट इस बारे में बात करती है, पर कोई काम होने की बात नहीं कहती।", _ASK_AGAIN),
    # Part done, the rest not even promised: the weakest part decides (docs/DECISIONS.md).
    "partial": ("Deflected", "रिपोर्ट के अनुसार काम का केवल कुछ हिस्सा हुआ है, पूरा काम होने की बात नहीं कही गई।",
                _ASK_AGAIN),
    "info_missing": ("Deflected", "आपने जो जानकारी माँगी थी, वह रिपोर्ट में साफ़ नहीं दी गई है।",
                     "फ़ीडबैक में यही जानकारी दोबारा साफ़ शब्दों में माँगें।"),
    # Information demands only: the report says the information was given, but does not give it here.
    "info_claimed": ("Unverified", "रिपोर्ट कहती है कि आपको यह जानकारी दे दी गई है, पर वह जानकारी रिपोर्ट में नहीं लिखी है।",
                     "जानकारी सच में मिल गई हो तो 'हाँ, मिली' चुनें, नहीं तो 'नहीं मिली' चुनें।"),
    "not_mentioned": ("Deflected", "रिपोर्ट में इस माँग का कोई ज़िक्र नहीं है।",
                      "फ़ीडबैक में यह माँग दोबारा लिखें ताकि इस पर जवाब मिले।"),
    "unclear": ("Deflected", "रिपोर्ट का पाठ साफ़ नहीं पढ़ा जा सका, इसलिए जाँच नहीं हो सकी।",
                "रिपोर्ट का पूरा पाठ दोबारा पेस्ट करें।"),
}
# An information demand has the buttons 'हाँ, मिली' / 'नहीं मिली' / 'पता नहीं' and never gets "काम"
# wording, so its texts differ where the ones above talk about work: reason -> (explanation, next step).
# ("done_claim" has none: a work claim makes the demand an action demand, see label_demands.)
_ASK_AGAIN_INFO = "जानकारी फिर भी मिल गई हो तो 'हाँ, मिली' चुनें। नहीं तो फ़ीडबैक में यह जानकारी दोबारा माँगें।"
INFO_TEXTS = {
    "answered": (TEMPLATES["answered"][1],
                 "रिपोर्ट में लिखी जानकारी ऊपर दी है (सुनें बटन से सुन सकते हैं)। सही लगे तो 'हाँ, मिली' चुनें, "
                 "गलत या अधूरी लगे तो 'नहीं मिली' चुनें।"),
    "later": ("रिपोर्ट कहती है कि यह बात आगे होगी, अभी हुई नहीं है।",
              "रिपोर्ट में लिखी तारीख या शर्त ऊपर दी है। पक्की जानकारी मिल गई हो तो 'हाँ, मिली' चुनें, नहीं तो फ़ीडबैक में पूछें।"),
    "transfer": ("रिपोर्ट के अनुसार यह माँग किसी दूसरे दफ़्तर या विभाग से जुड़ी है। यहाँ माँगी गई जानकारी नहीं दी गई।",
                 _ASK_AGAIN_INFO),
    "rejected": (TEMPLATES["rejected"][1],
                 "अगर आप इससे सहमत नहीं हैं तो 'नहीं मिली' चुनें और फ़ीडबैक में सही बात लिखें।"),
    "generic": (TEMPLATES["generic"][1], _ASK_AGAIN_INFO),
    "no_action": ("रिपोर्ट इस बारे में बात करती है, पर माँगी गई जानकारी नहीं देती।", _ASK_AGAIN_INFO),
    "partial": ("रिपोर्ट के अनुसार यह बात अभी केवल कुछ हद तक पूरी हुई है।", _ASK_AGAIN_INFO),
}

# ---------- small text helpers ----------

# Sentence ends: danda, ? ! and newlines, and a full stop that is not inside a number like 18.12.2026.
_SENTENCE_END = re.compile(r"[\u0964\u0965?!\n]+|\.(?!\d)|(?<!\d)\.")
_CONNECTOR_RE = re.compile(r"\s+(" + "|".join(CONNECTORS) + r")\s+")
# Clause breaks inside one report sentence: commas and "तथा / और / एवं".
_CLAUSE_SPLIT = re.compile(r",|\s(?:तथा|और|एवं)\s")


def _sentences(text: str, end=_SENTENCE_END) -> list[str]:
    return [s.strip(" \t,;:") for s in end.split(text or "") if s.strip(" \t,;:")]


# Inside one report sentence the offline rules also cut at line breaks (a list printed line by line).
# Full stops were already handled by report_sentences, which knows abbreviations ("ग्रा. पं."), so a
# quote is not cut in the middle of "सड़क की मरम्मत ग्रा. पं. द्वारा ...".
_LINE_BREAK = re.compile(r"\n+")


# ---------- splitting the complaint ----------

def _is_request(text: str) -> bool:
    return _has(text, REQUEST_MARKERS)


def _split_on_connectors(sentence: str) -> list[str]:
    """Cut at "तथा / और / ..." only when the text on both sides is a request."""
    parts = _CONNECTOR_RE.split(sentence)  # [text, connector, text, connector, text ...]
    chunks, current = [], parts[0]
    for i in range(1, len(parts), 2):
        rest = " ".join(parts[i + 1:])
        if _is_request(current) and _is_request(rest):
            chunks.append(current)
            current = parts[i + 1]
        else:
            current = f"{current} {parts[i]} {parts[i + 1]}"
    return chunks + [current]


def _short_phrase(chunk: str) -> str:
    """Keep only the request clause when it makes sense on its own."""
    clauses = [c.strip() for c in chunk.split(",") if c.strip()]
    request = next((c for c in reversed(clauses) if _is_request(c)), chunk)
    if len(request.split()) >= 4 and not _has(request, REFERENCE_WORDS):
        chunk = request
    for word in FILLER:
        chunk = re.sub(rf"(?<![\u0900-\u097F]){re.escape(word)}(?![\u0900-\u097F])", " ", chunk)
    chunk = re.sub(r"^\s*(साथ ही|तथा|और|एवं|इसके अलावा)\s+", "", chunk)
    return " ".join(chunk.split()).strip(" ,;:")


# ---------- labelling one demand ----------

def _sent_to_office(sentence: str) -> bool:
    """"... कार्यालय / अभियंता को भेज दिया गया है" (see OFFICE_WORDS), and nothing is sent up for approval."""
    if _has(sentence, SENT_UP_WORDS):
        return False
    text = normalise(sentence)
    offices = [normalise(w) for w in OFFICE_WORDS]
    for match in re.finditer(r"(?<!\S)(?:भेज (?:दिया|दी|दिए|दिये)|भेजा|भेजी|भेजे)(?= (?:गया|गई|गयी|गए|गये|है|हैं|जा)(?!\S))",
                             text):
        before = text[:match.start()].split()[-7:]
        if "को" in before:  # the office words stand in the 3 words before the last "को"
            k = len(before) - 1 - before[::-1].index("को")
            if any(same_word(w, o) for w in before[max(0, k - 3):k] for o in offices):
                return True
    return False


def _is_transfer(sentence: str) -> bool:
    return _has(sentence, DEFLECT_MARKERS) or _sent_to_office(sentence)


def _is_promise(sentence: str) -> bool:
    return _has(sentence, PROMISE_MARKERS) or bool(_SENT_FOR_TEST.search(normalise(sentence)))


def _is_partial(sentence: str) -> bool:
    return claims_partial_work(sentence) or (_has(sentence, PARTIAL_MARKERS) and _says_done(sentence))


def _says_done(sentence: str) -> bool:
    """A completed-work claim, or a clause saying the problem is gone now (STATE_DONE) that orders nothing."""
    return claims_work_done(sentence) or any(
        _has(c, STATE_DONE) and not _has(c, ORDER_MARKERS) for c in clauses(sentence))


def _classify(demand: str, dtype: str, sentence: str) -> str:
    """Return a reason key from TEMPLATES. The order makes the weakest outcome win."""
    if _is_transfer(sentence):
        return "transfer"
    if dtype == "action" and _has(sentence, REJECT_MARKERS):
        return "rejected"
    if _has(sentence, GENERIC_MARKERS):
        return "generic"
    promised = _is_promise(sentence)
    if dtype == "information":
        if promised:  # a vague future line ("तिथि नियमानुसार निर्धारित की जाएगी") does not give the information
            return "info_missing" if _has(sentence, VAGUE_MARKERS) else "later"
        if claims_work_done(sentence):  # a work claim answers a question about work only if the citizen agrees
            return "done_claim"
        if answers_question(demand, sentence):  # part done ("आंशिक"): the checker keeps it from Addressed
            return "answered"
        return "info_claimed" if says_info_given(sentence) else "info_missing"
    if promised:
        return "later"
    if _is_partial(sentence):  # part done and the rest not even promised: the weakest part decides
        return "partial"
    return "done_claim" if _says_done(sentence) else "no_action"


def _has_any_marker(sentence: str) -> bool:
    """Does the sentence say anything about action (a transfer, refusal, promise, claim ...)?"""
    return (_is_transfer(sentence) or _has(sentence, REJECT_MARKERS) or _has(sentence, GENERIC_MARKERS)
            or _is_promise(sentence) or _says_done(sentence) or _is_partial(sentence))


def _relevant_part(sentence: str, demand: str, other_demands: list[str]) -> str:
    """Drop the clauses of a long sentence that are only about another demand.

    "हैंडपंप ठीक करा दिया गया है तथा नाली का कार्य प्रस्तावित है" must not make the
    hand pump "Promised later". Clauses about no demand ("शेष भाग में कार्य प्रगति पर है")
    are kept, so partial work still gets the weakest label.
    """
    clauses = [c for c in _CLAUSE_SPLIT.split(sentence) if c.strip()]
    keep = [c for c in clauses if _mentions(demand, c) or not any(_mentions(o, c) for o in other_demands)]
    return ", ".join(keep) if keep else sentence


def _best_sentences(demand: str, dtype: str, sentences: list[str]) -> list[str]:
    """Report sentences that share the most content words with the demand.

    A word found in many sentences counts less (1 / number of sentences it is in).
    For an action demand, a sentence that says something about action wins a tie.
    """
    sent_words = [_content_words(s) for s in sentences]
    demand_words = _content_words(demand)
    hits = [set() for _ in sentences]
    for i, word in enumerate(demand_words):
        for j, words in enumerate(sent_words):
            if _word_in(word, words):
                hits[j].add(i)
    # A place or institution word alone (PLACE_WORDS) is no match: it says where, not what.
    places = [normalise(w) for w in PLACE_WORDS]
    place_ids = {i for i, word in enumerate(demand_words) if _word_in(word, places)}
    if len(place_ids) == len(demand_words):  # "सामुदायिक केंद्र": the place is the subject
        place_ids = set()
    # A whole complaint sentence used as a demand (6+ content words) carries background words,
    # so one shared word ("सड़क") is often by chance; ask for two. Short phrases need one.
    min_hits = 2 if len(demand_words) >= 6 else 1
    hits = [h if len(h) >= min_hits and h - place_ids else set() for h in hits]
    df = {i: sum(i in h for h in hits) for i in set().union(*hits)} if hits else {}
    keys = [(round(sum(1 / df[i] for i in h), 3), dtype == "action" and _has_any_marker(s))
            for h, s in zip(hits, sentences)]
    if not keys or max(keys)[0] == 0:
        return []
    return [s for s, k in zip(sentences, keys) if k == max(keys)]


def _is_header(sentence: str) -> bool:
    text = normalise(sentence)
    return ("जांच" in text or "निरीक्षण" in text) and any(text.endswith(normalise(e)) for e in HEADER_ENDINGS)


def _is_generic_line(sentence: str) -> bool:
    """A line that names no demand: "अन्य बिंदुओं पर ..." or a short "आवश्यक कार्यवाही की गई"."""
    if _has(sentence, OTHER_POINTS):
        return True
    return _has(sentence, GENERIC_MARKERS) and len(_content_words(sentence)) <= 4


def _is_closure(sentence: str) -> bool:
    """"अतः प्रकरण निस्तारित किया जाता है": closes the case, says nothing about any demand."""
    words = _content_words(sentence)
    return "निस्तारित" in words and len(words) <= 2


def _report_unclear(report: str) -> bool:
    """Unreadable only when it is not Devanagari text. No length limit: a short report ("नाली साफ कर दी गई
    है। निस्तारित।") is still checked, and a closure-only one gives "not mentioned" for every demand."""
    letters = [c for c in report if c.isalpha()]
    devanagari = [c for c in letters if "\u0900" <= c <= "\u097f"]
    return len(devanagari) < 0.5 * max(len(letters), 1)


def _make(i: int, demand: str, dtype: str, reason: str, quote: Optional[str]) -> LabelledDemand:
    label, explanation, next_step = TEMPLATES[reason]
    if dtype == "information":
        explanation, next_step = INFO_TEXTS.get(reason, (explanation, next_step))
    return LabelledDemand(id=i, demand_hi=demand, demand_type=dtype, label=label, evidence_quote=quote,
                          explanation_hi=explanation, next_step_hi=next_step)


# ---------- feedback ----------

# Without a verified quote the draft never says what the report claims about a demand
# (the citizen pastes it on the official portal): it only says there is no clear answer.
NO_CLEAR_ANSWER = "रिपोर्ट में इस माँग पर साफ़ जवाब नहीं मिला"
# Addressed without the citizen's "हाँ" (पता नहीं, or no answer): only the report says it was done,
# so the draft quotes the report and claims nothing itself (the same gate as rules.case_status).
UNCONFIRMED = "इसकी पुष्टि अभी मेरी ओर से नहीं हो सकी है।"


def _quote(item: FeedbackItem) -> str:
    return (item.evidence_quote or "").strip().rstrip("।").strip()


def _line_label(item: FeedbackItem) -> str:
    """The label the draft line is written for."""
    label = item.final_label
    if not _quote(item) and (label in ("Unverified", "Promised later")
                             or (label == "Addressed" and item.answer != "yes")):
        return "Evidence not found"  # these need a verified quote (or the citizen's own "हाँ")
    return label


def _is_open(item: FeedbackItem) -> bool:
    """Reopen every demand that is not done. An unconfirmed Addressed one is neither reopened nor
    thanked for: the citizen does not know yet."""
    return _line_label(item) != "Addressed"


def _feedback_line(item: FeedbackItem) -> str:
    quote = _quote(item)
    said = f"रिपोर्ट में लिखा है कि '{quote}'"
    info = item.demand_type == "information"  # a question, not a work request
    label = _line_label(item)
    if label == "Addressed" and item.answer != "yes":
        line = f"{said}। {UNCONFIRMED}"
    elif label == "Addressed":
        # The citizen's "हाँ हुआ" is the evidence here, not the report (which may never mention the
        # demand), so the line says nothing about what the report contains.
        line = "माँगी गई जानकारी मिल गई है।" if info else "यह काम हो गया है।"
    elif label == "Disputed":  # the citizen said "नहीं हुआ"
        if quote:
            line = f"{said}, परंतु " + ("यह जानकारी सही या पूरी नहीं है।" if info else "यह काम अभी तक नहीं हुआ है।")
        else:
            line = f"{NO_CLEAR_ANSWER}, और " + ("माँगी गई जानकारी नहीं मिली है।" if info else "यह काम अभी तक नहीं हुआ है।")
    elif label == "Unverified":
        # An information answer can be Unverified while its quote GIVES the information (a work claim
        # elsewhere in the sentence moved it), so the line never says the information is missing.
        line = (f"{said}। इस जानकारी की पुष्टि अभी नहीं हो सकी है, इसलिए पूरी और पक्की जानकारी लिखकर दी जाए।" if info
                else f"{said}, परंतु इसकी पुष्टि अभी नहीं हो सकी है। मौके पर इसकी जाँच कराई जाए।")
    elif label == "Promised later":
        # The same per-clause date reading as the future rule (hindi_text.promise_date_kind).
        kind = None if info else promise_date_kind(quote)
        if info:  # never claim the information is missing: the quote may already hold the asked date
            line = f"{said}। इस पर पूरी और पक्की जानकारी दी जाए।"
        elif kind == "by":  # the promise names the date it will be done by: hold the office to it
            line = f"{said}, यानी यह काम अभी बाकी है। इसे बताई गई तारीख तक पूरा कराया जाए।"
        elif kind == "from":  # only a start date ("दिनांक ... से"): it says nothing about finishing
            line = (f"{said}, यानी यह काम अभी बाकी है। इसे बताई गई तारीख से शुरू कराया जाए और पूरा होने की "
                    "पक्की तारीख बताई जाए।")
        else:
            line = f"{said}, यानी यह काम अभी बाकी है। काम पूरा होने की पक्की तारीख बताई जाए और उसी समय में काम पूरा कराया जाए।"
    elif label == "Evidence not found":  # the code could not verify what the report says
        line = f"{NO_CLEAR_ANSWER}। " + ("माँगी गई जानकारी साफ़ लिखकर दी जाए।" if info
                                         else "इस पर साफ़ जवाब दिया जाए और कार्यवाही की जाए।")
    elif quote:  # Deflected with a quote
        # Not "केवल" and not "जानकारी नहीं दी गई": another report sentence may say more about it.
        line = f"{said}, लेकिन इस माँग पर साफ़ जवाब नहीं मिला। " + (
            "माँगी गई जानकारी साफ़ लिखकर दी जाए।" if info else "इस पर ठोस कार्यवाही की जाए।")
    else:  # Deflected, not mentioned
        line = "रिपोर्ट में इस माँग का कोई उल्लेख नहीं है। " + (
            "माँगी गई जानकारी दी जाए।" if info else "इस पर कार्यवाही की जाए।")
    if item.note.strip():
        line += f" वास्तविक स्थिति: {item.note.strip()}"
    return line


# ---------- the provider ----------

class OfflineProvider(Provider):
    name = "offline"
    supports_ocr = False  # extract_text() from the base class raises ProviderError

    def split_demands(self, complaint: str) -> list[str]:
        demands = []
        for sentence in _sentences(complaint):
            for chunk in _split_on_connectors(sentence):
                phrase = _short_phrase(chunk)
                if _is_request(chunk) and phrase and phrase not in demands:
                    demands.append(phrase)
        # Nothing looks like a request: give the whole complaint as one demand.
        return demands or ([complaint.strip()] if complaint.strip() else [])

    def label_demands(
        self, complaint: str, report: str, demands: list[str], retry_hint: Optional[str] = None
    ) -> LabelOutput:
        # retry_hint is ignored: the rules are deterministic, so a retry gives the same answer.
        if _report_unclear(report or ""):
            out = [_make(i, d, demand_type(d), "unclear", None) for i, d in enumerate(demands, 1)]
            return LabelOutput(demands=out, report_unclear=True)

        # Split inside the evidence check's own sentences, so a quote never spans two of them
        # (e.g. a one-line report typed with "|" for the danda).
        sentences = [p for s in report_sentences(report) for p in _sentences(s, _LINE_BREAK) if len(p.split()) >= 2]
        candidates = [s for s in sentences if not _is_header(s) and not _is_closure(s)]
        generic_line = next((s for s in candidates if _is_generic_line(s)), None)

        out = []
        for i, demand in enumerate(demands, 1):
            dtype = demand_type(demand)
            best = _best_sentences(demand, dtype, candidates)
            if not best:
                # Not named anywhere: quote a generic line if the report has one, else no quote.
                reason = "generic" if generic_line else "not_mentioned"
                out.append(_make(i, demand, dtype, reason, generic_line))
                continue
            # Several equally related sentences: the weakest label wins (so a work claim beats a
            # mere mention of the demand, whatever their order in the report).
            others = demands[: i - 1] + demands[i:]
            options = [(_classify(demand, dtype, _relevant_part(s, demand, others)), s) for s in best]
            if dtype == "information":
                # A sentence that only names the topic of a question says nothing about it, so it does not
                # outvote one that does (a claim, a promise, an answer) as "the weakest part".
                options = [o for o in options if o[0] != "info_missing"] or options
            reason, quote = min(options, key=lambda o: WEAKEST_FIRST.index(TEMPLATES[o[0]][0]))
            if reason == "info_missing":
                # Nothing near the question answers it, but another clause may claim this very work
                # ("सड़क की मरम्मत करा दी गई है" for "मरम्मत की स्थिति क्या है"): that claim is the answer.
                # As in the checker, the claim becomes the quote only if it lies inside one report sentence
                # (a claim across a cut after "J.E." keeps the first piece as the quote).
                hit = claim_on_subject(report, demand, others)
                if hit and hit[1]:
                    reason, quote = "done_claim", hit[0] if find_sentence(hit[0], report) else quote
            if reason == "done_claim":  # answered with work done: now a work demand, as in the checker
                dtype = "action"
            out.append(_make(i, demand, dtype, reason, quote))
        return LabelOutput(demands=out, report_unclear=False)

    def draft_feedback(self, data: FeedbackInput) -> str:
        lines = ["महोदय/महोदया,", "मेरी शिकायत पर मिली निस्तारण आख्या के बारे में मेरा फ़ीडबैक इस प्रकार है:"]
        open_items = []
        for n, item in enumerate(data.items, 1):
            lines.append(f"{n}. {item.demand_hi}: {_feedback_line(item)}")
            if _is_open(item):
                open_items.append((n, item))
        if open_items:
            asks = []
            if any(i.demand_type != "information" for _, i in open_items):
                asks.append("अधूरे काम पूरे कराए जाएं")
            if any(i.demand_type == "information" for _, i in open_items):
                asks.append("माँगी गई जानकारी दी जाए")
            points = ", ".join(str(n) for n, _ in open_items)
            lines.append(f"अनुरोध है कि बिंदु {points} पर शिकायत दोबारा खोली जाए, {' और '.join(asks)}।")
        elif data.items and all(i.answer == "yes" for i in data.items):
            # Thanks only when the citizen confirmed every demand (never for nothing).
            lines.append("सभी बिंदुओं पर कार्यवाही के लिए आभार।")
        lines.append("धन्यवाद।")
        return "\n".join(lines)
