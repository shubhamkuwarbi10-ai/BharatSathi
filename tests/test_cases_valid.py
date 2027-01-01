"""Every case file in data/cases must be valid, so team-written cases are checked too.

This checks the DATA (format, labels, gold quotes really in the report), never how
well the checker does on it. Run it after adding or editing a case.
"""
import json
import re
from pathlib import Path

import pytest

from backend.evidence import quote_in_report
from backend.schemas import LABELS

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / "data" / "cases").glob("*/*.json"))
KEYS = {"id", "synthetic", "split", "title", "department", "patterns", "complaint", "report", "gold_demands"}
GOLD_KEYS = {"demand_hi", "type", "label", "quote", "why"}


def test_there_are_dev_cases():
    # data/cases/test (the held-out split) is gitignored: it is checked here only where it exists.
    assert "dev" in {f.parent.name for f in FILES}


@pytest.mark.parametrize("path", FILES, ids=[f"{f.parent.name}/{f.name}" for f in FILES])
def test_case_file_is_valid(path):
    case = json.loads(path.read_text(encoding="utf-8"))
    assert KEYS <= set(case) <= KEYS | {"title_en"}  # title_en: the English title (the page's English switch)
    assert not re.search(r"[\u0900-\u097F]", case.get("title_en", "")), "title_en is the English title"
    assert case["synthetic"] is True, "only synthetic cases are allowed"
    assert case["split"] == path.parent.name and case["id"] == path.stem
    assert not re.search(r"\d{10}", case["complaint"] + case["report"]), "looks like a phone number"
    assert case["gold_demands"], "a case needs at least one gold demand"
    for g in case["gold_demands"]:
        assert set(g) == GOLD_KEYS
        assert g["label"] in LABELS and g["type"] in ("information", "action")
        assert not (g["label"] == "Addressed" and g["type"] == "action"), "Addressed is only for information demands"
        if g["quote"] is None:
            assert g["label"] == "Deflected", "a null quote is only allowed for Deflected"
        else:
            assert quote_in_report(g["quote"], case["report"]), f"gold quote not inside one report sentence: {g['quote']}"
