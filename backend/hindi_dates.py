"""Promises and promised dates: does the text promise something for later (is_future), and which
date does each promise name (promised_date, promise_date_kind, is_vague_future)?

Import these from backend.hindi_text, which re-exports them. Future verb forms (one word at a time)
and clauses are in hindi_core.py.
"""
import re
import unicodedata
from typing import Optional

from .hindi_core import _CAN, _HOGA, _ends_promise, _is_future_word, clauses, normalise, quote_clauses

# ---------- promises: future wording ----------
# "होगा" / "सकेगा" promise only next to a time word or a condition ("कार्य शीघ्र प्रारंभ होगा", "बजट मिलने पर
# होगा"); alone they are often a duty or an ability ("आवेदन करना होगा", "आवेदन कर सकेगा"). A condition
# alone ("निरीक्षण करने पर पाया गया") is the past in UP reports, so it never makes a promise by itself.
_SOON_OR_IF = ("शीघ्र", "जल्द", "जल्दी", "यथाशीघ्र", "होने पर", "करने पर", "मिलने पर", "होते ही",
               "होने के उपरांत", "होने के बाद")
# "is proposed / is to be done / can be done": "बिछाया जाना प्रस्तावित है", "बिछाई जा सकेगी".
_TO_BE_DONE = ("प्रस्तावित है", "प्रस्तावित हैं", "जाना है", "जानी है", "जाने हैं",
               "जा सकेगा", "जा सकेगी", "जा सकेंगे", "जा सकेंगी")
# "complete / start + होगा" is a promise by itself: "पाइपलाइन बिछाने का कार्य पूर्ण होगा".
_DONE_STATE = ("पूर्ण", "पूरा", "पूरी", "पूरे", "प्रारंभ", "प्रारम्भ", "शुरू", "संपन्न", "सम्पन्न", "चालू", "ठीक",
               "उपलब्ध", "स्थापित", "बहाल")
_WILL_BE_DONE = tuple(f"{state} {hoga}" for state in _DONE_STATE for hoga in _HOGA)

_TO_BE_DONE_N = [f" {normalise(p)} " for p in _TO_BE_DONE + _WILL_BE_DONE]  # normalised once
_SOON_OR_IF_N = [f" {normalise(p)} " for p in _SOON_OR_IF]


def is_future(text: Optional[str]) -> bool:
    """Does the text promise something for later ("बिछाई जाएगी", "प्रस्तावित है", "शीघ्र होगा")?"""
    norm = normalise(text or "")
    words, padded = norm.split(), f" {norm} "
    if any(_is_future_word(w) for w in words) or any(p in padded for p in _TO_BE_DONE_N):
        return True
    return any(w in _HOGA or w in _CAN for w in words) and any(p in padded for p in _SOON_OR_IF_N)


# ---------- the promised date ----------
_D = r"[0-9\u0966-\u096f]"
_MONTHS = ("जनवरी|फरवरी|मार्च|अप्रैल|अप्रेल|मई|जून|जुलाई|अगस्त|सितंबर|सितम्बर|अक्टूबर|अक्तूबर|नवंबर|नवम्बर|"
           "दिसंबर|दिसम्बर")
# dd.mm.yyyy, d/m/yy, d-m-yyyy, "18 मार्च 2027", "15 फरवरी, 2027", "15 फरवरी" or "फरवरी 2027", in either kind
# of digits, followed by तक / को (the date the work will be done by or on) or से (the day it starts).
# A date followed by anything else ("शिकायत दिनांक ... के क्रम में") is a reference, not a promise.
_PROMISED_DATE = re.compile(
    rf"(?:(?<!{_D}){_D}{{1,2}}[./-]{_D}{{1,2}}[./-](?:{_D}{{4}}|{_D}{{2}})"
    rf"|(?<!{_D}){_D}{{1,2}}\s+(?:{_MONTHS})(?:\s*,?\s*{_D}{{4}})?"
    rf"|(?<![\u0900-\u097f])(?:{_MONTHS})\s*,?\s*{_D}{{4}})"
    rf"(?!{_D})\)?\s*(?P<pp>तक|को|से\s+(?:पूर्व|पहले)|से)(?![\u0900-\u0963\u0971-\u097f])")  # whole word
# Between the date and the clause's future verb, these show the date belongs to something already done
# or to a reference: "दिनांक ... को किए गए निरीक्षण में", "... को प्राप्त शिकायत", "... से लंबित",
# "... को जारी आदेश", "... को आयोजित बैठक", "पत्रांक ... दिनांक ... के अनुसार".
_NOT_PROMISE_DATE = set(normalise(
    "गया गई गयी गए गये गईं गयीं हुआ हुई हुए हुईं था थी थे है हैं चुका चुकी चुके प्राप्त लंबित लम्बित क्रम संदर्भ "
    "सन्दर्भ निरीक्षण जाँच शिकायत शिकायतों जारी प्रेषित निर्गत पारित आयोजित संपन्न सम्पन्न पत्र पत्रांक आदेश "
    "आदेशों शासनादेश बैठक दिवस अनुपालन अनुसार निर्णय").split())
_TO_BE = {"जाना", "जानी", "जाने"}
# A promise only to START the work ("कार्य दिनांक ... तक प्रारंभ करा दिया जाएगा") names no finish date.
# Only when what starts is the work itself: "जलापूर्ति ... प्रारंभ करा दी जाएगी" starts the very outcome.
_START_WORDS = set(normalise("प्रारंभ प्रारम्भ शुरू शुरु आरंभ आरम्भ").split())
_FINISH_WORDS = set(normalise("पूर्ण पूरा पूरी पूरे समाप्त").split())
_WORK_NOUNS = set(normalise("कार्य कार्यों काम कामों निर्माण मरम्मत").split())
_DATE_WORDS = set(normalise("दिनांक दिनाँक दि तिथि").split())


def _date_kind(match: re.Match, before_date: list[str], before_verb: list[str]) -> str:
    """"by" (a finish date: तक / को / से पूर्व / से पहले) or "from" (a start date: से, or a promise only
    to start the work). before_date / before_verb: the clause's words before the date and between the
    date and its future verb."""
    pp = match.group("pp")
    if pp == "से":
        return "from"
    if pp.startswith("से") or any(w in _FINISH_WORDS for w in before_verb):  # से पूर्व / से पहले: before then
        return "by"
    subject = [w for w in before_date if w not in _DATE_WORDS]
    for j, word in enumerate(before_verb):
        if word in _START_WORDS:
            what = before_verb[j - 1] if j else (subject[-1] if subject else "")
            if what in _WORK_NOUNS:
                return "from"
    return "by"


def _clause_dates(clause: str) -> list[tuple[re.Match, str]]:
    """In ONE promise clause: every date + तक/को/से that the clause's future verb follows with no past
    participle or reference word in between, each with its kind (_date_kind)."""
    if not is_future(clause):
        return []
    plain = unicodedata.normalize("NFD", clause).replace("\u093c", "")  # फ़रवरी = फरवरी
    found = []
    for match in _PROMISED_DATE.finditer(plain):
        words = normalise(plain[match.end():]).split()
        for i, word in enumerate(words):
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if _ends_promise(word) or word == "प्रस्तावित" or (word in _TO_BE and nxt in ("है", "हैं")):
                found.append((match, _date_kind(match, normalise(plain[:match.start()]).split(), words[:i])))
                break
            if word in _NOT_PROMISE_DATE:
                break
    return found


def _clause_date(clause: str) -> Optional[tuple[re.Match, str]]:
    """The clause's promised date and its kind. A finish date wins over a start date in the same clause
    ("दिनांक A से प्रारंभ कर दिनांक B तक पूर्ण किया जाएगा" is held to B). None if there is no such date."""
    found = _clause_dates(clause)
    return next((f for f in found if f[1] == "by"), found[0] if found else None)


def promised_date(text: Optional[str]) -> Optional[str]:
    """The date a promise in the text names ("दिनांक ... तक करा दी जाएगी"), read clause by clause, or None."""
    for clause in clauses(text):
        found = _clause_date(clause)
        if found:
            return found[0].group()
    return None


def _promise_dates(sentence: Optional[str], quote: Optional[str] = None) -> list[Optional[str]]:
    """For each promise clause of the quote: "by" (a तक / को date), "from" (a से start date) or None (no
    date of its own). The one helper behind the future rule and the offline feedback line.

    The date must sit in the quote's own promise: in "पाइपलाइन शीघ्र बिछाई जाएगी, कनेक्शन दिनांक ... तक
    दिए जाएंगे" a quote about the pipeline is vague. If the quote is no promise itself, every promise in
    the sentence counts.
    """
    promises = [c for c in clauses(sentence) if is_future(c)]
    if quote:
        mine = [c for c in quote_clauses(sentence, quote) if is_future(c)]
        promises = mine or promises
    kinds = []
    for clause in promises:
        found = _clause_date(clause)
        kinds.append(None if found is None else found[1])
    return kinds


def is_vague_future(sentence: Optional[str], quote: Optional[str] = None) -> bool:
    """A promise without its own date ("पाइपलाइन शीघ्र बिछाई जाएगी", "बजट मिलने पर कराया जाएगा").
    A start date ("दिनांक ... से") is a date here: it answers "कब से?"."""
    return None in _promise_dates(sentence, quote)


def promise_date_kind(quote: Optional[str]) -> Optional[str]:
    """For the feedback draft: "by" when every promise in the quote names its own तक / को date, "from"
    when one names only a start date (से), None when a promise has no date (or there is no promise)."""
    kinds = _promise_dates(quote)
    if not kinds or None in kinds:
        return None
    return "from" if "from" in kinds else "by"
