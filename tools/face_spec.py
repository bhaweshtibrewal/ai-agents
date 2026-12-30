#!/usr/bin/env python3
"""The face spec of one agent: check it and capture its runs. The format is in rollout-v3/SPEC-FORMAT.md.

    python3 tools/face_spec.py check SPEC_DIR [SPEC_DIR ...]     # rules, quotes and real runs; exit 1 on any problem
    python3 tools/face_spec.py check SPEC_DIR --no-run           # rules and quotes only
    python3 tools/face_spec.py check SPEC_DIR --allow-network    # a run marked "network": true needs this from the operator

A spec writer runs `check` on their own folder. It copies the agent repo and the spec's examples/ to a temporary
folder, runs every command there twice with a throwaway HOME inside a macOS sandbox (no network, no writes outside that
folder, no reads of the real home folder or of other temporary folders, no clipboard and no keychain), then saves what
was printed to SPEC_DIR/runs.json. On a machine without that sandbox nothing is run and the check fails. That file is
only ever written by this tool. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HUB = pathlib.Path(__file__).resolve().parents[1]
PARENT = HUB.parent
OUTSIDE = {"frontier-mode", "launch-video-agent"}  # these two live beside workers/, not inside it
HUB_NAME = "ai-agents"  # the hub has a spec too: no description, its own README template
DEMO_COLS, ROW_COLS = 84, 50
DEMO_MAX, ROW_MAX = 24, 13  # drawn lines, the command and the exit line included
SAFE_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
CLAIM = re.compile(r"\b(\d+(\.\d+)?\s?(%|x)(?!\w)|faster|cheaper|guarantee\w*|proven|trusted by|award\w*|best[- ]in|world[- ]class|"
                   r"state[- ]of[- ]the[- ]art|revolution\w*|supercharge\w*|seamless\w*|effortless\w*|boosts?|10x|benchmark(ed)?)\b|\d\s?%", re.I)
OXFORD = re.compile(r"[^,.;:!?()\n|]+,[^,.;:!?()\n|]+,\s+(and|or)\s", re.I)
DASHES = (chr(0x2014), chr(0x2013))
TOP = {"agent", "promise", "wont", "works", "description", "cwd", "env", "runs", "demo", "rows", "notes"}
RUN = {"cmd", "pre", "exit", "varies", "network", "cwd"}


def repo_of(agent: str) -> pathlib.Path:
    """The local checkout of an agent (CREW_WORKERS overrides the folder)."""
    base = pathlib.Path(os.environ.get("CREW_WORKERS", PARENT / "workers"))
    if agent == HUB_NAME:
        return HUB
    return (PARENT / agent) if agent in OUTSIDE else (base / agent)


def wrap(line: str, cols: int) -> list[str]:
    """Terminal wrapping: the one change ever made to a captured line."""
    out = []
    while len(line) > cols:
        cut = line.rfind(" ", 8, cols + 1)
        if cut <= cols * .3:  # no good space: break a long path after a slash, else at the edge
            cut = line.rfind("/", 8, cols) + 1
            cut = cut if cut > cols * .3 else cols
        out.append(line[:cut])
        line = "  " + line[cut:].lstrip(" ")
    return out + [line]


# Arial advances per 1000 em. Liberation Sans and Helvetica share them, so the wrap holds on every system.
_W = {**dict.fromkeys("ijl'", 222), **dict.fromkeys(" fIt.,:;/!|\\[]", 278), **dict.fromkeys("r()-`{}", 333), **dict.fromkeys("Jcksvxyz\"", 500),
      **dict.fromkeys("FTZ", 611), **dict.fromkeys("ABEKPSVXY&", 667), **dict.fromkeys("CDHNRUw", 722), **dict.fromkeys("GOQ", 778),
      **dict.fromkeys("mM", 833), "W": 944, "%": 889, "@": 1015, "+": 584, "=": 584, "<": 584, ">": 584, "→": 1000}


def prose_w(s: str, size: float) -> float:
    return sum(_W.get(c, 556) for c in s) / 1000 * size


def wrap_prose(s: str, width: float, size: float) -> list[str]:
    out, line = [], ""
    for word in s.split(" "):
        trial = f"{line} {word}" if line else word
        if line and prose_w(trial, size) > width:
            out.append(line)
            line = word
        else:
            line = trial
        while prose_w(line, size) > width:  # one very long token
            k = next(i for i in range(len(line), 0, -1) if prose_w(line[:i], size) <= width)
            out.append(line[:k])
            line = line[k:]
    return out + [line]


# two layouts of a before/after picture: the big one has its panes side by side, a row has them stacked
BA = {"demo": {"pane": 440.0, "size": 16.0, "max": 13}, "row": {"pane": 430.0, "size": 17.0, "max": 11}}


CODE_SCALE = .84  # code in a pane is drawn in a smaller monospace, like crew_face.MONO_SCALE


def code_text(raw: str) -> str:
    """The text of every fenced block that names a programming language, in the form quotes are compared in."""
    blocks = re.findall(r"^```(\w+)[^\n]*\n(.*?)^```", raw, re.M | re.S)
    return " ".join(flat(b) for lang, b in blocks if lang.lower() not in ("text", "txt", "markdown", "md"))


def ba_lines(pane: dict, where: str, raw: str) -> list[dict]:
    """The wrapped entries of one pane: [{"mono": bool, "lines": [...]}]. Quotes from a code block are monospace."""
    b, code, out = BA[where], code_text(raw), []
    for x in pane["lines"]:
        mono = flat(x) in code
        lines = wrap(x, int((b["pane"] - 40) / (b["size"] * CODE_SCALE * .602))) if mono else wrap_prose(flat(x), b["pane"] - 44, b["size"])
        out.append({"mono": mono, "lines": lines})
    return out


def flat(text: str) -> str:
    """Markdown as plain running text: marks dropped and hard-wrapped lines joined. Quotes are compared in this form."""
    text = re.sub(r"^\s*(?:#{1,6}|[-*>]|\d+\.)\s+", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text.replace("**", "").replace("`", "")).strip()


def check_quote(line: str, source: str) -> str | None:
    want = flat(line)
    at = source.find(want)
    if not want or at < 0:
        return "is not in the source word for word"
    end = at + len(want)
    if (at and source[at - 1].isalnum() and want[0].isalnum()) or (end < len(source) and source[end].isalnum() and want[-1].isalnum()):
        return "starts or ends in the middle of a word"
    return None


def style(where: str, text: str, limit: int, stop: bool, errs: list[str]):
    if not isinstance(text, str) or not text.strip():
        errs.append(f"{where}: missing")
        return
    if len(text) > limit:
        errs.append(f"{where}: {len(text)} characters, the limit is {limit}")
    if stop and not text.rstrip().endswith("."):
        errs.append(f"{where}: end it with a full stop")
    if any(d in text for d in DASHES):
        errs.append(f"{where}: no long dash")
    if OXFORD.search(text):
        errs.append(f'{where}: no comma before the final "and" or "or"')
    if CLAIM.search(text):
        errs.append(f'{where}: a claim or hype word nothing here measured: "{CLAIM.search(text).group(0)}"')
    if re.search(r"(?<!\w)[*_][^*_\s][^*_]*[*_](?!\w)", text):
        errs.append(f"{where}: no italics")


def check_static(spec: dict, folder: pathlib.Path, repo: pathlib.Path) -> list[str]:
    errs: list[str] = []
    agent = spec.get("agent")
    if agent != folder.name:
        errs.append(f'agent: "{agent}" is not the folder name "{folder.name}"')
    if extra := set(spec) - TOP:
        errs.append(f"unknown keys: {sorted(extra)}")
    style("promise", spec.get("promise"), 90, True, errs)
    if "works" in spec:
        style("works", spec["works"], 110, True, errs)
    d = spec.get("description")
    if agent != HUB_NAME:
        style("description", d, 900, True, errs)
    if isinstance(d, str):
        if not d.startswith("Use when "):
            errs.append('description: must start with "Use when "')
        if "Not for " not in d:
            errs.append('description: must hold a "Not for ..." sentence')
        if len(d) < 250:
            errs.append("description: under 250 characters, name 4 to 6 real tasks")
        if re.search(r"[<>\n]", d):
            errs.append("description: one line, no angle brackets")
        for other in set(re.findall(r"\b[a-z0-9]+(?:-[a-z0-9]+)*-agent\b", d)) - {agent}:
            if not repo_of(other).is_dir():
                errs.append(f"description: {other} is not an agent in the crew")
    runs = spec.get("runs", {})
    for key, r in runs.items():
        if extra := set(r) - RUN:
            errs.append(f"runs.{key}: unknown keys {sorted(extra)}")
        if not isinstance(r.get("cmd"), str) or "\n" in r.get("cmd", ""):
            errs.append(f"runs.{key}: cmd must be one line")
            continue
        if any(x in r["cmd"] for x in DASHES):
            errs.append(f"runs.{key}: no long dash in a command")
        cwd = workdir(repo, agent, cwd_of(spec, r, folder))
        toks = [t.strip("'\"") for t in re.split(r"[\s;|&]+", r["cmd"])]
        if not r.get("network") and not any("/" in t and pathlib.Path(os.path.normpath(cwd / t)).is_file() for t in toks):
            errs.append(f"runs.{key}: the command runs no file of this repo (looked from {cwd.relative_to(repo) if cwd != repo else 'the repo root'})")
    used: set[str] = set()

    def picture(where: str, block: dict, kind: str):
        have = [k for k in ("runs", "before_after") if block.get(k)]
        if len(have) != 1:
            errs.append(f"{where}: give exactly one of runs or before_after")
            return
        if have == ["runs"]:
            for item in block["runs"]:
                key = item if isinstance(item, str) else item.get("run")
                used.add(key)
                if key not in runs:
                    errs.append(f"{where}: no run called {key}")
                if isinstance(item, dict) and item.get("note"):
                    style(f"{where} note", item["note"], 70, False, errs)
            return
        ba = block["before_after"]
        src = repo / ba.get("source", "")
        if not ba.get("source") or not src.is_file():
            errs.append(f"{where}: source file not found in the repo: {ba.get('source')}")
            return
        raw = src.read_text(encoding="utf-8")
        text = flat(raw)
        total = 0
        for side in ("before", "after"):
            pane = ba.get(side)
            if not pane:
                if side == "after" or kind == "demo":
                    errs.append(f"{where}: {side} is missing")
                continue
            style(f"{where}.{side}.label", pane.get("label"), 34, False, errs)
            for i, l in enumerate(pane.get("lines", [])):
                if why := check_quote(l, text):
                    errs.append(f'{where}.{side}.lines[{i}] {why}: "{l[:70]}"')
                if any(x in l for x in DASHES):
                    errs.append(f"{where}.{side}.lines[{i}]: no long dash, quote another line")
            k = sum(len(x["lines"]) for x in ba_lines(pane, kind, raw))
            if not k:
                errs.append(f"{where}.{side}: no lines")
            total += k
            if kind == "demo" and k > BA["demo"]["max"]:
                errs.append(f"{where}.{side}: draws {k} lines, the limit is {BA['demo']['max']}")
        if kind == "row" and total > BA["row"]["max"]:
            errs.append(f"{where}: draws {total} lines in both panes, the limit is {BA['row']['max']}")

    demo = spec.get("demo") or {}
    picture("demo", demo, "demo")
    style("demo.alt", demo.get("alt"), 200, True, errs)
    rows = spec.get("rows") or []
    if not 3 <= len(rows) <= 5:
        errs.append(f"rows: {len(rows)}, give 3 to 5")
    for i, r in enumerate(rows):
        style(f"rows[{i}].title", r.get("title"), 42, False, errs)
        style(f"rows[{i}].sentence", r.get("sentence"), 190, True, errs)
        picture(f"rows[{i}]", r, "row")
    if len({r.get("title") for r in rows}) != len(rows):
        errs.append("rows: two rows share a title")
    if idle := set(runs) - used:
        errs.append(f"runs never shown: {sorted(idle)}")
    ex = folder / "examples"
    if ex.is_dir():
        said = json.dumps(runs)
        for p in sorted(x for x in ex.rglob("*") if x.is_file()):
            rel = p.relative_to(folder).as_posix()
            if p.name.startswith("."):
                errs.append(f"{rel}: hidden file, delete it")
            elif p.stat().st_size > 20_000:
                errs.append(f"{rel}: over 20 KB, make it small")
            elif (repo / rel).exists() and (repo / rel).read_bytes() != p.read_bytes():
                errs.append(f"{rel}: the repo already has a different file with this name")
            if not any(part in said for part in (p.name, p.parent.name + "/", "examples ", "examples\"")):
                errs.append(f"{rel}: no run uses it")
    return errs


def cwd_of(spec: dict, run: dict, folder: pathlib.Path) -> str:
    """Where a run starts: its own cwd, else the spec's, else examples/ when the spec has one, else the skill folder."""
    return run.get("cwd") or spec.get("cwd") or ("examples" if (folder / "examples").is_dir() else "skill")


def workdir(root: pathlib.Path, agent: str, cwd: str) -> pathlib.Path:
    return {"skill": root / "skills" / agent, "root": root}.get(cwd, root / cwd)


class NoSandbox(RuntimeError):
    """This machine cannot box a command in. Nothing was run."""


# What a run has no business talking to: the clipboard, the keychain, other apps.
NO_MACH = ("com.apple.pasteboard.1", "com.apple.SecurityServer", "com.apple.securityd.xpc", "com.apple.coreservices.launchservicesd",
           "com.apple.coreservices.appleevents", "com.apple.dnssd.service")


def sandbox(work: pathlib.Path, network: bool, loopback=False) -> list[str]:
    """The command prefix that boxes a run in. Raises NoSandbox where there is none: a run is never started open."""
    if sys.platform != "darwin" or not (exe := shutil.which("sandbox-exec", path=SAFE_PATH)):
        raise NoSandbox("no sandbox on this machine (it needs macOS and sandbox-exec), so nothing was run")
    w, home = work.resolve(), pathlib.Path.home().resolve()
    if '"' in f"{w}{home}" or "\\" in f"{w}{home}":
        raise NoSandbox("a quote or a backslash in the folder name, so nothing was run")
    prof = ("(version 1)(allow default)"
            f'(deny file-write*)(allow file-write* (subpath "{w}") (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper"))'
            f'(deny file-read* (subpath "{home}") (subpath "/private/tmp") (subpath "/private/var/folders") (subpath "/Volumes") (subpath "/Library/Keychains"))'
            f'(allow file-read-metadata (literal "/private/tmp") (literal "/private/var/folders"))(allow file-read* (subpath "{w}"))'
            "(deny mach-lookup " + " ".join(f'(global-name "{x}")' for x in NO_MACH) + ")(deny appleevent-send)(deny lsopen)"
            "(deny signal)(allow signal (target same-sandbox))" + ("" if network else "(deny network*)")
            + ('(allow network* (local ip "localhost:*"))(allow network-outbound (remote ip "localhost:*"))' if loopback and not network else ""))
    return [exe, "-p", prof]


def boxed(cmd: list[str], cwd: pathlib.Path, work: pathlib.Path, network=False, env: dict | None = None, timeout=180, loopback=False) -> subprocess.CompletedProcess:
    """One command inside the sandbox, with a throwaway HOME under work and nothing of this shell's environment."""
    home, tmp = work / "home", work / "tmp"
    home.mkdir(exist_ok=True), tmp.mkdir(exist_ok=True)
    clean = {"PATH": SAFE_PATH, "HOME": str(home), "TMPDIR": str(tmp), "LANG": "en_GB.UTF-8", "TERM": "dumb", "NO_COLOR": "1",
             "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "COLUMNS": "80"}
    clean.update({k: v.replace("$HOME", str(home)) for k, v in (env or {}).items()})
    try:
        return subprocess.run(sandbox(work, network, loopback) + cmd, cwd=cwd, env=clean, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"timed out after {timeout} s")


def workspace() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="face-", dir="/private/tmp" if sys.platform == "darwin" else None)


def copy_tree(src: pathlib.Path, dst: pathlib.Path, *skip: str, **kw):
    """A copy that never follows a link: a linked file could bring something from outside the repo into a picture or a release."""
    for top, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip]
        if link := next((x for x in dirs + files if x not in skip and os.path.islink(os.path.join(top, x))), None):
            raise SystemExit(f"{src.name}: {os.path.relpath(os.path.join(top, link), src)} is a link, put the file itself there")
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*skip), **kw)


def capture_once(spec: dict, folder: pathlib.Path, repo: pathlib.Path, allow_network=False) -> dict:
    """Every run in order, in one fresh copy of the repo with a throwaway HOME."""
    with workspace() as tmp:
        work = pathlib.Path(tmp)
        copy, home = work / spec["agent"], work / "home"
        copy_tree(repo, copy, ".git", "node_modules", "__pycache__", ".venv")
        if (folder / "examples").is_dir():
            copy_tree(folder / "examples", copy / "examples", dirs_exist_ok=True)
        got = {}
        for key, r in spec.get("runs", {}).items():
            cwd, net = workdir(copy, spec["agent"], cwd_of(spec, r, folder)), r.get("network") is True
            if net and not allow_network:
                got[key] = {"cmd": r["cmd"], "out": [], "exit": -1, "error": "wants the network: read the command, then pass --allow-network"}
                continue

            def go(cmd):
                return boxed(["/bin/bash", "-c", cmd], cwd, work, net, spec.get("env"))
            if r.get("pre"):
                p = go(r["pre"])
                if p.returncode:
                    got[key] = {"cmd": r["cmd"], "out": [], "exit": -1, "error": "pre failed: " + (p.stderr or p.stdout).strip()[:300]}
                    continue
            p = go(r["cmd"])
            text = (p.stdout + p.stderr).rstrip("\n").expandtabs(4)
            got[key] = {"cmd": r["cmd"], "out": text.split("\n") if text else [], "exit": p.returncode}
            if str(work) in text or str(pathlib.Path.home()) in text or "/private/tmp/face-" in text:
                got[key]["error"] = "the output prints a machine path, use relative paths"
        return got


def drawn(runs: dict, items: list, cols: int) -> int:
    k = 0
    for n, item in enumerate(items):
        r = runs[item if isinstance(item, str) else item["run"]]
        k += (n > 0) + bool(isinstance(item, dict) and item.get("note")) + len(wrap("$ " + r["cmd"], cols)) + sum(len(wrap(l, cols)) for l in r["out"]) + 1
    return k


def check_runs(spec: dict, folder: pathlib.Path, repo: pathlib.Path, allow_network=False, saved: dict | None = None) -> tuple[list[str], dict]:
    """saved: what these same runs printed at the last green build of the same files. They are judged again, not run again."""
    if not spec.get("runs"):
        return [], {}
    try:
        got = saved or capture_once(spec, folder, repo, allow_network)
        again = saved or capture_once(spec, folder, repo, allow_network)
    except NoSandbox as e:
        return [f"runs: SKIPPED, {e}"], {}
    errs = []
    for key, r in spec["runs"].items():
        g = got[key]
        if g.get("error"):
            errs.append(f"runs.{key}: {g['error']}")
            continue
        if g["exit"] != r.get("exit", 0):
            errs.append(f"runs.{key}: exit {g['exit']}, the spec says {r.get('exit', 0)}. Last line: {(g['out'] or [''])[-1][:160]}")
        if not g["out"]:
            errs.append(f"runs.{key}: prints nothing")
        if any(x in l for l in g["out"] for x in DASHES):
            errs.append(f"runs.{key}: the output holds a long dash, show another run")
        if (again[key]["out"], again[key]["exit"]) != (g["out"], g["exit"]) and not r.get("varies"):
            errs.append(f'runs.{key}: two runs print different text (a date or a time?). Change the run, or set "varies": true if that is the point of it')
    for where, block, cols, cap in [("demo", spec["demo"], DEMO_COLS, DEMO_MAX)] + [(f"rows[{i}]", r, ROW_COLS, ROW_MAX) for i, r in enumerate(spec["rows"])]:
        if block.get("runs"):
            k = drawn(got, block["runs"], cols)
            if k > cap:
                errs.append(f"{where}: draws {k} lines at {cols} columns, the limit is {cap}")
    return errs, got


def house_style(folder: pathlib.Path, own=False) -> list[str]:
    """The crew lint (names, paths, emails, house style) on the spec folder. The private word lists come from the environment.
    own: the copy of the lint in that folder, called the way its CI calls it."""
    if not os.environ.get("CHECK_BANNED_WORDS"):
        private = PARENT / "oss-workers-plan-2026-12-29/private"
        if not (private / "banned-words.txt").is_file():
            return ["names gate: set CHECK_BANNED_WORDS and CHECK_ALLOW_PATTERNS"]
        os.environ.update(CHECK_BANNED_WORDS=str(private / "banned-words.txt"), CHECK_ALLOW_PATTERNS=str(private / "allow-patterns.txt"))
    env, extra = dict(os.environ), PARENT / "oss-workers-plan-2026-12-29/rollout-v3/allow-additions.txt"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as both:  # the new marketplace name, until stage 3 merges it
        if extra.is_file() and env.get("CHECK_ALLOW_PATTERNS"):
            both.write(pathlib.Path(env["CHECK_ALLOW_PATTERNS"]).read_text(encoding="utf-8").rstrip("\n") + "\n" + extra.read_text(encoding="utf-8"))
            both.flush()
            env["CHECK_ALLOW_PATTERNS"] = both.name
        return _lint(folder, env, own)


def trusted_lint(tool: pathlib.Path) -> bool:
    """The lint is handed the private word lists, so the only copy ever run is byte for byte the hub's."""
    same = [hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() and not p.is_symlink() else p for p in (tool, HUB / "tools/check_repo.py")]
    return same[0] == same[1]


def _lint(folder: pathlib.Path, env: dict, own=False) -> list[str]:
    tool = (folder if own else HUB) / "tools/check_repo.py"
    if not trusted_lint(tool):
        return ["tools/check_repo.py is not the hub's copy, so it was not run"]
    generic = [] if own and folder.parent.name in OUTSIDE | {HUB_NAME} else ["--generic"]
    r = subprocess.run([sys.executable, "-I", str(tool), "--root", str(folder), *generic], capture_output=True, text=True, env=env)
    return [f"lint: {l}" for l in r.stdout.splitlines()] or ([] if r.returncode == 0 else [f"lint failed: {r.stderr.strip()[:200]}"])


def check(folder: pathlib.Path, run=True, allow_network=False) -> list[str]:
    folder = folder.resolve()
    try:
        spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"spec.json: {e}"]
    repo = repo_of(folder.name)
    if not repo.is_dir():
        return [f"no local repo for {folder.name} at {repo.parent.name}/"]
    errs = check_static(spec, folder, repo)
    if run and not errs:
        errs, got = check_runs(spec, folder, repo, allow_network)
        if got:
            (folder / "runs.json").write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return errs + house_style(folder)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["check"])
    ap.add_argument("folders", nargs="+", type=pathlib.Path)
    ap.add_argument("--no-run", action="store_true")
    ap.add_argument("--allow-network", action="store_true", help='let a run marked "network": true reach the internet')
    a = ap.parse_args()
    bad = 0
    for f in a.folders:
        errs = check(f, not a.no_run, a.allow_network)
        bad += bool(errs)
        print(f"{f.resolve().name}: {'OK' if not errs else f'{len(errs)} problem(s)'}")
        for e in errs:
            print("  -", e)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
