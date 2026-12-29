"""Offline rules for promises and refusals: does a report sentence promise the work, refuse it, or neither?

offline.py picks the report sentence about the demand; future_reading() reads it clause by clause.
A promise: "मरम्मत कराई जाएगी", "प्रस्ताव स्वीकृति हेतु भेजा गया है". A refusal: "मरम्मत नहीं कराई जाएगी",
"बजट उपलब्ध नहीं है", "मरम्मत संभव नहीं है". When a sentence holds both, or a refusal next to a work claim,
the clause that shares more words with the demand decides. A wrong guess here moves a label between
Promised later, Deflected and Unverified, never to Addressed: a refusal is checked before the date and
answer rules, so "दिनांक ... तक नहीं हो पाएगी" is never read as the answer to "कब तक", and a claim that
outweighs a refusal ("claim") goes straight to Unverified, never to the answer rules.
Every word list is matched as whole words after normalise(), like the lists in offline.py.
"""
import re

from ..hindi_text import (FUTURE_VERBS, claims_work_done, clause_pieces, content_words, has_phrase, is_finite,
                          is_future, normalise, subject_words, word_in)

# ---------- promises ----------
# Future, conditional or still-in-progress action. Bare "के उपरांत" and "सर्वे" are left out:
# "निरीक्षण के उपरांत" is the past and "सर्वे सूची" is just a list name.
PROMISE_MARKERS = ("प्रस्तावित", "प्रस्ताव", "बजट", "धनराशि उपलब्ध", "धनराशि प्राप्त", "स्वीकृति",
                   "होने के उपरांत", "होने पर", "होते ही", "करने पर", "जाना है",
                   "जा रहा है", "जा रही है", "जा रहे हैं", "प्रगति पर", "प्रचलित", "सर्वे के उपरांत",
                   "सर्वे के बाद", "सर्वेक्षण के उपरांत", "शीघ्र", "यथाशीघ्र", "लंबित", "प्रक्रियाधीन",
                   "विचाराधीन", "जाँचाधीन", "प्रतीक्षित", "कार्ययोजना", "चल रहा है", "चल रही है", "आगामी")
# The future verbs: the जा- / करे- forms of hindi_core.FUTURE_VERBS, the list the code rules use ("जाएगा",
# "जायेगा", "जावेगा", "जाऐगी" ...: add a new spelling there), and "होगा". Other future verbs ("लगेगा",
# "बनेगी", "करवाएगा") are no promise offline: they count only against a refusal in the same sentence
# ("पुरानी सड़क की मरम्मत नहीं कराई जाएगी, नई सड़क बनेगी").
PROMISE_VERBS = FUTURE_VERBS | {normalise(w) for w in ("होगा", "होगी", "होंगे", "होंगी")}
# Sent for a test: the result is still to come ("मिट्टी का नमूना परीक्षण हेतु भेजा जा चुका है"), so a promise.
_SENT_FOR_TEST = re.compile(r"(?<!\S)(?:जांच|परीक्षण|विश्लेषण) (?:हेतु|के लिए|के लिये)(?: \S+){0,5}? "
                            r"(?:भेज|भेजा|भेजी|भेजे)(?!\S)")

# ---------- refusals: where a negation reaches ----------
# A future verb or a promise word refused by a negation. The negation stands just before the verb, with at
# most one other word between ("मरम्मत नहीं कराई जाएगी", "कराई नहीं जाएगी", "नहीं कराया जाना है") or a
# verb and a light verb ("नहीं पूरी की जाएगी", "नहीं होने दिया जाएगा"), or just after the promise word
# ("बजट उपलब्ध नहीं है", "प्रस्तावित नहीं है"). With more words between, the "नहीं" belongs to something
# else ("जिन घरों में कनेक्शन नहीं उन्हें दिए जाएंगे", "इस वर्ष नहीं अगले वर्ष होगा"), and a finite verb
# after it takes it ("मरम्मत नहीं हुई कराई जाएगी" is a promise).
NEGATION = ("नहीं", "नही", "नहि", "न", "ना")
# Not counted as the word between: "न तो", "न ही", "नहीं कराई जा सकेगी", "नहीं कराई भी जाएगी".
NEG_FILLERS = ("तो", "ही", "भी", "जा")
# "न तो ..." / "न ही ..." negate their whole clause ("और न ही नाली पर स्लैब डाला जाएगा"), and so does a
# "न" that opens it ("न सड़क की मरम्मत होगी और न ही ...").
NOR = ("तो", "ही")
_JOINERS = {"और", "तथा", "एवं", "व"}
# Not a verb, so never the first half of "verb + light verb": "जिन घरों में कनेक्शन नहीं उन्हें दिए जाएंगे".
_PRONOUNS = {"उसे", "इसे", "उन्हें", "इन्हें", "जिन्हें", "उनको", "इनको", "उसको", "इसको"}
# "न केवल / न सिर्फ ... बल्कि": "not only", no refusal.
NOT_ONLY = ("केवल", "सिर्फ", "सिर्फ़", "मात्र")
# "can": negated, a refusal ("नहीं हो पाएगी", "नहीं कराई जा सकेगी", "नहीं किया जा सकता"); not negated, no promise.
CANNOT_VERBS = ("पाएगा", "पाएगी", "पाएंगे", "पायेगा", "पायेगी", "पायेंगे", "सकेगा", "सकेगी", "सकेंगे", "सकेंगी",
                "सकता", "सकती", "सकते")
REFUSAL_PHRASES = ("संभव नहीं", "सम्भव नहीं", "असंभव", "असम्भव")
# A contrast word starts a new clause: "नई सड़क नहीं बनाई जाएगी | केवल गड्ढे भरे जाएंगे", "मरम्मत नहीं | बल्कि
# नवनिर्माण होगा". normalise() keeps these words, so the cut is made on the raw text. A clause with no verb
# that ends in "नहीं" before "केवल / सिर्फ / मात्र" refuses: "सड़क का निर्माण नहीं, केवल गड्ढे भरे जाएंगे".
_CONTRAST = re.compile(r"\s+(?=(?:केवल|सिर्फ़?|मात्र|बल्कि|अपितु|वरन्?)(?:\s|$))")
# "वार्ड न. 5", "न.पं." (नगर पंचायत): a number or a place, not the negation "न".
_NUMBER_ABBR = re.compile(r"(?<!\S)न\.")
# normalise() drops dashes, brackets and slashes, so they cut a clause here ("पूर्ण नहीं – कराई जाएगी").
_DASH_OR_BRACKET = re.compile(r"[–—()/]")

# ---------- negations that promise ----------
# A negated fault promises the work (litotes): "देरी नहीं की जाएगी", "कोई कमी नहीं छोड़ी जाएगी", "समस्या
# नहीं होगी", "वंचित नहीं रखा जाएगा". Only with a light verb after the negation (LIGHT_VERBS, or none):
# "हैंडपंप की खराबी नहीं सुधारी जाएगी" refuses. FAULT_FILLERS may stand between the fault and the
# negation ("विलंब किसी भी स्थिति में नहीं").
NEGATED_FAULTS = ("देरी", "देर", "विलंब", "विलम्ब", "कमी", "कमियां", "कसर", "कोताही", "लापरवाही", "शिथिलता",
                  "ढिलाई", "अधूरा", "अधूरी", "अधूरे", "खराब", "खराबी", "बाधित", "प्रभावित", "समस्या", "परेशानी",
                  "असुविधा", "व्यवधान", "पुनरावृत्ति", "कटौती", "आपत्ति", "भेदभाव", "अनदेखी", "उपेक्षा",
                  "नजरअंदाज", "निराश", "वंचित", "रुकने", "बख्शा", "बख्शे", "बख्शी", "बर्दाश्त", "बीच", "अधर",
                  "जलभराव", "किल्लत", "गंदगी", "दुर्घटना", "अतिक्रमण")
# ...and these too, unless the demand asks for that very thing: "पोषाहार वितरण बंद नहीं होगा" promises,
# but for "दुकान बंद कराई जाए", "दुकान बंद नहीं की जाएगी" refuses.
NEGATED_UNLESS_ASKED = ("बंद", "समझौता")
LIGHT_VERBS = ("की", "किया", "किए", "किये", "बरती", "बरता", "बरते", "छोड़ी", "छोड़ा", "छोड़े", "रहने", "होने",
               "करने", "आने", "रखा", "रखी", "रखे", "दी", "दिया", "दिए", "दिये")
FAULT_FILLERS = ("बिल्कुल", "कतई", "भी", "कोई", "किसी", "प्रकार", "तरह", "का", "की", "के", "स्थिति", "दशा",
                 "हाल", "में", "अब", "और", "आड़े")
# "won't be stopped / put off" assures the work ("भुगतान नहीं रोका जाएगा", "भुगतान टाला नहीं जाएगा"),
# unless the demand asks to stop something (STOP_WORDS: "खनन नहीं रोका जाएगा" refuses "खनन रोका जाए").
HALT_VERBS = ("रोका", "रोकी", "रोके", "टाला", "टाली", "टाले")
# A demand to NOT do something ("पेड़ को न काटा जाए") is granted by a negated future ("पेड़ नहीं काटा जाएगा").
# So is a demand to STOP something ("अवैध वसूली बंद कराई जाए"): "अब वसूली नहीं की जाएगी", with a light verb
# and no stop word before the negation ("दुकान बंद नहीं की जाएगी" refuses).
REQUEST_VERBS = ("जाए", "जाएं", "जाये", "जायें")
STOP_WORDS = ("बंद", "रोक", "रोका", "रोकी", "रोके")
# A refusal under a denial is a promise: "शिकायतकर्ता का यह कहना गलत है कि सड़क नहीं बनाई जाएगी".
DENIAL_FRAMES = ("गलत है कि", "असत्य है कि", "निराधार है कि", "तथ्यहीन है कि", "सही नहीं है कि",
                 "ऐसा नहीं है कि")
# A refusal under a condition puts the work off, like "बजट प्राप्त होने पर कराया जाएगा" (a promise):
# "जब तक बजट प्राप्त नहीं होगा, ... नहीं कराया जाएगा", "वर्षा ऋतु से पहले नहीं", "स्वीकृति के बिना ... नहीं होगा".
CONDITIONS = ("जब तक", "तब तक", "से पहले", "से पूर्व", "के बिना", "बिना")

# ---------- which clause decides ----------
# A promise clause after a refusal that names only a time (and the same work) puts the refused work off:
# "... इस वर्ष नहीं कराई जाएगी, अगले वर्ष अप्रैल माह में कराई जाएगी", "... तक नहीं दिए जा सकेंगे, जून 2029 में
# दिए जाएंगे". One that names other work ("..., टैंकर से जलापूर्ति कराई जाएगी") does not.
TIME_WORDS = ("अगले", "अगली", "आगामी", "माह", "महीने", "वर्ष", "साल", "सप्ताह", "दिन", "दिवस", "दिनांक", "तिथि",
              "बाद", "उपरांत", "पश्चात", "तक", "से", "में", "जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
              "जुलाई", "अगस्त", "सितंबर", "सितम्बर", "अक्टूबर", "नवंबर", "नवम्बर", "दिसंबर", "दिसम्बर")
DO_WORDS = ("करा", "कराई", "कराया", "कराए", "कराये", "कर", "की", "किया", "किए", "किये", "दी", "दिया", "दिए",
            "दिये", "पूर्ण", "पूरा", "पूरी", "पूरे")

(_NEG, _FILL, _NOR, _NOT_ONLY, _CANNOT, _FAULTS, _UNLESS_ASKED, _LIGHT, _FAULT_FILL, _HALT, _REQUEST, _STOP,
 _TIME, _DO) = ({normalise(w) for w in words} for words in (
    NEGATION, NEG_FILLERS, NOR, NOT_ONLY, CANNOT_VERBS, NEGATED_FAULTS, NEGATED_UNLESS_ASKED, LIGHT_VERBS,
    FAULT_FILLERS, HALT_VERBS, REQUEST_VERBS, STOP_WORDS, TIME_WORDS, DO_WORDS))
_NA = normalise("न")
_NAHIN = {normalise(w) for w in ("नहीं", "नही", "नहि")}
_HOGA = {normalise(w) for w in ("होगा", "होगी", "होंगे", "होंगी")}
_MARKERS = [normalise(m).split() for m in PROMISE_MARKERS]
_DENIALS = [normalise(f).split() for f in DENIAL_FRAMES]
_NO_ASK = (frozenset(), False)  # (the demand's words, does it ask to stop something)


def _pieces(sentence: str) -> list[str]:
    """The sentence cut at every clause break, dash, bracket and contrast word."""
    text = _NUMBER_ABBR.sub("नं ", sentence or "")
    return [p for part in clause_pieces(text) for piece in _DASH_OR_BRACKET.split(part)
            for p in _CONTRAST.split(piece) if normalise(p)]


def _negation_before(words: list[str], i: int):
    """The index of the negation of words[i] (see NEGATION), or None."""
    for k in range(i - 1, -1, -1):
        if words[k] in _NEG:
            between = [w for w in words[k + 1:i] if w not in _FILL]
            nor = words[k] == _NA and (words[k + 1] in _NOR or k == 0 or words[k - 1] in _JOINERS)
            compound = (len(between) == 2 and between[1] in _LIGHT and between[0] not in _PRONOUNS
                        and between[0].endswith(("ने", "ा", "ी", "े")))  # "नहीं पूरी की जाएगी"
            if (len(between) > 1 and not (nor or compound)) or words[k + 1] in _NOT_ONLY:
                return None
            return k
        if is_finite(words[k]):  # "मरम्मत नहीं हुई कराई जाएगी": the "नहीं" is for "हुई"
            return None
    return None


def _fault_before(words: list[str], k: int, demand_words) -> bool:
    """A fault word (NEGATED_FAULTS) just before the negation words[k], FAULT_FILLERS between."""
    for j in range(k - 1, max(-1, k - 6), -1):
        if words[j] in _FAULTS or (words[j] in _UNLESS_ASKED and words[j] not in demand_words):
            return True
        if words[j] not in _FAULT_FILL:
            return False
    return False


def _verb_reading(words: list[str], i: int, ask) -> str:
    """The future verb words[i]: "plain" (no negation), "refused", or "assured" (a negation that promises:
    "देरी नहीं की जाएगी", "भुगतान नहीं रोका जाएगा"). ask: (the demand's words, does it ask to stop something)."""
    demand_words, stop = ask
    k = _negation_before(words, i)
    if k is None:
        return "plain"
    after = [w for w in words[k + 1:i] if w not in _FILL]
    light = not after or after[0] in _LIGHT
    if light and _fault_before(words, k, demand_words):  # "देरी नहीं की जाएगी"
        return "assured"
    if not stop and (after[0] if after else words[k - 1] if k else "") in _HALT:  # "भुगतान नहीं रोका जाएगा"
        return "assured"
    if words[i] in _HOGA and after and after[0].endswith(("ना", "ने")):  # "इंतजार नहीं करना होगा"
        return "assured"
    if stop and light and not (k and words[k - 1] in _STOP):  # "अब वसूली नहीं की जाएगी"
        return "assured"
    return "refused"


def _marker_negated(words: list[str], start: int, end: int) -> bool:
    """"बजट उपलब्ध नहीं है", "प्रस्तावित नहीं है", "नहीं कराया जाना है"."""
    return bool(_NEG & set(words[end:end + 2])) or _negation_before(words, start) is not None


def _find(words: list[str], phrase: list[str]):
    """The index of the phrase (a list of words) in words, or None."""
    return next((s for s in range(len(words) - len(phrase) + 1) if words[s:s + len(phrase)] == phrase), None)


def _piece_kind(piece: str, ask=_NO_ASK) -> str:
    """"promise", "refusal", "assure" (only a negation that promises, see _verb_reading), "other" (only
    another future verb, see PROMISE_VERBS) or ""."""
    words = normalise(piece).split()
    for frame in _DENIALS:  # "यह कहना गलत है कि ... नहीं बनाई जाएगी": the refusal is denied
        at = _find(words, frame)
        if at is not None:
            tail = _piece_kind(" ".join(words[at + len(frame):]), ask)
            return "promise" if tail == "refusal" else tail
    promise = refusal = other = marker = assure = False
    for i, w in enumerate(words):
        if w in PROMISE_VERBS or w in _CANNOT or is_future(w):
            reading = _verb_reading(words, i, ask)
            refusal, assure = refusal or reading == "refused", assure or reading == "assured"
            if w in PROMISE_VERBS:
                promise = promise or reading == "plain"
            else:
                other = other or reading == "plain"
    for m in _MARKERS:
        for s in range(len(words) - len(m) + 1):
            if words[s:s + len(m)] == m:
                negated = _marker_negated(words, s, s + len(m))
                refusal, marker = refusal or negated, marker or not negated
    refusal = refusal or has_phrase(piece, REFUSAL_PHRASES)
    if promise or (refusal and other):  # a verb not negated keeps the promise ("यदि ... नहीं करेगा तो ... कराएगा")
        return "promise"
    if refusal:  # the verb decides, not a promise word in its clause ("बजट के अभाव में ... नहीं कराया जाएगा")
        return "refusal"
    return "promise" if marker else ("assure" if assure else ("other" if other else ""))


def _puts_off(piece: str, refusal: str) -> bool:
    """Does the promise piece only give a new time for the refused work (see TIME_WORDS)?"""
    words = normalise(piece).split()
    refused = set(normalise(refusal).split())
    own = [w for w in content_words(piece) if not (w in _TIME or w in _DO or w in refused or w.isdigit()
                                                   or w in PROMISE_VERBS or w in _CANNOT)]
    return not own and any(w in _TIME - {"तक", "से", "में"} or w.isdigit() for w in words)


def _only_after(pieces: list[str], j: int) -> str:
    """"refusal" for a verbless "X नहीं" right before "केवल / सिर्फ / मात्र Y" (see _CONTRAST), else ""."""
    words = normalise(pieces[j]).split()
    following = normalise(pieces[j + 1]).split()[:1] if j + 1 < len(pieces) else []
    return "refusal" if words and words[-1] in _NAHIN and set(following) & _NOT_ONLY else ""  # not "न केवल"


def _asks_not_to(demand: str) -> bool:
    """"पेड़ को न काटा जाए": the demand asks that something NOT be done."""
    words = normalise(demand).split()
    return bool(words) and words[-1] in _REQUEST and bool(_NEG & set(words[-3:-1]))


def _asks_to_stop(demand: str) -> bool:
    """"अवैध वसूली बंद कराई जाए", "खनन रोका जाए": the demand asks to stop something."""
    words = normalise(demand).split()
    return bool(words) and words[-1] in _REQUEST and bool(_STOP & set(words[-4:-1]))  # not "बंद पड़ा नलकूप ..."


def future_reading(demand: str, sentence: str) -> str:
    """"promise", "refusal", "claim" (a work claim outweighs a refusal) or "" (neither), for one report
    sentence about the demand."""
    if _SENT_FOR_TEST.search(normalise(sentence)):
        return "promise"
    ask = (frozenset(normalise(demand).split()), _asks_to_stop(demand))
    pieces = _pieces(sentence)
    kinds = [(kind, j) for j, p in enumerate(pieces) if (kind := _piece_kind(p, ask) or _only_after(pieces, j))]
    subject = [d for d in subject_words(demand) if d not in PROMISE_VERBS and d not in _DO]

    def overlap(piece: str) -> int:
        words = content_words(piece)
        return sum(word_in(d, words) for d in subject)

    # A claim naming the demand's work; one shared word is not enough (as in rules.claim_on_subject).
    claim = max((overlap(p) for p in pieces if claims_work_done(p)), default=-1)
    names_work = claim >= min(2, len(subject))
    if not any(k == "refusal" for k, _ in kinds):
        if any(k == "promise" for k, _ in kinds):
            return "promise"
        if any(k == "assure" for k, _ in kinds):  # "नाली साफ कराई जा चुकी है, अब जलभराव नहीं होगा": the claim decides
            return "claim" if names_work else "promise"
        return ""
    if _asks_not_to(demand) or has_phrase(sentence, CONDITIONS):
        return "promise"
    refusal, promise, last_refusal, kept = -1, -1, None, ""
    for kind, j in kinds:
        piece = pieces[j]
        if kind == "refusal":
            refusal, last_refusal = max(refusal, overlap(piece)), piece
            # "हैंडपंप का निर्माण नहीं, केवल मरम्मत ...": the "केवल" clause keeps "हैंडपंप का"; only the word
            # before "नहीं" is swapped.
            kept = " ".join(normalise(piece).split()[:-2]) if _only_after(pieces, j) else ""
        else:
            put_off = last_refusal is not None and _puts_off(piece, last_refusal)
            promise = max(promise, overlap(last_refusal) if put_off else overlap(f"{kept} {piece}"))
            kept = ""
    if promise >= refusal:  # a tie keeps the promise, as before refusals were read
        return "promise"
    # The refusal is about other work ("नाली साफ कराई जा चुकी है, नया पाइप नहीं डाला जाएगा"): a claim
    # naming more of the demand decides.
    if claim > refusal and names_work:
        return "promise" if promise >= 0 else "claim"
    return "refusal"


def speaks_of_future(sentence: str) -> bool:
    """Does the sentence promise or refuse anything (for the choice between sentences in offline.py)?"""
    return bool(_SENT_FOR_TEST.search(normalise(sentence))) or any(
        _piece_kind(p) in ("promise", "refusal", "assure") for p in _pieces(sentence))
