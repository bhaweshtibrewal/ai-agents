#!/usr/bin/env python3
"""Repo face v3: build the whole next version of a crew repo from its checkout and its face spec, then copy it in.

    python3 tools/repo_face.py build --specs DIR --out BUILD [--only a,b] [--date YYYY-MM-DD] [--jobs 3] [--full]
    python3 tools/repo_face.py render --out BUILD [--only a,b]          # GitHub-rendered shots at 1012 and 390 px
    python3 tools/repo_face.py hub --allow-network                      # this hub's own pictures, from tools/hub-face
    python3 tools/repo_face.py hub --own-runs                           # the same without the sandbox, for the auto-publish Action
    python3 tools/repo_face.py versions --out BUILD                     # the new versions, into catalog/skills.json
    python3 tools/repo_face.py hub-check [--names-elsewhere]            # every gate on this hub, after the pages are built
    python3 tools/repo_face.py apply --out BUILD [--only a,b]           # copy the built files into the local checkout

build never touches a checkout. For each agent it writes BUILD/<agent>/repo (every file of the next commit),
BUILD/<agent>/runs.json (what the shown runs printed) and BUILD/<agent>/gates.json. It captures the runs again in a
sandboxed copy, draws the header, badges, terminals and before/after pictures, writes the new README around the old
text (every section is kept, most of them folded), swaps the old hub and marketplace names, sets the new skill
description, raises the version and runs every gate. Exit 1 when any gate of any agent fails or could not run.

A build is incremental. BUILD/.green/<agent> keeps what the last green build captured. While the skill folder, the
examples, the tests and the spec stay the same, neither the shown runs nor the repo's tests are run again. A picture whose
drawing is the same is not drawn again. Text and all other gates are always redone. --full does everything again.
An agent repo never says how many agents the crew has: only the hub, its site, the MCP and the profile do.

The hub's own pictures can also be made on Linux, where the sandbox is missing. hub --own-runs runs only the commands of
tools/hub-face: this hub's own tools on this hub's own files. It reads no agent repo. A run that wants the network is
not made there: its picture stays the captured run it was. The header and the social preview are drawn again
only when their drawing changed (tools/hub-face/drawn.json), because Chrome smooths letters differently on each system.

A gate whose tool is missing is printed as SKIPPED and apply then refuses the repo. apply --dry-run writes nothing.
apply refuses a checkout that has changes or has moved since the build. It never commits and never pushes.
The spec format is in face_spec.py and rollout-v3/SPEC-FORMAT.md. PNGs need headless Chrome.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import difflib
import filecmp
import hashlib
import inspect
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_manifest as bm
import crew_face as cf  # noqa: E402
import neutral as nt  # noqa: E402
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
SKILL_FOR = "AI agent skill for any AI assistant or agent"  # no AI tool is named on any public text (his rule, 1 Jan 2027): tools/neutral.py
WORKS = f"{SKILL_FOR}."
CREW_N = cf.crew_n(CAT["skills"])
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


# An agent repo points at the whole crew and never says how big it is, so a new member changes no other repo.
UNCOUNT = [
    (r"\(all\s+\d+\s+AI\s+agents, one line each\)", "(the whole AI crew, one line per agent)"),
    (r"whole\s+crew\s+of\s+\d+\s+AI\s+agents", "whole AI crew"),
    (r"crew\s+of\s+\d+\s+AI\s+agents", "crew of AI agents"),
    (rf"See\s+all\s+\d+\s+AI\s+agents\s+in\s+{MAKER}'s", f"See every agent in {MAKER}'s"),
    (r"See\s+all\s+\d+\s+AI\s+agents\s+on", "See the whole AI crew on"),
    (r"AI\s+Crew:\s+all\s+\d+\s+AI\s+agents\s+at\s+", "AI Crew. See the whole crew at "),
]
CREW_SIZE = re.compile(r"\bcrew\s+of\s+(?:about\s+|over\s+)?\d+|\b(?:all|the|other|any\s+of(?:\s+the)?)\s+\d{2,}\s+(?:[\w-]+,?\s+){0,3}?(?:agents|members|agent\s+skills)\b|"
                       r"\b\d{2,}[\s-]+(?:agent|member)[\s-]+crew\b", re.I)
CREW_SIZE_FACE = re.compile(r"\b\d{2,}\s+(?:[\w-]+,?\s+){0,2}?(?:AI\s+)?agents\b", re.I)  # the pages that speak for the crew: any count of agents


def uncount(text: str) -> str:
    for old, new in UNCOUNT:
        text = re.sub(old, new, text)
    return text


def crew_size(texts: dict[str, str]) -> list[str]:
    """Places where an agent repo says how many agents the crew has. The changelog is history and stays."""
    out = []
    for k, x in texts.items():
        name = pathlib.PurePath(k).name
        face = name in ("README.md", "SKILL.md", "AGENTS.md", "llms.txt", "CITATION.cff") or k.startswith((".claude-plugin/", ".github/", "assets/"))
        if name != "CHANGELOG.md" and (m := CREW_SIZE.search(x) or (face and CREW_SIZE_FACE.search(x))):
            out.append(f"{k}: {' '.join(m[0].split())}")
    return out


INBOX = ("- GitHub route: the user forks {hub} and opens a pull request that adds the text to\n"
         "  `learnings/{name}.md` (create the file if it is not there). Never change SKILL.md in a suggestion.")


def improve_route(text: str, name: str) -> str:
    """Suggestions go to the one inbox on the hub."""
    return re.sub(r"- GitHub route: .*?(?=\n- |\n\n)", INBOX.format(hub=HUB_URL, name=name), text, count=1, flags=re.S)


# ---------- a new member: what new_skill.py does not write yet, in the words every other repo has ----------

SEE_EVERY = f"> **See every agent in {MAKER}'s AI Crew:** [the crew hub]({HUB_URL}) · [the website with every agent]({SITE_URL})"
OVER_MCP = """## Use it over MCP

Load this agent, or the whole AI crew, into any AI assistant or agent that speaks MCP with the free local MCP server
[{o}-crew](https://github.com/{o}/{o}-crew).
It runs on your own machine and checks every file against the hub catalogue.

```bash
# this agent only
npx -y {o}-crew --only {name}
# the whole crew
npx -y {o}-crew
```

Add the line as an MCP server in your assistant's settings. Setup lines for each kind of client are in the [MCP server README](https://github.com/{o}/{o}-crew#readme).

"""


def first_readme(text: str, name: str) -> str:
    """The README of a freshly scaffolded repo, with its banner and badge lines taken off and the crew lines put in."""
    if not re.match(r'<p align="center">\n.*?assets/banner-', text, re.S):
        return text
    text = re.sub(r"\A<p align=.*?</p>\n+# ([^\n]+)\n", r'<div align="center">\n\n# \1\n\n</div>\n', text, count=1, flags=re.S)
    text = re.sub(r"^\[!\[[^\n]*shields\.io[^\n]*\n+", "", text, flags=re.M)
    text = re.sub(rf"^> \*\*Part of {MAKER}'s AI Crew: [^\n]*$", lambda _: SEE_EVERY, text, flags=re.M)
    if "## Use it over MCP" not in text:
        text = text.replace("## What it does\n", OVER_MCP.format(o=OWNER, name=name, short=name.removesuffix("-agent")) + "## What it does\n", 1)
    return text


def join_crew(repo: pathlib.Path, name: str):
    """AGENTS.md gets the two crew sections of SKILL.md. A repo that has them stays as it is."""
    s, a = repo / "skills" / name / "SKILL.md", repo / "AGENTS.md"
    skill, agents = s.read_text(encoding="utf-8"), a.read_text(encoding="utf-8")
    for h in ("Bring in another crew member", "Improve the crew"):
        m = re.search(rf"^## {h}\n.*?(?=^## )", skill, re.M | re.S)
        if m and f"## {h}\n" not in agents:
            agents = re.sub(r"^(?=## Rules$)", lambda _: m[0].replace("the exact title, as in Hand-offs", "the member's exact title"), agents, count=1, flags=re.M)
    if a.read_text(encoding="utf-8") != agents:
        a.write_text(agents, encoding="utf-8")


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


UNRELEASED = re.compile(r"^## Unreleased[ \t]*\n+(.*?)(?=^## |\Z)", re.M | re.S)


def raise_version(repo: pathlib.Path, name: str, date: str, said: list[str], faced: bool, released: bool) -> str:
    """The next version, in every file that states it, plus a changelog entry. New work waiting under "Unreleased" or a first
    v3 page is a minor version, words alone are a patch. A version that has no tag yet is not raised: it is the one going out."""
    pj, log = repo / ".claude-plugin/plugin.json", repo / "CHANGELOG.md"
    old = json.loads(pj.read_text(encoding="utf-8"))["version"]
    if not log.is_file():  # one repo keeps its history in the README
        log.write_text("# Changelog\n\n## Earlier releases\n\nSee the Changelog section of the [README](README.md#changelog).\n", encoding="utf-8")
    text = log.read_text(encoding="utf-8")
    waiting = UNRELEASED.search(text)
    c = repo / "CITATION.cff"
    if c.is_file():
        c.write_text(re.sub(r"^date-released:.*$", f"date-released: {date}", c.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    if not released and not waiting:
        return old
    a, b, p = old.split(".")
    new = f"{a}.{b}.{int(p) + 1}" if faced and not waiting else f"{a}.{int(b) + 1}.0"
    for rel, pat in ((".claude-plugin/plugin.json", rf'("version":\s*"){re.escape(old)}(")'), (".claude-plugin/marketplace.json", rf'("version":\s*"){re.escape(old)}(")'),
                     (f"skills/{name}/SKILL.md", rf'(^\s+version:\s*"?){re.escape(old)}("?$)'), ("CITATION.cff", rf'(^version:\s*"?){re.escape(old)}("?$)'),
                     ("llms.txt", rf"(Version: ){re.escape(old)}(\b)"), ("package.json", rf'("version":\s*"){re.escape(old)}(")')):
        q = repo / rel
        if q.is_file():
            q.write_text(re.sub(pat, rf"\g<1>{new}\g<2>", q.read_text(encoding="utf-8"), count=1, flags=re.M), encoding="utf-8")
    v = "v" if re.search(r"^## v\d", text, re.M) else ""
    if waiting:
        text, said = text[:waiting.start()] + text[waiting.end():], [waiting[1].strip()] + said
    entry = f"## {v}{new}\n\n" + "\n".join(said) + "\n\n"
    m = re.search(r"^## ", text, re.M)
    at = m.start() if m else len(text)
    log.write_text(text[:at] + entry + text[at:], encoding="utf-8")
    return new


OLD_PYTHON = "\n  python-3-9:\n"  # the job of the check that runs on the Python of a Mac. Its one source is the template for a new agent


def old_python(repo: pathlib.Path) -> bool:
    """Put that job at the end of the agent's own check, or the current copy of it. The rest of the file stays. True when it was changed."""
    flow = repo / ".github/workflows/check.yml"
    if not flow.is_file():
        return False
    text = flow.read_text(encoding="utf-8")
    job = OLD_PYTHON + (HUB / "templates/skill-repo/.github/workflows/check.yml").read_text(encoding="utf-8").split(OLD_PYTHON)[1]
    rest, _, had = text.partition(OLD_PYTHON)
    if "\njobs:\n" not in rest or re.search(r"^[^\s#]", rest.split("\njobs:\n")[1], re.M) or re.search(r"^  [\w-]+:", had, re.M):
        raise SystemExit(f"{repo.parent.name}: check.yml has something after its jobs, or after the Python 3.9 job. Put the job in by hand")
    new = rest.rstrip("\n") + "\n" + job
    if new != text:
        flow.write_text(new, encoding="utf-8")
    return new != text


def news(name: str, faced: bool, examples: bool, lint: bool, title="", old="") -> list[str]:
    """What this release changes, for the changelog. old: the page as it is now."""
    said = []
    if faced and title and f"\n# {title}\n" not in old:
        said.append(f'- The page has a new title: "{title}". What it runs in stands in the first line under it.')
    if faced and f"\n## {BETTER}\n" not in old:
        said.append(f'- New part "{BETTER}": how to report a wrong answer or change the text in the browser, without a terminal.')
    if faced and said:
        return said + (["- `tools/check_repo.py` is the crew's current copy."] if lint else [])
    if faced:
        return ["- The README, `SKILL.md` and `AGENTS.md` point to the whole AI crew without a number, so they stay true when an agent joins."] + (
            ["- `tools/check_repo.py` is the crew's current copy."] if lint else [])
    return ["- New README: what it does is shown first, with every earlier section kept below.",
            "- The skill description starts with the tasks it is for, so an agent can match a request to it."] + (
           ["- `examples/`: the input files of the runs in the README, so you can repeat them."] if examples else []) + [
            f"- The crew hub is now {HUB_URL}. Install from it with `{name}@{MARKET}`."]


# ---------- README ----------

OPEN = ["Quick install", "Quick start", "Use it over MCP"]
BETTER = "Make this agent better"  # drawn new on every build, like the pictures
TAIL = ["About the maker", "Licence"]
REQUIRES = "Requirements"  # drawn from the catalogue's "requires" on every build
NEUTRAL = "- The public text no longer names specific AI tools: it says any AI assistant or agent."
# (what the closed line says for each section it holds, in order). A pattern not listed lands under "More".
FOLDS = [
    [(r"What this plugin changes", "What this plugin changes: read this before you install")],
    [(r"First run", "first run"), (r"Demo: .*", "a demo"), (r"How it works.*", "how it works"), (r"Rules it follows", "the rules it follows")],
    [(r"When to use it", "when to use it"), (r"Example prompts", "example prompts")],
    [(r".* compared with .*", "how it compares"), (r"What .* does not do", "what it does not do")],
    [(r"Run (it|the audit) .*", "run it on every commit")],
    [(r"Use it with", "Use it with any AI assistant or agent")],
    [(r"FAQ", "FAQ")],
    [(r"Install", "every install route"), (r"Use", "use"), (r"Test", "tests")],
    [(r"Repo layout", "repo layout"), (r"Rebuilding the catalogue", "rebuilding the catalogue"), (r"Checking the repo", "checks"), (r"Changelog", "changelog")],
]


SEE_ALL = ("> **See all", "> **See every agent")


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
    return header, "\n".join(l for l in lead.split("\n") if not l.startswith(SEE_ALL)).strip("\n"), secs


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
    return fold(REPEAT, out + ["```", ""])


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


EVERYTHING, REPEAT = "Everything it does, in full", "Repeat the runs on this page"
OPEN_FOLD = r"<details>\n<summary><b>[^\n]*</b></summary>"


def page_title(spec: dict, title: str, was="") -> str:
    """"<Name>: <promise>". The name is the crew title without the word Agent, which stands in the line below."""
    return f"{title.removesuffix(' Agent')}: {spec['h1']}" if spec.get("h1") else was


def first_line(spec: dict) -> str:
    """The line under the title: the words people search for, then where it runs."""
    said = spec.get("search")
    return spec.get("works") or (f"{said[0].upper()}{said[1:]}: an {WORKS}" if said else WORKS)


def faced(text: str) -> bool:
    return 'srcset="assets/header-dark.png"' in text


def quick(slug: str) -> str:
    return f"```bash\nnpx skills add {slug}\n```\n\nEvery install route is under [Install](#install)."


def people() -> dict:
    return json.loads((HUB / "catalog/helpers.json").read_text(encoding="utf-8"))


def better(name: str, title: str) -> list[str]:
    """Where a reader says what is wrong and where they change it, both without a terminal. Then the names of those who did."""
    repo = f"https://github.com/{OWNER}/{name}"
    form = f"{repo}/issues/new?template=agent-got-it-wrong.yml&agent={urllib.parse.quote(title)}"
    out = [f"## {BETTER}", "", "Did it get something wrong? You can help from your browser. No terminal and no setup.", "",
           f"- **Tell us what went wrong:** [open the form]({form}). It asks three things: what you asked, what came back and what you expected.",
           f"- **Fix the words yourself:** [open this agent's text]({repo}/edit/main/skills/{name}/SKILL.md), change it and press the green button. GitHub makes",
           "  your own copy and the pull request.",
           f"- **Suggest an agent we do not have:** [open the form]({HUB_URL}/issues/new?template=request-an-agent.yml).", "",
           f"Every report gets an answer or a fix within 15 days. [How it works, in one page]({HUB_URL}/blob/main/CONTRIBUTING.md).", ""]
    rows = people()["helpers"].get(name, [])
    if rows:
        out += ["**Made better by:**", ""]
        for r in rows:
            who = f"[{r['name']}](https://github.com/{r['login']})" if r.get("login") else r["name"]
            pull = f" ([pull request {r['pull']}]({repo}/pull/{r['pull']}))" if r.get("pull") else ""
            out.append(f"- {who}: {r['what']}{pull}")
        out.append("")
    return out


def unface(text: str, slug: str) -> str:
    """A v3 README back to the plain sections readme() starts from, so a page can be built again from itself."""
    if not faced(text):
        return text
    header, lead, secs = sections(text)
    out = ['<div align="center">', "", re.search(r"^# .+$", header, re.M)[0], "", "</div>", "", lead, ""]
    for h, body in secs:
        body = re.sub(OPEN_FOLD + r"\s*\Z", "", body).rstrip("\n")  # the next fold opens under the last section of this one
        bare = re.sub(r"^```.*?^```", "", body, flags=re.M | re.S)
        if bare.count("</details>") > bare.count("<details>"):
            body = body[:body.rindex("</details>")].rstrip("\n")
        if h == "What it does":
            m = re.search(rf"<summary><b>{EVERYTHING}</b></summary>\n\n(.*?)\n+</details>\s*(?=<details>\n<summary><b>{REPEAT}</b>|\Z)", body, re.S)
            if not m:
                continue
            body = m[1]
        if h == BETTER or h == "Quick install" and body.strip() == quick(slug):
            continue
        out += [f"## {h}", "", body, ""]
    return "\n".join(out)


def readme(old: str, spec: dict, meta: dict, folder: pathlib.Path) -> str:
    name, slug = spec["agent"], f"{OWNER}/{spec['agent']}"
    header, lead, secs = sections(old)
    h1 = page_title(spec, meta["title"], re.search(r"^# (.+)$", header or old, re.M).group(1))
    alt = f"{meta['title']}: {meta['tagline'].rstrip('.')}. A free, open-source AI agent by {MAKER}."
    badges = " ".join(f'<a href="{href}">{themed("badge-" + stem, "Website of the crew" if stem == "site" else f"{label.capitalize()}: {value}", 'height="30"')}</a>' for stem, label, value, href in meta["badges"])
    o = ['<div align="center">', "", "<picture>", '  <source media="(prefers-color-scheme: dark)" srcset="assets/header-dark.png">',
         f'  <img src="assets/header-light.png" alt={quoteattr(alt)} width="100%">', "</picture>", "", f"# {h1}", "",
         first_line(spec), "", f"<h3>{escape(spec['promise'])}</h3>", "", badges, "",
         f'<h3><a href="#quick-install">Install</a> &nbsp;·&nbsp; <a href="{HUB_URL}">The whole AI crew</a></h3>', "",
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
        o += fold(EVERYTHING, [by["What it does"], ""])
    o += repeat_runs(spec, folder, slug)
    if "Quick install" not in by:
        o += ["## Quick install", "", quick(slug), ""]
    for h in OPEN:
        if h in by:
            o += sec(h)
    for group in FOLDS:
        hit = [(h, said) for pat, said in group for h, _ in secs if h not in used and h not in TAIL and re.fullmatch(pat, h)]
        if hit:
            o += fold(listed(list(dict.fromkeys(s for _, s in hit))), [x for h, _ in hit for x in sec(h)])
    rest = [h for h, _ in secs if h not in used and h not in TAIL and h not in (BETTER, REQUIRES)]
    if rest:
        o += fold("More", [x for h in rest for x in sec(h)])
    if meta.get("requires"):  # his pick 2 Jan 02:19: the one format a script reads today, named once and deep in the page
        used.add(REQUIRES)
        o += [f"## {REQUIRES}", "", meta["requires"].strip(), ""]
    o += better(name, meta["title"])
    for h in TAIL:
        if h in by:
            o += sec(h)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(o)).rstrip("\n") + "\n"
    return text.replace("banner and social preview images", "header, demo and social preview images")


def lost(old: str, new: str) -> list[str]:
    """Headings, links and lines of the old body (names already swapped) that the new README does not hold. Of an old v3 page
    the parts drawn from the spec are left out: they follow the spec."""
    body = old[len(sections(old)[0]):]
    if faced(old):
        body = re.sub(rf"(?<=^## What it does\n).*?(?=^<details>\n<summary><b>(?:{EVERYTHING}|{REPEAT})|^## )", "", body, flags=re.M | re.S)
        body = re.sub(rf"^<details>\n<summary><b>{REPEAT}</b></summary>.*?^</details>$", "", body, flags=re.M | re.S)
        body = re.sub(rf"^{OPEN_FOLD}$", "", body, flags=re.M)
        body = re.sub(rf"^## {BETTER}\n.*?(?=^## )", "", body, flags=re.M | re.S)
    heads = [l for l in body.split("\n") if re.match(r"#{2,3} ", l)]
    links = set(re.findall(r"\]\(([^)\s]+)\)", body)) | set(re.findall(r"https?://[^\s)>\"'`]+", body))
    lines = set(new.split("\n"))
    text = [l for l in body.split("\n") if l.strip() and l not in lines and "social preview images" not in l and not l.startswith(SEE_ALL)]
    return [h for h in heads if h not in lines] + [u for u in sorted(links) if u not in new] + [f"text: {l[:80]}" for l in text]


# ---------- changes that came from outside ----------

def outsiders(repo: pathlib.Path, tip="HEAD") -> list[tuple[str, str, str]]:
    """(commit, name, address) of every commit on this branch that is not the maker's and not a robot's."""
    out = git(repo, "log", "--no-merges", "--format=%H%x1f%an%x1f%ae", tip)
    rows = [tuple(l.split("\x1f")) for l in out.splitlines() if l]
    return [r for r in rows if r[1] != MAKER and not r[2].endswith(f"+{OWNER}@users.noreply.github.com") and not r[1].endswith("[bot]")]


def touched(repo: pathlib.Path, commit: str) -> dict[str, tuple[list[str], list[str]]]:
    """{file: (lines taken out, lines put in)} of one commit. Lines of fewer than eight characters say nothing."""
    out, file, body = {}, None, False
    for l in git(repo, "-c", "core.quotePath=false", "show", "--format=", "--no-color", "--no-ext-diff", "--no-renames", "-U0", commit).splitlines():
        if l.startswith("diff --git "):
            file, body = None, False
        elif not body and l.startswith(("--- a/", "+++ b/")):
            file = l[6:].rstrip("\t")
        elif l.startswith("@@"):
            body = True
        elif body and file and l[:1] in "+-" and len(l[1:].strip()) > 7:
            out.setdefault(file, ([], []))[l[0] == "+"].append(l[1:].strip())
    return out


def outside_words(src: pathlib.Path, built: pathlib.Path) -> list[str]:
    """What somebody from outside changed in the checkout and this build would undo: a line they wrote that is gone, or a line
    they took out that is back. Such a line belongs in the spec (tools/bring_back.py puts it there) or in let_go."""
    def lines(root, f):
        p = root / f
        return {l.strip() for l in p.read_text(encoding="utf-8", errors="replace").splitlines()} if p.is_file() else set()
    bad, free = [], set(people()["let_go"])
    for commit, who, _ in outsiders(src):
        if commit in free:
            continue
        for f, (minus, plus) in touched(src, commit).items():
            if f.startswith("assets/"):
                continue
            now, then = lines(src, f), lines(built, f)
            bad += [f"{f}: a line by {who} ({commit[:9]}) would be lost: {l[:80]}" for l in plus if l in now and l not in then]
            bad += [f"{f}: a line {who} took out ({commit[:9]}) would come back: {l[:80]}" for l in minus if l not in now and l in then]
    return bad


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
        if not r.get("stays"):
            draw(r, f"row-{i + 1}", fs.ROW_COLS, 14.0, "row", True)


# ---------- gates ----------

def hub_gate(name: str, repo: pathlib.Path) -> list[str]:
    """What the hub refuses, asked before the release: its own read_entry on a throwaway commit of the built files."""
    with tempfile.TemporaryDirectory() as t:
        d = pathlib.Path(shutil.copytree(repo, pathlib.Path(t, name), symlinks=True))
        for c in (["init", "-q", "--template="], ["add", "-A", "-f"], ["-c", "user.name=x", "-c", "user.email=x@x", "-c", "commit.gpgsign=false", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(d), *c], check=True, capture_output=True)
        version = json.loads((d / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
        try:
            bm.read_entry(dict(next(s for s in CAT["skills"] if s["name"] == name), version=version), [d.parent])
        except bm.ManifestError as e:
            return [x.strip() for x in str(e).splitlines()[1:]] or [str(e)]
    return []


def _title(name: str) -> str:
    return next((s["title"] for s in CAT["skills"] if s["name"] == name), name)


def gates(name: str, repo: pathlib.Path, old: str, runs: dict, tested=False) -> dict:
    """tested: the repo's own tests were green on these same files, so they are not run again."""
    g = {}
    new = (repo / "README.md").read_text(encoding="utf-8")
    g["lost"] = lost(nt.readme(uncount(rename(old)), name, _title(name)), new)
    tree = [p for p in repo.rglob("*") if p.is_file()]
    texts = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in tree if p.suffix in TEXT | {".svg", ".csv"} and p.name != "LICENSE"}
    g["long dash"] = [k for k, t in texts.items() if chr(0x2014) in t]
    g["old names"] = [k for k, t in texts.items() if k != "CHANGELOG.md" and re.search(rf"{OLD_HUB}|{OLD_BRAND}|Xtarvrse marketplace", t)]
    g["crew size"] = crew_size(texts)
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
    g["repo tests"] = [] if tested else repo_tests(repo, name)
    if exe := shutil.which("agentskills"):
        g["skill format"] = []
        for d in sorted((repo / "skills").iterdir()):
            r = subprocess.run([exe, "validate", str(d)], capture_output=True, text=True)
            g["skill format"] += [] if r.returncode == 0 else [(r.stdout + r.stderr).strip()[:200]]
    g["hub gate"] = hub_gate(name, repo) if name in {s["name"] for s in CAT["skills"]} else []
    g["gitleaks"] = gitleaks(repo)
    return {k: v for k, v in g.items() if v is not None}


GATES_WITH_A_TOOL = ("skill format", "gitleaks", "repo tests")


def skipped(g: dict) -> list[str]:
    """A gate that did not run is named, never counted as passed."""
    return [k for k in GATES_WITH_A_TOOL if g.get(k) is None]


def gitleaks(folder: pathlib.Path) -> list[str] | None:
    if not (exe := shutil.which("gitleaks")):
        return None
    r = subprocess.run([exe, "detect", "--no-git", "--source", str(folder), "--redact", "--no-banner"], capture_output=True, text=True)
    return [] if r.returncode == 0 else ["a finding, run gitleaks on the folder"]


# Their tests start a small web server on this machine and read from it. Nothing outside this machine is reached. Added here by hand only.
# For the owner's own, reviewed tests only. It opens every port of this Mac to them, and OPEN_DOOR below is a check for mistakes,
# not a wall. Before code from anybody else runs in the box: named ports only and the address enforced while it runs.
LOOPBACK = {"agent-runtime-engineer-agent", "backend-hardening-engineer-agent", "brand-entity-specialist-agent",
            "cloud-cost-controller-agent", "fact-checker-agent", "homepage-messaging-strategist-agent", "integrations-engineer-agent",
            "integrations-lead-agent", "market-research-analyst-agent", "partnerships-manager-agent", "security-lead-agent",
            "seo-implementation-engineer-agent", "seo-specialist-agent", "site-reliability-engineer-agent",
            "website-frontend-engineer-agent", "website-strategist-agent"}
OPEN_DOOR = re.compile(r"""(?:\bbind|\w*[sS]erver)\(\s*\(\s*(?!["']127\.0\.0\.1["'])""")  # a server given any other address than 127.0.0.1


def repo_tests(repo: pathlib.Path, name: str) -> list[str] | None:
    """The tests the repo's own CI runs, on a throwaway copy inside the sandbox of the shown runs. None: no sandbox, so not run.
    An agent without a script has no tests."""
    if not (repo / "tests/run_all.py").is_file():
        return []
    if name in LOOPBACK and (bad := [p.name for p in sorted(repo.glob("tests/**/*.py")) if OPEN_DOOR.search(p.read_text(encoding="utf-8"))]):
        return [f"{', '.join(bad)}: a test server listens on 127.0.0.1 only"]
    with fs.workspace() as box:
        fs.copy_tree(repo, box.path / "repo", *SKIP)
        try:
            r = fs.boxed(["/usr/bin/env", "python3", "-I", "tests/run_all.py"], box.path / "repo", box, timeout=600, loopback=name in LOOPBACK)
        except fs.NoSandbox:
            return None
    return [] if r.returncode == 0 else [(r.stdout + r.stderr).strip()[-300:] or f"exit {r.returncode}"]


# ---------- what a build may keep from the last green one ----------

# Files a build rewrites on every release. They do not count, unless a shown run or a test reads them.
FACE_FILES = {"README.md", "CHANGELOG.md", "CITATION.cff", "llms.txt", "AGENTS.md", "LICENSE", "NOTICE", ".gitignore", "tools/check_repo.py"}
FACE_DIRS = (".github", ".claude-plugin", "assets")


def digest(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        b = p if isinstance(p, bytes) else str(p).encode()
        h.update(str(len(b)).encode() + b":" + b)
    return h.hexdigest()


def plain_skill(text: str, name: str) -> str:
    """SKILL.md without what a release rewrites: the description, the version and the crew lines."""
    text = re.sub(r"^description:.*?(?=^\S)", "", text, count=1, flags=re.M | re.S)
    text = re.sub(r"^\s+version:.*$", "", text, count=1, flags=re.M)
    return nt.skill_key_text(improve_route(uncount(rename(text)), name))


def work_key(repo: pathlib.Path, folder: pathlib.Path) -> str:
    """One hash of all that the shown runs and the tests can depend on: the skill folder, the examples, the tests, every other
    file that is not a page, the spec, Python and the code here that runs them. A page file counts when a run or a test names
    it, and all of them count when a run points at a folder that holds them."""
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    work = json.dumps({k: v for k, v in spec.items() if k not in ("h1", "search")}, ensure_ascii=False)  # no run and no test reads the title
    name, runs = spec["agent"], spec.get("runs", {}).values()
    said = "\n".join(r["cmd"] + "\n" + (r.get("pre") or "") for r in runs)
    tests = "\n".join(p.read_text(encoding="utf-8") for p in sorted(repo.glob("tests/**/*.py")))
    skill = repo / "skills" / name
    all_pages = bool(re.search(r"\brglob\(|\bos\.walk\(|\*\*/", tests))
    for r in runs:
        cwd = fs.workdir(repo, name, fs.cwd_of(spec, r, folder))
        for tok in filter(None, re.split(r"[\s;|&=]+", r["cmd"] + " " + (r.get("pre") or ""))):
            at = pathlib.Path(os.path.normpath(cwd / tok.strip("'\"")))
            all_pages |= at in (repo, skill, skill.parent, *repo.parents) or bool(re.search(r"\.\.?/\S*\*", tok))
    files = {p.relative_to(repo).as_posix(): p for p in repo.rglob("*") if p.is_file() and not SKIP & set(p.relative_to(repo).parts)}
    if (folder / "examples").is_dir():
        files |= {p.relative_to(folder).as_posix(): p for p in (folder / "examples").rglob("*") if p.is_file()}
    parts = []
    for rel, p in sorted(files.items()):
        read = all_pages or p.name in said or p.name in tests
        if rel == f"skills/{name}/SKILL.md" and not read:
            parts += [rel, plain_skill(p.read_text(encoding="utf-8"), name)]
        elif read or not (rel in FACE_FILES or rel.split("/")[0] in FACE_DIRS):
            parts += [rel, p.read_bytes()]
    python = subprocess.run(["/usr/bin/env", "python3", "--version"], env={"PATH": fs.SAFE_PATH}, capture_output=True, text=True).stdout
    code = "".join(inspect.getsource(f) for f in (fs.sandbox, fs.rule, fs.Workspace, fs.boxed, fs.ours, fs.sweep, fs.capture_once, repo_tests))
    code += repr((fs.SYSTEM, fs.DEVICES, fs.MACH, fs.MACH_NET, fs.NO_EXEC))
    return digest(work, python, code, name in LOOPBACK, *parts)


def picture_key(jobs: dict[str, tuple]) -> str:
    return digest(json.dumps(jobs), cf.FONT_FILE.read_bytes(), inspect.getsource(cf.svg_to_png), inspect.getsource(cf.chrome))


def crew_gates(out: pathlib.Path) -> dict:
    """What no single repo can show: every header, title, promise and face differs from every other."""
    g, seen, titles = {"same header": [], "same promise": [], "same face": [], "same title": []}, {}, {}
    props = cf.assign_props(CAT["skills"])
    area = {s["name"]: s["area"] for s in CAT["skills"]}
    for p in sorted(out.glob("*/gates.json")):
        name, repo = p.parent.name, p.parent / "repo"
        if name not in area:
            continue
        page = (repo / "README.md").read_text(encoding="utf-8")
        titles[name], promise = re.search(r"^# (?:[^:\n]+: )?(.+)\n\n(?:[^<\n].*\n\n)?<h3>(.+)</h3>", page, re.M).groups()
        for kind, key in (("same header", hashlib.sha256((repo / "assets/header-dark.png").read_bytes()).hexdigest()), ("same promise", promise),
                          ("same face", f"{cf.SPECIES[area[name]]} {props[name]}")):
            if (kind, key) in seen:
                g[kind].append(f"{name} and {seen[kind, key]}")
            seen[kind, key] = name
    g["same title"] = alike(titles)
    return g


def alike(titles: dict[str, str], most=0.86) -> list[str]:
    """Pairs of titles that say nearly the same."""
    rows = [(n, fs.words_of(t)) for n, t in titles.items() if not t.startswith(("AI agent skill", "AI "))]
    return [f"{a} and {b}: {x!r}, {y!r}" for i, (a, x) in enumerate(rows) for b, y in rows[i + 1:]
            if x == y or difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= most]


def captured_text(svg: pathlib.Path) -> list[str]:
    body = re.sub(r"</?tspan[^>]*>", "", svg.read_text(encoding="utf-8"))
    found = re.findall(r'<text x="[^"]+" y="[^"]+" fill="[^"]+" textLength[^>]*>([^<]*)</text>', body)
    return [re.sub(r"^\$ ", "", t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")).strip() for t in found]


# ---------- build, render, apply ----------

def write_badges(assets: pathlib.Path, badges: list, area: str):
    for stem, label, value, _ in badges:
        for theme in ("dark", "light"):
            (assets / f"badge-{stem}-{theme}.svg").write_text(cf.badge_svg(label, value, area, theme), encoding="utf-8")


FACE = HUB / "tools/hub-face"  # the hub's own spec, and what its PNGs were last drawn from


def own_runs(spec: dict) -> tuple[dict, dict]:
    """The hub's own commands, run twice in throwaway copies with nothing of this shell. A run that wants the network is not
    made and the row that shows it is marked: its picture stays. Only for the spec in tools/hub-face: it is as trusted as this file."""
    away = {k for k, r in spec["runs"].items() if r.get("network")}
    if away & set(spec["demo"].get("runs", [])):
        raise SystemExit("repo_face: the demo of the hub may not need the network")
    rows = [{"title": r["title"], "stays": True} if away & {x if isinstance(x, str) else x["run"] for x in r.get("runs", [])} else r for r in spec["rows"]]
    spec = spec | {"runs": {k: r for k, r in spec["runs"].items() if k not in away}, "rows": rows}

    def once():
        got = {}
        with tempfile.TemporaryDirectory() as t:
            copy, home = pathlib.Path(t) / HUB_NAME, pathlib.Path(t) / "home"
            fs.copy_tree(HUB, copy, *SKIP)
            home.mkdir()
            env = {"PATH": fs.SAFE_PATH, "HOME": str(home), "LC_ALL": "C", "TERM": "dumb", "NO_COLOR": "1", "COLUMNS": "80", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
            for k, r in spec["runs"].items():
                for cmd in filter(None, (r.get("pre"), r["cmd"])):
                    p = subprocess.run(["/bin/bash", "-c", cmd], cwd=copy, env=env, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
                    if cmd == r.get("pre") and p.returncode:
                        raise SystemExit(f"repo_face: the pre step of runs.{k} failed")
                text = (p.stdout + p.stderr).rstrip("\n").expandtabs(4)
                if t in text:
                    raise SystemExit(f"repo_face: runs.{k} prints a machine path")
                got[k] = {"cmd": r["cmd"], "out": text.split("\n") if text else [], "exit": p.returncode}
        return got
    got = once()
    if got != once():
        raise SystemExit("repo_face: two runs of the hub's own commands print different text")
    return spec, got


def hub_pngs(promise: str, assets: pathlib.Path, always: bool) -> bool:
    """The header and the social preview. They hold the size of the crew, so a new size draws them again. True when drawn."""
    jobs, drawn = cf.png_jobs("hub", promise, f"/plugin marketplace add {HUB_REPO}"), FACE / "drawn.json"
    key = digest(json.dumps(jobs).replace(cf.FONT_FILE.as_uri(), "font").replace(str(cf.FONT_FILE), "font"), cf.FONT_FILE.read_bytes())
    was = json.loads(drawn.read_text(encoding="utf-8")).get("pngs") if drawn.is_file() else None
    if key == was and not always and all((assets / f).is_file() for f in jobs):
        return False
    cf.write_pngs(jobs, assets)
    drawn.write_text(json.dumps({"pngs": key}, indent=1) + "\n", encoding="utf-8")
    return True


def hub(folder: pathlib.Path, allow_network=False, own=False, redraw=False) -> dict:
    """The hub's pictures. Its README comes from tools/readme-template.md through build_readme.py."""
    folder, assets = folder.resolve(), HUB / "assets"
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8").replace("{crew_n}", str(CREW_N)))
    errs, runs = fs.check_static(spec, folder, HUB), None
    if own and not errs:
        spec, runs = own_runs(spec)
    e2, runs = fs.check_runs(spec, folder, HUB, allow_network, runs) if not errs else ([], {})
    if errs + e2:
        return {"spec": errs + e2}
    cf.measure()
    hub_pngs(spec["promise"], assets, redraw)
    write_badges(assets, [("licence", "LICENCE", "APACHE-2.0", ""), ("crew", "CREW", f"{CREW_N} AI AGENTS", ""), ("mcp", "MCP", "ON NPM", ""), ("site", "WEBSITE", f"{OWNER}.com".upper(), "")], "marketing")
    pictures(spec, runs, HUB, assets, cf.AREA["marketing"])
    for p in [*assets.glob("*-static.svg"), *assets.glob("banner-*"), assets / "social-preview.svg"]:
        p.unlink(missing_ok=True)
    text = (HUB / "README.md").read_text(encoding="utf-8")
    return {"promise": [] if escape(spec["promise"]) in text else ["the README does not carry the promise line of the spec"],
            "links": [u for u in re.findall(r'(?:src|srcset)="([^"#]+)"', text) if not (HUB / u).exists()],
            "rows": [r["title"] for r in spec["rows"] if escape(r["title"]) not in text]}


def hub_gates(src: pathlib.Path, names=True) -> dict:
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
        return _hub_gates(repo, names)


def hub_check(g: dict) -> int:
    """What hub-check prints and its exit code. A secret scan that did not run is a failure."""
    fails = {k: v for k, v in g.items() if v}
    scanned = g.get("gitleaks") is not None
    print("hub:", fails or ("every gate green" if scanned else "FAILED"), "" if scanned else "| SKIPPED: gitleaks is not installed, so nothing was scanned for secrets")
    return 0 if scanned and not fails else 1


def _hub_gates(repo: pathlib.Path, names=True) -> dict:
    """names: False when the lint with the private word lists runs in another job, the only one that may see them."""
    g, new = {}, (repo / "README.md").read_text(encoding="utf-8")
    texts = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in repo.rglob("*") if p.is_file() and p.suffix in TEXT | {".svg", ".html", ".xml"} and p.name != "LICENSE"}
    g["long dash"] = [k for k, t in texts.items() if chr(0x2014) in t]
    g["old names"] = [k for k, t in texts.items() if k != "tools/repo_face.py" and re.search(rf"{OLD_HUB}|{OLD_BRAND}|Xtarvrse marketplace", t)]
    g["links"] = [u for u in re.findall(r'(?:src|srcset|href)="([^"#]+)"', new) if not u.startswith("http") and not (repo / u).exists()]
    g["request link"] = [] if "issues/new?template=request-an-agent.yml" in new else ["no Request an agent link"]
    g["sizes"] = [p.name for p in repo.glob("assets/header-*.png") if p.stat().st_size > 300_000]
    if names:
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


def git(repo: pathlib.Path, *args) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True).stdout.strip()


def head(repo: pathlib.Path) -> str:
    return git(repo, "rev-parse", "HEAD")


def build(folder: pathlib.Path, out: pathlib.Path, date: str, full=False, allow_network=False) -> dict:
    name, folder = folder.name, folder.resolve()
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    src, dst, green = fs.repo_of(name), out / name, out / ".green" / name
    skill = next(s for s in CAT["skills"] if s["name"] == name)
    keys = json.loads((green / "keys.json").read_text(encoding="utf-8")) if not full and (green / "keys.json").is_file() else {}
    fs.no_links(src, *SKIP), fs.no_links(folder)
    kept, saved = [], None
    if spec.get("runs") and keys.get("runs") == work_key(src, folder):
        kept, saved = ["runs"], json.loads((green / "runs.json").read_text(encoding="utf-8"))
    errs = fs.check_static(spec, folder, src)
    e2, runs = fs.check_runs(spec, folder, src, allow_network, saved) if not errs else ([], {})
    if errs + e2:
        return {"spec": errs + e2}
    shutil.rmtree(dst, ignore_errors=True)
    repo = dst / "repo"
    fs.copy_tree(src, repo, *SKIP)
    if (folder / "examples").is_dir():
        fs.copy_tree(folder / "examples", repo / "examples", dirs_exist_ok=True)
    (dst / "runs.json").write_text(json.dumps(runs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    old = first_readme((src / "README.md").read_text(encoding="utf-8"), name)
    join_crew(repo, name)
    for p in repo.rglob("*"):
        if p.is_file() and p.suffix in TEXT and p.name not in ("CHANGELOG.md", "LICENSE"):
            t = p.read_text(encoding="utf-8")
            t2 = uncount(rename(t))
            if p.name in ("SKILL.md", "AGENTS.md"):
                t2 = improve_route(t2, name)
            if p.name == "SKILL.md":
                t2 = nt.skill_text(t2)  # the crew-loading line names no AI tool (tools/neutral.py)
            if t2 != t:
                p.write_text(t2, encoding="utf-8")
    lint, ours = repo / "tools/check_repo.py", (HUB / "tools/check_repo.py").read_bytes()
    stale = not lint.is_file() or lint.read_bytes() != ours
    if stale:  # the lint reads the private word lists, so every repo carries the hub's own copy and no other is ever run
        lint.write_bytes(ours)
    set_description(repo, name, spec["description"])
    older = old_python(repo)
    released = bool(git(src, "tag", "--list", "v" + json.loads((src / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]))
    said = news(name, faced(old), (folder / "examples").is_dir(), stale, page_title(spec, skill["title"]), old)
    if nt.names(old) and NEUTRAL not in said:  # the release that takes the names out says so, and words alone stay a patch
        said = [NEUTRAL] + [s for s in said if not s.startswith("- The README, `SKILL.md` and `AGENTS.md` point to the whole AI crew")]
    if older:
        said.append("- The checks on GitHub also run on Python 3.9, the Python that comes with a Mac.")
    version = raise_version(repo, name, date, said, faced(old), released)
    assets = repo / "assets"
    assets.mkdir(exist_ok=True)
    for p in assets.glob("*"):
        if p.name.startswith(("banner-", "social-preview")):
            p.unlink()
    cf.measure()
    jobs = cf.png_jobs(name, spec["promise"], f"npx skills add {OWNER}/{name}")
    if keys.get("pictures") == picture_key(jobs):
        kept.append("pictures")
        for f in jobs:
            shutil.copy2(green / f, assets / f)
    else:
        cf.write_pngs(jobs, assets)
    home = f"{SITE_URL}{name}/"
    badges = [("licence", "LICENCE", "APACHE-2.0", "LICENSE"), ("version", "VERSION", version, "CHANGELOG.md"),
              ("mcp", "MCP", "ON NPM", NPM_URL), ("site", "WEBSITE", f"{OWNER}.com".upper(), home)]
    write_badges(assets, badges, skill["area"])
    pictures(spec, runs, src, assets, cf.AREA[skill["area"]])
    meta = {"title": skill["title"], "tagline": skill["tagline"], "badges": badges, "row_w": 470, "requires": skill.get("requires", "")}
    (repo / "README.md").write_text(readme(nt.readme(uncount(rename(unface(old, f"{OWNER}/{name}"))), name, skill["title"]), spec, meta, folder), encoding="utf-8")
    nt.fix_repo(repo, title=skill["title"])  # every face file, the README above included: no AI tool is named
    tests_key = work_key(repo, folder)
    if tested := keys.get("tests") == tests_key and (repo / "tests/run_all.py").is_file():
        kept.append("repo tests")
    result = gates(name, repo, old, runs, tested)
    result["outside words"] = outside_words(src, repo)
    keep = dst / "still"  # stills are for the screenshots only
    keep.mkdir()
    for p in assets.glob("*-static.svg"):
        p.rename(keep / p.name)
    (dst / "gates.json").write_text(json.dumps({"base": head(src), "version": version, "skipped": skipped(result), "kept": kept, "gates": result}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if not any(result.values()) and not skipped(result):
        shutil.rmtree(green, ignore_errors=True)
        green.mkdir(parents=True)
        shutil.copy2(dst / "runs.json", green / "runs.json")
        for f in jobs:
            shutil.copy2(assets / f, green / f)
        (green / "keys.json").write_text(json.dumps({"runs": work_key(src, folder), "tests": tests_key, "pictures": picture_key(jobs)}, indent=1) + "\n", encoding="utf-8")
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
    ap.add_argument("--full", action="store_true", help="build: keep nothing from the last green build")
    ap.add_argument("--jobs", type=int, default=1, help="build: how many agents at a time")
    ap.add_argument("--allow-network", action="store_true", help='build, hub: let a run marked "network": true reach the internet')
    ap.add_argument("--own-runs", action="store_true", help="hub: run the hub's own commands without the sandbox, never an agent's")
    ap.add_argument("--redraw", action="store_true", help="hub: draw the PNGs even when their drawing did not change")
    ap.add_argument("--names-elsewhere", action="store_true", help="hub-check: leave out the lint with the private word lists, another job runs it")
    a = ap.parse_args()
    if a.action == "hub":
        if a.own_runs and (a.specs or a.allow_network):
            ap.error("--own-runs is only for the spec in tools/hub-face, without the network")
        fails = {k: v for k, v in hub((a.specs or FACE) / HUB_NAME, a.allow_network, a.own_runs, a.redraw).items() if v}
        print("hub:", fails or "pictures written")
        return 1 if fails else 0
    if a.action == "hub-check":
        if a.names_elsewhere:
            print("hub-check: the names and house style lint is NOT part of this run, another job has to run it")
        return hub_check(hub_gates(HUB, not a.names_elsewhere))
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
    if a.action == "build":
        out.mkdir(parents=True, exist_ok=True)

        def one(name):
            try:
                return build(a.specs / name, out, a.date, a.full, a.allow_network)
            except (Exception, SystemExit) as e:  # one broken repo never stops the others
                return {"build": [f"{type(e).__name__}: {e}"]}
        with concurrent.futures.ThreadPoolExecutor(max(a.jobs, 1)) as pool:
            for name, res in zip(names, pool.map(one, names)):
                fails = {k: v for k, v in res.items() if v}
                missing = [] if {"spec", "build"} & set(res) else skipped(res)
                bad += bool(fails or missing)
                kept = json.loads((out / name / "gates.json").read_text(encoding="utf-8"))["kept"] if not fails else []
                print(f"{name}: {'FAILED' if fails else 'SKIPPED a gate' if missing else 'every gate green, LOST none'}{' (kept: ' + ', '.join(kept) + ')' if kept else ''}")
                for k, v in fails.items():
                    print(fs.plain(f"  - {k}: {v[:6]}"))
                if missing:
                    print(f"  - SKIPPED: {', '.join(missing)}")
                sys.stdout.flush()
        names = []
    for name in names:
        if a.action == "render":
            render(name, out)
            print(f"{name}: rendered")
        else:
            said = apply(name, out, a.dry_run)
            bad += said.startswith("REFUSED")
            print(f"{name}: {said}")
    if a.action == "build":
        fails = {k: v for k, v in crew_gates(out).items() if v}
        bad += bool(fails)
        print("crew:", fails or "every header, title, promise and face is different")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
