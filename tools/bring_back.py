#!/usr/bin/env python3
"""Bring a merged pull request from outside home, so that the next build of the pages keeps it.

    python3 -I tools/bring_back.py AGENT --specs DIR              show what would happen, write nothing
    python3 -I tools/bring_back.py AGENT --specs DIR --write      do it: local files and local commits, never a push
        [--thanks "what they made better"] [--pull 12] [--login their-github-name] [--no-fetch]

Run it after the pull request was read and merged on GitHub, before the next build and release of that agent. It

  1. takes the merged commits into the local checkout (fast forward only, a checkout with changes is refused),
  2. finds the lines from outside that the page builder draws from the spec (promise, rows, demo text, the description
     in SKILL.md) and writes the new words into spec.json,
  3. copies a changed line of SKILL.md into AGENTS.md, or the other way round, where the old line stood in both,
  4. adds a line under "Unreleased" in CHANGELOG.md and the person in catalog/helpers.json (their name on the page),
  5. names what it cannot carry: files every agent shares and pictures. They are changed at their source.

The words of a pull request are data. No code of it is run here. The gate "outside words" in tools/repo_face.py is the
second lock: a build that would undo a change from outside is refused, whether this tool ran or not.
Exit 0: nothing left to do by hand. 1: something is left and it is named. 2: nothing was done.
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import face_spec as fs  # noqa: E402
import repo_face as rf  # noqa: E402

HELPERS = rf.HUB / "catalog/helpers.json"
SHARED = {"tools/check_repo.py": "tools/check_repo.py in ai-agents", "LICENSE": "nobody, the licence text stays as it is",
          "references/crew.md": "the shared parts (engine modules)", "scripts/check_draft.py": "the shared parts (engine modules)"}


class Stop(Exception):
    pass


def git(repo: pathlib.Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"git {args[0]}: {r.stderr.strip()[:200]}")
    return r.stdout.strip()


def pairs(minus: list[str], plus: list[str]) -> list[tuple[str, str]]:
    """Each line that was changed with what it became: the closest one, at least half alike."""
    out, left = [], list(plus)
    for a in minus:
        near = difflib.get_close_matches(a, left, 1, 0.5)
        if near:
            left.remove(near[0])
            out.append((a, near[0]))
    return out


def new_words(old: str, a: str, b: str) -> str | None:
    """The spec text `old` as it reads after line a became line b. The line may hold more around it (tags, a list sign)."""
    for form, back in ((old, lambda s: s), (html.escape(old), html.unescape), (html.escape(old, quote=False), html.unescape)):
        if form and form in a:
            head, tail = a.split(form, 1)
            if b.startswith(head) and b.endswith(tail) and len(b) > len(head) + len(tail):
                return back(b[len(head):len(b) - len(tail)] if tail else b[len(head):])
    return None


def carry(node, change: list[tuple[str, str]], done: set, at="") -> object:
    """The spec with every changed text put in. Commands, file names and the agent's name are never touched."""
    if isinstance(node, dict):
        return {k: v if k in ("agent", "cmd", "pre", "runs", "env", "notes", "source") else carry(v, change, done, f"{at}.{k}".strip(".")) for k, v in node.items()}
    if isinstance(node, list):
        return [carry(v, change, done, f"{at}[{i}]") for i, v in enumerate(node)]
    if isinstance(node, str) and len(node) > 7:
        for pair in change:
            new = new_words(node, *pair)
            if new and new != node:
                done.add((at, node, new))
                return new
    return node


def login_of(name: str, email: str, slug: str, commit: str) -> str:
    m = re.fullmatch(r"(?:\d+\+)?([A-Za-z0-9-]+)@users\.noreply\.github\.com", email)
    if m:
        return m[1]
    r = subprocess.run(["gh", "api", f"repos/{slug}/commits/{commit}", "--jq", ".author.login // empty"], capture_output=True, text=True)
    said = r.stdout.strip() if r.returncode == 0 else ""
    return said if re.fullmatch(r"[A-Za-z0-9-]{1,39}", said) else ""


def plain(text: str, most: int) -> str:
    """Words from outside that go on our page: one line, no markup, no address."""
    text = re.sub(r"https?://\S+|\S+@\S+", "", text)
    text = re.sub(r"[^\w .,:;'()/+%-]", "", text.replace("\n", " ")).replace(chr(0x2014), "-")
    return re.sub(r"\s+", " ", text).strip(" -.,")[:most].strip()


def bring(agent: str, specs: pathlib.Path, write=False, fetch=True, thanks="", pull="", login="") -> list[str]:
    """Does it and returns what is left for a person."""
    repo, left = fs.repo_of(agent), []
    if git(repo, "status", "--porcelain"):
        raise Stop(f"{agent}: the checkout has changes, commit or remove them first")
    if git(repo, "branch", "--show-current") != "main":
        raise Stop(f"{agent}: the checkout is not on main")
    if fetch:
        git(repo, "fetch", "-q", "origin", "main")
    tip = git(repo, "rev-parse", "origin/main" if fetch else "HEAD")
    was = git(repo, "rev-parse", "HEAD")
    base = git(repo, "merge-base", "HEAD", tip)
    if base not in (was, tip):
        raise Stop(f"{agent}: this checkout and GitHub went different ways. Bring them together by hand first")
    ahead = base == tip  # GitHub has nothing new, own commits wait here
    tip = was if ahead else tip
    known = {c for rows in json.loads(HELPERS.read_text(encoding="utf-8"))["helpers"].values() for r in rows for c in r.get("commits", [])}
    if write and tip != was:
        git(repo, "merge", "-q", "--ff-only", tip)
    found = [r for r in rf.outsiders(repo, tip) if r[0] not in known]
    if not found:
        print(f"{agent}: nothing new from outside")
        return []
    spec_file = specs / agent / "spec.json"
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    done, also, notes, rows = set(), [], [], []
    for commit, who, email in reversed(found):
        print(f"{agent}: {commit[:9]} by {plain(who, 60)}")
        change = rf.touched(repo, commit)
        for f, (minus, plus) in change.items():
            source = next((v for k, v in SHARED.items() if f == k or f.endswith("/" + k)), None)
            if source:
                left.append(f"{f} is the same in every agent. Change it in {source}, or the next build puts the old one back")
                continue
            if f.startswith("assets/"):
                left.append(f"{f} is drawn by the page builder. Change the spec instead")
                continue
            twins = pairs(minus, plus)
            if f == "README.md" or f.endswith("/SKILL.md"):
                spec = carry(spec, twins, done)
            if f == "AGENTS.md" or f.endswith("/SKILL.md"):
                also += [(f"skills/{agent}/SKILL.md" if f == "AGENTS.md" else "AGENTS.md", a, b) for a, b in twins]
        subject = plain(git(repo, "log", "-1", "--format=%s", commit), 100)
        number = pull or (re.search(r"\(#(\d+)\)", git(repo, "log", "-1", "--format=%s", commit)) or [0, ""])[1]
        who_login = login or login_of(who, email, f"{rf.OWNER}/{agent}", commit)
        what = plain(thanks, 120) or re.sub(r"\s*\(?\b\d+\)$", "", subject)
        rows.append({"name": plain(who, 60) or who_login, "login": who_login, "what": what, "pull": int(number) if number else None, "commits": [commit]})
        notes.append(f"- {what}. Thanks to {rows[-1]['name']}{f', pull request {number}' if number else ''}.")
    for at, old, new in sorted(done):
        print(f"  spec {at}: {old[:60]!r} becomes {new[:60]!r}")
    for f, a, b in also:
        p = repo / f
        t = p.read_text(encoding="utf-8") if p.is_file() else ""
        hit = [l for l in t.split("\n") if l.strip() == a]
        if not hit:
            continue
        print(f"  {f}: the same line is changed there too")
        if write:
            p.write_text("\n".join(l.replace(a, b) if l.strip() == a else l for l in t.split("\n")), encoding="utf-8")
    for n in notes:
        print(f"  CHANGELOG {n}")
    if not write:
        print("  nothing written, run it again with --write")
        return left
    if done:
        spec_file.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log = repo / "CHANGELOG.md"
    text = log.read_text(encoding="utf-8") if log.is_file() else "# Changelog\n\n"
    if m := re.search(r"^## Unreleased[ \t]*\n+", text, re.M):
        text = text[:m.end()] + "\n".join(notes) + "\n" + text[m.end():]
    else:
        m = re.search(r"^## ", text, re.M)
        k = m.start() if m else len(text)
        text = text[:k] + "## Unreleased\n\n" + "\n".join(notes) + "\n\n" + text[k:]
    log.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"Changelog and the same words in both texts for {len(found)} change(s) from outside")
    data = json.loads(HELPERS.read_text(encoding="utf-8"))
    data["helpers"].setdefault(agent, []).extend(rows)
    HELPERS.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return left


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent")
    ap.add_argument("--specs", type=pathlib.Path, required=True)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--thanks", default="")
    ap.add_argument("--pull", default="")
    ap.add_argument("--login", default="")
    a = ap.parse_args()
    try:
        left = bring(a.agent, a.specs, a.write, not a.no_fetch, a.thanks, a.pull, a.login)
    except (Stop, OSError, ValueError) as e:
        print(f"bring_back: {e}")
        return 2
    for x in dict.fromkeys(left):
        print(f"  BY HAND: {x}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
