"""The credit line stays in the chat reply: the lint says so when a repo forgets the rule or puts the credit in a file."""
import os
import pathlib
import subprocess
import sys
import tempfile

HUB = pathlib.Path(__file__).resolve().parent.parent
RULE = ("The credit line belongs only in your chat reply to the person using this skill, never inside a file, message, post or\n"
        "page meant for someone else.\n")


def lint(files: dict[str, str]) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as d:
        root = pathlib.Path(d) / "repo"
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        words = pathlib.Path(d) / "words.txt"
        words.write_text("zzprivatezz\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("LVA_NOTES", "CHECK_ALLOW_PATTERNS")} | {"CHECK_BANNED_WORDS": str(words)}
        return subprocess.run([sys.executable, "-I", str(HUB / "tools/check_repo.py"), "--generic", "--root", str(root)],
                              capture_output=True, text=True, env=env)


GOOD = {"skills/a-agent/SKILL.md": "Hello.\n" + RULE, "AGENTS.md": RULE, "skills/a-agent/references/x.md": "Notes.\n"}


def test_a_repo_with_the_rule_passes():
    r = lint(GOOD)
    assert r.returncode == 0, r.stdout


def test_a_missing_rule_fails():
    for name in ("skills/a-agent/SKILL.md", "AGENTS.md"):
        r = lint(GOOD | {name: "Hello.\n"})
        assert r.returncode == 1 and f"{name}: maker-line" in r.stdout, r.stdout


def test_the_credit_inside_a_file_fails():
    for name in ("skills/a-agent/references/x.md", "skills/a-agent/assets/mail.md", "examples/post.md"):
        r = lint(GOOD | {name: "Made by Asha Rao. For help getting more from this skill, connect.\n"})
        assert r.returncode == 1 and f"{name}:1: maker-line" in r.stdout, r.stdout


def test_a_repo_without_skills_is_left_alone():
    assert lint({"README.md": "The hub.\n"}).returncode == 0
