"""The held-out test cases must not leak into the prompts or the offline rules.

If a phrase or date that appears only in data/cases/test is copied into a prompt example or
a keyword list, the test score stops measuring anything. Phrases that also occur in the dev
cases (stock lines like "अतः प्रकरण निस्तारित किया जाता है") are allowed.

Four checks: Hindi 4-word phrases, dates in any common format, and English 5-word phrases
from the test cases' English fields ("why" rationales) against the code's English text; and dates
alone against the unit tests (tests/*.py).
A phrase is allowed only with an entry (EN_ALLOWED / HI_ALLOWED) that names the dev case behind it;
a date in a unit test only with an entry in TEST_DATE_ALLOWED that gives its reason.
3-word Hindi phrases were tried too, but on the current files they flag only stock Hindi
("किया गया है", "जा रहा है") that happens to be missing from dev, so they are not checked.
"""
import functools
import json
import re

import pytest

from backend.config import ROOT
from backend.hindi_text import normalise

N = 4  # a 4-word Hindi phrase is specific enough to be a copy, not a coincidence
EN_N = 5  # English rationales reuse stock words ("the report says"), so 5 words, not 4
# Every file whose text reaches the model (prompts, schemas, the provider, the checker's retry
# hint) or decides a label (offline rules, text helpers, code rules).
CHECKED_FILES = ["backend/prompts.py", "backend/providers/offline.py", "backend/hindi_text.py", "backend/rules.py",
                 "backend/checker.py", "backend/schemas.py", "backend/providers/anthropic_llm.py",
                 "backend/hindi_core.py", "backend/hindi_claims.py", "backend/hindi_dates.py",
                 "backend/providers/offline_answers.py", "backend/providers/offline_promises.py"]
# The model's and the rules' instructions in English (checker.py sends an English retry hint;
# schemas.py and anthropic_llm.py hold the field descriptions and calls sent to the model).
EN_CHECKED_FILES = ["backend/prompts.py", "backend/providers/offline.py", "backend/checker.py",
                    "backend/schemas.py", "backend/providers/anthropic_llm.py", "backend/providers/offline_answers.py", "backend/providers/offline_promises.py"]
EN_FIELDS = ("why", "notes", "title")  # English text in a case file (only "why" holds English today)

# English 5-word phrases that may appear although only a test rationale has them, because a dev
# case supports the same rule. Every entry must name that dev case. Empty: nothing is flagged.
EN_ALLOWED: dict[str, str] = {}

# Unit tests do not reach the model, but a test-only date in one is a sign that test-case text went into
# the tuning loop. Dates only: unit tests share stock 4-word Hindi phrases with test cases by chance.
TEST_FILES = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").glob("*.py"))
# Test-only dates allowed in ONE unit-test file, each with the reason it is no copy (e.g. an invented
# date that happens to match a test case). Format, date as "d.m.yyyy":
#   ("tests/test_x.py", "7.3.2028"): "invented for the date-format test, not taken from a case",
# Empty: nothing is flagged (the one known date, in tests/test_offline.py, was replaced by its owner).
TEST_DATE_ALLOWED: dict[tuple[str, str], str] = {}

# Hindi 4-word phrases allowed in ONE file although only a test case has them word for word,
# because a dev case has the same generic phrase in another form. Each entry names that dev case
# and its text; test_allowed_phrases_have_dev_support checks the dev case really holds it. Format:
#   ("backend/checker.py", "<4-word phrase>"): ("dev_002", "<the dev case's wording>"),
# Empty: nothing is flagged (checker.py's old comment example was reworded by its owner).
HI_ALLOWED: dict[tuple[str, str], tuple[str, str]] = {}


# The held-out split is gitignored (kept only on the team's computers): without it there is nothing to check.
pytestmark = pytest.mark.skipif(not any((ROOT / "data" / "cases" / "test").glob("*.json")),
                                reason="data/cases/test is not on this computer (it is gitignored)")


# ---------- reading the cases ----------

def _cases(split):
    for path in sorted((ROOT / "data" / "cases" / split).glob("*.json")):
        yield json.loads(path.read_text(encoding="utf-8-sig"))


def case_texts(split):
    """The Hindi text of every case: complaint, report, title, gold demands and quotes."""
    for case in _cases(split):
        yield case["complaint"]
        yield case["report"]
        yield case.get("title") or ""
        for d in case["gold_demands"]:
            yield d["demand_hi"]
            yield d["quote"] or ""


def english_texts(split):
    for case in _cases(split):
        yield from (case.get(k) or "" for k in EN_FIELDS)
        for d in case["gold_demands"]:
            yield from (d.get(k) or "" for k in EN_FIELDS)


# ---------- phrases ----------

def ngrams(text, n=N):
    words = normalise(text).split()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def english_ngrams(text, n=EN_N):
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", (text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


# ---------- dates ----------
# A leaked date must be caught however it is written (examples use the invented date of the tests
# below): 07.03.2028 = 7.3.2028 = 07/03/28 = 2028-03-07 = ०७.०३.२०२८ = 07.  03.  2028 = 7 मार्च 2028 =
# 7-Mar-2028 = 7.Mar.2028 = 7/मार्च/2028 = 7मार्च2028 = 07 मार्च सन् 2028 = 7 मार्च 28 = 07 मार्च '28 =
# March 7th, 2028 = 7th of March 2028 = March the 7th, 2028 = मार्च 7, 2028 = मार्च 7, 28.
# Every date becomes one canonical "day.month.year".
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# Numeric dates: spaces may stand on either side of the separator ("07.  03.  2028"), but not a line
# break, so a number ending one line and another starting the next never pair up.
_SEP = r"[^\S\n]*[./-][^\S\n]*"
_DMY = re.compile(rf"(?<!\d)(\d{{1,2}}){_SEP}(\d{{1,2}}){_SEP}(\d{{4}}|\d{{2}})(?!\d)")
_YMD = re.compile(rf"(?<!\d)(\d{{4}}){_SEP}(\d{{1,2}}){_SEP}(\d{{1,2}})(?!\d)")
# Dates with a month name. \w misses Devanagari vowel signs in Python's re, so the month word uses
# an explicit range; non-month words are dropped later (_MONTHS), which is what keeps the loose
# joins below from false alarms. Parts are joined by spaces, a comma, a hyphen, a dot or a slash,
# or, where digits meet letters, by nothing ("7मार्च2028"); "of" / "the" may stand before the month
# or day, "सन्" / "सन" or an apostrophe ("'28") before the year.
_MONTH = r"([\u0900-\u097fA-Za-z]+)\.?"
_GAP = r"\s*(?:[,./-]\s*)?"  # may be empty: only between digits and a month word
_GAP1 = r"(?:\s*[,./-]\s*|\s+)"  # never empty: else "मार्च 2028" would read as day 20, year 28
_SAN = r"(?:सन्?\.?\s+)?['\u2019]?"
_YEAR = r"(\d{4}|\d{2})(?!\d)"
_D_MONTH_Y = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?{_GAP}(?:(?:of|the)\s+)?{_MONTH}{_GAP}{_SAN}{_YEAR}")
# Month first, as English text writes it ("March 7, 2028", "Mar 7th 2028", "मार्च 7, 2028").
_MONTH_D_Y = re.compile(rf"(?<![\u0900-\u097fA-Za-z]){_MONTH}{_GAP}(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?{_GAP1}{_SAN}{_YEAR}")
_MONTH_NAMES = [
    "जनवरी january jan", "फरवरी फ़रवरी february feb", "मार्च march mar", "अप्रैल अप्रेल april apr",
    "मई may", "जून june jun", "जुलाई july jul", "अगस्त august aug", "सितंबर सितम्बर september sep sept",
    "अक्टूबर अक्तूबर october oct", "नवंबर नवम्बर november nov", "दिसंबर दिसम्बर december dec",
]
_MONTHS = {normalise(name): i for i, names in enumerate(_MONTH_NAMES, 1) for name in names.split()}


def _canonical(day, month, year):
    day, month, year = int(day), int(month), int(year)
    if year < 100:
        year += 2000  # "07/03/28": all case dates are in the 2000s
    return f"{day}.{month}.{year}" if 1 <= day <= 31 and 1 <= month <= 12 else None


def dates(text):
    """Every date in the text as "d.m.yyyy" (no leading zeros), whatever its format."""
    text = (text or "").translate(_DEVANAGARI_DIGITS)
    found = {_canonical(d, m, y) for d, m, y in _DMY.findall(text)}
    found |= {_canonical(d, m, y) for y, m, d in _YMD.findall(text)}
    found |= {_canonical(d, _MONTHS[normalise(m)], y) for d, m, y in _D_MONTH_Y.findall(text)
              if normalise(m) in _MONTHS}
    found |= {_canonical(d, _MONTHS[normalise(m)], y) for m, d, y in _MONTH_D_Y.findall(text)
              if normalise(m) in _MONTHS}
    return found - {None}


# ---------- what only the test split has ----------

@functools.lru_cache(maxsize=1)  # the case files do not change during a run; many checks use this
def only_in_test():
    test_text, dev_text = list(case_texts("test")), list(case_texts("dev"))
    grams = set().union(*map(ngrams, test_text)) - set().union(*map(ngrams, dev_text))
    days = set().union(*map(dates, test_text)) - set().union(*map(dates, dev_text))
    return grams, days


def english_only_in_test():
    test_text, dev_text = list(english_texts("test")), list(english_texts("dev"))
    return set().union(*map(english_ngrams, test_text)) - set().union(*map(english_ngrams, dev_text))


# ---------- the checks ----------

@pytest.mark.parametrize("path", CHECKED_FILES)
def test_no_test_case_phrase_or_date_in_code(path):
    grams, days = only_in_test()
    source = (ROOT / path).read_text(encoding="utf-8")
    allowed = {phrase for file, phrase in HI_ALLOWED if file == path}
    leaked = sorted((ngrams(source) & grams) - allowed) + sorted(dates(source) & days)
    assert not leaked, f"{path} contains text from the held-out test cases: {leaked}"


@pytest.mark.parametrize("path", TEST_FILES)
def test_no_test_case_date_in_unit_tests(path):
    _, days = only_in_test()
    source = (ROOT / path).read_text(encoding="utf-8")
    allowed = {day for file, day in TEST_DATE_ALLOWED if file == path}
    if path == "tests/test_no_test_leak.py":  # this file names every allowed date in TEST_DATE_ALLOWED
        allowed |= {day for _, day in TEST_DATE_ALLOWED}
    leaked = sorted((dates(source) & days) - allowed)
    assert not leaked, (f"{path} contains a date that only the held-out test cases have: {leaked}. "
                        "Use an invented or dev-case date, or add an entry with its reason to TEST_DATE_ALLOWED.")


def test_date_allow_list_is_well_formed():
    for (path, day), reason in TEST_DATE_ALLOWED.items():
        assert path in TEST_FILES and dates(day) == {day} and reason.strip(), (path, reason)


def test_allowed_phrases_have_dev_support():
    dev = {case["id"]: " ".join(normalise(t) for t in (case["complaint"], case["report"])) for case in _cases("dev")}
    for (path, phrase), (case_id, dev_text) in HI_ALLOWED.items():
        assert path in CHECKED_FILES and len(normalise(phrase).split()) == N, phrase
        assert f" {normalise(dev_text)} " in f" {dev[case_id]} ", (phrase, case_id)


@pytest.mark.parametrize("path", EN_CHECKED_FILES)
def test_no_test_case_rationale_in_code(path):
    source = (ROOT / path).read_text(encoding="utf-8")
    leaked = sorted((english_ngrams(source) & english_only_in_test()) - set(EN_ALLOWED))
    assert not leaked, f"{path} contains English wording from the held-out test rationales: {leaked}"


def test_dates_are_compared_in_one_format():
    # An invented date, written many ways.
    forms = ["07.03.2028", "7.3.2028", "07/03/28", "7-3-2028", "2028-03-07", "०७.०३.२०२८",
             "7 मार्च 2028", "७ मार्च, २०२८", "7 March 2028", "7th Mar 2028",
             # month first (English text), hyphens, "सन्", spaces after the dots, 2-digit year
             "March 7, 2028", "Mar 7, 2028", "March 7th, 2028", "Mar. 7 2028", "7-Mar-2028", "7-मार्च-2028",
             "07 मार्च सन् 2028", "7 मार्च, सन 2028 ई.", "मार्च 7, 2028", "07. 03. 2028", "07 . 03 . 2028",
             "7 मार्च 28",
             # "of" / "the", dots and slashes around the month, no space, an apostrophe year, many
             # spaces in a numeric date, month first with a 2-digit year
             "7th of March 2028", "March the 7th, 2028", "the 7th of March, 2028", "7.Mar.2028", "7/मार्च/2028",
             "7मार्च2028", "07 मार्च '28", "07 March \u201928", "07.  03.  2028", "मार्च 7, 28", "Mar 7 28"]
    for form in forms:
        assert dates(f"पानी दिनांक {form} से छोड़ा जाएगा") == {"7.3.2028"}, form
    assert dates("पत्रांक 123/जल/2026-27, सं. 45, कि.मी. 2.5, धारा 3.4") == set()  # not dates
    assert dates("31.02.2027 99/99/2027") == {"31.2.2027"}  # month 99 is no date
    assert dates("Section 3, 2026; step 5, 2027; विभाग 4, 2027") == set()  # a word that is no month
    # A month and a year with no day is no date (never "20 March 2028"); nor is a code-like "jan2027"
    # or a number at a line end followed by one on the next line.
    assert dates("मार्च 2028 में, March 2028, जनवरी, 2027; jan2027 mar28 123मार्च2028") == set()
    assert dates("कुल 7.\n3.\n2028 तक") == set()


def test_a_leaked_test_date_is_caught_in_any_format():
    # Take one date that only the test cases contain and write it the other ways: the check must
    # still see it. Failures name the form, never the date itself.
    _, days = only_in_test()
    if not days:
        pytest.skip("no test-only dates")
    day, month, year = (int(x) for x in sorted(days)[0].split("."))
    names = _MONTH_NAMES[month - 1].split()
    month_hi, english = names[0], [w.capitalize() for w in names if w.isascii()]
    full, short = english[0], english[-1]
    forms = {
        "d.m.yyyy": f"{day}.{month}.{year}", "dd/mm/yy": f"{day:02d}/{month:02d}/{year % 100:02d}",
        "yyyy-mm-dd": f"{year}-{month:02d}-{day:02d}",
        "Devanagari digits": f"{day:02d}.{month:02d}.{year}".translate(str.maketrans("0123456789", "०१२३४५६७८९")),
        "d Hindi-month yyyy": f"{day} {month_hi} {year}", "Month d, yyyy": f"{full} {day}, {year}",
        "Mon d, yyyy": f"{short} {day}, {year}", "Month dth, yyyy": f"{full} {day}th, {year}",
        "d-Mon-yyyy": f"{day}-{short}-{year}", "d-Hindi-month-yyyy": f"{day}-{month_hi}-{year}",
        "dd Hindi-month सन् yyyy": f"{day:02d} {month_hi} सन् {year}",
        "Hindi-month d, yyyy": f"{month_hi} {day}, {year}", "dd. mm. yyyy": f"{day:02d}. {month:02d}. {year}",
        "d Hindi-month yy": f"{day} {month_hi} {year % 100:02d}",
        "dth of Month yyyy": f"{day}th of {full} {year}", "Month the dth, yyyy": f"{full} the {day}th, {year}",
        "d.Mon.yyyy": f"{day}.{short}.{year}", "d/Hindi-month/yyyy": f"{day}/{month_hi}/{year}",
        "dHindi-monthyyyy": f"{day}{month_hi}{year}", "dd Hindi-month 'yy": f"{day:02d} {month_hi} '{year % 100:02d}",
        "dd.  mm.  yyyy": f"{day:02d}.  {month:02d}.  {year}", "Hindi-month d, yy": f"{month_hi} {day}, {year % 100:02d}",
    }
    for name, form in forms.items():
        assert dates(f"Example: water is released from {form}.") & days, name


def test_a_copied_test_rationale_is_caught():
    test_only = english_only_in_test()
    if not test_only:
        pytest.skip("no English rationale only in test")
    phrase = sorted(test_only)[0]
    assert english_ngrams(f'LABEL_SYSTEM = """... {phrase.upper()} ..."""') & test_only
