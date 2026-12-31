#!/usr/bin/env python3
"""Every check of this repo that a visitor can run, with one command: python3 -I tools/check_all.py

It reads and changes nothing. A check that needs something your computer does not have is named and left out, never
counted as passed. House style is only a hint here: we fix commas ourselves. Exit 0 all good, 1 something is red.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

HUB = pathlib.Path(__file__).resolve().parent.parent
CHECKS = ["tools/build_readme.py --check", "tools/build_manifest.py --check", "tools/sync_learnings.py --check"]


def run(line: str, **env) -> tuple[int, str]:
    r = subprocess.run([sys.executable, "-I", *line.split()], cwd=HUB, capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env})
    return r.returncode, (r.stdout + r.stderr).strip()


def main() -> int:
    if sys.version_info < (3, 12):
        print(f"These checks need Python 3.12 or later, this is {sys.version.split()[0]}. Send your change anyway: GitHub runs them for you.")
        return 1
    # the names of the tests come from the workflow, so this list is never older than what GitHub runs
    flow = (HUB / ".github/workflows/check.yml").read_text(encoding="utf-8")
    red, start = [], time.monotonic()
    for line in CHECKS + sorted(set(re.findall(r"tests/test_\w+\.py", flow))):
        code, said = run(line)
        print(("ok   " if code == 0 else "RED  ") + line, flush=True)
        if code:
            red.append(line)
            print("\n".join("     " + x for x in said.splitlines()[-12:]))
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as words:
        words.write("-".join(("nobody", "has", "this", "word")) + "\n")
        words.flush()
        code, said = run("tools/check_repo.py", CHECK_BANNED_WORDS=words.name)
    print("ok   house style" if code == 0 else "HINT house style, we can fix this for you:\n" + "\n".join("     " + x for x in said.splitlines()[-12:]))
    print("left out: the check for private words (only we have the list) and the format check of the template")
    if not shutil.which("node"):
        print("left out: most tests of the search, they need Node.js")
    print(f"{'RED: ' + ', '.join(red) if red else 'All green'}, {time.monotonic() - start:.0f} seconds")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
