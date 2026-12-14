#!/usr/bin/env python3
"""One entry point for updating the catalog: calls the existing tools in the right order.

Usage, from the repository root:
    python3 -I tools/update.py check                  validate sets, fail if index.json is stale (as CI does)
    python3 -I tools/update.py index                  validate, then rewrite index.json
    python3 -I tools/update.py dictionaries           rebuild the offline dictionaries locally
                                                      (.cache/out/, dictionaries.json); never publishes
    python3 -I tools/update.py frequency <lang>       extract (cached) -> draft -> review split, then STOP:
                                                      the batches need a reviewer (tools/frequency/REVIEW.md)
    python3 -I tools/update.py frequency <lang> --finish
                                                      after the reviewed *.out.json files are in place:
                                                      review merge -> make_sets -> index -> check
    python3 -I tools/update.py all                    index, then check (the safe, offline steps)
Add --dry-run anywhere to print the commands without running them.

Does not push, create releases or upload anything. Other work has its own tools: adding a language is
tools/translate_sets.py (the `translations` skill), pictures are tools/images/library.py.
Standard library only.
"""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from sets import LANGUAGES  # noqa: E402

PY = "python3"


def run(command: list[str], dry: bool) -> int:
    print("$ " + " ".join(command), flush=True)
    if dry:
        return 0
    return subprocess.run(command, cwd=ROOT).returncode


def tool(path: str, *arguments: str) -> list[str]:
    return [PY, "-I", f"tools/{path}", *arguments]


def sequence(commands: list[list[str]], dry: bool) -> int:
    for command in commands:
        code = run(command, dry)
        if code:
            print(f"failed ({code}), stopping", file=sys.stderr)
            return code
    return 0


def frequency(language: str, finish: bool, dry: bool) -> int:
    if language not in LANGUAGES:
        print(f"unknown language {language}; one of {', '.join(LANGUAGES)}", file=sys.stderr)
        return 1
    if finish:
        return sequence([
            tool("frequency/review.py", "merge", language),
            tool("frequency/make_sets.py", language),
            tool("build.py"),
            tool("build.py", "--check"),
        ], dry)
    # draft.py needs the extract of every app language; extract.py streams from kaikki.org (slow, cached)
    commands = [tool("frequency/extract.py", code) for code in LANGUAGES
                if not (HERE / "frequency/.cache" / f"{code}.jsonl.gz").exists() or dry]
    commands += [tool("frequency/draft.py", language), tool("frequency/review.py", "split", language)]
    code = sequence(commands, dry)
    if not code:
        print(f"\nSTOP: review needed. Batches are in tools/frequency/.cache/review/{language}-NN.json;\n"
              f"a reviewer writes {language}-NN.out.json for each (rules: tools/frequency/REVIEW.md).\n"
              f"Then: python3 -I tools/update.py frequency {language} --finish")
    return code


def main(arguments: list[str]) -> int:
    dry = "--dry-run" in arguments
    finish = "--finish" in arguments
    words = [a for a in arguments if not a.startswith("--")]
    if not words:
        print(__doc__)
        return 1
    step, rest = words[0], words[1:]
    if step == "check":
        return run(tool("build.py", "--check"), dry)
    if step == "index":
        return run(tool("build.py"), dry)
    if step == "dictionaries":
        code = run(tool("dictionaries/build.py"), dry)
        if not code:
            print("\nBuilt locally only. To publish (manual, not run here), after committing dictionaries.json:\n"
                  f"  {PY} tools/dictionaries/build.py --upload\n"
                  "which creates/updates the GitHub release dictionaries-<RELEASE> via gh.")
        return code
    if step == "frequency" and len(rest) == 1:
        return frequency(rest[0], finish, dry)
    if step == "all":
        return sequence([tool("build.py"), tool("build.py", "--check")], dry)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
