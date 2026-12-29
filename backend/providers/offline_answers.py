"""Offline rules for information demands: does the report sentence GIVE what was asked?

offline.py picks the report sentence about the demand; this file decides whether that sentence holds
the asked fact: a list, a number, a stated reason, a time, or (for a status or yes/no question) a state
or verdict. Naming the demand's topic is never enough: "कारण के बारे में ... बताया जाएगा", a count when a
list was asked (docs/DECISIONS.md), or any other fact about the same thing.
Every word list is matched as whole words after normalise(), like the lists in offline.py.
"""
import re

from ..hindi_text import alternatives, clauses, content_words, has_phrase, normalise, same_word

# What kind of fact the demand asks for. answers_question checks them in this order.
# "किन-किन" / "कौन-कौन" ask for a list too (normalise() turns the hyphen into a space). A list word
# followed by में / से / पर is a place, not the thing asked for ("सूची में नाम का क्रमांक").
LIST_QUESTION = ("सूची", "विवरण", "ब्योरा", "किन किन", "कौन कौन", "नाम सहित", "नामवार")
_LIST_NOUNS = {normalise(w) for w in ("सूची", "विवरण", "ब्योरा")}
_PLACE_AFTER = {"में", "से", "पर"}
NUMBER_QUESTION = ("कितना", "कितनी", "कितने", "संख्या")
REASON_QUESTION = ("क्यों", "कारण", "वजह")
TIME_QUESTION = ("कब", "तारीख", "तिथि", "समय", "साल", "वर्ष", "दिनों", "महीने")
TIME_ANSWER = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "बृहस्पतिवार", "शुक्रवार", "शनिवार", "रविवार",
               "जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर",
               "नवंबर", "दिसंबर", "प्रतिदिन", "बजे")

# ---------- a list ----------
# At least three items: two separators (comma, तथा, एवं, और, व), one of them a comma, with an item between
# them that is a short phrase with no verb ("सोमवार, बुधवार एवं शुक्रवार", "गीता पत्नी मोहन, ..."); or two
# numbered items; or "निम्नवत" (the list follows). A single count ("कुल 27 परिवार") or clauses joined by
# commas and "तथा" ("... करा दी गई है, ... की गई है तथा ...") are no list: the verb shows a clause.
LIST_FOLLOWS = ("निम्नवत", "निम्नानुसार", "निम्नलिखित")
_SEPARATOR = re.compile(r",|(?<=\s)(?:तथा|एवं|और|व)(?=\s)")
_NUMBERED = re.compile(r"(?:^|\s)\(?\d{1,2}[.)]\s")
_VERB_WORDS = set(normalise("है हैं था थी थे गया गई गयी गए गये हुआ हुई हुए होगा होगी होंगे जाएगा जाएगी "
                            "जाएंगे जाएंगी जायेगा जायेगी जायेंगे जायेंगी चुका चुकी चुके रहा रही रहे").split())


def _is_item(text: str) -> bool:
    words = normalise(text).split()
    return 1 <= len(words) <= 6 and not _VERB_WORDS & set(words)


def _gives_list(sentence: str) -> bool:
    if has_phrase(sentence, LIST_FOLLOWS) or len(_NUMBERED.findall(sentence)) >= 2:
        return True
    seps = list(_SEPARATOR.finditer(sentence))
    return any("," in (a.group(), b.group()) and _is_item(sentence[a.end():b.start()])
               for a, b in zip(seps, seps[1:]))


# ---------- a number ----------
# A date ("18.12.2026") is no count: "कितने शिक्षक" is not answered by the inspection date. Nor is a
# reference number ("पत्रांक 456", "प्रकरण संख्या 12/2026", "वार्ड नं. 5"): it names a paper or a place.
# Plain "संख्या" stays: "शिक्षकों की संख्या 6 है" is the count itself.
_DATE = re.compile(r"\d{1,4}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{1,4}")
_REFERENCE = re.compile(r"(?:पत्रांक|क्रमांक|(?:पत्र|शिकायत|प्रकरण|आवेदन|संदर्भ|खसरा|गाटा|वार्ड|मकान)\s*"
                        r"(?:संख्या|सं\.|नं\.?|नंबर))\s*[:\-]?\s*\d[\d/.\-]*")


def _numbers_left(sentence: str, keep_dates: bool) -> bool:
    text = _REFERENCE.sub(" ", sentence)
    return bool(re.search(r"\d", text if keep_dates else _DATE.sub(" ", text)))


def _gives_number(sentence: str) -> bool:
    return _numbers_left(sentence, keep_dates=False)


# ---------- a reason ----------
# These words always state a reason ("क्योंकि ...", "... के चलते", "फलस्वरूप").
REASON_LINKS = ("क्योंकि", "चलते", "फलस्वरूप", "परिणामस्वरूप", "कारणवश")
# "कारण" / "वजह" states a reason as a postposition after के / की, with the effect after it ("खाता
# लिंक न होने के कारण पेंशन रुकी"), after "इस / इसी" pointing back at the clause before ("..., इस कारण
# आवेदक अपात्र है"), as "कारण यह है कि ...", or as "X का कारण <cause> है" (_names_cause).
# As a topic it only names the question: "कारण के बारे में बताया जाएगा", "कारणों का परीक्षण", "कारण पर
# विचार", "कारणों से आवेदक को सूचित / बता दिया गया": a genitive or "पर" after it, a topic word, or a
# clause that only says the applicant was told.
_REASON_NOUNS = {"कारण", "कारणों", "वजह"}
_TOPIC_NEXT = set(normalise("संबंध सम्बन्ध बारे जाँच जानकारी पता उल्लेख विवरण स्पष्टीकरण").split())
_TOLD_WORDS = set(normalise("अवगत सूचित बता बताया बताई बताए बतला स्पष्ट").split())
_NOUN_AFTER = {"का", "की", "के", "पर"}
# "X का कारण <cause> है/था": the cause is a verbal noun ("जमा न होना", "कार्य छोड़ देना") or a lack ("मशीन का
# अभाव", "स्टाफ की कमी"). Anything else after "का कारण ... है" can be a dodge ("कारण अज्ञात है", "कारण
# पत्रावली में अंकित है"), so it is not read as a reason. (A "बजट" anywhere is read as a promise first.)
_CAUSE_VERBS = set(normalise("होना करना कराना करवाना देना जाना मिलना रहना लेना पाना आना").split())
_LACK = set(normalise("अभाव कमी").split())
_COPULA_END = set(normalise("है हैं था थी थे").split())


def _names_cause(after: list[str]) -> bool:
    if len(after) < 2 or after[-1] not in _COPULA_END or after[-2] in ("नहीं", "न"):
        return False
    return after[-2] in _CAUSE_VERBS or bool(_LACK & set(after))


def _states_reason(sentence: str) -> bool:
    if has_phrase(sentence, REASON_LINKS):
        return True
    for clause in clauses(sentence):
        words = normalise(clause).split()
        for i, word in enumerate(words):
            if word not in _REASON_NOUNS:
                continue
            after = words[i + 1:]
            if after[:1] == ["यह"]:
                return True
            if (after[:1] and after[0] in _NOUN_AFTER) or _TOPIC_NEXT & set(after[:3]) or _TOLD_WORDS & set(after) \
                    or says_info_given(" ".join(after)):
                continue
            before = words[i - 1] if i else ""
            # "... के कारण पेंशन रुकी"; "..., इस / इसी कारण आवेदक अपात्र है" (the reason is the clause before).
            if before in ("के", "की", "इस", "इसी") and content_words(" ".join(after)):
                return True
            if before == "का" and _names_cause(after):
                return True
    return False


# ---------- a state or verdict (status and yes/no questions) ----------
# A status question ("आवेदन की स्थिति क्या है") or a yes/no question ("भवन सुरक्षित है या नहीं") is
# answered only by a sentence that says what the state or the verdict IS, not by any sentence on the topic
# ("नमूना जाँच हेतु भेजा गया है" or another fact about the same hand pump).
STATE_WORDS = ("स्वीकृत", "अस्वीकृत", "स्वीकार", "निरस्त", "पात्र", "अपात्र", "सम्मिलित", "शामिल", "दर्ज",
               "पंजीकृत", "अंकित", "निर्गत", "उपलब्ध", "अनुपलब्ध", "सत्यापित", "वितरित", "आवंटित", "भुगतान",
               "पूर्ण", "अपूर्ण", "अधूरा", "अधूरी", "योग्य", "अयोग्य", "उपयुक्त", "अनुपयुक्त", "सुरक्षित",
               "असुरक्षित", "दूषित", "शुद्ध", "मानक", "मानकों", "संतोषजनक", "असंतोषजनक", "खराब", "चालू", "बंद",
               "क्रियाशील", "सही", "गलत", "वैध", "अवैध", "तैनात", "नियुक्त", "निलंबित", "ठीक", "सुचारू", "सुचारु",
               "कार्यरत")
VERDICT_PHRASES = ("पाया गया", "पाई गई", "पायी गयी", "पाए गए", "पाये गये", "हो चुका", "हो चुकी", "हो चुके")
_STATES = {normalise(w) for w in STATE_WORDS}
# "दर्ज करने हेतु", "भुगतान के लिए", "स्वीकृत किए जाने": a purpose, not the state.
_PURPOSE = set(normalise("हेतु करने कराने करवाने करना कराना").split())
_VERB_END = set(normalise("है हैं था थी थे होगा होगी होंगे हुआ हुई हुए गया गई गए रहा रही रहे").split())
_COPULA = set(normalise("है हैं था थी थे नहीं पाया पाई पायी पाए पाये").split())
# The state word only names the topic: "भुगतान के संबंध में", "नाम दर्ज होने की स्थिति", "हैंडपंप खराब
# होने की शिकायत पर ...". A genitive after it is a verb only when a verb follows ("स्वीकृत की गई है").
_GENITIVE = {"का", "की", "के"}
_POSTPOSITIONS = {"का", "की", "के", "पर", "से", "में"}
_VERB_NEXT = set(normalise("गया गई गयी गए गये जा जाता जाती जाते है हैं").split())


def _purpose(after: list[str]) -> bool:
    return bool(after) and (after[0] in _PURPOSE or after[:2] == ["के", "लिए"] or
                            any(w in ("जाने", "जाना", "जानी") for w in after[1:3]))


def _topic_use(after: list[str]) -> bool:
    if after[:1] in (["न"], ["नहीं"]):  # "पात्र न होने के कारण": still the topic
        after = after[1:]
    if after[:1] and after[0] in ("होने", "होनी") and after[1:2] and after[1] in _POSTPOSITIONS:
        return True
    if after[:1] and after[0] in _GENITIVE and not (after[1:2] and after[1] in _VERB_NEXT):
        return True
    return after[:1] in (["संबंधी"], ["सम्बन्धी"], ["विषयक"])


def _asked_predicate(demand: str):
    """The word a yes/no question asks about: "मजबूत" in "छत मजबूत है या नहीं"."""
    words = normalise(demand).split()
    for i in range(len(words) - 1):
        if words[i:i + 2] == ["या", "नहीं"]:
            before = words[:i]
            while before and before[-1] in _VERB_END:
                before.pop()
            return before[-1] if before and content_words(before[-1]) else None
    return None


def _states_status(demand: str, sentence: str) -> bool:
    words = normalise(sentence).split()
    if any(w in _STATES and not _purpose(words[i + 1:i + 4]) and not _topic_use(words[i + 1:i + 4])
           for i, w in enumerate(words)):
        return True
    if has_phrase(sentence, VERDICT_PHRASES):
        return True
    # The asked predicate itself, said of the thing: "छत मजबूत है", "मार्ग गारंटी अवधि में है".
    predicate = _asked_predicate(demand)
    alts = alternatives(predicate) if predicate else []
    return any(any(same_word(a, w) for a in alts) and _COPULA & set(words[i + 1:i + 4]) for i, w in enumerate(words))


def _asks_list(demand: str) -> bool:
    """A list word that is not a place ("सूची में" is dropped first), or "किन-किन" / "नाम सहित"."""
    words = normalise(demand).split()
    kept = [w for i, w in enumerate(words) if not (w in _LIST_NOUNS and words[i + 1:i + 2] and words[i + 1] in _PLACE_AFTER)]
    return has_phrase(" ".join(kept), LIST_QUESTION)


def answers_question(demand: str, sentence: str) -> bool:
    """Does the sentence contain the kind of fact the information demand asks for?"""
    if _asks_list(demand):  # before the number: a count never answers a list
        return _gives_list(sentence)
    if has_phrase(demand, NUMBER_QUESTION):
        return _gives_number(sentence)
    if has_phrase(demand, REASON_QUESTION):
        return _states_reason(sentence)
    if has_phrase(demand, TIME_QUESTION):  # a date is a time; a reference number is not
        return _numbers_left(sentence, keep_dates=True) or has_phrase(sentence, TIME_ANSWER)
    return _states_status(demand, sentence)


# ---------- information only said to be given ----------
# "आवेदक को सूचित कर दिया गया है", "सूची उपलब्ध करा दी गई है", "विवरण संलग्न है": the report says the
# information was given or sent, but it is not in the report. The Claude prompt calls this a claim
# (backend/prompts.py: Unverified), so the offline rules do too. "बता दिया गया / बताया गया" counts the same,
# but not before "कि": "बताया गया कि ..." goes on to give the information itself.
_W = r"(?<!\S)"
_TOLD = re.compile(_W + r"(?:अवगत|सूचित|बता|बताया|बताई|बताए)(?: \S+){0,2}? "
                   r"(?:गया|गई|गयी|गए|गये|(?:दिया|दी|दिए|दिये) (?:है|हैं))(?!\S)(?!(?: है| हैं| था| थी| थे)? कि(?!\S))")
_GIVEN = re.compile(_W + r"(?:जानकारी|सूचना|सूची|विवरण|ब्योरा|प्रति|छायाप्रति)(?: \S+){0,4}? "
                    r"(?:दे दी|दी|दे दिया|दिया|उपलब्ध करा दी|उपलब्ध करा दिया|उपलब्ध कराई|उपलब्ध कराया|भेज दी|भेजी) "
                    r"(?:गई|गयी|गया|है)(?!\S)")
_ATTACHED = re.compile(_W + r"संलग्न (?:है|हैं|किया|की|कर)(?!\S)")


def says_info_given(sentence: str) -> bool:
    text = normalise(sentence)
    return any(rx.search(text) for rx in (_TOLD, _GIVEN, _ATTACHED))
