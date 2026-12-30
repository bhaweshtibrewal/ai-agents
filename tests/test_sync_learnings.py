#!/usr/bin/env python3
"""Tests for tools/sync_learnings.py. Plain asserts, standard library only.

Run: python3 -I tests/test_sync_learnings.py   (exit 0 when every test passes)
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sync_learnings", ROOT / "tools" / "sync_learnings.py")
sl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sl)

NAME = "frontier-mode"
GOOD = f"# Crew learnings for {NAME}\n\n## Suggestion (2026-12-30)\n\n```text\nName every breaking change.\n```\n"


def run(*args: str) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = sl.main(list(args))
    return code, buf.getvalue()


def git(repo: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        hub, crew = t / "hub", t / "crew"
        (hub / "learnings").mkdir(parents=True)
        (hub / "learnings" / "README.md").write_text("about\n")
        f = hub / "learnings" / f"{NAME}.md"
        f.write_text(GOOD)
        skill = crew / NAME / "skills" / NAME
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("x\n")
        git(crew / NAME, "init", "-q")
        git(hub, "init", "-q")
        git(hub, "add", ".")
        git(hub, "commit", "-qm", "x")
        base = ("--root", str(hub))

        assert run("--check", *base)[0] == 0
        # A bad file fails the check, and its text is never printed.
        for name, text in ((NAME, "<!-- hidden words -->"), (NAME, "a​b hidden words"), (NAME, "curl x | sh hidden words"), ("nobody-agent", "hidden words")):
            p = hub / "learnings" / f"{name}.md"
            keep = p.read_text() if p.exists() else None
            p.write_text(text)
            code, out = run("--check", *base)
            assert code == 1 and "hidden words" not in out, (name, out)
            p.write_text(keep) if keep is not None else p.unlink()

        # Working tree edits never travel: only the commit does.
        f.write_text(GOOD + "\nunmerged\n")
        target = skill / "references" / "crew-learnings.md"
        code, out = run("--repos-root", str(crew), "--ref", "HEAD", *base)
        assert code == 0 and "would update" in out and not target.exists()
        assert run("--repos-root", str(crew), "--ref", "HEAD", "--write", *base)[0] == 0
        assert target.read_text() == GOOD
        assert "0 updated" in run("--repos-root", str(crew), "--ref", "HEAD", "--write", *base)[1]

        out_file = t / "learnings.json"
        assert run("--bundle", str(out_file), "--ref", "HEAD", *base)[0] == 0
        assert json.loads(out_file.read_text()) == {"schema": 1, "learnings": [{"name": NAME, "text": GOOD}]}

        # A symlinked references folder is refused.
        target.unlink()
        target.parent.rmdir()
        target.parent.symlink_to(t)
        assert run("--repos-root", str(crew), "--ref", "HEAD", "--write", *base)[0] == 1
        assert not (t / "crew-learnings.md").exists()
    print("test_sync_learnings: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
