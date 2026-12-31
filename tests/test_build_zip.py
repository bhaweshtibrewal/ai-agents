#!/usr/bin/env python3
"""Tests for tools/build_zip.py on a small repo made here. Plain asserts, standard library and git only.

Run: python3 -I tests/test_build_zip.py   (exit 0 when every test passes)
"""
from __future__ import annotations

import importlib.util
import io
import pathlib
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_zip", ROOT / "tools" / "build_zip.py")
bz = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bz)

SKILL = "---\nname: demo-agent\ndescription: >-\n  Use when a demo is needed.\n  It has two lines.\nlicense: Apache-2.0\n---\n\n# Demo\n"


def repo(files: dict[str, str]) -> pathlib.Path:
    d = pathlib.Path(tempfile.mkdtemp(prefix="zip-test-"))
    for path, text in files.items():
        p = d / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    run = lambda *a: subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True)  # noqa: E731
    run("init", "-q")
    run("add", "-A")
    run("commit", "-qm", "one")
    run("tag", "v1.0.0")
    return d


GOOD = {"skills/demo-agent/SKILL.md": SKILL, "skills/demo-agent/references/a.md": "A\n", "skills/demo-agent/scripts/x.py": "print(1)\n",
        "skills/demo-agent/scripts/q.sql": "select 1;\n", "LICENSE": "L\n", "NOTICE": "N\n", "README.md": "not in the zip\n"}


def names(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        return z.namelist()


def test_the_two_shapes() -> None:
    made = bz.build(repo(GOOD), "v1.0.0")
    assert list(made) == ["demo-agent.zip", "demo-agent-gemini.zip"]
    inside = ["LICENSE.txt", "NOTICE.txt", "SKILL.md", "references/a.md", "scripts/q.sql", "scripts/x.py"]
    assert names(made["demo-agent.zip"]) == [f"demo-agent/{x}" for x in inside]
    assert names(made["demo-agent-gemini.zip"]) == [x for x in inside if not x.endswith(".sql")]


def test_same_input_same_bytes() -> None:
    one, two = repo(GOOD), repo(GOOD)
    (two / "skills/demo-agent/SKILL.md").write_text("changed, not committed", encoding="utf-8")
    (two / "skills/demo-agent/__pycache__").mkdir()
    (two / "skills/demo-agent/__pycache__/x.pyc").write_bytes(b"\0")
    assert bz.build(one, "v1.0.0") == bz.build(two, "v1.0.0"), "read from the tag, not from the working files"


def test_what_the_upload_pages_refuse_stops_here() -> None:
    bad = {"another name": SKILL.replace("name: demo-agent", "name: other"), "no front matter": "# Demo\n",
           "a long description": SKILL.replace("It has two lines.", "x" * 1100)}
    for why, text in bad.items():
        try:
            bz.build(repo({**GOOD, "skills/demo-agent/SKILL.md": text}), "v1.0.0")
        except SystemExit:
            continue
        raise AssertionError(f"made a zip with {why}")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    print(f"test_build_zip: {len(tests)} passed")
