"""The model's explanation never says the problem is solved before the citizen's हाँ (review #3).

The demand screen shows explanation_hi next to the neutral check chip, so "समाधान हो गया" there
would break the rule that only the citizen's हाँ makes a demand "समाधान हुआ". The checker replaces
such a text with the fixed text for the label. Synthetic data only; no test calls a real API.
"""
import ast
import re

import pytest

from backend.checker import check_case
from backend.config import ROOT
from backend.providers.base import Provider
from backend.rules import (CONFIRM_EXPLANATION, CONFIRM_NOTE, CONFIRM_NOTE_INFO, DEFLECTED_EXPLANATION,
                           UNVERIFIED_EXPLANATION, says_solved)
from backend.schemas import LabelledDemand, LabelOutput

REPORT = (
    "आख्या: प्रकरण की स्थलीय जाँच की गई।\n"
    "हैंडपंप की मरम्मत करा दी गई है।\n"
    "स्वीकृत सड़कों की सूची संलग्न है: सड़क संख्या 1 और सड़क संख्या 2।"
)
DEMANDS = ["हैंडपंप की मरम्मत कराई जाए", "नई नाली बनवाई जाए", "स्वीकृत सड़कों की सूची दी जाए"]
SOLVED = "रिपोर्ट के अनुसार आपकी समस्या का समाधान हो गया है।"


@pytest.mark.parametrize("text", [
    "रिपोर्ट के अनुसार आपकी समस्या का समाधान हुआ है।",
    "आपकी समस्या का समाधान हो गया है।",
    "समस्या का समाधान कर दिया गया है।",
    "विभाग ने समाधान करा दिया है।",
    "शिकायत का समाधान किया गया।",
    "समाधान हो चुका है।",
    # Found by the live test: other words for "solved", and the completed passive "किया जा चुका है".
    "आपकी समस्या का समाधान किया जा चुका है।",
    "समस्या का समाधान कराया जा चुका है।",
    "आपकी समस्या हल हो गई है।",
    "रिपोर्ट के अनुसार समस्या हल की गई है।",
    "शिकायत का निराकरण कर दिया गया है।",
    "आपकी समस्या का निराकरण हो गया है।",
    "समस्या दूर कर दी गई है।",
    "सारी समस्याएँ दूर कर दी गईं।",
    "समस्या सुलझ गई है",
    "रिपोर्ट के अनुसार आपकी समस्या सुलझा दी गई है।",
    "दोनों समस्याएँ सुलझाई जा चुकी हैं।",
    # Quote marks do not hide a claim: the label name quoted as a fact, or the report's own word quoted.
    "रिपोर्ट के अनुसार आपकी समस्या का 'समाधान हुआ' है।",
    "रिपोर्ट में इसे “समाधान हुआ” माना गया है।",
    "रिपोर्ट के अनुसार शिकायत का \"निराकरण\" कर दिया गया है।",
    "पानी की समस्या 'हल' हो गई है।",
])
def test_solved_wording_is_caught(text):
    assert says_solved(text)


@pytest.mark.parametrize("text", [
    "समस्या का समाधान नहीं हुआ है।",
    "समाधान अभी नहीं हुआ।",
    "समाधान हुआ है या नहीं, यह आप ही बता सकते हैं।",
    "समाधान कर दिया जाएगा।",
    "रिपोर्ट कहती है कि हैंडपंप ठीक कर दिया गया है। यह सच है या नहीं, यह आप ही बता सकते हैं।",
    "रिपोर्ट कहती है कि बजट मिलने पर नाली बनेगी। अभी काम नहीं हुआ है।",
    "",
    None,
    # A promise, or work still going on.
    "समाधान किया जाएगा।",
    "समस्या को हल किया जाएगा।",
    "शिकायत का निराकरण कराया जाएगा।",
    "समाधान किया जा रहा है।",
    "समस्या सुलझ जाएगी।",
    # A denial.
    "समस्या हल नहीं हुई है।",
    "निराकरण अभी नहीं हुआ।",
    # A condition.
    "समस्या का समाधान होने पर सूचना दी जाएगी।",
    "अगर समस्या का समाधान हो गया हो तो 'हाँ हुआ' चुनें।",
    "अगर समस्या हल हो गई है तो 'हाँ हुआ' चुनें।",
    # दूर as a distance, and हल / दूर inside other words (पहल, मजदूर, दूरभाष).
    "हैंडपंप गाँव से दूर है।",
    "पुराना कूड़ाघर गाँव से दूर कर दिया गया है।",
    "इस पर पहल की गई है।",
    "मजदूर लगा दिए गए हैं।",
    "दूरभाष पर सूचना दी गई।",
    # The label's own name in quotes after "तभी" (as the rule notes use it): a name, not a claim.
    "यह माँग तभी 'समाधान हुआ' मानी जाएगी, जब आप 'हाँ हुआ' चुनें।",
    "जब आप 'हाँ हुआ' चुनेंगे, तभी इसे 'समाधान हुआ' माना जाएगा।",
])
def test_other_wording_is_kept(text):
    assert not says_solved(text)


# Files whose Hindi string literals are texts the app itself shows or writes (fixed explanations, next
# steps, rule notes, error messages, feedback lines). prompts.py is left out: it quotes the forbidden words
# to Claude. A regex source (rules._SOLVED) is a pattern, not a text.
APP_TEXT_FILES = ["backend/rules.py", "backend/checker.py", "backend/providers/offline.py",
                  "backend/providers/base.py", "backend/providers/anthropic_llm.py", "backend/main.py"]
DEVANAGARI = re.compile("[\u0900-\u097F]")
REGEX_SOURCE = re.compile(r"\(\?|\\s|\[")


def app_texts():
    """(file, text) for every Hindi string literal in APP_TEXT_FILES, docstrings and regex sources left out."""
    for name in APP_TEXT_FILES:
        tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
        docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings \
                    and DEVANAGARI.search(node.value) and not REGEX_SOURCE.search(node.value):
                yield name, node.value


def test_no_fixed_text_of_the_app_says_solved():
    texts = list(app_texts())
    found = {text for _, text in texts}
    # The walk really reads the app's texts: the offline templates, the rule texts, the checker's texts.
    assert len(texts) > 100
    assert {UNVERIFIED_EXPLANATION, CONFIRM_NOTE, CONFIRM_NOTE_INFO, DEFLECTED_EXPLANATION} <= found
    assert "रिपोर्ट कहती है कि काम हो गया है, पर आपकी पुष्टि बाकी है।" in found
    assert [(name, text) for name, text in texts if says_solved(text)] == []


class ScriptedProvider(Provider):
    """Returns one scripted answer instead of calling a model."""

    name = "fake"

    def __init__(self, output):
        self.output = output

    def split_demands(self, complaint):
        return list(DEMANDS)

    def label_demands(self, complaint, report, demands, retry_hint=None):
        return self.output


def labelled(id, dtype, label, quote, explanation):
    return LabelledDemand(id=id, demand_hi=DEMANDS[id - 1], demand_type=dtype, label=label,
                          evidence_quote=quote, explanation_hi=explanation, next_step_hi="अगला कदम।")


def test_checker_replaces_a_solved_explanation_with_the_fixed_text_for_the_label():
    out = LabelOutput(demands=[
        labelled(1, "action", "Unverified", "हैंडपंप की मरम्मत करा दी गई है", SOLVED),
        labelled(2, "action", "Deflected", None, SOLVED),
        labelled(3, "information", "Addressed", "स्वीकृत सड़कों की सूची संलग्न है", SOLVED),
    ], report_unclear=False)
    result = check_case("शिकायत", REPORT, ScriptedProvider(out), demands=DEMANDS)
    texts = [d.explanation_hi for d in result.demands]
    assert texts == [UNVERIFIED_EXPLANATION, DEFLECTED_EXPLANATION, CONFIRM_EXPLANATION]
    assert [d.label for d in result.demands] == ["Unverified", "Deflected", "Addressed"]  # labels unchanged


def test_checker_keeps_an_explanation_that_does_not_say_solved():
    kept = "समस्या का समाधान अभी नहीं हुआ है।"
    out = LabelOutput(demands=[
        labelled(1, "action", "Unverified", "हैंडपंप की मरम्मत करा दी गई है", "रिपोर्ट कहती है कि हैंडपंप ठीक कर दिया गया है।"),
        labelled(2, "action", "Deflected", None, kept),
        labelled(3, "information", "Addressed", "स्वीकृत सड़कों की सूची संलग्न है", "रिपोर्ट में सूची दी गई है।"),
    ], report_unclear=False)
    result = check_case("शिकायत", REPORT, ScriptedProvider(out), demands=DEMANDS)
    assert [d.explanation_hi for d in result.demands] == [
        "रिपोर्ट कहती है कि हैंडपंप ठीक कर दिया गया है।", kept, "रिपोर्ट में सूची दी गई है।"]
