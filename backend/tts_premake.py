"""Make the Piper audio of the fixed lines once, at build time, so they play at once on any host.

    python -m backend.tts_premake            # after the voice is downloaded (README, "Deploy")
    python -m backend.tts_premake --check    # say how many lines are missing, make nothing

The lines are in data/speech/fixed-lines.txt, one per line: everything the app says aloud that is
the same on every case (screen titles, the home tour, questions, hints). The list is made by
tools/speech_lines.mjs, which walks the app with two different demo cases and keeps the lines both
walks said. The audio goes to <voice folder>/premade/ (backend/tts.py reads it before making
anything). A line already there is skipped, so running this again is quick.

Without piper-tts or the voice file this prints a note and ends with exit code 0: the build must
not fail because the optional voice is missing.
"""
import argparse
import sys
import time

from . import config, tts

LINES_FILE = config.ROOT / "data" / "speech" / "fixed-lines.txt"


def fixed_lines() -> list[str]:
    if not LINES_FILE.is_file():
        return []
    lines = []
    for raw in LINES_FILE.read_text(encoding="utf-8").splitlines():
        try:
            text = tts.clean(raw)
        except Exception:  # an empty or too long line: not a part the app would ask for
            continue
        if text not in lines:
            lines.append(text)
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the Piper audio of the app's fixed lines.")
    parser.add_argument("--check", action="store_true", help="only count the lines still missing")
    args = parser.parse_args(argv)
    lines = fixed_lines()
    folder = tts.premade_dir()
    missing = [t for t in lines if not (folder / tts.audio_name(t)).is_file()]
    print(f"fixed lines: {len(lines)}, already made: {len(lines) - len(missing)}, to make: {len(missing)}")
    if args.check or not missing:
        return 0
    voice = tts.get_voice()
    if voice is None:
        print("No Piper voice here (piper-tts or the voice file is missing): nothing made.")
        return 0
    started = time.monotonic()
    for i, text in enumerate(missing, 1):
        with tts._synth_lock:
            tts.make(voice, text, folder=folder)
        if i % 25 == 0 or i == len(missing):
            print(f"  made {i}/{len(missing)} in {time.monotonic() - started:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
