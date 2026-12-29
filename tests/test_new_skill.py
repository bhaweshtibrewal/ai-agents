#!/usr/bin/env python3
"""Tests for tools/new_skill.py. Plain asserts, standard library only.

Run: python3 -I tests/test_new_skill.py   (exit 0 when every test passes)

Scaffolds a throwaway repo in a temp folder and checks that no template token is left unfilled,
in particular {{owner}} and {{maker}} (GitHub's own ${{ ... }} expressions are left alone).
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))
OWNER = CATALOG["hub"].split("/")[0]
MAKER = CATALOG["maker"]["name"]
LEFTOVER = re.compile(r"(?<!\$)\{\{\s*[a-z_]+\s*\}\}")


def scaffold(out: pathlib.Path) -> pathlib.Path:
    subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "new_skill.py"), "demo-thing", "--title", "Demo thing",
                    "--description", "Demo skill for a scaffold test.", "--area", "review", "--out", str(out)],
                   check=True, capture_output=True)
    return out / "demo-thing"


def test_no_unfilled_tokens(repo: pathlib.Path) -> None:
    bad = []
    for p in repo.rglob("*"):
        if p.is_file() and p.suffix not in {".png"}:
            for m in LEFTOVER.finditer(p.read_text(encoding="utf-8", errors="ignore")):
                bad.append(f"{p.relative_to(repo)}: {m.group(0)}")
    assert not bad, "unfilled tokens: " + ", ".join(bad)


def test_owner_and_maker_filled(repo: pathlib.Path) -> None:
    src = f"https://github.com/{OWNER}/demo-thing"
    checks = {
        "NOTICE": MAKER,
        ".claude-plugin/plugin.json": src,
        ".claude-plugin/marketplace.json": MAKER,
        "skills/demo-thing/SKILL.md": f'publisher: "{MAKER}"',
        "AGENTS.md": f"Made by {MAKER}",
        ".github/workflows/check.yml": f"'{OWNER}/demo-thing'",
        "CITATION.cff": MAKER.rsplit(" ", 1)[1],
    }
    for rel, want in checks.items():
        text = (repo / rel).read_text(encoding="utf-8")
        assert want in text, f"{rel} lacks {want!r}"
    plugin = json.loads((repo / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert plugin["author"]["name"] == MAKER


def test_token_re_covers_template(repo: pathlib.Path) -> None:
    spec_text = (ROOT / "tools" / "new_skill.py").read_text(encoding="utf-8")
    for tok in ("owner", "maker", "maker_given", "maker_family"):
        assert tok in re.search(r"TOKEN_RE = re.compile\((.*)\)", spec_text).group(1), f"TOKEN_RE lacks {tok}"


def main() -> int:
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        repo = scaffold(pathlib.Path(tmp))
        for name, fn in sorted(globals().items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn(repo)
                    print(f"ok   {name}")
                except AssertionError as e:
                    failures += 1
                    print(f"FAIL {name}: {e}")
    print(f"{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
