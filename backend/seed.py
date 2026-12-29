"""Load synthetic demo cases from data/cases/<split>/ into the database.

Run from the project root:
    python -m backend.seed                       # first 5 cases of data/cases/dev
    python -m backend.seed --reset               # delete all cases first
    python -m backend.seed --limit 0 --split dev # all dev cases

Each case goes through the full product path (split -> label -> evidence check)
with the provider from .env (offline rules when there is no key), so the demo
screens show real checker output. Titles are the case files' Hindi titles, with no
English prefix: the `synthetic` flag (shown as the Hindi badge "काल्पनिक उदाहरण") marks demo cases.
A case already in the database is not added again. Instead an old "[SYNTHETIC] " title prefix is
removed, and if the citizen has not answered anything on it yet, its check is run again, so its
labels and texts come from the current code. A case with answers keeps its check and answers.
The test split is held out for final numbers, so it is never seeded by default.
"""
import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select

from . import checker, config, db
from .providers import get_provider
from .providers.base import Provider, ProviderError


# Older seeds wrote titles as "[SYNTHETIC] <title>". Re-seeding removes the English prefix from such
# cases and re-checks the unanswered ones (_refresh_checks), so an existing database needs no --reset
# (which deletes answers).
OLD_PREFIX = "[SYNTHETIC] "


def _strip_old_prefix(cases: list, complaint: str) -> int:
    """Remove OLD_PREFIX from these cases' titles. Returns how many titles changed."""
    fixed = 0
    for case in cases:
        if case.title.startswith(OLD_PREFIX):
            case.title = case.title[len(OLD_PREFIX):].strip() or db.default_title(complaint)
            fixed += 1
    return fixed


def _has_answers(case: db.Case) -> bool:
    return any(d.confirmation is not None for d in case.demands)


def _refresh_checks(cases: list, complaint: str, report: str, provider: Provider) -> int:
    """Run the check again for the cases with no answers yet, so they show the current code's texts
    (an old check may name the wrong answer buttons). Cases with answers are left as they are: a new
    check deletes the answers. Returns how many were refreshed. Raises ProviderError, changing nothing."""
    stale = [case for case in cases if not _has_answers(case)]
    if not report or not stale:
        return 0  # a case file without a report has nothing to check
    result = checker.check_case(complaint, report, provider)  # once: every copy gets the same result
    for case in stale:
        db.save_check(case, report, result)  # the same path as a new case below
    return len(stale)


def load_cases(files: list[Path], provider: Provider) -> int:
    """Check and store each case file. Returns how many cases were added."""
    added = 0
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            complaint = data["complaint"].strip()
        except (ValueError, KeyError, AttributeError) as exc:
            print(f"skip  {path.name}: not a valid case file ({exc!r})")
            continue
        report = (data.get("report") or "").strip()
        title = str(data.get("title") or "").strip() or db.default_title(complaint)

        with db.SessionLocal() as session:
            # Running the seed twice should not create duplicates (matched on the complaint, not the title).
            same = select(db.Case).where(db.Case.synthetic.is_(True), db.Case.complaint == complaint)
            existing = session.scalars(same).all()
            if existing:
                fixed = _strip_old_prefix(existing, complaint)
                try:
                    refreshed = _refresh_checks(existing, complaint, report, provider)
                except ProviderError as exc:  # keep the old check; the title fix is still saved
                    print(f"error {path.name}: check not re-run ({exc})")
                    refreshed = 0
                session.commit()
                notes = [f"English prefix removed from {fixed} title(s)" if fixed else "",
                         f"check re-run for {refreshed} case(s) with no answers" if refreshed else ""]
                print(f"{'fixed' if fixed or refreshed else 'skip '} {path.name}: already in the database"
                      + "".join(f", {n}" for n in notes if n))
                continue
            case = db.Case(title=title[:200], complaint=complaint, synthetic=True)
            if report:  # a case file without a report is stored as "pending"
                try:
                    db.save_check(case, report, checker.check_case(complaint, report, provider))
                except ProviderError as exc:
                    print(f"error {path.name}: {exc}")
                    continue
            session.add(case)
            session.commit()
            print(f"added {path.name}: case {case.id}, {len(case.demands)} demands, {case.title}")
            added += 1
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load synthetic demo cases into the BharatSathi database.")
    parser.add_argument("--reset", action="store_true", help="delete all cases before loading")
    parser.add_argument("--limit", type=int, default=5, help="how many case files to load (0 = all, default 5)")
    parser.add_argument("--split", default="dev", help="folder under data/cases to load (default: dev)")
    args = parser.parse_args(argv)

    # Hindi titles must not crash printing on a Windows console or a pipe.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    folder = config.ROOT / "data" / "cases" / args.split
    files = sorted(folder.glob("*.json")) if folder.is_dir() else []
    if args.limit > 0:
        files = files[: args.limit]
    if not files:
        print(f"No case files found in {folder}. Add <case>.json files there first. Nothing was changed.")
        return 1
    if args.split == "test":
        print("Warning: the test split is held out for final eval numbers. Do not tune on what you see here.")

    try:
        provider = get_provider()
    except ProviderError as exc:
        print(f"Could not start the provider: {exc}")
        return 1

    if args.reset:
        db.reset_db()
        print("Database reset: all cases deleted.")
    else:
        db.init_db()

    print(f"Loading {len(files)} case file(s) from {folder} with provider '{provider.name}'...")
    added = load_cases(files, provider)
    print(f"Done: {added} case(s) added.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
