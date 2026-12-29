"""The lowest layer of the Hindi text helpers: normalise(), stemming, future verb forms and clauses.

hindi_text, hindi_claims and hindi_dates all build on these, and this file imports none of them,
so there is no import cycle. Import from backend.hindi_text, which re-exports every public name;
a name with a leading underscore is shared only between the backend/hindi_*.py files.
"""
import functools
import os
import re
import unicodedata
from typing import Optional

# Spelling variants people and models swap freely:
# chandrabindu -> anusvara (हाँ = हां), and the nukta dot is dropped (ड़ = ड, ज़ = ज).
_VARIANTS = {"\u0901": "\u0902", "\u093c": ""}


def normalise(text: str) -> str:
    """Canonical form for comparing text.

    Drops invisible format characters (zero-width, soft hyphen, direction marks),
    turns every punctuation mark and space (including । and ॥) into one space,
    and writes Devanagari digits as 0-9 (१५ = 15).
    """
    out = []
    for ch in unicodedata.normalize("NFD", text or ""):
        ch = _VARIANTS.get(ch, ch)
        if not ch:
            continue
        category = unicodedata.category(ch)
        if category == "Cf":
            continue
        if category[0] in "PZ" or category == "Cc" or ch == "|":  # "|" is often typed for "।"
            out.append(" ")
        elif "\u0966" <= ch <= "\u096f":
            out.append(str(ord(ch) - 0x966))
        else:
            out.append(ch)
    return " ".join(unicodedata.normalize("NFC", "".join(out)).split()).casefold()


def _last_words(text: str, start: int, end: int, n: int = 2) -> list[str]:
    """The last n words of text[start:end], read backwards (no copy of a long sentence)."""
    words, j = [], end
    while len(words) < n:
        while j > start and text[j - 1].isspace():
            j -= 1
        i = j
        while i > start and not text[i - 1].isspace():
            i -= 1
        if i == j:
            break
        words.insert(0, text[i:j])
        j = i
    return words


# ---------- stemming ----------

# Hindi suffixes removed before comparing words ("नालियों" -> "नाल" = "नाली" -> "नाल").
SUFFIXES = sorted(normalise("ियों ियाँ ाओं ाएँ ुओं ाकर ाने ाना ाती ाता ाते ाई ाए ाया ों ें ीं ाँ कर ने ना नी ता ती ते ा ी े ो ि").split(),
                  key=len, reverse=True)


def stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 2:
            return word[: -len(suffix)]
    return word


def same_word(a: str, b: str) -> bool:
    """Same word up to a Hindi suffix: equal stems, or a long shared start (निर्माण ~ निर्मित)."""
    sa, sb = stem(a), stem(b)
    if a == b or sa == sb:
        return True
    common = len(os.path.commonprefix([sa, sb]))
    return common >= 3 and common >= 0.7 * max(len(sa), len(sb))


# ---------- promises: future verb forms ----------
# One word at a time; whole promise phrases (is_future) are in hindi_dates.py.
# A future verb, with the spellings found in reports ("जावेगी", "जायगा", "जाऐगी", "जाएगें").
FUTURE_VERBS = set(normalise("जाएगा जाएगी जाएंगे जाएंगी जायेगा जायेगी जायेंगे जायेंगी जावेगा जावेगी जावेंगे जायगा "
                             "जायगी जाऐगा जाऐगी जाऐंगे जाऐंगी जाएगें जायेगें जावेंगी जावेगें करेगा करेगी करेंगे").split())
# Any other future form, by its ending: "बिछवाएगा", "शीघ्र बिछेगी", "कनेक्शन मिलेगा". A few nouns share
# the ending ("मनरेगा", "मेगा शिविर"); "सकेगा" (can) is handled apart, like "होगा".
_FUTURE_ENDINGS = ("एगा", "एगी", "एंगे", "एंगी", "एगें", "येगा", "येगी", "येंगे", "येंगी", "येगें",
                   "\u0947गा", "\u0947गी", "\u0947ंगे", "\u0947ंगी", "\u0947गें")
_HOGA = ("होगा", "होगी", "होंगे")
_CAN = ("सकेगा", "सकेगी", "सकेंगे", "सकेंगी")
_NOT_FUTURE = {normalise(w) for w in ("मनरेगा", "नरेगा", "मेगा", "ओमेगा")} | set(_CAN)


@functools.lru_cache(maxsize=4096)
def _is_future_word(word: str) -> bool:
    """A future verb form (word already normalised): "जाएगा", "करेगा", "बिछवाएगा", "मिलेगी"."""
    if word in FUTURE_VERBS:
        return True
    return word not in _NOT_FUTURE and any(len(word) > len(e) and word.endswith(e) for e in _FUTURE_ENDINGS)


@functools.lru_cache(maxsize=4096)  # called for every word of every clause; a report repeats its words
def _ends_promise(word: str) -> bool:
    """A normalised word that closes a promise clause: a future verb, "होगा" or "सकेगा"."""
    return _is_future_word(word) or word in _HOGA or word in _CAN


# ---------- clauses inside one sentence ----------
# Clause breaks: comma, semicolon, ": ", " - ", and a joiner (तथा, एवं, और, व, साथ ही, जबकि, किंतु,
# परंतु, लेकिन; the joiner stays with the clause after it). A clause also ends after each future verb,
# so two promises never share one clause ("... शीघ्र कराया जाएगा नल कनेक्शन दिनांक ... तक दिए जाएंगे").
_JOINERS = "तथा|एवं|एवम्|और|व|साथ ही|जबकि|किंतु|किन्तु|परंतु|परन्तु|लेकिन"
_CLAUSE_BREAK = re.compile(rf"[,;]|:\s|\s-\s|\s+(?=(?:{_JOINERS})\s)")
_FINITE = set(normalise("है हैं था थी थे गया गई गयी गए गये गईं गयीं हुआ हुई हुए होगा होगी होंगे चुका चुकी चुके "
                        "रहा रही रहे प्रस्तावित").split())


def _after_promises(piece: str) -> list[str]:
    """The piece cut after each future verb ("... जाएगा | नल कनेक्शन ... दिए जाएंगे")."""
    out, start = [], 0
    for match in re.finditer(r"\S+", piece):
        if any(_ends_promise(w) for w in normalise(match.group()).split()):
            out.append(piece[start:match.end()])
            start = match.end()
    return out + [piece[start:]]


def clause_pieces(sentence: Optional[str]) -> list[str]:
    """The sentence cut at every clause break (see _CLAUSE_BREAK), with nothing merged. Unlike clauses(),
    a piece without a verb stays apart: "मरम्मत अभी पूर्ण नहीं, कराई जाएगी" gives two pieces."""
    return _CLAUSE_BREAK.split(sentence or "")


def is_finite(word: str) -> bool:
    """A normalised finite verb or auxiliary ("है", "गई", "हुई", "होगा", "चुका" ...), see _FINITE."""
    return word in _FINITE


def clauses(sentence: Optional[str]) -> list[str]:
    """The sentence cut into clauses (see _CLAUSE_BREAK). A piece without a verb ("दिनांक ... तक,",
    "बुखार और") stays with the next piece, so a date or a subject is never cut off from its verb."""
    out, carry = [], ""
    for part in _CLAUSE_BREAK.split(sentence or ""):
        for piece in _after_promises(part):
            carry = f"{carry} {piece.strip()}".strip()
            words = normalise(piece).split()
            if any(w in _FINITE or _ends_promise(w) for w in words):
                out.append(carry)
                carry = ""
    if carry:
        out[-1:] = [f"{out[-1]} {carry}"] if out else [carry]
    return [c for c in out if normalise(c)]


def quote_clauses(sentence: Optional[str], quote: Optional[str]) -> list[str]:
    """The clauses of the sentence that hold part of the quote (all clauses if it cannot be placed)."""
    parts = clauses(sentence)
    norm = [normalise(c) for c in parts]
    q = normalise(quote or "")
    pos = f" {' '.join(norm)} ".find(f" {q} ")
    if not q or pos < 0:
        return parts
    out, offset = [], 0
    for clause, n in zip(parts, norm):
        if offset < pos + len(q) and pos < offset + len(n):
            out.append(clause)
        offset += len(n) + 1
    return out or parts
