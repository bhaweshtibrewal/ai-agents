#!/usr/bin/env python3
"""Repo face v3: build the whole next version of a crew repo from its checkout and its face spec, then copy it in.

    python3 tools/repo_face.py build --specs DIR --out BUILD [--only a,b] [--date YYYY-MM-DD]
    python3 tools/repo_face.py render --out BUILD [--only a,b]          # GitHub-rendered shots at 1012 and 390 px
    python3 tools/repo_face.py hub --specs DIR                          # this hub's own pictures, from DIR/ai-agents
    python3 tools/repo_face.py versions --out BUILD                     # the new versions, into catalog/skills.json
    python3 tools/repo_face.py hub-check                                # every gate on this hub, after the pages are built
    python3 tools/repo_face.py apply --out BUILD [--only a,b]           # copy the built files into the local checkout

build never touches a checkout. For each agent it writes BUILD/<agent>/repo (every file of the next commit),
BUILD/<agent>/runs.json (what the shown runs printed) and BUILD/<agent>/gates.json. It captures the runs again in a
sandboxed copy, draws the header, badges, terminals and before/after pictures, writes the new README around the old
text (every section is kept, most of them folded), swaps the old hub and marketplace names, sets the new skill
description, raises the minor version and runs every gate. Exit 1 when any gate of any agent fails.

A gate whose tool is missing is printed as SKIPPED and apply then refuses the repo. apply --dry-run writes nothing.
apply refuses a checkout that has changes or has moved since the build. It never commits and never pushes.
The spec format is in face_spec.py and rollout-v3/SPEC-FORMAT.md. PNGs need headless Chrome.
"""
from __future__ import annotations

import argparse
import datetime
import filecmp
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import crew_face as cf  # noqa: E402
import face_spec as fs  # noqa: E402

HUB = pathlib.Path(__file__).resolve().parents[1]
CAT = json.loads((HUB / "catalog/skills.json").read_text(encoding="utf-8"))
MAKER = CAT["maker"]["name"]
(OWNER, HUB_NAME), MARKET = CAT["hub"].split("/"), CAT["marketplace"]
OLD_HUB, OLD_BRAND = "xtarvrse-" + "skills", "Xtarvrse " + "Skills"
HUB_REPO = CAT["hub"]
HUB_URL = f"https://github.com/{HUB_REPO}"
SITE_URL = f"https://{OWNER}.com/ai-agents/"
NPM_URL = f"https://www.npmjs.com/package/{OWNER}-crew"
CREW = f"{MAKER}'s AI Crew"
WORKS = "Works in Claude Code, ChatGPT, Gemini, Codex, Cursor and GitHub Copilot."
CREW_N = len(CAT["skills"])
PHONE = "(max-width: 600px)"
PHONE_COLS = 46
SKIP = {".git", "node_modules", "__pycache__", ".venv"}
TEXT = {".md", ".txt", ".cff", ".json", ".yml", ".yaml", ".py", ".toml", ""}

# ---------- names: everything that still points at the old hub or marketplace ----------

RENAME = [
    (rf"https://{OWNER}\.github\.io/{OLD_HUB}/?", SITE_URL),
    (rf"{OWNER}/{OLD_HUB}", HUB_REPO),
    (rf"@{OLD_HUB}", f"@{MARKET}"),
    (r"From the Xtarvrse marketplace \(all skills\)", "From the crew marketplace (all agents)"),
    (r"from the Xtarvrse marketplace", "from the crew marketplace"),
    (OLD_BRAND, CREW),
]


def rename(text: str) -> str:
    for old, new in RENAME:
        text = re.sub(old, new, text)
    return text


INBOX = ("- GitHub route: the user forks {hub} and opens a pull request that adds the text to\n"
         "  `learnings/{name}.md` (create the file if it is not there). Never change SKILL.md in a suggestion.")


def improve_route(text: str, name: str) -> str:
    """Suggestions go to the one inbox on the hub."""
    return re.sub(r"- GitHub route: .*?(?=\n- |\n\n)", INBOX.format(hub=HUB_URL, name=name), text, count=1, flags=re.S)


def set_description(repo: pathlib.Path, name: str, desc: str):
    p = repo / "skills" / name / "SKILL.md"
    text = p.read_text(encoding="utf-8")
    new, k = re.subn(r"^description:.*?(?=^\S)", lambda _: f"description: >-\n  {desc}\n", text, count=1, flags=re.M | re.S)
    if k != 1:
        raise SystemExit(f"{name}: no description in SKILL.md")
    p.write_text(new, encoding="utf-8")
    was = json.loads((repo / ".claude-plugin/plugin.json").read_text(encoding="utf-8")).get("description")
    for f in ("plugin.json", "marketplace.json"):
        q = repo / ".claude-plugin" / f
        if q.is_file():
            d = json.loads(q.read_text(encoding="utf-8"))
            if d.get("description") == was:  # a marketplace may carry its own shorter line
                d["description"] = desc
            for pl in d.get("plugins", []):
                if pl.get("name") == name:
                    pl["description"] = desc
            q.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def raise_version(repo: pathlib.Path, name: str, date: str, examples: bool, desc: bool) -> str:
    """Minor version up, in every file that states it, plus a changelog entry."""
    pj = repo / ".claude-plugin/plugin.json"
    old = json.loads(pj.read_text(encoding="utf-8"))["version"]
    a, b, _ = old.split(".")
    new = f"{a}.{int(b) + 1}.0"
    for rel, pat in ((".claude-plugin/plugin.json", rf'("version":\s*"){re.escape(old)}(")'), (".claude-plugin/marketplace.json", rf'("version":\s*"){re.escape(old)}(")'),
                     (f"skills/{name}/SKILL.md", rf'(^\s+version:\s*"?){re.escape(old)}("?$)'), ("CITATION.cff", rf'(^version:\s*"?){re.escape(old)}("?$)'),
                     ("llms.txt", rf"(Version: ){re.escape(old)}(\b)"), ("package.json", rf'("version":\s*"){re.escape(old)}(")')):
        p = repo / rel
        if p.is_file():
            p.write_text(re.sub(pat, rf"\g<1>{new}\g<2>", p.read_text(encoding="utf-8"), count=1, flags=re.M), encoding="utf-8")
    c = repo / "CITATION.cff"
    if c.is_file():
        c.write_text(re.sub(r"^date-released:.*$", f"date-released: {date}", c.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    log = repo / "CHANGELOG.md"
    if not log.is_file():  # one repo keeps its history in the README
        log.write_text("# Changelog\n\n## Earlier releases\n\nSee the Changelog section of the [README](README.md#changelog).\n", encoding="utf-8")
    text = log.read_text(encoding="utf-8")
    v = "v" if re.search(r"^## v\d", text, re.M) else ""
    said = ["- New README: what it does is shown first, with every earlier section kept below."]
    if desc:
        said.append("- The skill description starts with the tasks it is for, so an agent can match a request to it.")
    if examples:
        said.append("- `examples/`: the input files of the runs in the README, so you can repeat them.")
    said.append(f"- The crew hub is now {HUB_URL}. Install from it with `{name}@{MARKET}`.")
    entry = f"## {v}{new}\n\n" + "\n".join(said) + "\n\n"
    m = re.search(r"^## ", text, re.M)
    at = m.start() if m else len(text)
    log.write_text(text[:at] + entry + text[at:], encoding="utf-8")
    return new


# ---------- README ----------

OPEN = ["Quick install", "Quick start", "Use it over MCP"]
TAIL = ["About the maker", "Licence"]
# (what the closed line says for each section it holds, in order). A pattern not listed lands under "More".
FOLDS = [
    [(r"What this plugin changes", "What this plugin changes: read this before you install")],
    [(r"First run", "first run"), (r"Demo: .*", "a demo"), (r"How it works.*", "how it works"), (r"Rules it follows", "the rules it follows")],
    [(r"When to use it", "when to use it"), (r"Example prompts", "example prompts")],
    [(r".* compared with .*", "how it compares"), (r"What .* does not do", "what it does not do")],
    [(r"Run (it|the audit) .*", "run it on every commit")],
    [(r"Use it with", "Use it with Claude, ChatGPT, Gemini, Codex, Cursor, GitHub Copilot and local agents")],
    [(r"FAQ", "FAQ")],
    [(r"Install", "every install route"), (r"Use", "use"), (r"Test", "tests")],
    [(r"Repo layout", "repo layout"), (r"Rebuilding the catalogue", "rebuilding the catalogue"), (r"Checking the repo", "checks"), (r"Changelog", "changelog")],
]


def listed(words: list[str]) -> str:
    s = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
    return s[0].upper() + s[1:]


def sections(text: str) -> tuple[str, str, list[tuple[str, str]]]:
    """(header, lead, [(heading, body)]). A "## " inside a code fence is not a heading."""
    lines, fence, cuts = text.split("\n"), False, []
    for i, l in enumerate(lines):
        if l.startswith("```"):
            fence = not fence
        elif l.startswith("## ") and not fence:
            cuts.append(i)
    top = "\n".join(lines[:cuts[0]]) if cuts else text
    secs = [(lines[a][3:].strip(), "\n".join(lines[a + 1:b]).strip("\n")) for a, b in zip(cuts, cuts[1:] + [len(lines)])]
    m = re.search(r"</div>\n", top)
    header, lead = (top[:m.end()], top[m.end():]) if m else ("", top)
    return header, "\n".join(l for l in lead.split("\n") if not l.startswith("> **See all")).strip("\n"), secs


def fold(summary: str, body: list[str]) -> list[str]:
    return ["<details>", f"<summary><b>{escape(summary)}</b></summary>", ""] + body + ["</details>", ""]


def themed(stem: str, alt: str, attrs: str) -> str:
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{stem}-dark.svg">'
            f'<img src="assets/{stem}-light.svg" alt={quoteattr(alt)} {attrs}></picture>')


def repeat_runs(spec: dict, folder: pathlib.Path, slug: str) -> list[str]:
    """The exact commands behind the pictures, so a reader can run them."""
    if not spec.get("runs"):
        return []
    name, at = spec["agent"], None
    out = ["Every terminal on this page is a captured run of the files in this repo. Nothing in it was edited, long lines are only", "wrapped. To repeat them:", "", "```bash", f"git clone https://github.com/{slug}"]
    for r in spec["runs"].values():
        cwd = fs.cwd_of(spec, r, folder)
        rel = {"skill": f"/skills/{name}", "root": ""}.get(cwd, "/" + cwd)
        if rel != at:
            out.append(f"cd {name}{rel}" if at is None else f'cd "$(git rev-parse --show-toplevel){rel}"')
            at = rel
        out += [x for x in (r.get("pre"), r["cmd"]) if x]
    return fold("Repeat the runs on this page", out + ["```", ""])


def rows_block(spec: dict, width: int) -> list[str]:
    """Title, picture on the right, sentence. On a phone the picture takes the full width and the words follow it."""
    o = []
    for i, r in enumerate(spec["rows"]):
        kind = "a captured run" if r.get("runs") else "quoted from the worked example"
        o += [f"<h3>{escape(r['title'])}</h3>", "", f'<img align="right" src="assets/row-{i + 1}.svg" alt={quoteattr(r["title"] + ": " + kind)} width="{width}">', "",
              r["sentence"], "", '<br clear="all">', ""]
    return o


def wont(spec: dict) -> list[str]:
    """One visible line under the rows, from the agent's own "Not for ..." text (or the spec's "wont" when its limits say it better)."""
    said = spec.get("wont")
    if not said:
        m = re.search(r"\bNot for (.+)$", spec.get("description", ""))
        if not m:
            return []
        said = re.sub(r"\bor for ", "or ", m[1])
    titles = {s["name"]: s["title"] for s in CAT["skills"]}
    said = re.sub(r"\(use ([a-z0-9-]+-agent)\)", lambda m: f"(use the [{titles[m[1]]}](https://github.com/{OWNER}/{m[1]}))", said)
    return [f"**What it won't do:** {said}", ""]


def readme(old: str, spec: dict, meta: dict, folder: pathlib.Path) -> str:
    name, slug = spec["agent"], f"{OWNER}/{spec['agent']}"
    header, lead, secs = sections(old)
    h1 = re.search(r"^# (.+)$", header or old, re.M).group(1)
    alt = f"{meta['title']}: {meta['tagline'].rstrip('.')}. A free, open-source AI agent by {MAKER}."
    badges = " ".join(f'<a href="{href}">{themed("badge-" + stem, "Website of the crew" if stem == "site" else f"{label.capitalize()}: {value}", 'height="30"')}</a>' for stem, label, value, href in meta["badges"])
    o = ['<div align="center">', "", "<picture>", '  <source media="(prefers-color-scheme: dark)" srcset="assets/header-dark.png">',
         f'  <img src="assets/header-light.png" alt={quoteattr(alt)} width="100%">', "</picture>", "", f"# {h1}", "",
         f"<h3>{escape(spec['promise'])}</h3>", "", spec.get("works", WORKS), "", badges, "",
         f'<h3><a href="#quick-install">Install</a> &nbsp;·&nbsp; <a href="{HUB_URL}">All {CREW_N} AI agents</a></h3>', "",
         f'<p><picture><source media="{PHONE}" srcset="assets/demo-phone.svg"><img src="assets/demo.svg" alt={quoteattr(spec["demo"]["alt"])} width="100%"></picture></p>', "", "</div>", "",
         lead, ""]
    by, used = dict(secs), set()

    def sec(h):
        used.add(h)
        return [f"## {h}", "", by[h], ""]
    o += ["## What it does", ""]
    o += rows_block(spec, meta["row_w"]) + wont(spec)
    if "What it does" in by:
        used.add("What it does")
        o += fold("Everything it does, in full", [by["What it does"], ""])
    o += repeat_runs(spec, folder, slug)
    if "Quick install" not in by:
        o += ["## Quick install", "", "```bash", f"npx skills add {slug}", "```", "", "Every install route is under [Install](#install).", ""]
    for h in OPEN:
        if h in by:
            o += sec(h)
    for group in FOLDS:
        hit = [(h, said) for pat, said in group for h, _ in secs if h not in used and h not in TAIL and re.fullmatch(pat, h)]
        if hit:
            o += fold(listed(list(dict.fromkeys(s for _, s in hit))), [x for h, _ in hit for x in sec(h)])
    rest = [h for h, _ in secs if h not in used and h not in TAIL]
    if rest:
        o += fold("More", [x for h in rest for x in sec(h)])
    for h in TAIL:
        if h in by:
            o += sec(h)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(o)).rstrip("\n") + "\n"
    return text.replace("banner and social preview images", "header, demo and social preview images")


def lost(old: str, new: str) -> list[str]:
    """Headings and links of the old body (names already swapped) that the new README does not hold."""
    body = old[len(sections(old)[0]):]
    heads = [l for l in body.split("\n") if re.match(r"#{2,3} ", l)]
    links = set(re.findall(r"\]\(([^)\s]+)\)", body)) | set(re.findall(r"https?://[^\s)>\"'`]+", body))
    lines = set(new.split("\n"))
    text = [l for l in body.split("\n") if l.strip() and l not in lines and "social preview images" not in l and not l.startswith("> **See all")]
    return [h for h in heads if h not in lines] + [u for u in sorted(links) if u not in new] + [f"text: {l[:80]}" for l in text]


# ---------- assets ----------

def invented(source: pathlib.Path) -> bool:
    """True when the quoted file, or the brief beside it, says its example is made up. The picture then says so too."""
    heads = [p.read_text(encoding="utf-8")[:600] for p in (source, source.parent / "brief.md") if p.is_file()]
    return any(re.search(r"\b(invented|fictional|made[- ]up)\b", h, re.I) for h in heads)


def pictures(spec: dict, runs: dict, repo: pathlib.Path, assets: pathlib.Path, accent: str):
    def steps(items):
        return [{"cmd": runs[k]["cmd"], "out": runs[k]["out"], "exit": runs[k]["exit"], "note": note} for k, note in
                ((i, None) if isinstance(i, str) else (i["run"], i.get("note")) for i in items)]

    def named(items):  # the window title: the agent and the file this picture runs
        cmd = runs[items[0] if isinstance(items[0], str) else items[0]["run"]]["cmd"]
        script = next((pathlib.PurePath(t).name for t in re.split(r"[\s;|]+", cmd) if t.endswith((".py", ".sh", ".mjs", ".js"))), "")
        return " · ".join(x for x in (spec["agent"], script) if x)

    def draw(block, stem, cols, font, kind, stacked):
        foot = 12 if kind == "row" and stem != "demo-phone" else 0
        for still in (False, True):
            if block.get("runs"):
                svg = cf.term_svg(steps(block["runs"]), named(block["runs"]), accent, cols, font, not still and stem.startswith("demo"), foot)  # one moving picture a page: the rows stand still
            elif still:
                continue
            else:
                ba, b = block["before_after"], fs.BA[kind]
                raw = (repo / ba["source"]).read_text(encoding="utf-8")
                panes = [{"side": s, "label": ba[s]["label"], "entries": fs.ba_lines(ba[s], kind, raw)} for s in ("before", "after") if ba.get(s)]
                svg = cf.before_after_svg(panes, "from " + "/".join(pathlib.Path(ba["source"]).parts[-2:]), accent, b["pane"], b["size"], stacked, foot,
                                          "INVENTED EXAMPLE" if invented(repo / ba["source"]) else "")
            (assets / f"{stem}{'-static' if still else ''}.svg").write_text(svg, encoding="utf-8")
    draw(spec["demo"], "demo", fs.DEMO_COLS, 15.0, "demo", False)
    draw(spec["demo"], "demo-phone", PHONE_COLS, 14.0, "row", True)
    for i, r in enumerate(spec["rows"]):
        draw(r, f"row-{i + 1}", fs.ROW_COLS, 14.0, "row", True)


# ---------- gates ----------

def gates(name: str, repo: pathlib.Path, old: str, runs: dict) -> dict:
    g = {}
    new = (repo / "README.md").read_text(encoding="utf-8")
    g["lost"] = lost(rename(old), new)
    tree = [p for p in repo.rglob("*") if p.is_file()]
    texts = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in tree if p.suffix in TEXT | {".svg", ".csv"} and p.name != "LICENSE"}
    g["long dash"] = [k for k, t in texts.items() if chr(0x2014) in t]
    g["old names"] = [k for k, t in texts.items() if k != "CHANGELOG.md" and re.search(rf"{OLD_HUB}|{OLD_BRAND}|Xtarvrse marketplace", t)]
    g["machine path"] = [k for k, t in texts.items() if k.endswith((".svg", ".csv")) and re.search("/" + "Users/|/" + "home/|/private/tmp", t)]
    want = {f"/plugin marketplace add {HUB_REPO}", f"/plugin install {name}@{MARKET}"} if name != "frontier-mode" else set()
    g["wont line"] = [] if "\n**What it won't do:** " in new else ["the README does not say what it won't do"]
    g["inbox"] = [k for k, t in texts.items() if k.endswith(("SKILL.md", "AGENTS.md")) and "## Improve the crew" in t
                  and (f"learnings/{name}.md" not in t or f"forks {HUB_URL} " not in re.sub(r"\s+", " ", t))]
    g["inbox"] += [k for k in (f"skills/{name}/SKILL.md", "AGENTS.md") if "## Improve the crew" not in texts.get(k, "")]
    g["install lines"] = [w for w in want if w not in new]
    g["links"] = [u for u in re.findall(r'(?:src|srcset|href)="([^"#]+)"', new) if not u.startswith("http") and not (repo / u).exists()]
    g["links"] += [u for u in re.findall(r"\]\((?!https?:|#|mailto:)([^)\s#]+)", new) if not (repo / u).exists()]
    anchors = {re.sub(r"[^\w -]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#{1,6} (.+)$", new, re.M)}
    g["anchors"] = [a for a in set(re.findall(r'(?:\]\(|href=")#([^)"]+)', new)) if a not in anchors]
    g["badge kinds"] = re.findall(r"shields\.io[^\s)]*|badge-(?:stars|trending|award|members|users|language)", new)
    g["sizes"] = [p.name for p in tree if (p.suffix == ".png" and p.name.startswith("header") and p.stat().st_size > 300_000) or (p.suffix == ".svg" and p.stat().st_size > 2_000_000)]
    shown = [l for r in runs.values() for l in [r["cmd"], *r["out"]]]
    flat_shown = re.sub(r"\s+", "", "".join(shown) + "".join(f"exit {r['exit']}" for r in runs.values()))
    g["invented lines"] = [t for p in (repo / "assets").glob("*-static.svg") for t in captured_text(p) if re.sub(r"\s+", "", t) not in flat_shown and not t.startswith("# ")]
    g["lint"] = fs.house_style(repo)
    g["own lint"] = fs.house_style(repo, own=True)
    g["repo tests"] = repo_tests(repo)
    if exe := shutil.which("agentskills"):
        g["skill format"] = []
        for d in sorted((repo / "skills").iterdir()):
            r = subprocess.run([exe, "validate", str(d)], capture_output=True, text=True)
            g["skill format"] += [] if r.returncode == 0 else [(r.stdout + r.stderr).strip()[:200]]
    g["gitleaks"] = gitleaks(repo)
    return {k: v for k, v in g.items() if v is not None}


GATES_WITH_A_TOOL = ("skill format", "gitleaks")


def skipped(g: dict) -> list[str]:
    """A gate that did not run is named, never counted as passed."""
    return [k for k in GATES_WITH_A_TOOL if g.get(k) is None]


def gitleaks(folder: pathlib.Path) -> list[str] | None:
    if not (exe := shutil.which("gitleaks")):
        return None
    r = subprocess.run([exe, "detect", "--no-git", "--source", str(folder), "--redact", "--no-banner"], capture_output=True, text=True)
    return [] if r.returncode == 0 else ["a finding, run gitleaks on the folder"]


def repo_tests(repo: pathlib.Path) -> list[str]:
    """The tests the repo's own CI runs, on a throwaway copy. An agent without a script has none."""
    if not (repo / "tests/run_all.py").is_file():
        return []
    with tempfile.TemporaryDirectory() as t:
        copy = pathlib.Path(t) / "repo"
        shutil.copytree(repo, copy)
        r = subprocess.run([sys.executable, "-I", "tests/run_all.py"], cwd=copy, capture_output=True, text=True, timeout=600)
    return [] if r.returncode == 0 else [(r.stdout + r.stderr).strip()[-300:]]


def crew_gates(out: pathlib.Path) -> dict:
    """What no single repo can show: every header, promise and face differs from every other."""
    g, seen = {"same header": [], "same promise": [], "same face": []}, {}
    props = cf.assign_props(CAT["skills"])
    area = {s["name"]: s["area"] for s in CAT["skills"]}
    for p in sorted(out.glob("*/gates.json")):
        name, repo = p.parent.name, p.parent / "repo"
        if name not in area:
            continue
        promise = re.search(r"^# .+\n\n<h3>(.+)</h3>", (repo / "README.md").read_text(encoding="utf-8"), re.M)[1]
        for kind, key in (("same header", hashlib.sha256((repo / "assets/header-dark.png").read_bytes()).hexdigest()), ("same promise", promise),
                          ("same face", f"{cf.SPECIES[area[name]]} {props[name]}")):
            if (kind, key) in seen:
                g[kind].append(f"{name} and {seen[kind, key]}")
            seen[kind, key] = name
    return g


def captured_text(svg: pathlib.Path) -> list[str]:
    body = re.sub(r"</?tspan[^>]*>", "", svg.read_text(encoding="utf-8"))
    found = re.findall(r'<text x="[^"]+" y="[^"]+" fill="[^"]+" textLength[^>]*>([^<]*)</text>', body)
    return [re.sub(r"^\$ ", "", t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")).strip() for t in found]


# ---------- build, render, apply ----------

def write_badges(assets: pathlib.Path, badges: list, area: str):
    for stem, label, value, _ in badges:
        for theme in ("dark", "light"):
            (assets / f"badge-{stem}-{theme}.svg").write_text(cf.badge_svg(label, value, area, theme), encoding="utf-8")


def hub(folder: pathlib.Path) -> dict:
    """The hub's pictures. Its README comes from tools/readme-template.md through build_readme.py."""
    folder, assets = folder.resolve(), HUB / "assets"
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    errs = fs.check_static(spec, folder, HUB)
    e2, runs = fs.check_runs(spec, folder, HUB) if not errs else ([], {})
    if errs + e2:
        return {"spec": errs + e2}
    cf.measure()
    cf.write_header("hub", assets)
    cf.svg_to_png(cf.hub_social_svg(cf.catalogue(), spec["promise"], f"/plugin marketplace add {HUB_REPO}"), assets / "social-preview.png", 1280, 640, 1.0, cf.THEME["dark"]["page"])
    write_badges(assets, [("licence", "LICENCE", "APACHE-2.0", ""), ("crew", "CREW", f"{CREW_N} AI AGENTS", ""), ("mcp", "MCP", "ON NPM", ""), ("site", "WEBSITE", f"{OWNER}.com".upper(), "")], "marketing")
    pictures(spec, runs, HUB, assets, cf.AREA["marketing"])
    for p in [*assets.glob("*-static.svg"), *assets.glob("banner-*"), assets / "social-preview.svg"]:
        p.unlink(missing_ok=True)
    text = (HUB / "README.md").read_text(encoding="utf-8")
    return {"promise": [] if escape(spec["promise"]) in text else ["the README does not carry the promise line of the spec"],
            "links": [u for u in re.findall(r'(?:src|srcset)="([^"#]+)"', text) if not (HUB / u).exists()],
            "rows": [r["title"] for r in spec["rows"] if escape(r["title"]) not in text]}



def hub_gates(src: pathlib.Path) -> dict:
    """The same checks for the finished hub: its README, its pages, its lint, its tests and its secret scan. They read a copy of
    the files git would commit, so a worktree's own .git file is never looked at."""
    # -z: git quotes odd names otherwise, and a quoted name would be left out of the secret scan without a word
    def listed(*flags):
        out = subprocess.run(["git", "-C", str(src), "ls-files", "-z", *flags], capture_output=True, check=True).stdout
        return {os.fsdecode(f) for f in out.split(b"\0") if f}
    files = sorted(listed("-co", "--exclude-standard") - listed("-d"))
    with tempfile.TemporaryDirectory() as t:
        repo = pathlib.Path(t) / "hub"
        for f in files:
            if not (src / f).is_file():
                raise SystemExit(f"hub_gates: cannot copy {f!r}, so it cannot be scanned")
            (repo / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / f, repo / f)
        return _hub_gates(repo)


def _hub_gates(repo: pathlib.Path) -> dict:
    g, new = {}, (repo / "README.md").read_text(encoding="utf-8")
    texts = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in repo.rglob("*") if p.is_file() and p.suffix in TEXT | {".svg", ".html", ".xml"} and p.name != "LICENSE"}
    g["long dash"] = [k for k, t in texts.items() if chr(0x2014) in t]
    g["old names"] = [k for k, t in texts.items() if k != "tools/repo_face.py" and re.search(rf"{OLD_HUB}|{OLD_BRAND}|Xtarvrse marketplace", t)]
    g["links"] = [u for u in re.findall(r'(?:src|srcset|href)="([^"#]+)"', new) if not u.startswith("http") and not (repo / u).exists()]
    g["request link"] = [] if "issues/new?template=request-an-agent.yml" in new else ["no Request an agent link"]
    g["sizes"] = [p.name for p in repo.glob("assets/header-*.png") if p.stat().st_size > 300_000]
    g["lint"] = fs.house_style(repo, own=True)
    g["gitleaks"] = gitleaks(repo)
    with tempfile.TemporaryDirectory() as t:
        copy = pathlib.Path(t) / repo.name
        shutil.copytree(repo, copy)
        runs = [["tools/build_readme.py", "--check"], ["tools/build_manifest.py", "--check"], *([str(p.relative_to(repo))] for p in sorted((repo / "tests").glob("test_*.py")))]
        for cmd in runs:
            r = subprocess.run([sys.executable, "-I", *cmd], cwd=copy, capture_output=True, text=True, timeout=900)
            g[" ".join(cmd)] = [] if r.returncode == 0 else [(r.stdout + r.stderr).strip()[-300:]]
    return {k: v for k, v in g.items() if v is not None}


def set_versions(out: pathlib.Path) -> int:
    """The version each built repo now states, written into the catalogue."""
    data, k = json.loads((HUB / "catalog/skills.json").read_text(encoding="utf-8")), 0
    for s in data["skills"]:
        p = out / s["name"] / "gates.json"
        if p.is_file() and s["version"] != (v := json.loads(p.read_text(encoding="utf-8"))["version"]):
            s["version"], k = v, k + 1
    (HUB / "catalog/skills.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return k


def head(repo: pathlib.Path) -> str:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def build(folder: pathlib.Path, out: pathlib.Path, date: str) -> dict:
    name, folder = folder.name, folder.resolve()
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    src, dst = fs.repo_of(name), out / name
    skill = next(s for s in CAT["skills"] if s["name"] == name)
    errs = fs.check_static(spec, folder, src)
    e2, runs = fs.check_runs(spec, folder, src) if not errs else ([], {})
    if errs + e2:
        return {"spec": errs + e2}
    shutil.rmtree(dst, ignore_errors=True)
    repo = dst / "repo"
    shutil.copytree(src, repo, ignore=shutil.ignore_patterns(*SKIP))
    if (folder / "examples").is_dir():
        shutil.copytree(folder / "examples", repo / "examples", dirs_exist_ok=True)
    (dst / "runs.json").write_text(json.dumps(runs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    old = (src / "README.md").read_text(encoding="utf-8")
    for p in repo.rglob("*"):
        if p.is_file() and p.suffix in TEXT and p.name not in ("CHANGELOG.md", "LICENSE"):
            t = p.read_text(encoding="utf-8")
            t2 = rename(t)
            if p.name in ("SKILL.md", "AGENTS.md"):
                t2 = improve_route(t2, name)
            if t2 != t:
                p.write_text(t2, encoding="utf-8")
    set_description(repo, name, spec["description"])
    version = raise_version(repo, name, date, (folder / "examples").is_dir(), True)
    assets = repo / "assets"
    for p in assets.glob("*"):
        if p.name.startswith(("banner-", "social-preview")):
            p.unlink()
    cf.measure()
    cf.write_header(name, assets)
    cf.write_social(name, spec["promise"], f"npx skills add {OWNER}/{name}", assets)
    home = f"{SITE_URL}{name}/"
    badges = [("licence", "LICENCE", "APACHE-2.0", "LICENSE"), ("version", "VERSION", version, "CHANGELOG.md"),
              ("mcp", "MCP", "ON NPM", NPM_URL), ("site", "WEBSITE", f"{OWNER}.com".upper(), home)]
    write_badges(assets, badges, skill["area"])
    pictures(spec, runs, src, assets, cf.AREA[skill["area"]])
    meta = {"title": skill["title"], "tagline": skill["tagline"], "badges": badges, "row_w": 470}
    (repo / "README.md").write_text(readme(rename(old), spec, meta, folder), encoding="utf-8")
    result = gates(name, repo, old, runs)
    keep = dst / "still"  # stills are for the screenshots only
    keep.mkdir()
    for p in assets.glob("*-static.svg"):
        p.rename(keep / p.name)
    (dst / "gates.json").write_text(json.dumps({"base": head(src), "version": version, "skipped": skipped(result), "gates": result}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


CSS = """
:root{--bg:#0d1117;--fg:#f0f6fc;--muted:#9198a1;--border:#3d444d;--a:#4493f8;--code:#151b23;--codei:rgba(101,108,118,.2)}
html[data-theme=light]{--bg:#fff;--fg:#1f2328;--muted:#59636e;--border:#d1d9e0;--a:#0969da;--code:#f6f8fa;--codei:rgba(129,139,152,.12)}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif;word-wrap:break-word}
.markdown-body{padding:32px}@media(max-width:600px){.markdown-body{padding:16px}}
h1,h2{padding-bottom:.3em;border-bottom:1px solid var(--border)}h1{font-size:2em;margin:.67em 0}h2{font-size:1.5em;margin:24px 0 16px}h3{font-size:1.25em;margin:24px 0 16px}
h1,h2,h3{font-weight:600;line-height:1.25}a{color:var(--a)}img{max-width:100%;box-sizing:content-box;vertical-align:middle}img[align=right]{padding-left:20px}
p,blockquote,ul,ol,table,pre,details{margin:0 0 16px}ul,ol{padding-left:2em}
code{font:85% ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--codei);padding:.2em .4em;border-radius:6px}
pre{background:var(--code);padding:16px;border-radius:6px;overflow:auto;font-size:85%;line-height:1.45}pre code{background:none;padding:0;font-size:100%}
table{border-collapse:collapse;display:block;max-width:100%;overflow:auto;width:max-content}th,td{border:1px solid var(--border);padding:6px 13px}
summary{cursor:pointer}.anchor,.octicon{display:none}
"""


def render(name: str, out: pathlib.Path):
    """The README through GitHub's own renderer, with still pictures: shots/<agent>-<theme>-<width>.png."""
    repo, shots = out / name / "repo", out / "shots"
    shots.mkdir(exist_ok=True)
    r = subprocess.run(["gh", "api", "markdown", "-F", f"text=@{repo / 'README.md'}", "-f", "mode=gfm", "-f", f"context={OWNER}/{name}"], capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise SystemExit(f"gh api markdown failed: {r.stderr[:300]}")
    for theme, w, h, scale in (("dark", 1012, 2700, 1.0), ("dark", 390, 3300, 1.6), ("light", 1012, 2700, 1.0)):
        html = re.sub(r"assets/((?:demo(?:-phone)?|row-\d)\.svg)", lambda m: f"../still/{m[1][:-4]}-static.svg" if (out / name / "still" / f"{m[1][:-4]}-static.svg").is_file() else m[0], r.stdout)
        html = html.replace("<br>\n", "\n")  # the endpoint draws comments, where a line end is a break. A README has none
        html = re.sub(r'<source media="\(prefers-color-scheme: dark\)"', '<source media="all"' if theme == "dark" else '<source media="not all"', html)
        page = repo / f"_page-{theme}-{w}.html"
        page.write_text(f'<!doctype html><html data-theme="{theme}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style><body><article class="markdown-body">{html}</article></body></html>', encoding="utf-8")
        target = page
        if w < 500:  # headless Chrome lays out at 500 px or more, a frame gives the true phone width
            target = repo / "_frame.html"
            target.write_text(f'<!doctype html><body style="margin:0"><iframe src="{page.name}" style="border:0;width:{w}px;height:{h}px;display:block"></iframe></body>', encoding="utf-8")
        cf.chrome(target.as_uri(), shots / f"{name}-{theme}-{w}.png", w, h, scale, budget=6000)
        for p in {page, target}:
            p.unlink()


def apply(name: str, out: pathlib.Path, dry=False) -> str:
    """Copy the built tree over the checkout. Nothing is committed. dry: every check, no write."""
    dst, src = fs.repo_of(name), out / name / "repo"
    state = json.loads((out / name / "gates.json").read_text(encoding="utf-8"))
    if any(state["gates"].values()) or state.get("skipped"):
        return "REFUSED: a gate failed or was skipped in the build"
    if subprocess.run(["git", "-C", str(dst), "status", "--porcelain"], capture_output=True, text=True).stdout.strip():
        return "REFUSED: the checkout has changes"
    if head(dst) != state["base"]:
        return "REFUSED: the checkout moved since the build, build again"
    new = {p.relative_to(src) for p in src.rglob("*") if p.is_file()}
    tracked = subprocess.run(["git", "-C", str(dst), "ls-files"], capture_output=True, text=True).stdout.splitlines()
    gone = [f for f in tracked if pathlib.Path(f) not in new]
    if odd := [f for f in gone if not f.startswith("assets/")]:
        return f"REFUSED: the build lacks tracked files outside assets/: {odd[:3]}"
    changed = [f for f in new if not (dst / f).is_file() or not filecmp.cmp(src / f, dst / f, shallow=False)]
    if dry:
        return f"would write {len(changed)} files and remove {len(gone)} old assets, version {state['version']}"
    for f in changed:
        (dst / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / f, dst / f)
    for f in gone:
        (dst / f).unlink()
    return f"{len(changed)} files written, {len(gone)} old assets removed, version {state['version']}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["build", "render", "apply", "hub", "hub-check", "versions"])
    ap.add_argument("--specs", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--dry-run", action="store_true", help="apply: run every check and write nothing")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    a = ap.parse_args()
    if a.action == "hub":
        if not a.specs:
            ap.error("hub needs --specs")
        fails = {k: v for k, v in hub(a.specs / HUB_NAME).items() if v}
        print("hub:", fails or "pictures written")
        return 1 if fails else 0
    if a.action == "hub-check":
        g = hub_gates(HUB)
        fails = {k: v for k, v in g.items() if v}
        print("hub:", fails or "every gate green", "" if "gitleaks" in g else "| SKIPPED: gitleaks")
        return 1 if fails else 0
    if not a.out:
        ap.error("give --out")
    if a.action == "versions":
        print(f"catalogue: {set_versions(a.out.resolve())} versions changed")
        return 0
    only, out = [x for x in a.only.split(",") if x], a.out.resolve()
    if a.action == "build" and not a.specs:
        ap.error("build needs --specs")
    root = a.specs if a.action == "build" else out
    names = only or sorted(p.name for p in root.iterdir() if (p / ("spec.json" if a.action == "build" else "gates.json")).is_file() and p.name != fs.HUB_NAME)
    bad = 0
    for name in names:
        if a.action == "build":
            out.mkdir(parents=True, exist_ok=True)
            res = build(a.specs / name, out, a.date)
            fails = {k: v for k, v in res.items() if v}
            bad += bool(fails)
            print(f"{name}: {'every gate green, LOST none' if not fails else 'FAILED'}")
            for k, v in fails.items():
                print(f"  - {k}: {v[:6]}")
            if "spec" not in res and skipped(res):
                print(f"  - SKIPPED: {', '.join(skipped(res))}")
            sys.stdout.flush()
        elif a.action == "render":
            render(name, out)
            print(f"{name}: rendered")
        else:
            said = apply(name, out, a.dry_run)
            bad += said.startswith("REFUSED")
            print(f"{name}: {said}")
    if a.action == "build":
        fails = {k: v for k, v in crew_gates(out).items() if v}
        bad += bool(fails)
        print("crew:", fails or "every header, promise and face is different")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
