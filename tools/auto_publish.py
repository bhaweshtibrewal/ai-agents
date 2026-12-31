#!/usr/bin/env python3
"""The first link of the auto-publish chain: agent repo release -> this hub. Run by .github/workflows/auto-publish.yml.

    python3 -I tools/auto_publish.py look  --state DIR [--full]            # which members have a newer release
    python3 -I tools/auto_publish.py build --state DIR --work DIR [--full] # rebuild the hub at those releases, every gate
    python3 -I tools/auto_publish.py apply --state DIR --sha256 HEX        # put that build into a fresh checkout
    python3 -I tools/auto_publish.py push  --state DIR [--dry-run]         # commit it, tag it, push both or neither
    python3 -I tools/auto_publish.py issue --state DIR [--dry-run]         # the one open issue: open, update or close

look reads the tags of every live member with git ls-remote (no API call) and asks the API for the CI only of a tag that
is newer than the pin. A member is left at its old pin when the tag of its pin moved, when its repo has a tag called
main, when the new commit is not in the history of its main branch, when its CI there is not green or when the new
release fails the content checks of tools/build_manifest.py, README.md included. The others go on.

A release goes in by itself only when every file that differs between the old and the new commit is text or a picture
(TEXT below, plus the version alone in plugin.json), none of that text can run anything and no install line is new. All
else is held for the owner: scripts, hooks, tests, workflows, links, new kinds of files, every member of the kind
plugin-with-hooks and every new member. The one issue lists it with the compare link. The owner says yes with one line
in catalog/approved.txt, the member and the full commit. That opens this gate for that very commit and no other gate. A
build can not change that file.

A new member is one the catalogue has and the manifest has not. It joins, and turns live, when its release is approved
and good. Until then the others are built without it, and one that was set live by hand goes back to coming-soon.

No code of a member is ever run and no member is ever checked out: files are read as git objects at the exact commit,
and only README.md and SKILL.md are written to disk, as plain files. All text of a member is data. What reaches a report
is cut to plain characters by safe(). Standard library only.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PR = _load("pin_release")
BM, BR = PR.BM, PR.BM.BR
GITHUB, API, PROTOCOL = "https://github.com/", "https://api.github.com/", "https"
CI_FILE = ".github/workflows/check.yml"  # every member has the same one
HUB_TAG = re.compile(r"catalog-v([1-9][0-9]{0,5})")
AUTHOR_ID = "107643124"
TITLE = "Auto publish needs a look"
# all a build may change. A patch that touches anything else is refused, the tools and the workflows above all.
MAY_CHANGE = re.compile(r"(catalog/(skills|manifest|page-days)\.json|README\.md|llms\.txt|CITATION\.cff|\.github/repo-meta\.json|"
                        r"\.claude-plugin/marketplace\.json|docs/[A-Za-z0-9._/-]+|assets/[A-Za-z0-9._-]+\.(svg|png)|tools/hub-face/drawn\.json)")
PAGE_MAX = 1024 * 1024
APPROVED = ROOT / "catalog" / "approved.txt"
# what a release may change without the owner, {name} is the member. An allowlist: a file that is not named here waits.
_SEG = r"[A-Za-z0-9][A-Za-z0-9._-]*"
TEXT = rf"(?:{_SEG}\.md|CHANGELOG|llms\.txt|CITATION\.cff|(?:skills/{{name}}|docs|examples)/(?:{_SEG}/)*{_SEG}\.md)"
PICTURE = re.compile(rf"assets/(?:{_SEG}/)*{_SEG}\.(svg|png|jpg|jpeg|gif|webp)")
MAGIC = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff", "gif": b"GIF8", "webp": b"RIFF"}
HELD_MAX = 40  # an issue holds 65,536 characters
PLUGIN = ".claude-plugin/plugin.json"
SVG = "{http://www.w3.org/2000/svg}"
SVG_TAGS = set("svg g defs title desc style rect circle ellipse line polyline polygon path text tspan clipPath mask pattern use linearGradient radialGradient stop".split())
# A list of dangerous commands can always be dodged, so this is the other way round: a changed line goes in alone only when every
# character of it is one that plain English prose needs. No code marks, markup, underscore, slash, at sign or letter from another
# alphabet. A dot or a colon stands only at the end of a word, so no address of any kind. All else waits for a yes to that commit.
PROSE = re.compile(r"(?!.* {4})(?!.*[0-9]+(?:\.[0-9]+){3}) {0,3}(?:#{1,6} |(?:[-*+]|\d{1,3}\.) +)?(?:[A-Za-z0-9 ,;'\"()?%+=-]|[.:!](?=[ )\"']|$)|(?<=[0-9])\.(?=[0-9]))*")
BADGE = re.compile(r'alt="Version: V?[0-9]+\.[0-9]+\.[0-9]+"', re.I)  # the README's version badge is the one bit of markup a release always changes
# second net: the bare name of a tool that runs or fetches things. The name alone is enough, so a command in quotes, with a scope or
# split over two lines is found too. A harmless sentence that names one waits as well, which costs one look
INSTALLS = re.compile(r"\b(?:np[xm]|pnpm|yarn|bunx?|deno|uvx?|pipx?3?|conda|python[0-9.]*|perl|ruby|gem|node|bash|zsh|fish|sh|pwsh|powershell|cmd|brew|apt|apt-get|yum|dnf|pacman|snap|choco|winget|scoop|cargo|"
                      r"go +(?:run|get|generate|install|tool|test)|docker|podman|gh|git|curl|wget|iwr|irm|iex|ssh|scp|rsync|nc|chmod|chown|eval|exec|sudo|osascript|crontab|launchctl|plugins?|install\w*|marketplace)\b", re.I)
FENCE = re.compile(r"^\s*(?:(?:[-*+>]|\d+[.)])\s+)*(`{3,}|~{3,})(.*)$")


class Stop(Exception):
    """The run cannot go on. The message is ours, never a member's text."""


def safe(text: object, limit=300) -> str:
    """Text that may come from another repo, for a report: plain characters, no markup, no mention, one line."""
    s = re.sub(r"[^A-Za-z0-9 .,:;/_()+=-]", "?", " ".join(str(text).split()))
    return s if len(s) <= limit else s[:limit] + " (cut)"


def git_env() -> dict:
    keep = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR") if k in os.environ}
    return keep | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}


def remote_git(*args: str, cwd: pathlib.Path | None = None, tries=3) -> str | None:
    """git against another repo: no credentials, no config, no hooks, one protocol. None when it failed every time."""
    cmd = ["git", "-c", "protocol.allow=never", "-c", f"protocol.{PROTOCOL}.allow=always", "-c", "credential.helper=",
           "-c", f"core.hooksPath={os.devnull}", "-c", "fetch.fsckObjects=true",
           "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args]  # no clean-up left running in a folder that is about to go
    for i in range(tries):
        try:
            r = subprocess.run(cmd, cwd=cwd, env=git_env(), capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
            if r.returncode == 0:
                return r.stdout
        except subprocess.TimeoutExpired:
            pass
        time.sleep(2 * i)
    return None


def remote_tags(repo: str) -> dict[str, str] | None:
    """tag -> commit, annotated tags followed to their commit. None when the repo did not answer."""
    out = remote_git("ls-remote", "--tags", f"{GITHUB}{repo}")
    if out is None:
        return None
    direct, peeled = {}, {}
    for line in out.splitlines():
        sha, _, ref = line.partition("\t")
        name = ref.removeprefix("refs/tags/")
        if BM.REF_RE.fullmatch(sha):
            (peeled if name.endswith("^{}") else direct)[name.removesuffix("^{}")] = sha
    return direct | peeled


def api(path: str, body: dict | None = None, method: str | None = None):
    head = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "crew-auto-publish"}
    if token := os.environ.get("GITHUB_TOKEN"):
        head["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, headers=head, method=method, data=None if body is None else json.dumps(body).encode())
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == 2:
                raise Stop(f"the GitHub API answered {e.code}") from None
        except (OSError, ValueError):
            if i == 2:
                raise Stop("the GitHub API did not answer") from None
        time.sleep(2 * (i + 1))


def on_main(repo: str, sha: str, crew: pathlib.Path) -> bool:
    """True when this commit is in the history of the branch refs/heads/main. Only commits are read, in a folder of their own."""
    d = crew / ".main" / repo.split("/")[1]
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "--bare", "--template=", str(d)], env=git_env(), check=True, capture_output=True)
    if remote_git("fetch", "-q", "--no-tags", "--filter=tree:0", f"{GITHUB}{repo}", "+refs/heads/main:refs/heads/main", cwd=d) is None:
        raise BM.ManifestError("its main branch could not be read")
    r = subprocess.run(["git", "-C", str(d), "rev-list", "refs/heads/main"], env=git_env(), check=True, capture_output=True, text=True)
    return sha in r.stdout.split()


def ci_state(repo: str, sha: str) -> str:
    """green, red, running or none: the newest run of the member's own check.yml for a push of this commit to main. GitHub writes
    a tag called main in head_branch too, so on_main() is the proof of the branch."""
    runs = api(f"repos/{repo}/actions/runs?head_sha={sha}&event=push&per_page=100").get("workflow_runs", [])
    mine = [r for r in runs if r.get("path") == CI_FILE and r.get("head_branch") == "main" and r.get("head_sha") == sha and r.get("event") == "push"]
    if not mine:
        return "none"
    last = max(mine, key=lambda r: r["run_number"])
    if last["status"] != "completed":
        return "running"
    return "green" if last["conclusion"] == "success" else "red"


def fetch(repo: str, sha: str, version: str, crew: pathlib.Path) -> pathlib.Path:
    """The member at this commit, as git objects only. The local tag names the pinned commit, whatever GitHub's tag says later."""
    d = crew / repo.split("/")[1]
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "--template=", str(d)], env=git_env(), check=True, capture_output=True)
    if remote_git("fetch", "-q", "--depth", "1", "--no-tags", f"{GITHUB}{repo}", sha, cwd=d) is None:
        raise BM.ManifestError("its commit could not be fetched")
    if BM._git(d, "rev-parse", "FETCH_HEAD^{commit}").decode().strip() != sha:
        raise BM.ManifestError("another commit came back")
    BM._git(d, "update-ref", f"refs/tags/v{version}", sha)
    return d


def pages(d: pathlib.Path, name: str, sha: str):
    """README.md and SKILL.md as plain files, the only two the site reads. A link or a huge file is refused."""
    for rel in ("README.md", f"skills/{name}/SKILL.md"):
        row = BM._git(d, "ls-tree", "-z", "-l", sha, "--", rel).decode("utf-8", "replace").strip("\0")
        mode, kind, blob, size = (row.partition("\t")[0].split() + [""] * 4)[:4]
        if kind != "blob" or mode not in ("100644", "100755") or int(size) > PAGE_MAX:
            raise BM.ManifestError(f"{rel} is missing, a link or over {PAGE_MAX} bytes")
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(BM._git(d, "cat-file", "blob", blob))


def checked(entry: dict, version: str, sha: str, crew: pathlib.Path) -> dict:
    """The catalogue entry at this release, after the content checks. Raises ManifestError with the reason."""
    d = fetch(entry["repo"], sha, version, crew)
    pages(d, entry["name"], sha)
    new = PR.set_release(entry, version, PR.skill_text(d, sha, entry["name"]))
    if BM.read_entry(new, [crew])["ref"] != sha:
        raise BM.ManifestError("the hashes were taken at another commit")
    return new


# ---------- what may go in without the owner ----------

def approvals(names: set[str]) -> tuple[dict[str, set[str]], list[int]]:
    """catalog/approved.txt: member -> the commits the owner approved, and the numbers of the lines that are not one."""
    yes, odd = {}, []
    for i, line in enumerate(APPROVED.read_text(encoding="utf-8").splitlines() if APPROVED.is_file() else [], 1):
        if not line.strip() or line.startswith("#"):
            continue
        name, _, sha = line.strip().partition(" ")
        if name in names and BM.REF_RE.fullmatch(sha.strip()):
            yes.setdefault(name, set()).add(sha.strip())
        else:
            odd.append(i)
    return yes, odd


def _once(pairs):
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("a key twice")
    return dict(pairs)


def _picture_ok(path: str, data: bytes) -> bool:
    """A picture that is what its name says. An SVG holds drawing elements only: no script, no handler, nothing from outside."""
    kind = path.rpartition(".")[2]
    if kind != "svg":
        return data.startswith(MAGIC[kind])
    try:
        text = data.decode("utf-8")
        if "<!" in text.replace("<!--", "") or "<?" in re.sub(r"\A<\?xml [^<>]*\?>", "", text):
            return False
        for e in xml.etree.ElementTree.fromstring(text).iter():
            if not isinstance(e.tag, str) or not e.tag.startswith(SVG) or e.tag.removeprefix(SVG) not in SVG_TAGS:
                return False
            css = " ".join([*e.attrib.values(), e.text or ""] if e.tag == SVG + "style" else e.attrib.values())
            if re.search(r"@import|\\|url\(\s*[\"']?(?!#)|javascript:", css, re.I):
                return False
            if any((k := a.rpartition("}")[2].lower()).startswith("on") or k in ("href", "src") and not v.startswith("#") for a, v in e.attrib.items()):
                return False
    except (UnicodeDecodeError, xml.etree.ElementTree.ParseError):
        return False
    return True


def _front(text: str) -> tuple[list[str], list[str], str] | None:
    """Front matter lines that must stay, the free ones (description and version) and the body. None when its end is in doubt."""
    if not text.startswith("---\n"):
        return [], [], text
    lines = text.split("\n")
    end = next((k for k, l in enumerate(lines[1:], 1) if l.startswith("---")), None)
    if end is None or lines[end] != "---":
        return None
    kept, words, free = ["---"], [], False
    for l in lines[1:end]:
        if not l.startswith(" ") and l.strip():
            free = l in ("description: >-", "description: >")
            kept.append(l)
        elif re.fullmatch(r'  version: "[0-9]+\.[0-9]+\.[0-9]+"', l):
            kept.append("  version")
        else:
            (words if free else kept).append(l)
    return kept, words, "\n".join(lines[end + 1:])


def _code(lines: list[str]) -> list[str] | None:
    """Every line that is a fence or stands inside one, in order, as CommonMark counts them. None when a block stays open."""
    out, mark = [], ""
    for l in lines:
        m = FENCE.match(l)
        if mark:
            out.append(l)
            if m and m[1][0] == mark[0] and len(m[1]) >= len(mark) and not m[2].strip():
                mark = ""
        elif m:
            mark = m[1]
            out.append(l)
    return None if mark else out


def _plain(line: str) -> bool:
    return bool(PROSE.fullmatch(line)) and not INSTALLS.search(line)


def prose_only(old: str, new: str, skill=False) -> bool:
    """True when every changed line is plain prose: no code, markup or address. The code around it stands where it stood.
    Only a SKILL.md may change words in its front matter, and only its description and version."""
    old, new = (BADGE.sub('alt="Version"', t) for t in (old, new))
    a, b = _front(old), _front(new)
    if a is None or b is None or a[0] != b[0] or "\r" in new:
        return False
    if a[1] != b[1] and not (skill and all(_plain(l.strip()) for l in b[1] if l not in a[1])):
        return False
    if not skill and a[0] and old[:len(old) - len(a[2])] != new[:len(new) - len(b[2])]:
        return False
    was, now = a[2].split("\n"), b[2].split("\n")
    code = _code(was), _code(now)
    if None in code or code[0] != code[1] or [l for l in was if not _plain(l)] != [l for l in now if not _plain(l)]:
        return False  # a line that is not prose came, went, moved or changed
    return True


def held(d: pathlib.Path, name: str, old: str, new: str) -> list[str]:
    """Why the step from old to new needs the owner, one line for each file. Empty when all of it is text and pictures. d holds both."""
    why = []
    rows = BM._git(d, "diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-abbrev", old, new).decode("utf-8", "replace").split("\0")
    for meta, path in zip(rows[::2], rows[1::2]):
        was, now, _, blob, what = meta.removeprefix(":").split(" ")
        if not {was, now} <= {"100644", "000000"}:
            why.append(f"{path}: a program, a link or a changed file mode")
        elif path == PLUGIN and what == "M":
            try:
                a, b = (json.loads(BM._git(d, "cat-file", "blob", f"{c}:{path}"), object_pairs_hook=_once) for c in (old, new))
                same = a | {"version": 0} == b | {"version": 0}
            except (ValueError, TypeError):
                same = False
            if not same:
                why.append(f"{path}: more than the version changed")
        elif PICTURE.fullmatch(path):
            if what != "D" and not _picture_ok(path, BM._git(d, "cat-file", "blob", blob)):
                why.append(f"{path}: not a plain picture")
        elif not re.fullmatch(TEXT.replace("{name}", re.escape(name)), path):
            why.append(f"{path}: not a text file")
        elif what != "D":
            data = BM._git(d, "cat-file", "blob", blob)
            if bad := BM.gate_problems(path, data):
                why += bad
            else:
                before = BM._git(d, "cat-file", "blob", f"{old}:{path}").decode("utf-8", "replace") if was != "000000" else ""
                if not prose_only(before, data.decode("utf-8"), path == f"skills/{name}/SKILL.md"):
                    why.append(f"{path}: more than plain prose changed")
    return why


def needs_owner(entry: dict, pin: dict | None, sha: str, crew: pathlib.Path) -> list[str]:
    """Why this release waits for the owner, empty when it goes in by itself. checked() has put the new commit into crew."""
    if not pin:
        return ["a new member: nothing of it was checked before"]
    d = crew / entry["repo"].split("/")[1]
    version = json.loads(BM._git(d, "cat-file", "blob", f"{sha}:{PLUGIN}"))["version"]
    kinds = {pin.get("kind"), BM.read_entry(entry | {"version": version}, [crew])["kind"]}
    why = [] if kinds == {"instructions"} else ["it ships hooks or other parts that run"]
    if remote_git("fetch", "-q", "--depth", "1", "--no-tags", f"{GITHUB}{entry['repo']}", pin["ref"], cwd=d) is None:
        return why + ["the old commit is gone, so the two can not be compared"]
    return why + held(d, entry["name"], pin["ref"], sha)


def look(catalog: dict, manifest: dict, tags: dict[str, dict | None], crew: pathlib.Path) -> dict:
    """What a build would do. tags: member -> its tags on GitHub."""
    pins = {e["name"]: e for e in manifest["skills"]}
    yes, odd = approvals({s["name"] for s in catalog["skills"]})
    bad_lines = [{"name": "catalog/approved.txt", "version": f"line {i}", "why": "is not one agent of the catalogue, a space and a full commit"} for i in odd]

    def member(s: dict) -> tuple[list, ...]:
        updates, refused, waiting, hold, blocked = found_all = [], [], [], [], []
        name, pin, on, live = s["name"], pins.get(s["name"]), tags.get(s["name"]), s["status"] == "live"
        if not live and (pin or not on):
            return found_all  # just taken off the list, or coming soon without any release: nothing to say

        def no(version, why, where=refused, name=name):
            where.append({"name": name, "version": version, "why": safe(why)})
        have = pin["version"] if pin else None
        found = False
        if on is None:
            no(have, "its repo did not answer")
        elif bad := {"main", "refs/heads/main"} & set(on):
            no(have, f"its repo has a tag called {min(bad)}, which can pass for the branch. Delete that tag")
        elif pin and on.get("v" + have) != pin["ref"]:
            no(have, f"its tag v{have} no longer points at the commit that was checked. Nothing newer is taken until a person has looked")
        else:
            floor = PR.number(have or s.get("version") or "0.0.0")
            newer = sorted((t for t in on if PR.TAG.fullmatch(t) and (PR.number(t) > floor or (not pin and PR.number(t) == floor))), key=PR.number, reverse=True)
            for tag in newer:
                version, sha = tag[1:], on[tag]
                state = ci_state(s["repo"], sha)
                if state == "running":
                    no(version, "its CI is still running", waiting)
                elif state != "green":
                    no(version, "its CI is red" if state == "red" else "it has no CI run on main for this commit")
                else:
                    try:
                        if not on_main(s["repo"], sha, crew):
                            no(version, "its commit is not in the history of its main branch")
                            continue
                        checked(s, version, sha, crew)
                        if sha not in yes.get(name, ()) and (why := needs_owner(s, pin, sha, crew)):
                            hold.append({"name": name, "version": version, "from": have, "repo": s["repo"], "ref": sha, "old": pin and pin["ref"],
                                         "why": [safe(w, 160) for w in why[:5]] + ([f"and {len(why) - 5} more"] if len(why) > 5 else [])})
                            continue
                    except BM.ManifestError as e:
                        no(version, e)
                        break
                    updates.append({"name": name, "from": have, "to": version, "ref": sha})
                    found = True
                    break
            if live and not pin and not newer:
                no(s["version"], "a new member without a release at or above this version")
        if live and not pin and not found:
            blocked.append(name)
        return found_all
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        updates, refused, waiting, hold, blocked = ([x for part in parts for x in part] for parts in zip(*pool.map(member, catalog["skills"])))
    refused = bad_lines + refused
    gone = sorted(set(pins) - {s["name"] for s in BR.live(catalog)})
    return {"updates": updates, "gone": gone, "refused": refused, "waiting": waiting, "held": hold, "blocked": blocked, "red": [],
            "changed": bool(updates or gone)}


def next_tag() -> str:
    tags = remote_tags(BR.load_catalog()["hub"])
    if tags is None:
        raise Stop("the hub's own tags could not be read")
    return f"catalog-v{max([int(m[1]) for t in tags if (m := HUB_TAG.fullmatch(t))], default=0) + 1}"


# ---------- the build ----------

def run(name: str, cmd: list[str], env: dict, report: dict) -> bool:
    print(f"== {name}", flush=True)
    r = subprocess.run([sys.executable, *cmd], cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
    said = (r.stdout + r.stderr).strip()
    print("\n".join("  " + l[:400] for l in said.splitlines()[-15:]), flush=True)  # two spaces first: a line can never be a workflow command
    if r.returncode:
        report["red"].append({"gate": name, "why": safe(said[-300:])})
    return r.returncode == 0


def own_git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), "-c", f"core.hooksPath={os.devnull}", *args], check=True, capture_output=True, env=git_env()).stdout


def build(plan: dict, state: pathlib.Path, work: pathlib.Path, full=False) -> bool:
    if own_git("rev-parse", "HEAD").decode().strip() != plan["base"]:
        raise Stop("this checkout is not the commit that look read")
    if own_git("status", "--porcelain").strip():
        raise Stop("the checkout is not clean")
    catalog = BR.load_catalog()
    pins = {e["name"]: (e["version"], e["ref"]) for e in json.loads(BM.MANIFEST.read_text(encoding="utf-8"))["skills"]}
    pins |= {u["name"]: (u["to"], u["ref"]) for u in plan["updates"]}
    crew = work / "crew"

    def one(s):
        for wait in (0, 10):  # a member already checked by look: only the network can fail here
            time.sleep(wait)
            try:
                return checked(s, *pins[s["name"]], crew)
            except BM.ManifestError as e:
                why = e
        raise Stop(f"{s['name']} at its pin: {safe(why)}")
    for s in catalog["skills"]:
        if s["name"] in plan["blocked"]:
            s["status"] = "coming-soon"  # it has no commit to build from, and the others do not wait for it
    joins = {u["name"] for u in plan["updates"]}
    live = [i for i, s in enumerate(catalog["skills"]) if s["status"] == "live" or s["name"] in joins]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for i, new in zip(live, pool.map(one, [catalog["skills"][i] for i in live])):
            catalog["skills"][i] = new
    BR.CATALOG.write_text(PR.dumps(catalog), encoding="utf-8")
    print(f"{len(live)} members read at their commits", flush=True)

    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG", "CHECK_BANNED_WORDS", "CHECK_ALLOW_PATTERNS")}
    elsewhere = [] if env.get("CHECK_BANNED_WORDS") else ["--names-elsewhere"]
    steps = [("manifest", ["-I", "tools/build_manifest.py", "--repos-root", str(crew)]),
             ("README and marketplace", ["-I", "tools/build_readme.py"]),
             ("hub pictures", ["-I", "tools/repo_face.py", "hub", "--own-runs", *(["--redraw"] if full else [])]),
             ("days of the sitemap", ["-I", "tools/page_days.py", "--crew-root", str(crew)]),
             ("site", ["-I", "tools/build_site.py", "--crew-root", str(crew)])]
    gates = [("manifest rebuilt and compared", ["-I", "tools/build_manifest.py", "--check", "--repos-root", str(crew)]),
             ("learnings", ["-I", "tools/sync_learnings.py", "--check"]),
             ("hub-check", ["-I", "tools/repo_face.py", "hub-check", *elsewhere])]
    if all(run(n, c, env, plan) for n, c in steps):  # a failed step makes the next ones meaningless, a failed gate does not
        for n, c in gates:
            run(n, c, env, plan)
    own_git("add", "-A")
    files = [f for f in own_git("diff", "--cached", "--name-only", "-z", "--no-renames").decode().split("\0") if f]
    if odd := [f for f in files if not MAY_CHANGE.fullmatch(f)]:
        plan["red"].append({"gate": "files", "why": safe("the build changed files it may not touch: " + ", ".join(odd[:5]))})
    patch = own_git("diff", "--cached", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv")
    (state / "update.patch").write_bytes(patch)
    own_git("reset", "-q")
    plan["files"], plan["sha256"] = files, hashlib.sha256(patch).hexdigest()
    return not plan["red"]


def apply(state: pathlib.Path, sha256: str):
    """The patch of build in a fresh checkout. It must be the very bytes build made and touch only what a build may."""
    patch = state / "update.patch"
    if hashlib.sha256(patch.read_bytes()).hexdigest() != sha256:
        raise Stop("the patch is not the one that was built")
    if not patch.stat().st_size:
        print("the build equals this checkout")
        return
    rows = own_git("apply", "--numstat", "-z", str(patch.resolve())).decode().split("\0")
    names = [r.split("\t", 2)[2] for r in rows if r]
    if not names or any(not MAY_CHANGE.fullmatch(n) or ".." in n for n in names):
        raise Stop("the patch touches a file that a build may not change")
    if re.search(rb"^(new file mode|new mode) (?!100644$)", patch.read_bytes(), re.M):
        raise Stop("the patch makes a link or a program")
    own_git("apply", "--index", str(patch.resolve()))
    print(f"{len(names)} files applied")


def message(plan: dict) -> str:
    """The commit message. Names and versions passed the catalogue's own patterns."""
    ups, new = [u for u in plan["updates"] if u["from"]], [u for u in plan["updates"] if not u["from"]]
    n = lambda k, w: f"{k} agent{'s' if k != 1 else ''} {w}"  # noqa: E731
    head = ", ".join([*([n(len(ups), "at a new release")] if ups else []), *([n(len(new), "joined")] if new else []), *([n(len(plan["gone"]), "left")] if plan["gone"] else [])])
    rows = [f"{u['name']} {u['from'] or 'new'} -> {u['to']}" for u in plan["updates"]] + [f"{g} left" for g in plan["gone"]]
    return f"Catalogue {plan['tag'].removeprefix('catalog-')}: {head}\n\n" + "\n".join(rows) + "\n"


def push(plan: dict, dry: bool):
    if not HUB_TAG.fullmatch(plan["tag"]) or own_git("rev-parse", "HEAD").decode().strip() != plan["base"]:
        raise Stop("the plan does not fit this checkout")
    hub, maker = BR.load_catalog()["hub"], BR.load_catalog()["maker"]["name"]
    mail = f"{AUTHOR_ID}+{hub.split('/')[0]}" + "@" + "users.noreply.github.com"
    who = {f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", maker), ("EMAIL", mail))}
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | who

    def go(*args):
        r = subprocess.run(["git", "-C", str(ROOT), "-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args], env=env, capture_output=True, text=True)
        if r.returncode:
            raise Stop(f"git {args[0]} was refused" + (": main moved while this ran, the next run does it again" if args[0] == "push" else ""))
    go("commit", "-q", "-m", message(plan))
    go("tag", plan["tag"])
    if dry:
        print("dry run: committed and tagged here, not pushed")
        return
    go("push", "--atomic", "origin", "HEAD:refs/heads/main", f"refs/tags/{plan['tag']}")
    print(f"pushed {plan['tag']}")


# ---------- the reports ----------

def lines(plan: dict) -> list[str]:
    """The report in Markdown. Every value went through safe() or a pattern."""
    out = [f"- {u['name']}: {u['from'] or 'new'} to {u['to']}" for u in plan.get("updates", [])]
    out = [f"**Newer releases: {len(out)}**", "", *out, ""] if out else ["**No newer release.**", ""]
    if plan.get("gone"):
        out += ["Taken off the live list: " + ", ".join(plan["gone"]), ""]
    for key, head in (("refused", "Kept at the old version"), ("waiting", "Waiting for the next run")):
        if plan.get(key):
            out += [f"**{head}**", "", *(f"- {r['name']} {r['version'] or ''}: `{r['why']}`" for r in plan[key]), ""]
    if hold := plan.get("held"):
        out += [f"**Waits for your yes: {len(hold)}**", ""]
        for r in hold[:HELD_MAX]:
            link = f"{GITHUB}{r['repo']}/" + (f"compare/{r['old']}...{r['ref']}" if r["old"] else f"tree/{r['ref']}")
            out += [f"- {r['name']} {r['from'] or 'new'} to {r['version']}: {link}", *(f"  - `{w}`" for w in r["why"])]
        if len(hold) > HELD_MAX:
            out += [f"- and {len(hold) - HELD_MAX} more, shown when these are done"]
        out += ["", "Read the link. To approve exactly that commit, add its line to `catalog/approved.txt` and commit. The next hourly run takes it in.",
                f"Edit the file here: {GITHUB}{BR.load_catalog()['hub']}/edit/main/catalog/approved.txt", "", "```", *(f"{r['name']} {r['ref']}" for r in hold[:HELD_MAX]), "```", ""]
    if plan.get("blocked"):
        out += ["**Left out, the others go on:** " + ", ".join(plan["blocked"]) + ". The catalogue says live, but there is no approved and good release. "
                "The next build sets it back to coming-soon. It turns live by itself once its release is good and approved.", ""]
    if plan.get("red"):
        out += ["**Red, nothing published**", "", *(f"- {r['gate']}: `{r['why']}`" for r in plan["red"]), ""]
    return out


def issue_text(plan: dict, jobs: dict[str, str], run_url: str) -> str | None:
    """The body of the one issue, None when all is well."""
    bad = [f"- job {j}: {r}" for j, r in sorted(jobs.items()) if r not in ("success", "skipped")]
    if not any(plan.get(k) for k in ("refused", "red", "blocked", "held")) and not bad:
        return None
    body = [l for l in lines({k: v for k, v in plan.items() if k != "waiting"})]
    if bad:
        body += ["**Stopped jobs, nothing published**", "", *bad, ""]
    state = hashlib.sha256(json.dumps([body, plan.get("held")]).encode()).hexdigest()[:16]
    return "\n".join(["The hourly job that brings new agent releases into this hub needs a person.", "", *body,
                      f"Last run with a change: {run_url}", "", "This issue is updated by the job and closes by itself when all is well.", "", f"State {state}"])


def set_issue(text: str | None, repo: str, dry: bool) -> str:
    """Open, update or leave the one issue. A comment goes out only when the reason changed, so there is one mail for each reason."""
    mine = [i for i in api(f"repos/{repo}/issues?state=open&per_page=100&creator=github-actions%5Bbot%5D")
            if i.get("title") == TITLE and i.get("user", {}).get("login") == "github-actions[bot]" and "pull_request" not in i]
    now = mine[0] if mine else None
    if text is None:
        what = "close" if now else "nothing to say"
    elif not now:
        what = "open"
    else:
        what = "already said" if (now.get("body") or "").rstrip().endswith(text[-16:]) else "update"
    if dry or what in ("nothing to say", "already said"):
        return what
    if what == "open":
        api(f"repos/{repo}/issues", {"title": TITLE, "body": text})
        return what
    at = f"repos/{repo}/issues/{int(now['number'])}"
    api(f"{at}/comments", {"body": "All is well again." if what == "close" else "The reason changed, see the updated text above."})
    api(at, {"state": "closed"} if what == "close" else {"body": text}, "PATCH")
    return what


def tell(plan: dict, **outputs):
    """The job summary, and the outputs the workflow reads: fixed words, a tag or a hash, nothing else."""
    print("\n".join(lines(plan)))
    if f := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(f, "a", encoding="utf-8") as h:
            h.write("\n".join(lines(plan)) + "\n")
    if f := os.environ.get("GITHUB_OUTPUT"):
        with open(f, "a", encoding="utf-8") as h:
            for k, v in outputs.items():
                if not re.fullmatch(r"[a-z0-9-]{0,64}", v):
                    raise Stop(f"output {k} is not plain")
                h.write(f"{k}={v}\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["look", "build", "apply", "push", "issue"])
    ap.add_argument("--state", type=pathlib.Path, required=True, help="the folder that carries plan.json and update.patch from job to job")
    ap.add_argument("--work", type=pathlib.Path, help="build: where the members are fetched to")
    ap.add_argument("--sha256", default="")
    ap.add_argument("--full", action="store_true", help="build all of it and draw every picture even when nothing is newer: a comparison, never pushed")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    a.state.mkdir(parents=True, exist_ok=True)
    at = a.state / "plan.json"
    plan = json.loads(at.read_text(encoding="utf-8")) if at.is_file() else {}
    try:
        if a.action == "look":
            catalog, manifest = BR.load_catalog(), json.loads(BM.MANIFEST.read_text(encoding="utf-8"))
            crew = catalog["skills"]
            with concurrent.futures.ThreadPoolExecutor(12) as pool:
                tags = dict(zip([s["name"] for s in crew], pool.map(lambda s: remote_tags(s["repo"]), crew)))
            if (quiet := sum(tags[s["name"]] is None for s in BR.live(catalog))) > 5:
                raise Stop(f"{quiet} repos did not answer, GitHub has a bad moment")
            plan = look(catalog, manifest, tags, a.state.resolve() / "candidates")
            shutil.rmtree(a.state / "candidates", ignore_errors=True)
            if a.full:  # nothing newer means no question to the API, so a full run asks about a few pins
                for e in manifest["skills"][:5]:
                    print(f"CI of the pinned {e['name']}: {ci_state(e['repo'], e['ref'])}")
            plan |= {"base": own_git("rev-parse", "HEAD").decode().strip(), "tag": next_tag()}
            at.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8")
            tell(plan, changed="true" if plan["changed"] else "false", tag=plan["tag"])
        elif a.action == "build":
            if not (plan["changed"] or a.full):
                raise Stop("nothing to build")
            green = build(plan, a.state, a.work.resolve(), a.full)
            at.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8")
            tell(plan, sha256=plan["sha256"])
            print(f"{len(plan['files'])} files differ from the checkout" + "".join(f"\n  {f}" for f in plan["files"][:200]))
            return 0 if green else 1
        elif a.action == "apply":
            apply(a.state, a.sha256)
        elif a.action == "push":
            if not plan.get("changed") or plan.get("red"):
                raise Stop("the plan has nothing to publish or is red")
            push(plan, a.dry_run)
        else:
            jobs = {k[4:].lower(): v for k, v in os.environ.items() if k.startswith("JOB_")}
            text = issue_text(plan, jobs, os.environ.get("RUN_URL", ""))
            print(text or "all is well")
            print("issue:", set_issue(text, BR.load_catalog()["hub"], a.dry_run))
    except Stop as e:
        print(f"auto_publish: {e}", file=sys.stderr)
        if f := os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(f, "a", encoding="utf-8") as h:
                h.write(f"Stopped: {e}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
