#!/usr/bin/env python3
"""Tests for tools/build_readme.py. Plain asserts, standard library only.

Run: python3 -I tests/test_build_readme.py   (exit 0 when every test passes)

Checks that README.md is generated from tools/readme-template.md with no HTML comment markers, that a
template missing a slot is refused and that --check reports the committed README as up to date.
"""
from __future__ import annotations

import importlib.util
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_readme", ROOT / "tools" / "build_readme.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


def test_render_fills_slots() -> None:
    out = br.render_readme("# Title\n\n{{start}}\n\n{{install}}\n\ntext\n\n{{skills}}\n", {"start": "START", "install": "INSTALL", "skills": "TABLE\n"})
    assert out == "# Title\n\nSTART\n\nINSTALL\n\ntext\n\nTABLE\n", out
    assert "{{" not in out and "<!--" not in out


def test_missing_slot_refused() -> None:
    try:
        br.render_readme("# Title\n\n{{start}}\n\n{{skills}}\n", {"start": "START", "install": "x", "skills": "y"})
    except SystemExit as e:
        assert "{{install}}" in str(e)
    else:
        raise AssertionError("a template without {{install}} must be refused")


def test_slot_must_be_its_own_line() -> None:
    try:
        br.render_readme("{{start}}\nsee {{install}} here\n{{skills}}\n", {"start": "START", "install": "x", "skills": "y"})
    except SystemExit:
        return
    raise AssertionError("an inline {{install}} must be refused")


def test_html_comment_refused() -> None:
    try:
        br.render_readme("<!-- x -->\n{{start}}\n{{install}}\n{{skills}}\n", {"start": "START", "install": "x", "skills": "y"})
    except SystemExit as e:
        assert "HTML comments" in str(e)
    else:
        raise AssertionError("an HTML comment in the template must be refused")


def test_repo_readme_clean_and_current() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "<!--" not in readme, "README.md must carry no HTML comments"
    template = (ROOT / "tools" / "readme-template.md").read_text(encoding="utf-8")
    assert "<!--" not in template
    r = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "build_readme.py"), "--check"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr


def test_one_count_and_the_start_first() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    n = len(br.live(br.load_catalog()))
    assert readme.index("## Five jobs to start with") < readme.index("## What you get") < readme.index("## Install everything")
    assert readme.count("and work as that agent. ") == 5
    for f in ("README.md", "llms.txt", "CITATION.cff", ".github/repo-meta.json"):
        text = (ROOT / f).read_text(encoding="utf-8")
        assert "plus Frontier Mode" not in text and "Plus Frontier Mode" not in text, f
        assert f"{n - 1} are" not in text and f"{n - 1} agent" not in text and f"{n} " in text, f


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    print(f"test_build_readme: {len(tests)} passed")
