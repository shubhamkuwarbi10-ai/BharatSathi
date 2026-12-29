"""Phase 1 command-line checker: check one complaint + report and print the result.

From the project root:
  python -m backend.cli --case data/cases/dev/dev_001.json
  python -m backend.cli --case data/cases/dev/dev_001.json --gold-demands --provider offline
  python -m backend.cli --complaint-file c.txt --report-file r.txt

--gold-demands skips the split step and uses the case's gold demand texts, so you can
look at labelling alone (the eval's "gold" mode does the same).
A held-out test case (folder "test" or "split": "test") gets a warning, and --gold-demands on it
is refused unless --allow-test is given: per-demand OK/WRONG on test is tuning on test.
Exit codes: 0 ok, 1 provider error, 2 bad arguments, unreadable input or refused.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Iterable, Optional

from .checker import check_case
from .providers import ProviderError, get_provider
from .rules import TYPE_NOTE, shown_label
from .schemas import CheckResult

HELD_OUT_NOTE = ("WARNING: {path} is a held-out test case. Do not tune prompts or rules on this result; "
                 "final test numbers come from eval/run_eval.py --split test only.")
REFUSE_GOLD_ON_TEST = ("Refused: --gold-demands on a held-out test case shows gold OK/WRONG per demand, "
                       "which is tuning on test. Add --allow-test only for a final check, never to tune.")


def is_held_out(folder, cases: Iterable[dict]) -> bool:
    """Is this the held-out test split? A folder named "test" (any letter case; resolve() follows
    links, so data/cases/test counts under any link name) or any case marked "split": "test".
    The eval (run_eval.run_split) uses this too, so both tools draw the line in the same place."""
    return Path(folder).resolve().name.lower() == "test" or any(c.get("split") == "test" for c in cases)


def label_rule_changed(rule_note: Optional[str]) -> bool:
    """Did a label rule change the model's label? rule_note joins the type rule's note (TYPE_NOTE,
    information -> action, no label change) and at most one label rule's note; every label rule
    moves Addressed to a safer label. The eval (run_eval.label_rule_result) uses this too."""
    return bool((rule_note or "").replace(TYPE_NOTE, "").strip())


def _read(path: str) -> str:
    # utf-8-sig also reads files saved with a BOM (Notepad, PowerShell's Out-File).
    return Path(path).read_text(encoding="utf-8-sig").strip()


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m backend.cli", description="Check a disposal report against a complaint.")
    p.add_argument("--case", help="case JSON file, e.g. data/cases/dev/dev_001.json")
    p.add_argument("--complaint-file", help="UTF-8 text file with the complaint")
    p.add_argument("--report-file", help="UTF-8 text file with the disposal report")
    p.add_argument("--provider", choices=["offline", "anthropic"], help="default: LLM_PROVIDER from .env")
    p.add_argument("--gold-demands", action="store_true", help="with --case: use the gold demand texts, do not split")
    p.add_argument("--allow-test", action="store_true",
                   help="with --gold-demands on a held-out test case: run anyway (final checks only, never to tune)")
    args = p.parse_args(argv)
    if args.case and (args.complaint_file or args.report_file):
        p.error("use either --case or --complaint-file/--report-file, not both")
    if not args.case and not (args.complaint_file and args.report_file):
        p.error("give --case, or both --complaint-file and --report-file")
    if args.gold_demands and not args.case:
        p.error("--gold-demands needs --case")
    if args.allow_test and not args.gold_demands:
        p.error("--allow-test only goes with --case and --gold-demands")
    return args


def load_input(args: argparse.Namespace) -> tuple[str, str, Optional[list[dict]], bool]:
    """Return (complaint, report, gold demands or None, held out). Text files are never held out:
    the test cases are JSON case files."""
    if args.case:
        case = json.loads(_read(args.case))
        held_out = is_held_out(Path(args.case).resolve().parent, [case])  # resolve: a link to a test file counts
        return case["complaint"], case["report"], case.get("gold_demands"), held_out
    return _read(args.complaint_file), _read(args.report_file), None, False


def rule_texts(rule_note: Optional[str], label: str) -> list[str]:
    """What the code rules did to one demand, each rule apart (E8): a label rule by the label it
    gave (all of them start from Addressed), the type rule on its own (it changes no label)."""
    parts = [f"code rule changed Addressed -> {label}"] if label_rule_changed(rule_note) else []
    if TYPE_NOTE in (rule_note or ""):
        parts.append("type rule information -> action")
    return parts


def summary_lines(result: CheckResult, gold: Optional[list[dict]] = None) -> list[str]:
    """One line per demand: the label the citizen would see, evidence status, demand text.

    gold is only passed with --gold-demands, where positions match the gold list exactly.
    """
    lines = []
    for i, d in enumerate(result.demands):
        shown = shown_label(d.label, d.evidence_status, None)  # None = citizen has not answered yet
        line = f"{d.id}. {shown} | evidence {d.evidence_status} | {d.demand_type} | {d.demand_hi}"
        line += "".join(f" | {text}" for text in rule_texts(d.rule_note, d.label))
        if gold and i < len(gold):
            verdict = "OK" if shown == gold[i]["label"] else "WRONG"
            line += f" | gold {gold[i]['label']} {verdict}"
        lines.append(line)
    return lines


def main(argv: Optional[list[str]] = None) -> int:
    # Windows consoles often use an old code page; Hindi text needs UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = parse_args(argv)
    try:
        complaint, report, gold, held_out = load_input(args)
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:  # the last two: JSON that is no object
        print(f"Could not read the input: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if held_out:  # before the provider is called (a paid run), like the eval's held-out warning
        print(HELD_OUT_NOTE.format(path=args.case), file=sys.stderr, flush=True)
        if args.gold_demands and not args.allow_test:
            print(REFUSE_GOLD_ON_TEST, file=sys.stderr)
            return 2
    if args.gold_demands and not gold:
        print("This case file has no gold_demands.", file=sys.stderr)
        return 2
    demands = [g["demand_hi"] for g in gold] if args.gold_demands else None

    try:
        provider = get_provider(args.provider)
        result = check_case(complaint, report, provider, demands=demands)
    except ProviderError as exc:
        print(f"Provider error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    print()
    print(f"provider={result.provider} retried={result.retried} report_unclear={result.report_unclear}")
    for line in summary_lines(result, gold if args.gold_demands else None):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
