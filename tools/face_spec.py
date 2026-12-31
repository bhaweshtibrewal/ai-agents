#!/usr/bin/env python3
"""The face spec of one agent: check it and capture its runs. The format is in rollout-v3/SPEC-FORMAT.md.

    python3 tools/face_spec.py check SPEC_DIR [SPEC_DIR ...]     # rules, quotes and real runs; exit 1 on any problem
    python3 tools/face_spec.py check SPEC_DIR --no-run           # rules and quotes only
    python3 tools/face_spec.py check SPEC_DIR --allow-network    # a run marked "network": true needs this from the operator

A spec writer runs `check` on their own folder. It copies the agent repo and the spec's examples/ to a temporary
folder, runs every command there twice with a throwaway HOME inside a macOS sandbox (no network, no writes outside that
folder, no reads of the real home folder or of other temporary folders, no launchctl, no other process, no terminal, no
clipboard and no keychain: whatever is not on its short list is refused), then saves what was printed to
SPEC_DIR/runs.json. On a machine without that sandbox nothing is run and the check fails. That file is only ever written
by this tool. Standard library only.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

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
H1_MOST = 60  # characters after the name
HYPE = re.compile(r"\b(ultimate|best|perfect\w*|powerful|amazing|incredible|magic\w*|unlock\w*|unleash\w*|empower\w*|leverage\w*|game[- ]chang\w*|next[- ]level|cutting[- ]edge|"
                  r"ai[- ]powered|smart(er|est)?|always|never|every time|instant\w*|in seconds|in minutes|100|safer|better than|win(s|ning)?|double|triple|skyrocket\w*|viral|rank first|number one)\b", re.I)
TOP = {"agent", "h1", "search", "promise", "wont", "works", "description", "cwd", "env", "runs", "demo", "rows", "notes"}
RUN = {"cmd", "pre", "exit", "varies", "network", "cwd"}
SKIP = (".git", "node_modules", "__pycache__", ".venv")  # never copied into a box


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


def check_h1(spec: dict, errs: list[str]):
    """The page title is "<Name>: <h1>": broad, short, what the reader wins and nothing the agent cannot keep."""
    h = spec.get("h1")
    style("h1", h, H1_MOST, False, errs)
    if not isinstance(h, str) or not h.strip():
        return
    if m := HYPE.search(h):
        errs.append(f'h1: a word that promises too much or says nothing: "{m[0]}"')
    if re.search(r"\d", h):
        errs.append("h1: no number, a title has no room for its proof")
    if h != h.strip() or h.endswith((".", "!", "?", ":")):
        errs.append("h1: no mark and no space at the end")
    if re.match(r"[A-Z][a-z]", h):
        errs.append("h1: it follows a colon, so it starts small")
    if ":" in h or "<" in h:
        errs.append("h1: no second colon and no tag")
    if words_of(h) == words_of(spec.get("promise") or ""):
        errs.append("h1: the same words as the promise under it")


def words_of(text: str) -> str:
    return " ".join(re.findall(r"[\w']+", text.lower()))


def check_static(spec: dict, folder: pathlib.Path, repo: pathlib.Path) -> list[str]:
    errs: list[str] = []
    agent = spec.get("agent")
    if agent != folder.name:
        errs.append(f'agent: "{agent}" is not the folder name "{folder.name}"')
    if extra := set(spec) - TOP:
        errs.append(f"unknown keys: {sorted(extra)}")
    style("promise", spec.get("promise"), 90, True, errs)
    if agent != HUB_NAME:
        check_h1(spec, errs)
    if "search" in spec:
        style("search", spec["search"], 60, False, errs)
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
    errs += [f"env: {k!r} is not a plain variable name" for k in spec.get("env") or {} if not re.fullmatch(r"[A-Za-z_]\w*", k)]
    for key, r in runs.items():
        if extra := set(r) - RUN:
            errs.append(f"runs.{key}: unknown keys {sorted(extra)}")
        if not isinstance(r.get("cmd"), str) or "\n" in r.get("cmd", ""):
            errs.append(f"runs.{key}: cmd must be one line")
            continue
        if any(x in r["cmd"] for x in DASHES):
            errs.append(f"runs.{key}: no long dash in a command")
        try:
            cwd = workdir(repo, agent, cwd_of(spec, r, folder))
        except Leaves as e:
            errs.append(f"runs.{key}: cwd {e}")
            continue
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
        try:
            src = inside(repo, ba.get("source") or "")
        except Leaves as e:
            errs.append(f"{where}: source {e}")
            return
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


class Leaves(ValueError):
    """A path in a spec that points out of the repo."""


def inside(root: pathlib.Path, rel: str) -> pathlib.Path:
    """root/rel. Raises Leaves when rel is absolute, climbs with .. or passes through a link."""
    if not isinstance(rel, str) or rel.startswith("/") or ".." in (parts := pathlib.PurePosixPath(rel).parts):
        raise Leaves(f'"{rel}" leaves the repo, give a path inside it')
    at = root
    for part in parts:
        at = at / part
        if at.is_symlink():
            raise Leaves(f'"{rel}" goes through a link, put the folder or file itself there')
    return at


def workdir(root: pathlib.Path, agent: str, cwd: str) -> pathlib.Path:
    return inside(root, {"skill": f"skills/{agent}", "root": "."}.get(cwd, cwd))


class NoSandbox(RuntimeError):
    """This machine cannot box a command in. Nothing was run."""


# The box. Everything is refused, then the few things bash and python need are allowed: read the system and the tools, start
# programs, look at this machine's facts and work in one folder. Nothing here starts or steers a launchd job or reaches the
# terminal, another app or another process. Both rules on process facts are needed, and by name: with one of them missing
# a run could read the variables of this user's other processes (seen on macOS 27.3).
SYSTEM = ("/usr", "/bin", "/sbin", "/System", "/Library", "/opt/homebrew", "/Applications/Xcode.app", "/private/etc", "/private/var/select",
          "/private/var/db/timezone", "/private/var/db/dyld", "/private/var/db/xcode_select_link", "/dev/fd")
DEVICES = ("/dev/null", "/dev/zero", "/dev/random", "/dev/urandom", "/dev/dtracehelper")
MACH = ("com.apple.system.opendirectoryd.libinfo", "com.apple.system.notification_center", "com.apple.system.logger")
MACH_NET = ("com.apple.SystemConfiguration.configd", "com.apple.dnssd.service", "com.apple.trustd.agent", "com.apple.trustd")
# Programs that ask another process to act for them. The rules above already leave them helpless, this names them.
NO_EXEC = ("/bin/launchctl", "/usr/bin/open", "/usr/bin/osascript", "/usr/bin/at", "/usr/bin/crontab", "/usr/bin/shortcuts", "/usr/bin/automator",
           "/usr/bin/ssh", "/usr/bin/sudo", "/usr/bin/su", "/usr/bin/login", "/usr/bin/security", "/usr/bin/pbcopy", "/usr/bin/pbpaste")


def rule(what: str, kind: str, names) -> str:
    return f"(allow {what} " + " ".join(f'({kind} "{x}")' for x in names) + ")"


def sandbox(work: pathlib.Path, network: bool, loopback=False, mark="face.box") -> list[str]:
    """The command prefix that boxes a run in. Raises NoSandbox where there is none: a run is never started open.
    work is a real path (see Workspace). It is not resolved here, so a link put in its place later changes nothing.
    loopback: a server on this machine, reached from this machine. Never "network*" with a local address there: a socket that is
    not bound yet counts as local, so that rule let a test reach the internet (seen on macOS 27.3). The box cannot tell 127.0.0.1 from this machine's address
    on the local network when something listens, so repo_face.repo_tests looks for that before it runs."""
    if sys.platform != "darwin" or not (exe := shutil.which("sandbox-exec", path=SAFE_PATH)):
        raise NoSandbox("no sandbox on this machine (it needs macOS and sandbox-exec), so nothing was run")
    if '"' in str(work) or "\\" in str(work):
        raise NoSandbox("a quote or a backslash in the folder name, so nothing was run")
    prof = ("(version 1)(deny default)(allow process-fork)(allow process-exec)(allow signal (target same-sandbox))"
            '(allow sysctl-read)(deny sysctl-read (sysctl-name-prefix "kern.proc"))(allow ipc-posix-sem (ipc-posix-name-regex #"^/mp-"))'
            + rule("file-read*", "subpath", SYSTEM) + rule("file-read* file-write-data", "literal", DEVICES)
            + rule("file-read*", "literal", ("/",)) + rule("file-read-metadata", "literal", ("/private", "/private/tmp", "/private/var", "/tmp", "/var", "/etc", "/dev", "/opt", "/Applications"))
            + '(deny file-read* (subpath "/Library/Keychains"))'
            + f'(allow file-read* file-write* file-ioctl (subpath "{work}"))(deny file-write* (literal "{work}"))'  # its content, never the folder itself
            + rule("mach-lookup", "global-name", (mark, *MACH, *(MACH_NET if network else ())))
            + ('(allow system-socket)(allow network-outbound (remote ip "*:*"))'
               '(allow network-outbound (literal "/private/var/run/mDNSResponder"))' if network else "")
            + ('(allow network-bind network-inbound (local ip "localhost:*"))(allow network-outbound (remote ip "localhost:*"))' if loopback and not network else "")
            + ('(deny network-outbound (remote ip "localhost:*"))' if network else "")  # after every other network rule, or it is not kept
            + "(deny job-creation)(deny process-info*)(allow process-info-listpids)(allow process-info-pidinfo process-info-pidfdinfo (target same-sandbox))"
            + "(deny process-exec " + " ".join(f'(literal "{x}")' for x in NO_EXEC) + ")")
    return [exe, "-p", prof]


class Workspace:
    """A folder the box may write to, resolved once when it is made. Before every command it must still be that same folder."""
    def __init__(self, path: str):
        self.path = pathlib.Path(path).resolve(strict=True)
        self.id = self.now()
        self.mark, self.before = f"face.box.{secrets.token_hex(16)}", processes()
        self.home, self.tmp = self.path / "home", self.path / "tmp"
        self.home.mkdir(), self.tmp.mkdir()

    def now(self) -> tuple[int, int] | None:
        try:
            st = os.lstat(self.path)
        except OSError:
            return None
        return (st.st_dev, st.st_ino) if stat.S_ISDIR(st.st_mode) else None

    def check(self, cwd: pathlib.Path):
        if self.now() != self.id:
            raise SystemExit("the work folder was swapped for something else during the run, so the build stops here")
        try:
            at = inside(self.path, cwd.relative_to(self.path).as_posix())
        except ValueError as e:
            raise SystemExit(f"a run may only start inside its own copy: {e}") from None
        if not at.is_dir():
            raise SystemExit(f"a run starts in {cwd.relative_to(self.path)}, which is not a folder")


@contextlib.contextmanager
def workspace():
    with tempfile.TemporaryDirectory(prefix="face-", dir="/private/tmp" if sys.platform == "darwin" else None) as tmp:
        yield Workspace(tmp)


def processes() -> dict[int, str]:
    """This user's processes and when each started."""
    out = subprocess.run(["/bin/ps", "-axo", "pid=,uid=,lstart="], capture_output=True, text=True, check=True).stdout
    return {int(pid): start for pid, uid, start in (l.split(None, 2) for l in out.splitlines()) if int(uid) == os.getuid()}


def ours(box: Workspace) -> list[int]:
    """The processes that live in this box. The kernel is asked, by the box's mark: a name drawn for this box that only its
    own profile allows. A process that was there before the box is never looked at."""
    ask = ctypes.CDLL(None).sandbox_check
    ask.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]

    def may(pid, name):  # 2: a mach service name. 0x40000000: no line in the system log
        return ask(pid, b"mach-lookup", 2 | 0x40000000, ctypes.c_char_p(name.encode())) == 0
    new = [pid for pid, start in processes().items() if box.before.get(pid) != start and pid != os.getpid()]
    return [pid for pid in new if ask(pid, None, 0) == 1 and may(pid, box.mark) and not may(pid, box.mark + "-not")]


def sweep(box: Workspace):
    """End what a command left running: it would still be there after the build, or change files under the next command."""
    for _ in range(50):
        if not (left := ours(box)):
            return
        for sig in (signal.SIGSTOP, signal.SIGKILL):  # stop them all first, so none can start another
            for pid in left:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, sig)
        time.sleep(.02)
    raise SystemExit("a run keeps starting processes that cannot be ended, so the build stops here")


def boxed(cmd: list[str], cwd: pathlib.Path, box: Workspace, network=False, env: dict | None = None, timeout=180, loopback=False) -> subprocess.CompletedProcess:
    """One command inside the sandbox, with a throwaway HOME in the box and nothing of this shell: no variable, no terminal."""
    prefix = sandbox(box.path, network, loopback, box.mark)
    box.check(cwd)
    clean = {"PATH": SAFE_PATH, "HOME": str(box.home), "TMPDIR": str(box.tmp), "LANG": "en_GB.UTF-8", "TERM": "dumb", "NO_COLOR": "1",
             "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "COLUMNS": "80"}
    # the spec's own variables are set inside the box: sandbox-exec itself starts outside it and would obey some of them
    own = [f"{k}={v.replace('$HOME', str(box.home))}" for k, v in (env or {}).items()]
    try:
        return subprocess.run([*prefix, "/usr/bin/env", *own, *cmd], cwd=cwd, env=clean, capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, start_new_session=True)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"timed out after {timeout} s")
    finally:
        sweep(box)


def no_links(src: pathlib.Path, *skip: str):
    """A linked file or folder, src itself included, could bring something from outside the repo into a picture or a release."""
    if src.is_symlink():
        raise SystemExit(f"{src.name} is a link, put the folder itself there")
    for top, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip]
        if link := next((x for x in dirs + files if x not in skip and os.path.islink(os.path.join(top, x))), None):
            raise SystemExit(f"{src.name}: {os.path.relpath(os.path.join(top, link), src)} is a link, put the file itself there")


def copy_tree(src: pathlib.Path, dst: pathlib.Path, *skip: str, **kw):
    """A copy that never follows a link. symlinks=True: one that turns up after the check is copied as a link, not read."""
    no_links(src, *skip)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*skip), symlinks=True, **kw)


def plain(text: str) -> str:
    """Text of a run or a spec for the operator's terminal, without the codes a terminal would act on."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "?", text)


def capture_once(spec: dict, folder: pathlib.Path, repo: pathlib.Path, allow_network=False) -> dict:
    """Every run in order, in one fresh copy of the repo with a throwaway HOME."""
    with workspace() as box:
        work = box.path
        copy = work / spec["agent"]
        copy_tree(repo, copy, *SKIP)
        if (folder / "examples").is_dir():  # true for a link too, which copy_tree refuses
            copy_tree(folder / "examples", copy / "examples", dirs_exist_ok=True)
        got = {}
        for key, r in spec.get("runs", {}).items():
            cwd, net = workdir(copy, spec["agent"], cwd_of(spec, r, folder)), r.get("network") is True
            if net and not allow_network:
                got[key] = {"cmd": r["cmd"], "out": [], "exit": -1, "error": "wants the network: read the command, then pass --allow-network"}
                continue

            def go(cmd):
                return boxed(["/bin/bash", "-c", cmd], cwd, box, net, spec.get("env"))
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
    try:
        no_links(repo, *SKIP), no_links(folder)
    except SystemExit as e:
        return [str(e)]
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
            print("  -", plain(e))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
