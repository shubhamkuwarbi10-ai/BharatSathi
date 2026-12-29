"""Tests for backend/cli.py, the command-line checker.

Synthetic cases and fake providers only (no API key). The fake providers and the two small cases
are shared with tests/test_eval.py, so both tools are tested on the same data.
"""
import json
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent

from backend import cli  # noqa: E402
from backend.providers.base import Provider  # noqa: E402
from backend.rules import CONFIRM_NOTE, PROMISED_NOTE, TYPE_NOTE  # noqa: E402
from backend.schemas import LabelledDemand, LabelOutput  # noqa: E402
from test_eval import CASE_1, CASE_2, AllAddressedProvider, FailOnCase2Provider, GoldProvider  # noqa: E402


def write_case(folder: Path, case: dict, name: str = "t_001.json") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return path


# ---------- basic use ----------

def test_cli_case_with_gold_demands(tmp_path, monkeypatch, capsys):
    path = write_case(tmp_path / "cases", CASE_2, "t_002.json")
    monkeypatch.setattr(cli, "get_provider", lambda name=None: AllAddressedProvider())
    rc = cli.main(["--case", str(path), "--gold-demands"])
    out = capsys.readouterr().out
    assert rc == 0
    data = json.loads(out.split("\n\n", 1)[0])  # the pretty JSON comes first
    assert [d["label"] for d in data["demands"]] == ["Addressed", "Addressed", "Unverified", "Unverified"]
    assert "राशन" in out  # Hindi printed as text, not as \\u escapes
    assert "2. Addressed | evidence found | information | छह माह की राशन वितरण सूची" in out
    assert "gold Deflected WRONG" in out and "code rule changed Addressed -> Unverified" in out


def test_cli_text_files_and_provider_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "c.txt").write_text(CASE_1["complaint"], encoding="utf-8-sig")  # with BOM, like Notepad
    (tmp_path / "r.txt").write_text(CASE_1["report"], encoding="utf-8")
    args = ["--complaint-file", str(tmp_path / "c.txt"), "--report-file", str(tmp_path / "r.txt")]
    monkeypatch.setattr(cli, "get_provider", lambda name=None: GoldProvider())
    assert cli.main(args) == 0
    assert "1. Unverified | evidence found | action | हैंडपंप की मरम्मत" in capsys.readouterr().out

    monkeypatch.setattr(cli, "get_provider", lambda name=None: FailOnCase2Provider([CASE_2]))
    (tmp_path / "r.txt").write_text(CASE_2["report"], encoding="utf-8")
    (tmp_path / "c.txt").write_text(CASE_2["complaint"], encoding="utf-8")
    assert cli.main(args) == 1
    assert "Provider error" in capsys.readouterr().err


def test_cli_rejects_bad_arguments():
    with pytest.raises(SystemExit):
        cli.parse_args(["--complaint-file", "c.txt"])  # report file missing
    with pytest.raises(SystemExit):
        cli.parse_args(["--complaint-file", "c.txt", "--report-file", "r.txt", "--gold-demands"])
    with pytest.raises(SystemExit):
        cli.parse_args(["--case", "x.json", "--allow-test"])  # only goes with --gold-demands


# ---------- NEW 2: each code rule is printed by what it did ----------

PROMISE = "गाँव में नई पाइपलाइन शीघ्र बिछाई जाएगी"
RULE_REPORT = f"प्रकरण की जाँच की गई। {PROMISE}। अतः प्रकरण निस्तारित किया जाता है।"
RULE_DEMANDS = ["नई पाइपलाइन बिछाने की तिथि क्या है", "चौराहे पर सोलर लाइट लगवाना", "खराब हैंडपंप दुरुस्त करवाना"]


class RuleProvider(Provider):
    """Every demand is called information:
    1. Addressed on a vague promise -> the promise rule gives Promised later;
    2. an action demand, Deflected -> the type rule only (no label change);
    3. an action demand, Addressed with no quote -> the type rule AND the action rule (Unverified)."""

    name = "fake-rules"
    ANSWERS = [("Addressed", PROMISE), ("Deflected", None), ("Addressed", None)]

    def split_demands(self, complaint):
        return RULE_DEMANDS

    def label_demands(self, complaint, report, demands, retry_hint=None):
        return LabelOutput(demands=[
            LabelledDemand(id=i, demand_hi=text, demand_type="information", label=label, evidence_quote=quote,
                           explanation_hi="परीक्षण", next_step_hi="परीक्षण")
            for i, (text, (label, quote)) in enumerate(zip(demands, self.ANSWERS), 1)])


def test_rule_texts():
    assert cli.rule_texts(None, "Addressed") == []
    assert cli.rule_texts(TYPE_NOTE, "Deflected") == ["type rule information -> action"]
    assert cli.rule_texts(PROMISED_NOTE, "Promised later") == ["code rule changed Addressed -> Promised later"]
    assert cli.rule_texts(f"{TYPE_NOTE} {CONFIRM_NOTE}", "Unverified") == [
        "code rule changed Addressed -> Unverified", "type rule information -> action"]
    assert not cli.label_rule_changed(TYPE_NOTE) and cli.label_rule_changed(f"{TYPE_NOTE} {CONFIRM_NOTE}")


def test_cli_prints_each_rule_by_its_result(tmp_path, monkeypatch, capsys):
    # The old line said "code rule changed Addressed -> Unverified" for every rule note, also for
    # the promise rule (-> Promised later) and for the type rule alone (no label change).
    (tmp_path / "c.txt").write_text("। ".join(RULE_DEMANDS), encoding="utf-8")
    (tmp_path / "r.txt").write_text(RULE_REPORT, encoding="utf-8")
    monkeypatch.setattr(cli, "get_provider", lambda name=None: RuleProvider())
    assert cli.main(["--complaint-file", str(tmp_path / "c.txt"), "--report-file", str(tmp_path / "r.txt")]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line[:3] in ("1. ", "2. ", "3. ")]
    assert lines == [
        f"1. Promised later | evidence found | information | {RULE_DEMANDS[0]} | code rule changed Addressed -> Promised later",
        f"2. Deflected | evidence not_required | action | {RULE_DEMANDS[1]} | type rule information -> action",
        f"3. Evidence not found | evidence not_found | action | {RULE_DEMANDS[2]} | "
        "code rule changed Addressed -> Unverified | type rule information -> action",
    ]


# ---------- NEW 3: a held-out test case ----------

def test_is_held_out():
    root = TESTS.parent
    # Path checks only: no test case is opened.
    assert cli.is_held_out(root / "data" / "cases" / "test", [])
    assert cli.is_held_out(Path("somewhere") / "Test", [])  # any letter case
    assert cli.is_held_out(Path("cases"), [{"split": "dev"}, {"split": "test"}])
    assert not cli.is_held_out(root / "data" / "cases" / "dev", [{"split": "dev"}])


@pytest.mark.parametrize("where", ["marked split test", "folder named test"])
def test_cli_held_out_case_warns_and_refuses_gold(tmp_path, monkeypatch, capsys, where):
    if where == "marked split test":
        path = write_case(tmp_path / "cases", dict(CASE_1, split="test"))
    else:  # no "split" key: only the folder says test
        path = write_case(tmp_path / "test", {k: v for k, v in CASE_1.items() if k != "split"})
    calls = []

    def provider(name=None):
        calls.append(name)
        return GoldProvider([CASE_1])

    monkeypatch.setattr(cli, "get_provider", provider)
    # --gold-demands shows OK/WRONG per demand: refused, before any (maybe paid) provider call.
    assert cli.main(["--case", str(path), "--gold-demands"]) == 2
    captured = capsys.readouterr()
    assert "is a held-out test case" in captured.err and "Refused: --gold-demands" in captured.err
    assert captured.out == "" and calls == []
    # --allow-test runs it for a final check, still with the warning.
    assert cli.main(["--case", str(path), "--gold-demands", "--allow-test"]) == 0
    captured = capsys.readouterr()
    assert "is a held-out test case" in captured.err and "Refused" not in captured.err
    assert "1. Unverified | evidence found | action | हैंडपंप की मरम्मत | gold Unverified OK" in captured.out
    # Without --gold-demands it runs (no gold shown) and still warns.
    assert cli.main(["--case", str(path)]) == 0
    captured = capsys.readouterr()
    assert "is a held-out test case" in captured.err and "| gold " not in captured.out


def test_cli_dev_case_has_no_held_out_warning(tmp_path, monkeypatch, capsys):
    path = write_case(tmp_path / "dev", CASE_1)  # "split": "dev"
    monkeypatch.setattr(cli, "get_provider", lambda name=None: GoldProvider([CASE_1]))
    assert cli.main(["--case", str(path), "--gold-demands"]) == 0
    captured = capsys.readouterr()
    assert "held-out" not in captured.err and "gold Unverified OK" in captured.out
