"""Work-claim forms: does a report sentence say the office COMPLETED work on the ground
(claims_work_done), or only part of it (claims_partial_work)?

Import these from backend.hindi_text, which re-exports them. hindi_text.demand_type also uses the
work participles and regex pieces below.
"""
import datetime
import re
from typing import Optional

from .hindi_core import _ends_promise, _last_words, normalise, same_word

# ---------- "the office GOT WORK DONE" (completed work only) ----------
# Such a sentence is a claim only the citizen can confirm, even when the demand was a question
# ("मरम्मत कब होगी?"). See rules.enforce_claim_rule. Matched on normalise()d text, so हाँ/हां,
# nukta and punctuation do not matter; "गई"/"गयी" and "दिए"/"दिये" are listed as separate spellings.
# Future and subjunctive forms ("करा दी जाएगी", "करा दिया जाए") never match: every pattern ends in
# a completed form (गया / है / जा चुका / हो गया).
_W = r"(?<!\S)"  # word start in normalised text (words are separated by single spaces)
_E = r"(?!\S)"   # word end
_WENT = r"(?:गई|गयी|गईं|गयीं|गया|गए|गये)"
_GIVE = r"(?:दी|दि|दिया|दिए|दिये|ली|लिया|लिए|लिये)"  # "दि" is a common misspelling of "दी"
_CHUKA = r"चुक(?:ा|ी|े)"
# Work verbs that take "दी गई / दिया गया": करा दी गई, लगवा दिया गया, बिछा दी गई, बदल दिया गया.
_DO = r"(?:करा|करवा|कर|लगा|लगवा|बनवा|बिछा|बिछवा|बदल|बदलवा|हटा|हटवा|भरवा)"
# The same work verbs as a simple passive: कराई गई, बिछाई गईं, लगवाया गया ("कराइ" is a misspelling).
_PASSIVE = r"(?:करा|करवा|लगवा|बनवा|बिछा|बिछवा|बदलवा|हटवा|भरवा)(?:ई|यी|इ|या|ए|ये)"
_WORK_NOUN = r"(?:कार्य|काम|मरम्मत|निर्माण|सफाई|स्थापना|रिबोर|भराई|खुदाई|पुनर्निर्माण)"
# A date or a named year may stand between a work noun and its verb ("मरम्मत दिनांक 12.11.2026 को की गई").
_WHEN = r"(?: दिनांक)?(?: \d{1,4}){3} को| (?:वर्ष|सन|सन्|साल) \d{4}(?: \d{2,4})? में"
_CLAIM_RES = [re.compile(p) for p in (
    rf"{_W}{_DO} ?{_GIVE} (?:{_WENT}|है|हैं|जा {_CHUKA}){_E}",      # करा दी गई, कर ली गई, करादी है
    rf"{_W}{_PASSIVE} {_WENT}{_E}",                                # कराई गई, कराए गए
    rf"{_W}(?:{_PASSIVE}|की|किया|किए|किये) जा {_CHUKA}{_E}",        # कराई जा चुकी, की जा चुकी
    # A work noun, then "हो गई / हो चुका" ("सड़क की मरम्मत हो गई है"). Group v marks the verb, so the
    # word just before it is checked ("मरम्मत हेतु धनराशि स्वीकृत हो चुकी है" is not work).
    rf"{_W}{_WORK_NOUN}{_E}(?: \S+){{0,3}} (?P<v>हो (?:{_WENT}|{_CHUKA})){_E}",
    # A work noun, then "complete": "कार्य पूर्ण हो गया", "कार्य पूरा हो गया", "कार्य संपन्न किया गया".
    rf"{_W}{_WORK_NOUN}{_E}(?: \S+){{0,8}} (?P<v>(?:पूर्ण|पूरा|पूरी|पूरे|संपन्न|सम्पन्न) "
    rf"(?:हो (?:{_WENT}|{_CHUKA})|(?:किया|की|किए|किये) {_WENT})){_E}",
    # A thing is in order now: "हैंडपंप ठीक हो गया है", "नाली साफ हो गई है", "आपूर्ति बहाल हो चुकी है".
    rf"{_W}(?P<v>(?:ठीक|दुरुस्त|चालू|सही|साफ|बहाल|क्रियाशील) हो (?:{_WENT}|{_CHUKA})){_E}",
)]
# A work noun + up to 2 words + "की गई / किया गया": "सड़क की मरम्मत की गई है", "का निर्माण किया गया है".
# The words in between must not make it paper work ("मरम्मत हेतु कार्यवाही की गई", "सफाई की जाँच की गई").
_NOUN_DONE = re.compile(
    rf"{_W}{_WORK_NOUN}{_E}(?P<mid>(?:{_WHEN})?(?: \S+){{0,2}}) (?P<v>(?:की|किया|किए|किये) {_WENT}){_E}")
_NOT_BETWEEN = {normalise(w) for w in (
    "हेतु", "लिए", "प्रस्ताव", "कार्यवाही", "कार्रवाई", "मांग", "अनुरोध", "संस्तुति", "सिफारिश", "शिकायत", "आवेदन",
    "जाँच", "निरीक्षण", "सत्यापन", "परीक्षण", "सर्वे", "सर्वेक्षण", "आकलन", "बैठक", "चर्चा", "नहीं", "न")}
# Placing, building, replacing, removing as a simple passive ("स्ट्रीट लाइट लगाई गई है", "ट्रांसफार्मर बदला
# गया है") is work only next to a physical work object, never next to a duty roster: "सफाई कर्मी की
# ड्यूटी ... लगाई गई है" (dev_004) answers when the sweeper comes.
_PLACE = re.compile(rf"{_W}(?P<v>(?:लगा|बना|हटा)(?:ई|यी|इ|या|ए|ये) {_WENT}|बदल(?:ा|ी|े) {_WENT}){_E}")
_OBJECTS = [normalise(w) for w in (
    "लाइट", "स्ट्रीट", "बल्ब", "सड़क", "मार्ग", "नाली", "नाला", "हैंडपंप", "ट्रांसफार्मर", "परिवर्तक", "पाइप",
    "पाइपलाइन", "पोल", "खंभा", "तार", "केबल", "मीटर", "टंकी", "नल", "पुलिया", "खड़ंजा", "इंटरलॉकिंग",
    "कूड़ेदान", "शौचालय", "चारदीवारी", "दीवार", "छत", "गेट", "ब्रेकर", "फर्श", "मोटर", "पंप")]
_ROSTER = {normalise(w) for w in ("ड्यूटी", "तैनाती", "तैनात")}
_ALL_CLAIM_RES = (*_CLAIM_RES, _NOUN_DONE, _PLACE)

# The word just before the verb says it is not work on the ground: informing the complainant
# ("अवगत करा दिया गया", "सूचित कर दिया गया"), paper work on the application or the case (स्वीकृत,
# निरस्त, अग्रसारित, प्रेषित, निस्तारित, जमा, "स्थिति स्पष्ट कर दी गई", "अपलोड कर दिया गया"), an order
# that someone do the work ("निर्देशित / आदेशित कर दिया गया": an order is not the work), or a negation
# ("नहीं कराई गई").
NOT_WORK_BEFORE = {"अवगत", "सूचित", "स्वीकृत", "अस्वीकृत", "निरस्त", "अग्रसारित", "प्रेषित", "निस्तारित",
                   "स्पष्ट", "जमा", "नहीं", "न", "अग्रेषित", "स्वीकार", "अपलोड", "दर्ज", "पंजीकृत", "सम्मिलित",
                   "शामिल", "निर्देशित", "आदेशित"}
# Only PART of the work is said to be done ("खड़ंजे की मरम्मत आंशिक कराई गई है"). In a mixed reply the
# weakest part decides (docs/DECISIONS.md), so this is no claim of completed work: see claims_partial_work.
# Read up to 6 words back from the verb, but not past a joiner or an earlier verb (another clause).
_PARTIAL = {normalise(w) for w in ("आंशिक", "अंशतः", "अंशत")}  # "अंशत:" loses its colon in normalise()
_PARTIAL_STOP = set(normalise("तथा एवं एवम् और व जबकि किंतु किन्तु परंतु परन्तु लेकिन है हैं था थी थे").split())
# The inspection of the complaint itself ("प्रकरण की जाँच कराई गई", "स्थलीय निरीक्षण कराया गया") is not
# work either. A test the citizen asked for ("पानी की जाँच कराई गई") still is: no case word before it.
_INSPECTION = {normalise(w) for w in ("जाँच", "परीक्षण", "निरीक्षण", "सत्यापन")}
_OF_THE_CASE = {"प्रकरण", "शिकायत", "मामले", "मामला", "आवेदन", "स्थलीय", "स्थल", "मौके", "संयुक्त", "औचक"}
_AGENT = {"द्वारा", "से"}  # "जाँच तहसीलदार द्वारा कराई गई", "जाँच उप जिलाधिकारी से कराई गई"
# History, not work on this complaint: "था" after the verb and, right before it, a year that is already
# over ("मार्ग का निर्माण वर्ष 2024 में कराया गया था" answers "किस साल बनी?", dev_014). This year's work
# ("वर्ष 2026 में करा दी गई थी", "वित्तीय वर्ष 2026-27 में ...") is a claim like any other.
_YEAR_BEFORE = re.compile(r"(?<!\S)(?:वर्ष|सन|सन्|साल) ([12]\d{3})(?: (\d{4}|\d{2}))?(?: में)? $")
_PAST = {"था", "थी", "थे"}


def _inspection_of_the_case(before: list[str]) -> bool:
    """"प्रकरण की (गहन) जाँच [तहसीलदार द्वारा]" right before the verb: the complaint's own inspection."""
    words = before
    if words[-1] in _AGENT:  # skip the agent: up to 3 words back to the inspection word
        cut = next((k for k in range(2, 6) if len(words) >= k and words[-k] in _INSPECTION), None)
        if cut is None:
            return False
        words = words[:len(words) - cut + 1]
    # A case word up to 4 words before the inspection word ("प्रकरण की गहन जाँच", "स्थलीय जाँच").
    return words[-1] in _INSPECTION and bool(_OF_THE_CASE & set(words[-5:-1]))


def _not_work(before: list[str]) -> bool:
    """Do the words before a completed verb (up to 8) show it is not work on the ground?"""
    if not before:
        return False
    return before[-1] in NOT_WORK_BEFORE or _inspection_of_the_case(before)


def _partial_before(text: str, pos: int) -> bool:
    """"आंशिक" / "अंशतः" in the same clause, up to 6 words before pos."""
    for word in reversed(_last_words(text, 0, pos, 6)):
        if word in _PARTIAL_STOP:
            return False
        if word in _PARTIAL:
            return True
    return False


def _past_year_before(text: str, pos: int) -> bool:
    """Is a year that is already over named right before pos ("... वर्ष 2024 में |कराया गया था")?"""
    match = _YEAR_BEFORE.search(text[max(0, pos - 40):pos])
    if not match:
        return False
    start, end = match.group(1), match.group(2)
    last = int(start[:2] + end) if end and len(end) == 2 else int(end or start)  # "2025-26" ends in 2026
    return last < datetime.date.today().year


def _history(text: str, verb_start: int, verb_end: int) -> bool:
    after = text[verb_end:verb_end + 8].split()[:1]
    return bool(after) and after[0] in _PAST and _past_year_before(text, verb_start)


def _placed_object(text: str, verb_start: int) -> bool:
    """A physical work object in the 8 words before the verb, and no duty roster."""
    before = _last_words(text, 0, verb_start, 8)
    if _ROSTER & set(before):
        return False
    return any(same_word(w, o) for w in before for o in _OBJECTS)


# ---------- the work participle: "मरम्मत कराकर ... अवगत करा दिया गया है" ----------
# The participle's work is done when its main verb is completed, even if that verb only informs.
_PARTICIPLE_NOUN = r"(?:कार्य|काम|मरम्मत|निर्माण|सफाई|स्थापना|ठीक|दुरुस्त|चालू|पूर्ण|पूरा|रिबोर|साफ|सही)"
_AFTER = r"(?:बाद|पश्चात|पश्चात्|उपरांत|उपरान्त)"
_PARTICIPLE = re.compile(
    rf"{_W}{_PARTICIPLE_NOUN} (?P<p>कराकर|करवाकर|कराके|करवाके|करके|करा कर|करवा कर|करा के|करवा के|कर के"
    rf"|करा(?:ई|यी|या|ये|ए) जाकर"                       # official: "मरम्मत कराई जाकर"
    rf"|(?:करा|करवा|कर)ने के {_AFTER}"                    # "मरम्मत कराने के बाद / पश्चात"
    rf"|करा(?:ई|यी|या|ये|ए) जाने के {_AFTER}){_E}")       # "मरम्मत कराये जाने के उपरांत"
# A causative participle after any noun: "ट्रांसफार्मर बदलवाकर", "हैंडपंप रिबोर कराकर", "लाइट लगवा कर".
_CAUSATIVE = re.compile(rf"{_W}(?P<p>\S+(?:वाकर|राकर)|(?:करवा|लगवा|बनवा|बिछवा|बदलवा|हटवा|भरवा|खुलवा) कर){_E}")
_NOT_CAUSATIVE = {normalise(w) for w in ("बुलवाकर", "लिखवाकर", "पढ़वाकर", "सुनवाकर", "घबराकर", "डराकर",
                                         "हराकर", "मुस्कराकर", "मुस्कुराकर", "दोहराकर")}
_PERFECT = {"गया", "गई", "गयी", "गए", "गये", "गईं", "गयीं", "चुका", "चुकी", "चुके"}
_GAVE = {"दी", "दिया", "दिए", "दिये", "ली", "लिया", "लिए", "लिये"}
# These end the participle's clause before a completed verb: a joiner, a present or past "है/था"
# ("कराया जा रहा है"), a future verb ("अवगत करा दिया जाएगा" is a promise), and an order that the work
# be done ("सफाई कराकर अवगत कराने हेतु ... निर्देशित किया गया है" is an instruction, not work done).
_CLAUSE_END = set(normalise("तथा एवं एवम् और व जबकि किंतु किन्तु परंतु परन्तु लेकिन है हैं था थी थे "
                            "हेतु निर्देशित आदेशित").split())  # and "के लिए" (not "करा लिए गए")
_INFINITIVE = set(normalise("कराने करने कराना करना करवाने करवाना जाने जाना").split())


def _work_participles(text: str):
    """The work participles in normalised text, minus inspections and paper work ("जाँच कराकर",
    "अवगत कराकर", "आवेदक को बुलवाकर")."""
    for rx in (_PARTICIPLE, _CAUSATIVE):
        for match in rx.finditer(text):
            if match.group("p") in _NOT_CAUSATIVE or _not_work(_last_words(text, 0, match.start(), 8)):
                continue
            yield match


def _participle_claims(text: str):
    """The start of each work participle whose main verb is completed ("मरम्मत कराकर ... अवगत करा दिया गया")."""
    for match in _work_participles(text):
        words = text[match.end():match.end() + 400].split()[:12]  # the main verb follows closely
        for i, word in enumerate(words):
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if word in _PERFECT or (word in _GAVE and nxt in ("है", "हैं")):
                if not (nxt in _PAST and _past_year_before(text, match.start("p"))):  # history, as above
                    yield match.start()
                break
            if word in _INFINITIVE and words[i + 1:i + 2] == ["के"] and re.fullmatch(_AFTER, "".join(words[i + 2:i + 3])):
                continue  # "... करने के बाद ..." is one more step before the main verb
            if word in _CLAUSE_END or word in _INFINITIVE or _ends_promise(word) or (
                    word == "लिए" and i > 0 and words[i - 1] == "के"):
                break


def _claims(text: str):
    """One bool per completed-work form in normalised text: True when only PART of the work is said to be done."""
    for rx in _ALL_CLAIM_RES:
        for match in rx.finditer(text):
            start = match.start("v") if "v" in rx.groupindex else match.start()
            if _not_work(_last_words(text, 0, start, 8)) or _history(text, start, match.end()):
                continue
            if rx is _NOUN_DONE and _NOT_BETWEEN & set(match.group("mid").split()):
                continue
            if rx is _PLACE and not _placed_object(text, start):
                continue
            yield _partial_before(text, start)
    for start in _participle_claims(text):
        yield _partial_before(text, start)


def claims_work_done(sentence: Optional[str]) -> bool:
    """True if the sentence says the office COMPLETED work ("मरम्मत करा दी गई है"). Part of the work
    ("पुलिया का निर्माण अंशतः कर दिया गया है") is not completed work: see claims_partial_work."""
    return any(not partial for partial in _claims(normalise(sentence or "")))


def claims_partial_work(sentence: Optional[str]) -> bool:
    """True if the sentence says only PART of the work was done ("मरम्मत अंशतः करा दी गई है"). The rest is
    not done, so this is never Addressed and never "the work is done" (checker.py, offline provider)."""
    return any(_claims(normalise(sentence or "")))
