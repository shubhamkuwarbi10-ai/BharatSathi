"""Small Hindi text helpers shared by the evidence check, the code rules and the offline rules.

Everything compares text after normalise(), so spacing, punctuation and common
spelling variants never decide a result.

Import every helper from this file: it re-exports the names of the other three.
- hindi_core.py: normalise(), stemming, future verb forms, clauses (the layer the others build on)
- hindi_claims.py: work-claim forms (claims_work_done)
- hindi_dates.py: promises and promised dates (is_future, promised_date, promise_date_kind, ...)
- this file: report sentences, content words, synonyms, keyword demand type
"""
import re

from .hindi_claims import _E, _PARTICIPLE_NOUN, _PASSIVE, _W, _work_participles
from .hindi_core import _ends_promise, _last_words, normalise, same_word

# Re-exported: rules.py, checker.py, the offline provider, eval/ and tests/ import these from here.
from .hindi_claims import NOT_WORK_BEFORE, claims_partial_work, claims_work_done  # noqa: F401
from .hindi_core import FUTURE_VERBS, SUFFIXES, clause_pieces, clauses, is_finite, quote_clauses, stem  # noqa: F401
from .hindi_dates import is_future, is_vague_future, promise_date_kind, promised_date  # noqa: F401

# ---------- report sentences ----------
# A report sentence ends at । ॥ ! | (typed for ।), at ? (but not the OCR mark "[?]"), at an ellipsis
# ("…" or two or more dots, even glued to the next word: "है...नाली") and at a full stop followed by a
# space. A line break is NOT a sentence end: printed and photographed reports wrap lines in the middle
# of a sentence. A date never splits (no space after its dots).
_SENTENCE_END = re.compile(r"[\u0964\u0965!|]+|(?<!\[)\?+(?!\])|\u2026+|\.{2,}|\.(?=\s|$)")
# A full stop after one of these short forms is an abbreviation, not a sentence end.
_ABBREVIATIONS = {
    "सं", "क्र", "श्री", "श्रीमती", "डॉ", "डा", "नं", "पृ", "मो", "कु", "स्व", "दि", "ता",  # संख्या, क्रमांक, ...
    "रु",   # रुपये: "रु. 45,000 की लागत से"
    "मा",   # माननीय: "मा. उच्च न्यायालय"
    "प्रा",  # प्राथमिक: "प्रा. वि." (प्राथमिक विद्यालय)
    "वि",   # विद्यालय / विभाग / विकास: "प्रा. वि.", "लो. नि. वि."
    "ग्रा",  # ग्राम: "ग्रा. पं." (ग्राम पंचायत)
    "पं",   # पंचायत / पंडित: "ग्रा. पं."
    "जि",   # जिला: "जि. पं." (जिला पंचायत)
    "उ",    # उत्तर: "उ. प्र." (उत्तर प्रदेश)
    "नि",   # निवासी / निर्माण: "नि. ग्राम ...", "लो. नि. वि."
    "ई",    # ईस्वी / इंजीनियर: "2026 ई. में", "जे. ई."
    # Office names that also come alone ("अधि. अभियंता"); none of them ends a Hindi sentence.
    # "ए" and "क" start "ए. ई." (सहायक अभियंता) and "क. अभि." (कनिष्ठ अभियंता): the chain rule
    # below no longer looks ahead, so they are listed.
    "लो", "जे", "एस", "डी", "एम", "अधि", "अभि", "अ", "खं", "न", "पा", "ए", "क",
}
# Short words that end many Hindi sentences: a full stop after one of them is a real end.
_SENTENCE_FINAL = set("है हैं था थी थे हो हुआ हुई हुए हुईं गई गईं गया गए गयी गये गयीं दी दिया दिए दिये की "
                      "किया किए किये ली लिया लिए जाए जाएं सके रहा रही रहे होगा होगी नहीं "
                      # More short verb forms ("हो चुकी.", "संपर्क करें.", "सूचना मिली."): a dotted
                      # office name after them ("जे. ई. द्वारा ...") starts a NEW sentence.
                      "चुका चुकी चुके सका सकी जाता जाती जाते पाया मिला मिली लगा आया आई करें दें लें जाये".split())
_FINAL = {normalise(w) for w in _SENTENCE_FINAL}


def _is_devanagari_letters(part: str) -> bool:
    """Non-empty and only Devanagari letters and signs (no digits, no Latin, no brackets)."""
    return bool(part) and all("\u0900" <= ch <= "\u097f" and not ch.isdigit() for ch in part)


def _is_short(word: str) -> bool:
    """A short Devanagari form (at most 4 code points, no digits) that is not a sentence-final word."""
    return _is_devanagari_letters(word) and len(word) <= 4 and word not in _SENTENCE_FINAL


def _is_short_dotted(word: str) -> bool:
    """"वि." or "कि.मी.": short Devanagari forms, each followed by a full stop."""
    return word.endswith(".") and all(_is_short(p) for p in word[:-1].split("."))


def _ends_sentence(word: str) -> bool:
    """A word after which a full stop is surely a sentence end: a listed verb form or a future verb."""
    parts = normalise(word).split()
    return bool(parts) and (parts[-1] in _FINAL or _ends_promise(parts[-1]))


def _is_abbreviation(words: list[str]) -> bool:
    """Is the word just before a full stop an abbreviation (so the stop does not end the sentence)?

    words: the last two words before the stop. Yes for a listed short form ("सं", "रु"), a dotted one
    made of short parts ("कि.मी", "उ.प्र"), or an unlisted short form right after a dotted short form
    ("ग्रा. वि. अ."). A short form BEFORE a dotted one is not enough: "हो चुकी. जे. ई. ..." and
    "संपर्क करें. रु. 5000 ..." are two sentences. No for a number, a bracket or a sentence-final word.
    """
    if not words:
        return False
    last = words[-1]
    if any(ch.isdigit() or ch in "()[]{}" for ch in last):
        return False  # "दिनांक 18.12.2026. अगला वाक्य", "(दिनांक 18.12.2026)."
    if last in _ABBREVIATIONS:
        return True
    if "." in last:  # "कि.मी", "प्रा.वि"
        return all(_is_devanagari_letters(p) and len(p) <= 4 for p in last.split("."))
    return _is_short(last) and len(words) == 2 and _is_short_dotted(words[0])


def _split(report: str) -> list[tuple[str, bool]]:
    """(sentence, soft) pairs in order. soft = the sentence ended at a full stop after a word that does
    not end Hindi sentences ("J.E", "जिलाधि", "सहा"): it may be ONE sentence cut at an unknown
    abbreviation, so rule_context reads across it. Being generous is safe: the rules only gain text."""
    text = report or ""
    parts, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        soft = False
        if match.group() == ".":
            words = _last_words(text, start, match.start())
            if _is_abbreviation(words):
                continue
            soft = bool(words) and not _ends_sentence(words[-1])
        parts.append((text[start:match.start()].strip(), soft))
        start = match.end()
    parts.append((text[start:].strip(), False))
    return [(s, soft) for s, soft in parts if s]


def report_sentences(report: str) -> list[str]:
    """The report's sentences, raw text, in order."""
    return [s for s, _ in _split(report)]


def rule_context(sentence: str, report: str) -> str:
    """The sentence plus its neighbours across a soft end, for the code rules only.

    "... मरम्मत सहा. अभियंता ..." splits after "सहा"; a quote from the part before the cut must not
    hide a work claim after it. Reading more text can only make a rule fire (the safe side);
    quotes are still checked against the single sentence.
    """
    parts = _split(report)
    texts = [s for s, _ in parts]
    if sentence not in texts:
        return sentence
    first = last = texts.index(sentence)
    while first > 0 and parts[first - 1][1]:
        first -= 1
    while last < len(parts) - 1 and parts[last][1]:
        last += 1
    return ". ".join(texts[first:last + 1])


def rule_units(report: str) -> list[str]:
    """Every sentence of the report with its soft neighbours joined: what rule_context gives each piece,
    in one pass (the checker's safety net reads every one of them)."""
    units, current = [], []
    for sentence, soft in _split(report):
        current.append(sentence)
        if not soft:
            units.append(". ".join(current))
            current = []
    if current:
        units.append(". ".join(current))
    return units


# ---------- word lists ----------

# Words too common to tell sentences apart. Place words are here too:
# "गली" or "ग्राम" says where, not what was asked.
STOPWORDS = set(normalise("""
का की के को में से पर है हैं था थी थे हो होना होने हुआ हुई हुए और तथा एवं या भी तो ही कि यह वह ये वे
इस उस इन उन इसे उसे इसका इसकी इसके उसका उसकी उसके इन्हें उन्हें एक लिए हेतु द्वारा किया किए गई गया गए
गयी कर करना करने करें कराना कराने कराया कराई करवाना करवाई जाए जाएं जाता जाती जाते जा रहा रही रहे अब
अभी तक साथ बताया बताना बताई बताएं क्या कब कौन किस किन क्यों कैसे हमारे हमारी हमारा हम मेरे मेरी मेरा
मैं मुझे हमें आप अपने अपनी अपना जो जब सभी पूरा पूरी पूरे बहुत नहीं न दिया दी दिए देना देने दें प्रति
वाले वाली वाला ने लेकिन परंतु अतः उक्त प्रकरण शिकायत शिकायतकर्ता आवेदक संबंध आख्या आधार क्रम
कार्य काम कृपया महोदय जी चाहिए रूप ओर तरफ बारे अनुसार फिर यहाँ वहाँ कभी कुछ कोई सकता सकती सकते
जिससे जिसमें जिसे ताकि जबकि क्योंकि रहता रहती रहते हर बाद पहले
ग्राम गाँव गली मोहल्ला मोहल्ले वार्ड बस्ती क्षेत्र शहर कस्बा कस्बे
""").split())

# Everyday word in a complaint -> official word a report uses for the same thing.
SYNONYMS = {
    "पानी": ("जल", "जलापूर्ति", "पेयजल"), "सप्लाई": ("आपूर्ति", "जलापूर्ति"), "बिजली": ("विद्युत",),
    "ट्रांसफार्मर": ("परिवर्तक",), "कनेक्शन": ("संयोजन",), "सड़क": ("मार्ग",), "पैसा": ("धनराशि", "राशि"),
    "तारीख": ("तिथि",), "साल": ("वर्ष",), "महीना": ("माह",), "महीने": ("माह",), "रोज़": ("प्रतिदिन",),
    "स्कूल": ("विद्यालय",), "दवाई": ("दवा", "औषधि"), "दवा": ("औषधि",), "अध्यापक": ("शिक्षक",),
    "शिक्षक": ("अध्यापक",), "कर्मचारी": ("कर्मी",), "कार्रवाई": ("कार्यवाही",), "जाँच": ("परीक्षण",),
    "गलती": ("त्रुटि",), "सुधार": ("संशोधन",), "मंजूर": ("स्वीकृत",), "सूची": ("विवरण",),
    "खर्च": ("व्यय",), "कूड़ा": ("कचरा",), "डॉक्टर": ("चिकित्सक",), "अस्पताल": ("चिकित्सालय",),
    "जमीन": ("भूमि",), "मेड़": ("सीमा",), "दर्ज": ("पंजीकृत",), "एफआईआर": ("मुकदमा", "अभियोग", "प्राथमिकी"),
}

# A demand with one of these asks for information; all other demands ask for action (see demand_type).
# "संख्या" is NOT a marker: it is mostly an ID ("वार्ड संख्या 9", "खसरा संख्या") inside a work request.
# "बताई जाए" / "बताए जाएं" are not markers either: "मरम्मत कराकर की गई कार्यवाही बताई जाए" asks for work.
INFO_MARKERS = ("जानकारी", "सूची", "स्थिति", "बताया जाए", "बताना", "बताएं", "कब",
                "कब तक", "क्यों", "कितना", "कितनी", "कितने", "विवरण", "सूचना", "कारण", "किस", "किन", "कौन",
                "क्या", "या नहीं", "समय", "तारीख", "तिथि")
# "समय पर आना" (come on time) asks for action, not for the time; removed before the info check.
NOT_INFO_PHRASES = ("समय पर", "समय से")


# ---------- word helpers ----------
# stem() and same_word() are in hindi_core.py (the claim rules need them too).

def has_phrase(text: str, phrases) -> bool:
    """True if any phrase appears in the text as whole words."""
    padded = f" {normalise(text)} "
    return any(f" {normalise(p)} " in padded for p in phrases)


def content_words(text: str) -> list[str]:
    return [w for w in normalise(text).split() if w not in STOPWORDS and len(w) > 1]


def alternatives(word: str) -> list[str]:
    """The word plus its official synonyms."""
    alts = [word]
    for key, official in SYNONYMS.items():
        if same_word(word, normalise(key)):
            alts += [normalise(o) for o in official]
    return alts


def word_in(word: str, text_words: list[str]) -> bool:
    """Is the word (or an official synonym of it) among the text's words?"""
    return any(same_word(a, w) for a in alternatives(word) for w in text_words)


def mentions(demand: str, text: str) -> bool:
    """Does the text talk about the demand (shares a content word or a synonym)?"""
    words = content_words(text)
    return any(word_in(d, words) for d in content_words(demand))


def subject_words(demand: str) -> list[str]:
    """The demand's content words without the question words: "सड़क", "मरम्मत" for "सड़क की मरम्मत
    की स्थिति क्या है"."""
    return [w for w in content_words(demand) if not has_phrase(w, INFO_MARKERS)]


# A request that work be done, joined to a request for news ("हैंडपंप की मरम्मत कराई जाए तथा इसकी सूचना
# दी जाए", "ट्रांसफार्मर बदलवाया जाए और बताया जाए"): the work part makes the demand "action". The verb must
# follow a work word or be a work verb itself, so "जानकारी उपलब्ध कराई जाए" stays information.
# Built from the work-claim pieces in hindi_claims.py.
_WORK_REQUEST = re.compile(
    rf"{_W}(?:{_PARTICIPLE_NOUN} (?:{_PASSIVE}|करा(?:ई|यी|या|ए|ये)|की|किया|किए|किये)"
    rf"|(?:लगवा|बनवा|बिछवा|बदलवा|हटवा|भरवा)(?:ई|यी|या|ए|ये)|बदल(?:ा|ी|े)) (?:जाए|जाये|जाएं|जायें|जाय){_E}")


def demand_type(demand: str) -> str:
    """"information" if the demand asks for facts, a list or a status; else "action".

    A work participle makes it "action" whatever else it asks ("मरम्मत करा कर जानकारी दी जाए",
    "हैंडपंप बदलवाकर सूचना दी जाए"): the work comes first, so only the citizen can say it was done.
    """
    text = normalise(demand)
    if next(_work_participles(text), None) or _WORK_REQUEST.search(text):
        return "action"
    for phrase in NOT_INFO_PHRASES:
        text = f" {text} ".replace(f" {normalise(phrase)} ", " ").strip()
    return "information" if has_phrase(text, INFO_MARKERS) else "action"
