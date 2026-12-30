#!/usr/bin/env python3
"""Apply the Bhawesh Tibrewal's AI Crew repo design and search skin to a skill repo, new or already built.

Usage:
    python3 tools/apply_seo.py REPO [REPO ...] [--catalog FILE ...] [--only PARTS] [--date YYYY-MM-DD]
                               [--no-png] [--dry-run]
    python3 tools/apply_seo.py --all WORKERS_DIR [same options]
    python3 tools/apply_seo.py --print-gh REPO
    python3 tools/apply_seo.py --banner-only ASSETS_DIR --title T --tagline T --cmd T --slug owner/repo [--wordmark T]

For each REPO (a folder with .claude-plugin/plugin.json and skills/NAME/SKILL.md) it reads:

  skills/NAME/SKILL.md      name, description, version, the H1, "When to use" and "Ground rules"
  .claude-plugin/plugin.json  name and version
  README.md                 the bodies of "What it does", "Example prompts" and "Repo layout" (kept as written)
  the catalogue entry       title, area, description and the search fields below (all optional)

and writes, from the templates in templates/skill-repo/:

  README.md                 the section order in the design spec
  llms.txt                  a short map of the repo for coding agents
  CITATION.cff              author: the catalogue maker (given and family names), no email
  .github/repo-meta.json    description, homepage and topics for the publish step
  assets/                   social-preview (1280x640) and banner-dark, banner-light: SVG sources and PNG renders
  AGENTS.md                 one identity line under the H1 (added once)

PARTS for --only: readme, llms, citation, meta, banner, agents (comma separated; default all).

--seo-only changes only the search blocks of a repo that is already built, and keeps every other line:
  .github/repo-meta.json    description and topics (homepage and other keys kept)
  README.md                 the H1, the definition paragraph (only when it still opens with the generated sentence),
                            "## Use it with" (replaced, or added just before the FAQ), the generated quick-install note
                            and Install step 5 (only when they are the template text), and the platform FAQ entries
                            (replaced by exact question, added after "What is ...?"; the old "work outside Claude
                            Code?" entry is removed). Hand-written sections and other FAQ entries are not touched.
  llms.txt                  the "> " summary line and "## Use it with" (replaced, or added before "## Docs")
  CITATION.cff              the keywords list only
A repo that is not in the catalogue is skipped (register it first). With --dry-run it prints a unified diff and
writes nothing. Crew-wide, after every repo is registered:
    python3 -I tools/apply_seo.py --seo-only --all ../workers --dry-run    # read the diff
    python3 -I tools/apply_seo.py --seo-only --all ../workers              # then write

Catalogue search fields (catalog/skills.json, per skill, all optional):

  keywords         list, primary keyword first, then 5 to 8 secondary ones
  topics           list of GitHub topics (20 at most, lowercase, hyphens)
  seo_description  the GitHub About text (350 characters at most, keyword first)
  tagline          one line for the banner (about 70 characters)
  install_cmd      the one-line install shown first (default: npx skills add OWNER/NAME)
  owner            the GitHub owner of the skill repo (default: the owner in "repo", else the hub owner)
  job_title        the crew job title, named in the README definition line
  compare          list of [job, by hand, with the skill] rows for the comparison table
  not_for          list of lines for "What it does not do"
  faq              list of {"q": ..., "a": ...} added to the generated questions

A missing field gets a plain default and the repo is listed under DERIVED, so a person can write a real one.
Everything written is visible text. The tool never commits, never pushes and never calls the network.
Run the repo lint afterwards. Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape, quoteattr

HUB = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = HUB / "templates" / "skill-repo"
# The hub repo. Its owner is the default owner of every skill repo; a catalogue entry can name another with
# "owner" (or through its "repo" value). The maker's name comes from the catalogue's "maker" object.
HUB_REPO = "bhaweshtibrewal/ai-agents"
DEFAULT_OWNER = HUB_REPO.split("/")[0]
HUB_URL = f"https://github.com/{HUB_REPO}"
OWNER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
MAKER: dict[str, str] = {}
PARTS = ("readme", "llms", "citation", "meta", "banner", "agents")
NAME_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
TOPIC_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
TOKEN_RE = re.compile(r"\{\{([a-z0-9_]+)\}\}")
EM_DASH = chr(0x2014)
BASE_TOPICS = ["ai-agent", "ai-agents", "agent-skills", "claude-code", "claude-code-skill", "claude-code-plugin",
               "claude-skills", "agents-md", "ai-worker", "open-source", "xtarvrse"]

# ---------- search set (SPEC section 3 and 4) ----------
# Every tool named here says in its own docs that it loads Agent Skills folders (SKILL.md). The doc links are the
# evidence and are printed in the README "Use it with" table. Re-check them before changing a route.
DOCS = {
    "claude_code": "https://code.claude.com/docs/en/skills",
    "claude_apps": "https://support.claude.com/en/articles/12512180-using-skills-in-claude",
    "claude_api": "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview",
    "chatgpt": "https://help.openai.com/en/articles/20001066-skills-in-chatgpt",
    "gemini_app": "https://support.google.com/gemini/answer/17094296",
    "codex": "https://learn.chatgpt.com/docs/build-skills",
    "antigravity": "https://antigravity.google/docs/skills",
    "gemini_cli": "https://geminicli.com/docs/cli/skills/",
    "cursor": "https://docs.grok.com/build/agents-window/skills",
    "copilot": "https://docs.github.com/en/copilot/concepts/agents/about-agent-skills",
    "devin": "https://docs.devin.ai/desktop/cascade/skills",
    "opencode": "https://opencode.ai/docs/skills/",
    "goose": "https://goose-docs.ai/docs/guides/context-engineering/using-skills",
    "ollama": "https://docs.ollama.com/integrations",
    "agents_md": "https://agents.md",
}
# Platform topics for a crew repo: searched terms whose topic pages are small enough for a new repo to be seen.
# 10 of them plus "xtarvrse" leave 9 slots for the job and output topics from the catalogue.
PLATFORM_TOPICS = ["agent-skills", "claude-skills", "claude-code-skill", "agents-md", "codex-skills", "chatgpt-skills",
                   "gemini-skills", "cursor-skills", "copilot-skills", "ai-agent-skills"]
# Topics that are platform or house terms, never job terms: dropped from a catalogue list before the job slots fill.
NON_JOB_TOPICS = set(BASE_TOPICS) | set(PLATFORM_TOPICS) | {
    "ai-workers", "claude-code-plugins", "claude-code-skills", "claude-skill", "agent-skill", "skills", "skill-md",
    "codex", "chatgpt", "gemini", "gemini-cli", "antigravity", "cursor", "copilot", "github-copilot", "opencode",
    "claude", "anthropic", "openai", "llm", "mcp"}
PLATFORM_KEYWORDS = ["AI agent skill", "Agent Skills format", "Claude skill", "Claude Code skill", "ChatGPT skill",
                     "Gemini skill", "Codex skill", "AGENTS.md"]
PLATFORM_LIST = "Claude, ChatGPT, Gemini, Codex, Cursor and GitHub Copilot"
USE_HEAD = "## Use it with"
FONT = "Geist, Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "Menlo, Consolas, 'DejaVu Sans Mono', monospace"
THEMES = {
    "dark": {"bg": "#0B0D10", "fg": "#FFFFFF", "soft": "#C9CED6", "muted": "#8B94A1", "panel": "#15181D", "line": "#2A2F37"},
    "light": {"bg": "#FFFFFF", "fg": "#0B0D10", "soft": "#3A424D", "muted": "#66707D", "panel": "#F4F5F7", "line": "#DFE3E8"},
}


def warn(msg: str) -> None:
    print(f"apply_seo: {msg}", file=sys.stderr)


# ---------- reading the repo ----------

def frontmatter(text: str) -> dict[str, str]:
    """name, description and version from a SKILL.md front matter block (plain or folded scalars)."""
    out: dict[str, str] = {}
    if not text.startswith("---"):
        return out
    block = text.split("\n---", 1)[0].splitlines()[1:]
    i = 0
    while i < len(block):
        line = block[i]
        m = re.match(r"^(\s*)([A-Za-z_]+):\s*(.*)$", line)
        if m:
            key, val = m.group(2), m.group(3).strip()
            if val in (">-", ">", "|", "|-"):
                parts = []
                i += 1
                while i < len(block) and (block[i].startswith("  ") or not block[i].strip()):
                    parts.append(block[i].strip())
                    i += 1
                val = " ".join(p for p in parts if p)
                i -= 1
            val = val.strip().strip('"').strip("'")
            if key in ("name", "description", "version") and key not in out:
                out[key] = val
        i += 1
    return out


def sections(text: str) -> dict[str, str]:
    """H2 heading -> body, ignoring headings inside code fences."""
    out: dict[str, str] = {}
    head, buf, fenced = None, [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            if head is not None:
                out[head] = "\n".join(buf).strip()
            head, buf = line[3:].strip(), []
        elif head is not None:
            buf.append(line)
    if head is not None:
        out[head] = "\n".join(buf).strip()
    return out


def bullets(body: str) -> list[str]:
    items: list[str] = []
    for line in body.splitlines():
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif items and line.startswith(" ") and line.strip():
            items[-1] += " " + line.strip()
        elif items and not line.strip():
            continue
        elif items:
            break
    return items


def first_sentence(text: str) -> str:
    m = re.match(r"(.+?[.!?])(\s|$)", text.strip())
    return (m.group(1) if m else text).strip()


def as_sentence(text: str) -> str:
    """A description that opens with a verb ("Runs the checks...") becomes a sentence ("It runs the checks...")."""
    first = text.split(" ", 1)[0]
    if re.fullmatch(r"[A-Z][a-z]+s", first):
        text = "It " + text[0].lower() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."


def clip(text: str, limit: int) -> str:
    """Cut at a sentence end, else at a word end, never past limit."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if stop > limit * 0.5:
        return cut[: stop + 1]
    return cut[: cut.rfind(" ")].rstrip(",;:") + "."


def load_catalog(paths: list[str]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for p in paths:
        path = pathlib.Path(p)
        if not path.is_file():
            warn(f"catalogue {path.name} not found, skipped")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        mk = data.get("maker")
        if isinstance(mk, dict) and isinstance(mk.get("name"), str) and " " in mk["name"].strip() and not MAKER:
            given, family = mk["name"].strip().rsplit(" ", 1)
            MAKER.update(name=mk["name"].strip(), given=given, family=family)
        for s in data.get("skills", []):
            merged.setdefault(s["name"], {}).update(s)
    return merged


def gather(repo: pathlib.Path, catalog: dict[str, dict], date: str | None) -> dict:
    plugin = json.loads((repo / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    name = plugin["name"]
    if not NAME_RE.fullmatch(name):
        raise ValueError(f"bad plugin name in {repo.name}")
    skill_path = repo / "skills" / name / "SKILL.md"
    skill = skill_path.read_text(encoding="utf-8")
    fm = frontmatter(skill)
    entry = catalog.get(name, {})
    repo_field = entry.get("repo") if isinstance(entry.get("repo"), str) else ""
    owner = entry.get("owner") or (repo_field.split("/")[0] if "/" in repo_field else DEFAULT_OWNER)
    if not isinstance(owner, str) or not OWNER_RE.fullmatch(owner):
        raise ValueError(f"{name}: owner must be a GitHub user or organisation name")
    readme = (repo / "README.md").read_text(encoding="utf-8") if (repo / "README.md").is_file() else ""
    h1 = re.search(r"^# (.+)$", readme, re.M) or re.search(r"^# (.+)$", skill.split("\n---", 1)[-1], re.M)
    title = entry.get("title") or (h1.group(1).split(": ")[0].strip() if h1 else name.replace("-", " ").title())
    if "{{" in title:
        title = name.replace("-", " ").title()
    desc = " ".join((fm.get("description") or entry.get("description") or plugin.get("description") or "").split())
    short = entry.get("description") or first_sentence(desc)
    version = plugin.get("version") or fm.get("version") or entry.get("version") or "0.1.0"
    area = entry.get("area") or "skills"
    derived = []

    keywords = entry.get("keywords")
    if not keywords:
        role = re.sub(r"\s+agent$", "", title, flags=re.I)
        keywords = [f"{role} AI agent", f"{role} agent skill", "AI agent skill", "Claude Code skill",
                    "Claude Code plugin", f"{area} AI worker", "open-source AI worker", "AGENTS.md instructions"]
        derived.append("keywords")
    topics = entry.get("topics")
    if not topics:
        role_slug = re.sub(r"-agent$", "", name)
        topics = [role_slug, name] + ([area] if entry.get("area") else []) + BASE_TOPICS
        derived.append("topics")
    seen, clean = set(), []
    for t in topics:
        t = t.lower().strip()
        if TOPIC_RE.fullmatch(t) and t not in seen:
            seen.add(t)
            clean.append(t)
    crew = entry.get("type", "crew") == "crew"
    topics = compose_topics(clean, name) if crew else clean[:20]
    seo_desc = entry.get("seo_description")
    if crew:
        # The catalogue text is the job; the platform sentence is added here so all crew repos say it the same way.
        seo_desc = compose_description(title, keywords[0], short, "keywords" not in derived)
    elif not seo_desc:
        seo_desc = clip(f"{title} is a free, open-source AI agent skill. {as_sentence(short)}", 350)
        derived.append("seo_description")
    if len(seo_desc) > 350:
        raise ValueError(f"{name}: seo_description is {len(seo_desc)} characters, the limit is 350")
    tagline = entry.get("tagline")
    if not tagline:
        tagline = short.split(":")[0] if 20 <= len(short.split(":")[0]) <= 90 else first_sentence(short)
        tagline = tagline.rstrip(".")
        derived.append("tagline")
    install_cmd = (entry.get("install_cmd") or f"npx skills add {owner}/{name}").splitlines()[0]

    old = {k: b for k, b in sections(readme).items() if "{{" not in b}
    skill_sec = sections(skill)
    refs = sorted(p.name for p in (repo / "skills" / name / "references").glob("*.md")) if (repo / "skills" / name / "references").is_dir() else []

    released = date or datetime.date.today().isoformat()
    cff = repo / "CITATION.cff"
    if cff.is_file() and not date:
        txt = cff.read_text(encoding="utf-8")
        if re.search(r'^version: "?' + re.escape(version) + '"?$', txt, re.M):
            m = re.search(r"^date-released: (\S+)$", txt, re.M)
            released = m.group(1).strip('"') if m else released
    return {
        "repo": repo, "name": name, "owner": owner, "title": title, "description": desc, "short": short, "version": version,
        "area": area, "keywords": keywords, "topics": topics, "seo_description": seo_desc, "tagline": tagline,
        "install_cmd": install_cmd, "entry": entry, "old": old, "skill_sec": skill_sec, "refs": refs,
        "released": released, "derived": derived, "crew": crew,
        "has_code": any((repo / d).is_dir() for d in ("hooks", "scripts")) or (repo / "skills" / name / "scripts").is_dir(),
    }


# ---------- search set: composed values ----------

def compose_topics(topics: list[str], name: str) -> list[str]:
    """Job and output topics from the catalogue (platform and house terms dropped), then the platform set."""
    job = [t for t in topics if t not in NON_JOB_TOPICS and t != name]
    return job[: 20 - len(PLATFORM_TOPICS) - 1] + PLATFORM_TOPICS + ["xtarvrse"]


def compose_description(title: str, kw0: str, short: str, authored: bool) -> str:
    """About text: name and job first, then "AI agent skill" and the platforms, then what it does, then the licence.
    When it runs long the job sentence is cut, never the platform sentence."""
    role = re.sub(r"\s+agent$", "", title, flags=re.I).lower()
    lead = f"{title}: {kw0}, an AI agent skill" if authored and role not in kw0.lower() else f"{title}: an AI agent skill"
    head = f"{lead} for {PLATFORM_LIST}."
    tail = "Free under Apache-2.0."
    mid = as_sentence(short)
    budget = 350 - len(head) - len(tail) - 2
    if len(mid) > budget:
        mid = clip(mid, budget) if budget >= 40 else ""
    return " ".join(x for x in (head, mid, tail) if x)


def citation_keywords(keywords: list[str]) -> list[str]:
    out, seen = [], set()
    for k in list(keywords) + PLATFORM_KEYWORDS:
        if k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out


def old_lead(title: str, job: str) -> str:
    return f"**{title}**{job} is a free, open-source AI agent skill for Claude Code and any coding agent that reads `AGENTS.md`."


def new_lead(title: str, job: str) -> str:
    return f"**{title}**{job} is a free, open-source AI agent skill."


PLATFORM_LINE = ("It works in any agent that loads the open Agent Skills format: Claude Code and the Claude apps, ChatGPT, "
                 "Gemini, Codex, Cursor, GitHub Copilot and local agents (see [Use it with](#use-it-with)). "
                 "An `AGENTS.md` copy covers other coding agents.")


QUICK_OLD = ("It works as a Claude Code skill and plugin, and as plain instructions for other coding agents (see `AGENTS.md`).\n"
             "Every install route is under [Install](#install).")
QUICK_OLD_LINE1 = QUICK_OLD.split("\n")[0]
QUICK_NEW = ("It works as a Claude skill and a Claude Code plugin. The routes for ChatGPT, Gemini, Codex, Cursor, GitHub Copilot\n"
             "and local agents are under [Use it with](#use-it-with). Every install route is under [Install](#install).")
INSTALL5_OLD = ("### 5. Codex, Cursor and other agents\n\n"
                "Point the agent at `AGENTS.md`, or copy it into your project's agent instructions.")
INSTALL5_NEW = ("### 5. Codex, Gemini CLI, Cursor, Copilot and other agents\n\n"
                "Copy `skills/{name}/` into `.agents/skills/` (one project) or `~/.agents/skills/` (all projects). The route for each\n"
                "tool is under [Use it with](#use-it-with). An agent that does not load skills can follow `AGENTS.md`.")


def doc_links(keys: str, labels: str) -> str:
    """"a+b", "A+B" -> "[A](url a), [B](url b)"; empty -> "n/a"."""
    if not keys:
        return "n/a"
    return ", ".join(f"[{lab}]({DOCS[k]})" for k, lab in zip(keys.split("+"), labels.split("+")))


def use_it_with(v: dict) -> str:
    """The README "Use it with" section: one short route per tool, each with the tool's own doc link."""
    name, owner, title = v["name"], v["owner"], v["title"]
    folder = f"skills/{name}/"
    rows = [
        ("Claude Code", f"Run `/plugin marketplace add {HUB_REPO}` then `/plugin install {name}@bhaweshtibrewal` or copy `{folder}` into `~/.claude/skills/`", "claude_code", "Skills"),
        ("Claude apps (web, desktop, mobile)", f"Zip `{folder}` and upload it as a skill, with code execution on", "claude_apps", "Using skills"),
        ("Claude API", "Upload the folder with the Skills API (`/v1/skills`)", "claude_api", "Agent Skills"),
        ("ChatGPT (Business, Enterprise, Healthcare and Edu)", "Skills, then Add, then Upload from your computer", "chatgpt", "Skills in ChatGPT"),
        ("ChatGPT (other plans)", "Add `SKILL.md` to a Project (or as a skill where your plan has them) and ask it to follow the file", "", ""),
        ("Gemini app (web, Mac, mobile; 18 or over)", f"Upload `SKILL.md`, the folder or a `.zip` of it on the Skills page", "gemini_app", "Skills for Gemini Apps"),
        ("Codex (CLI, IDE extension, app)", "Copy the folder into `.agents/skills/` in the repo or `~/.agents/skills/`", "codex", "Codex skills"),
        ("Antigravity and Gemini CLI", "Copy the folder into `.agents/skills/` in the workspace or `~/.agents/skills/`", "antigravity+gemini_cli", "Antigravity skills+Gemini CLI skills"),
        ("Cursor (now Grok Build)", "Copy the folder into `.agents/skills/` or `~/.cursor/skills/`", "cursor", "Skills"),
        ("GitHub Copilot (VS Code, CLI, cloud agent, JetBrains)", "Copy the folder into `.github/skills/`, `.agents/skills/` or `~/.copilot/skills/`", "copilot", "About agent skills"),
        ("Windsurf (now Devin Desktop)", "Copy the folder into `.agents/skills/` or `~/.agents/skills/`", "devin", "Skills"),
        ("OpenCode, goose and other local agents", "Copy the folder into `.agents/skills/` or `~/.agents/skills/`; on a local model run `ollama launch opencode`", "opencode+goose+ollama", "OpenCode skills+goose skills+Ollama"),
        ("Any other agent", "Point it at `AGENTS.md`, or paste `SKILL.md` into its instructions", "agents_md", "AGENTS.md"),
    ]
    table = "| Where | How to add it | Docs |\n|---|---|---|\n" + "\n".join(
        f"| {w} | {how} | {doc_links(key, label)} |" for w, how, key, label in rows)
    parts = [
        USE_HEAD,
        "",
        f"{title} is one folder in the open Agent Skills format (`{folder}SKILL.md`), so any agent that loads that "
        "format can use it as a skill. The routes below follow each tool's own docs. This repo's CI checks the format "
        "with the Agent Skills validator.",
        "",
        table,
        "",
        "One copy into the shared `.agents/skills/` folder serves Codex, Antigravity, Gemini CLI, GitHub Copilot, Devin "
        "Desktop, OpenCode and goose:",
        "",
        "```bash",
        f"git clone https://github.com/{owner}/{name}",
        f"mkdir -p ~/.agents/skills && cp -R {name}/{folder.rstrip('/')} ~/.agents/skills/",
        "```",
    ]
    if v.get("has_code"):
        parts += ["", "Helper scripts run only where the agent can run code. The Gemini app and the Claude API give them no internet access."]
    return "\n".join(parts)


def use_it_with_llms(v: dict) -> str:
    name = v["name"]
    return "\n".join([
        USE_HEAD,
        "",
        f"- Claude Code, the Claude apps and the Claude API: load `skills/{name}/SKILL.md` (Agent Skills format)",
        "- ChatGPT (Business, Enterprise, Healthcare and Edu) and the Gemini app: upload the skill folder as a skill",
        "- Codex, Antigravity, Gemini CLI, Cursor (now Grok Build), GitHub Copilot, Devin Desktop, OpenCode and goose: copy the folder into `.agents/skills/`",
        "- Any other agent: follow `AGENTS.md`",
    ])


def seo_faq(v: dict) -> list[tuple[str, str]]:
    title, name = v["title"], v["name"]
    return [
        (f"Is {title} a Claude skill?",
         f"Yes. {title} is a Claude skill in the open Agent Skills format: Claude Code, the Claude apps and the Claude "
         "API all load `SKILL.md` folders. It also installs as a Claude Code plugin from the crew marketplace."),
        (f"Does {title} work with ChatGPT and Gemini?",
         "Yes. ChatGPT Business, Enterprise, Healthcare and Edu workspaces can upload it as a skill. The Gemini app "
         "(web, Mac and mobile, signed in, 18 or over) takes a `SKILL.md`, folder or `.zip` upload. On other ChatGPT plans, "
         "add `SKILL.md` to a Project (or as a skill where your plan has them) and ask it to follow the file. Every route is "
         "under [Use it with](#use-it-with)."),
        (f"Does {title} work with Codex, Cursor, GitHub Copilot or Gemini CLI?",
         f"Yes. Each of them loads Agent Skills folders, per its own docs. Copy `skills/{name}/` into `.agents/skills/` "
         "in your project, or into `~/.agents/skills/` for every project. Cursor is now called Grok Build, and Gemini "
         "CLI is being replaced by Antigravity, which reads the same folder. Any other coding agent can follow `AGENTS.md`."),
        (f"Can {title} run with a local model?",
         "Yes, through a local agent that loads skills, such as OpenCode or goose. Copy the folder into "
         "`~/.agents/skills/`, then start the agent on a local model, for example with `ollama launch opencode`."),
    ]


# ---------- banner ----------

def wrap(text: str, width: int, lines: int) -> list[str]:
    out, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + (1 if cur else 0) <= width:
            cur = f"{cur} {word}".strip()
        else:
            out.append(cur)
            cur = word
    out.append(cur)
    return out[:lines] if len(out) <= lines else out[: lines - 1] + [" ".join(out[lines - 1:])]


def banner_svg(kind: str, theme: str, title: str, tagline: str, cmd: str, slug: str, scale: int = 1,
               wordmark: str = "Bhawesh Tibrewal's AI Crew") -> str:
    """kind: social (1280x640) or banner (1280x320). Flat, one sans, no gradient and no edge stripe."""
    c = THEMES[theme]
    w, h = (1280, 640) if kind == "social" else (1280, 320)
    pad, big, small, tag, mono = (80, 96, 26, 32, 25) if kind == "social" else (48, 54, 18, 22, 16)
    avail = w - 2 * pad
    size = int(min(big, avail / (max(len(title), 1) * 0.6)))
    tl = [title]
    if size < big * 0.6:
        tl = wrap(title, max(len(title) // 2 + 2, 12), 2)
        size = int(min(big * 0.8, avail / (max(len(x) for x in tl) * 0.6)))
    tag_lines = wrap(tagline, int(avail / (tag * 0.52)), 2)
    while len(tag_lines) == 2 and len(tag_lines[1]) * tag * 0.52 > avail and tag > 14:
        tag -= 2
        tag_lines = wrap(tagline, int(avail / (tag * 0.52)), 2)
    pill_h = int(mono * 2.6)
    prompt = "" if cmd.startswith("/") else "$ "
    pill_w = int((len(prompt) + len(cmd)) * mono * 0.61 + mono * 2.4)
    pill_y = h - pad - pill_h
    # Title and tagline sit as one block, centred between the wordmark row and the install pill.
    block = len(tl) * size * 1.08 + tag * 1.15 + (len(tag_lines) - 1) * tag * 1.4 + tag * 0.3
    first = pad + small
    top = first + max(0.0, (pill_y - first - block) / 2)
    y = top + size * 0.8
    e = []
    e.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * scale}" height="{h * scale}" viewBox="0 0 {w} {h}" role="img" aria-label={quoteattr(f"{title}: {tagline}")}>')
    e.append(f'<rect width="{w}" height="{h}" fill={quoteattr(c["bg"])}/>')
    if kind == "banner":
        e.append(f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke={quoteattr(c["line"])}/>')
    e.append(f'<text x="{pad}" y="{pad + small * 0.4:.0f}" font-family={quoteattr(FONT)} font-size="{small}" font-weight="600" fill={quoteattr(c["fg"])}>{escape(wordmark)}</text>')
    e.append(f'<text x="{w - pad}" y="{pad + small * 0.4:.0f}" text-anchor="end" font-family={quoteattr(MONO)} font-size="{small * 0.85:.0f}" fill={quoteattr(c["muted"])}>github.com/{escape(slug)}</text>')
    for i, line in enumerate(tl):
        e.append(f'<text x="{pad}" y="{y + i * size * 1.08:.0f}" font-family={quoteattr(FONT)} font-size="{size}" font-weight="700" letter-spacing="-{size * 0.025:.1f}" fill={quoteattr(c["fg"])}>{escape(line)}</text>')
    y = top + len(tl) * size * 1.08 + tag * 1.15
    for i, line in enumerate(tag_lines):
        e.append(f'<text x="{pad}" y="{y + i * tag * 1.4:.0f}" font-family={quoteattr(FONT)} font-size="{tag}" font-weight="400" fill={quoteattr(c["soft"])}>{escape(line)}</text>')
    e.append(f'<rect x="{pad}.5" y="{pill_y}.5" width="{pill_w}" height="{pill_h}" rx="{pill_h * 0.22:.0f}" fill={quoteattr(c["panel"])} stroke={quoteattr(c["line"])}/>')
    e.append(f'<text x="{pad + mono * 1.2:.0f}" y="{pill_y + pill_h / 2 + mono * 0.35:.0f}" font-family={quoteattr(MONO)} font-size="{mono}" fill={quoteattr(c["fg"])}><tspan fill={quoteattr(c["muted"])}>{prompt}</tspan>{escape(cmd)}</text>')
    e.append("</svg>")
    return "\n".join(e) + "\n"


def png_size(path: pathlib.Path) -> tuple[int, int]:
    with open(path, "rb") as fh:
        head = fh.read(24)
    if len(head) < 24 or head[1:4] != b"PNG":
        return (0, 0)
    return struct.unpack(">II", head[16:24])


def chrome_bin() -> str | None:
    for cand in (os.environ.get("CHROME"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser")):
        if cand and os.path.isfile(cand):
            return cand
    return None


def render_png(svg: str, out: pathlib.Path, w: int, h: int) -> str | None:
    """Render with the first tool that gives a PNG of exactly w x h. Returns the tool name or None."""
    with tempfile.TemporaryDirectory() as tmp:
        src = pathlib.Path(tmp) / "in.svg"
        src.write_text(svg, encoding="utf-8")
        dst = pathlib.Path(tmp) / "out.png"
        tries = []
        if shutil.which("rsvg-convert"):
            tries.append(("rsvg-convert", ["rsvg-convert", "-w", str(w), "-h", str(h), str(src), "-o", str(dst)]))
        if shutil.which("resvg"):
            tries.append(("resvg", ["resvg", "-w", str(w), "-h", str(h), str(src), str(dst)]))
        if shutil.which("magick"):
            tries.append(("magick", ["magick", "-background", "none", str(src), "-resize", f"{w}x{h}!", str(dst)]))
        if sys.platform == "darwin" and shutil.which("sips"):
            tries.append(("sips", ["sips", "-s", "format", "png", str(src), "--out", str(dst)]))
        chrome = chrome_bin()
        if chrome:
            tries.append(("chrome", [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                                     "--force-device-scale-factor=1", f"--window-size={w},{h}",
                                     f"--screenshot={dst}", src.as_uri()]))
        for tool, cmd in tries:
            try:
                dst.unlink(missing_ok=True)
                subprocess.run(cmd, check=True, capture_output=True, timeout=90)
            except (OSError, subprocess.SubprocessError):
                continue
            if dst.is_file() and png_size(dst) == (w, h):
                shutil.copyfile(dst, out)
                return tool
    return None


def write_banners(v: dict, png: bool) -> tuple[str, str]:
    return banner_set(v["repo"] / "assets", v["name"], v["title"], v["tagline"], v["install_cmd"], f'{v["owner"]}/{v["name"]}', png)


def banner_set(assets: pathlib.Path, name: str, title: str, tagline: str, cmd: str, slug: str, png: bool,
               wordmark: str = "Bhawesh Tibrewal's AI Crew") -> tuple[str, str]:
    assets.mkdir(parents=True, exist_ok=True)
    v = {"name": name}
    used, ext = "none", "svg"
    jobs = (("social-preview", "social", "dark", 1), ("banner-dark", "banner", "dark", 2), ("banner-light", "banner", "light", 2))
    ok = 0
    for stem, kind, theme, scale in jobs:
        args = (kind, theme, title, tagline, cmd, slug)
        (assets / f"{stem}.svg").write_text(banner_svg(*args, wordmark=wordmark), encoding="utf-8")
        if png:
            w, h = (1280, 640) if kind == "social" else (1280 * scale, 320 * scale)
            tool = render_png(banner_svg(*args, scale=scale if kind == "banner" else 1, wordmark=wordmark), assets / f"{stem}.png", w, h)
            if tool:
                used, ok = tool, ok + 1
    if ok == len(jobs):
        ext = "png"
    elif png:
        warn(f'{v["name"]}: no SVG renderer gave all PNG files; the README points at the SVG banners and the social preview still needs a PNG')
    return ext, used


# ---------- text blocks ----------

def fill(text: str, values: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        if m.group(1) not in values:
            raise KeyError(f"template token {m.group(0)} has no value")
        return values[m.group(1)]
    return re.sub(r"\n{3,}", "\n\n", TOKEN_RE.sub(sub, text))


def text_blocks(v: dict, banner_ext: str) -> dict[str, str]:
    name, title, entry = v["name"], v["title"], v["entry"]
    owner = v["owner"]
    blob = f"https://github.com/{owner}/{name}/blob/main"
    kw = v["keywords"]
    h1 = text_blocks_min(v)["h1"]
    job = f" (job title: {entry['job_title']})" if entry.get("job_title") else ""
    if v.get("crew", True):
        definition = f"{new_lead(title, job)} {as_sentence(v['short'])} {PLATFORM_LINE}"
    else:
        definition = f"{old_lead(title, job)} {as_sentence(v['short'])}"
    ver = v["version"].replace("-", "--")
    has_log = (v["repo"] / "CHANGELOG.md").is_file()
    changelog = "CHANGELOG.md" if has_log else "#changelog"
    badges = " ".join([
        f"[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-30363d)](LICENSE)",
        f"[![Version {v['version']}](https://img.shields.io/badge/version-{ver}-30363d)]({changelog})",
        f"[![Agent Skills format](https://img.shields.io/badge/format-Agent%20Skills-30363d)](skills/{name}/SKILL.md)",
        f"[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-30363d)](.claude-plugin/plugin.json)",
        f"[![Checks](https://github.com/{owner}/{name}/actions/workflows/check.yml/badge.svg)](https://github.com/{owner}/{name}/actions/workflows/check.yml)",
    ])
    old = v["old"]
    what = old.get("What it does") or "TODO: the steps the skill walks through and the files it writes."
    prompts = old.get("Example prompts") or "```text\nTODO: a realistic first prompt.\n```"
    rows = [(f"skills/{name}/SKILL.md", "the workflow (Agent Skills format)"), ("AGENTS.md", "the same workflow for other agents"),
            ("tools/check_repo.py", "lint: leaks, ids, contact details, house style"), (".claude-plugin/plugin.json", "plugin manifest"),
            (".claude-plugin/marketplace.json", "single-plugin marketplace"), (".github/workflows/check.yml", "CI: lint, skill format check, gitleaks"),
            ("CHANGELOG.md", "release notes")]
    layout = old.get("Repo layout") or "```text\n" + "\n".join(f"{p:<34}{d}" for p, d in rows) + "\n```"
    extra = [("assets/", "banner and social preview images"), ("llms.txt", "a short map of this repo for coding agents"),
             ("CITATION.cff", "how to cite this repo"), (".github/repo-meta.json", "GitHub description and topics")]
    add = [f"{p:<34}{d}" for p, d in extra if p not in layout]
    if add and layout.rstrip().endswith("```"):
        layout = layout.rstrip()[:-3].rstrip("\n") + "\n" + "\n".join(add) + "\n```"

    when = bullets(v["skill_sec"].get("When to use", ""))
    when_section = ("## When to use it\n\nThe skill loads when a request looks like one of these:\n\n"
                    + "\n".join(f"- {b}" for b in when[:8])) if when else ""
    rules = bullets(v["skill_sec"].get("Ground rules", ""))
    rules_section = ("## Rules it follows\n\nFrom `SKILL.md`, word for word:\n\n" + "\n".join(f"- {b}" for b in rules[:6])) if rules else ""
    n_refs = len(v["refs"])
    how = [f"1. The skill is one folder: `skills/{name}/SKILL.md`" + (f" plus {n_refs} reference file{'s' if n_refs != 1 else ''} that load only when a step needs them." if n_refs else "."),
           "2. The agent loads it when a request matches the skill's description, or when it is asked for by name.",
           "3. It follows the written workflow step by step and asks only for what is missing."]
    if not v["has_code"]:
        how.append("4. The skill is plain Markdown: no binary, no background process and no account.")
    rows = entry.get("compare") or []
    compare = ""
    if rows:
        compare = (f"## {title} compared with doing it by hand\n\n| Job | By hand | With {title} |\n|---|---|---|\n"
                   + "\n".join(f"| {a} | {b} | {c} |" for a, b, c in rows))
    not_for = entry.get("not_for") or []
    not_section = (f"## What {title} does not do\n\n" + "\n".join(f"- {x}" for x in not_for)) if not_for else ""
    faq = [
        (f"What is {title}?", f"{title} is a free, open-source AI agent skill published as part of Bhawesh Tibrewal's AI Crew. {as_sentence(v['short'])}"),
        (f"How is {title} installed?", f"Run `{v['install_cmd']}`. The other routes are under [Install](#install): the Claude Code plugin marketplace, a manual copy or `AGENTS.md`."),
    ]
    if v.get("crew", True):
        faq += seo_faq(v)
    else:
        faq.append((f"Does {title} work outside Claude Code?", "The repo ships an `AGENTS.md` file with the same workflow as plain instructions. Any coding agent that reads `AGENTS.md`, or accepts pasted instructions, can follow it. The skill format itself is validated in this repo's CI."))
    faq.append((f"Is {title} free?", "Yes. It is licensed under Apache-2.0, so it can be used, changed and shared, in commercial work too."))
    faq += [(x["q"], x["a"]) for x in entry.get("faq") or []]
    faq_md = "\n\n".join(f"### {q}\n\n{a}" for q, a in faq)
    ref_links = "\n".join(f"- [{r}]({blob}/skills/{name}/references/{r}): reference the skill loads on demand" for r in v["refs"])
    return {
        "name": name, "owner": owner, "title": title, "description": v["description"],
        "maker": MAKER["name"], "maker_given": MAKER["given"], "maker_family": MAKER["family"],
        "tests_line": "python3 tests/run_all.py   # the tests: standard library only, no network\n" if (v["repo"] / "tests" / "run_all.py").is_file() else "", "year": v["released"][:4], "version": v["version"],
        "h1": h1, "definition": definition, "badges": badges, "banner_ext": banner_ext,
        "banner_alt": f"{title}: {v['tagline']}. An open-source AI agent skill.",
        "install_cmd": v["install_cmd"], "what_it_does": what, "example_prompts": prompts, "repo_layout": layout,
        "when_to_use_section": when_section, "rules_section": rules_section, "how_it_works": "\n".join(how),
        "compare_section": compare, "not_for_section": not_section, "faq": faq_md,
        "seo_description": v["seo_description"], "blob": blob, "reference_links": ref_links,
        "changelog_link": f"- [CHANGELOG]({blob}/CHANGELOG.md): release notes" if has_log else "",
        "title_q": json.dumps(title, ensure_ascii=False), "abstract_q": json.dumps(v["seo_description"], ensure_ascii=False),
        "version_q": json.dumps(v["version"]), "date": v["released"],
        "keywords_yaml": "\n".join("  - " + json.dumps(k, ensure_ascii=False)
                                   for k in (citation_keywords(kw) if v.get("crew", True) else kw)),
        "use_it_with": use_it_with(v) if v.get("crew", True) else "",
        "use_it_with_llms": use_it_with_llms(v) if v.get("crew", True) else "",
        "quick_install_note": QUICK_NEW if v.get("crew", True) else QUICK_OLD,
        "install_other": INSTALL5_NEW.format(name=name) if v.get("crew", True) else INSTALL5_OLD,
    }


def self_check(name: str, label: str, text: str) -> None:
    if EM_DASH in text:
        warn(f"{name}: {label} has an em dash")
    if TOKEN_RE.search(text):
        warn(f"{name}: {label} has an unfilled token")


def gh_line(repo: pathlib.Path) -> str:
    meta = json.loads((repo / ".github" / "repo-meta.json").read_text(encoding="utf-8"))
    plugin = json.loads((repo / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    name = plugin.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) or len(name) > 64:
        raise ValueError(f"bad plugin name in {repo.name}")
    m = re.fullmatch(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/" + re.escape(name), str(plugin.get("homepage", "")))
    owner = m.group(1) if m else DEFAULT_OWNER
    return " ".join(["gh", "repo", "edit", shlex.quote(f"{owner}/{name}"), "--description", shlex.quote(meta["description"]),
                     "--homepage", shlex.quote(meta["homepage"]), "--add-topic", shlex.quote(",".join(meta["topics"]))])


# ---------- SEO-only mode: change the search blocks in place, keep every other line ----------

def _h2_spans(lines: list[str]) -> list[tuple[str, int, int]]:
    """(heading text, start line, end line) for each H2 outside code fences; end is the next H2 or the end."""
    heads, fenced = [], False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            heads.append((line[3:].strip(), i))
    return [(h, s, heads[k + 1][1] if k + 1 < len(heads) else len(lines)) for k, (h, s) in enumerate(heads)]


def _span(lines: list[str], heading: str) -> tuple[int, int] | None:
    for h, s, e in _h2_spans(lines):
        if h == heading:
            return s, e
    return None


def _block(text: str) -> list[str]:
    return text.split("\n") + [""]


def seo_readme(text: str, v: dict) -> tuple[str, list[str]]:
    """H1, definition, "Use it with", the quick-install note, Install step 5 and the platform FAQ entries.
    Everything else stays byte for byte. Returns the new text and notes on blocks left alone."""
    notes: list[str] = []
    title = v["title"]
    entry = v["entry"]
    job = f" (job title: {entry['job_title']})" if entry.get("job_title") else ""
    t = text_blocks_min(v)
    # 1. quick-install note and Install step 5 (only the exact template text, or our own earlier output). A lone
    # first line of the old note (some repos dropped the second line) becomes the platform line.
    if QUICK_OLD in text:
        text = text.replace(QUICK_OLD, QUICK_NEW, 1)
    elif QUICK_OLD_LINE1 + "\n" in text and PLATFORM_LINE not in text:
        text = text.replace(QUICK_OLD_LINE1 + "\n", PLATFORM_LINE + "\n", 1)
    elif QUICK_NEW not in text and PLATFORM_LINE not in text:
        notes.append("quick-install note is hand-written: kept")
    i5_new = INSTALL5_NEW.format(name=v["name"])
    if INSTALL5_OLD in text:
        text = text.replace(INSTALL5_OLD, i5_new, 1)
    elif i5_new not in text:
        notes.append("Install step 5 is hand-written: kept")
    lines = text.split("\n")
    # 2. H1 (first one outside a fence)
    fenced, h1_at = False, None
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("# "):
            h1_at = i
            break
    if h1_at is None:
        notes.append("no H1: H1 and definition left alone")
    else:
        if lines[h1_at][2:].startswith(title):
            lines[h1_at] = "# " + t["h1"]
        else:
            notes.append("H1 does not start with the title: kept")
        # 2. definition: the first paragraph after the H1
        i = h1_at + 1
        while i < len(lines) and not lines[i].strip():
            i += 1
        j = i
        while j < len(lines) and lines[j].strip():
            j += 1
        para = " ".join(x.strip() for x in lines[i:j])
        old, new = old_lead(title, job), new_lead(title, job)
        tail = None
        if para.startswith(old):
            tail = para[len(old):].strip()
        elif para.startswith(new):
            tail = para[len(new):].strip()
            if tail.endswith(PLATFORM_LINE):
                tail = tail[: -len(PLATFORM_LINE)].strip()
        if tail is None:
            if PLATFORM_LINE in text:
                notes.append("definition is hand-written: kept (platform line already present)")
            else:
                notes.append("definition is hand-written: kept, platform line added under it")
                lines[j:j] = ["", PLATFORM_LINE]
        else:
            lines[i:j] = [" ".join(x for x in (new, tail, PLATFORM_LINE) if x)]
    # 4. a FAQ section when there is none (before Install, else Licence, else at the end)
    if not _span(lines, "FAQ"):
        at = next((sp[0] for sp in (_span(lines, h) for h in ("Install", "Licence")) if sp), len(lines))
        lines[at:at] = ["## FAQ", ""]
        notes.append("no FAQ section: one was added for the platform questions")
    # 5. "Use it with": replace it, or add it just before the FAQ (depth after what the skill does)
    block = _block(use_it_with(v))
    span = _span(lines, USE_HEAD[3:])
    if span:
        lines[span[0]:span[1]] = block
    else:
        at = _span(lines, "FAQ")[0]
        lines[at:at] = block
    # 6. FAQ: platform entries replaced by exact question, added after "What is", the old outside-Claude-Code one removed
    span = _span(lines, "FAQ")
    if span:
        s, e = span
        body = lines[s + 1:e]
        pre, entries, cur = [], [], None
        fenced = False
        for line in body:
            if line.lstrip().startswith("```"):
                fenced = not fenced
            if not fenced and line.startswith("### "):
                cur = [line]
                entries.append(cur)
            elif cur is None:
                pre.append(line)
            else:
                cur.append(line)
        managed = dict(seo_faq(v))
        drop = {f"Does {title} work outside Claude Code?"}
        out, done = [], set()
        for ent in entries:
            q = ent[0][4:].strip()
            if q in drop:
                continue
            if q in managed:
                trailing = len(ent) - len("\n".join(ent).rstrip("\n").split("\n"))
                out.append(["### " + q, "", managed[q]] + [""] * max(trailing, 1))
                done.add(q)
            else:
                out.append(ent)
        missing = [q for q in managed if q not in done]
        if missing:
            new_ents = [["### " + q, "", managed[q], ""] for q in missing]
            at = next((k + 1 for k, ent in enumerate(out) if ent[0][4:].strip() == f"What is {title}?"), 0)
            if at and out[at - 1][-1].strip():
                out[at - 1] = out[at - 1] + [""]
            out[at:at] = new_ents
        lines[s + 1:e] = pre + [x for ent in out for x in ent]
    return "\n".join(lines), notes


def text_blocks_min(v: dict) -> dict[str, str]:
    """The H1 rule from text_blocks, without the rest (no maker or banner needed)."""
    title, kw = v["title"], v["keywords"]
    authored = "keywords" not in v["derived"]
    role = re.sub(r"\s+agent$", "", title, flags=re.I).lower()
    if authored and kw[0].lower() not in title.lower() and role not in kw[0].lower():
        h1 = f"{title}: {kw[0]}"
    elif v.get("crew", True):
        # The primary keyword only repeats the title: name the search phrase people type instead.
        h1 = f"{title}: AI agent skill for Claude, ChatGPT and Gemini"
        if len(h1) > 70:
            h1 = f"{title}: AI agent skill"
    else:
        h1 = f"{title}: open-source AI agent skill"
    return {"h1": h1 if len(h1) <= 70 else title}


def seo_llms(text: str, v: dict) -> str:
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("> "):
            lines[i] = "> " + v["seo_description"]
            break
    block = _block(use_it_with_llms(v))
    span = _span(lines, USE_HEAD[3:])
    if span:
        lines[span[0]:span[1]] = block
    else:
        docs = _span(lines, "Docs")
        at = docs[0] if docs else len(lines)
        if not docs and lines and lines[-1].strip():
            block = [""] + block
        lines[at:at] = block
    return "\n".join(lines)


def seo_citation(text: str, v: dict) -> str:
    kws = "keywords:\n" + "\n".join("  - " + json.dumps(k, ensure_ascii=False) for k in citation_keywords(v["keywords"])) + "\n"
    m = re.search(r"^keywords:\n(?:[ \t]+-.*\n?)*", text, re.M)
    if m:
        return text[: m.start()] + kws + text[m.end():]
    return text.rstrip("\n") + "\n" + kws


def seo_meta(text: str | None, v: dict) -> str:
    meta = json.loads(text) if text else json.loads((TEMPLATE / ".github" / "repo-meta.json").read_text(encoding="utf-8"))
    meta["description"] = v["seo_description"]
    meta["topics"] = v["topics"]
    meta.setdefault("homepage", v["entry"].get("homepage") or HUB_URL)
    return json.dumps(meta, indent=2, ensure_ascii=False) + "\n"


def apply_seo_only(repo: pathlib.Path, catalog: dict[str, dict], date: str | None, dry: bool) -> dict:
    """The SEO blocks only. Hand-written README sections, AGENTS.md, banners and every other file are not touched."""
    v = gather(repo, catalog, date)
    report = {"name": v["name"], "derived": v["derived"], "renderer": "skipped", "written": [], "notes": [], "diff": ""}
    if not v["entry"]:
        report["notes"].append("not in the catalogue: register it in catalog/skills.json first (the marketplace route "
                               "and the keywords come from there), then run again")
        return report
    if not v["crew"]:
        report["notes"].append(f"type {v['entry'].get('type')}: platform blocks skipped (this repo is not a plain crew skill)")
        return report
    jobs = []
    readme = repo / "README.md"
    if readme.is_file():
        new, notes = seo_readme(readme.read_text(encoding="utf-8"), v)
        report["notes"] += notes
        jobs.append(("README.md", new))
    llms = repo / "llms.txt"
    if llms.is_file():
        jobs.append(("llms.txt", seo_llms(llms.read_text(encoding="utf-8"), v)))
    cff = repo / "CITATION.cff"
    if cff.is_file():
        jobs.append(("CITATION.cff", seo_citation(cff.read_text(encoding="utf-8"), v)))
    meta = repo / ".github" / "repo-meta.json"
    jobs.append((".github/repo-meta.json", seo_meta(meta.read_text(encoding="utf-8") if meta.is_file() else None, v)))
    import difflib
    for rel, text in jobs:
        out = repo / rel
        before = out.read_text(encoding="utf-8") if out.is_file() else ""
        if before == text:
            continue
        self_check(v["name"], rel, text)
        if text.count("<!--") > before.count("<!--"):
            raise ValueError(f"{rel}: the SEO mode must never add an HTML comment")
        if dry:
            report["diff"] += "".join(difflib.unified_diff(before.splitlines(True), text.splitlines(True),
                                                           f"a/{v['name']}/{rel}", f"b/{v['name']}/{rel}"))
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
        report["written"].append(rel)
    return report


def apply(repo: pathlib.Path, catalog: dict[str, dict], only: set[str], png: bool, date: str | None, dry: bool) -> dict:
    v = gather(repo, catalog, date)
    report = {"name": v["name"], "derived": v["derived"], "renderer": "skipped", "written": []}
    if dry:
        return report
    ext = "png" if (repo / "assets" / "banner-dark.png").is_file() else "svg"
    if "banner" in only:
        ext, report["renderer"] = write_banners(v, png)
        report["written"].append("assets/")
    t = text_blocks(v, ext)
    jobs = []
    if "readme" in only:
        jobs.append(("README.md", fill((TEMPLATE / "README.md").read_text(encoding="utf-8"), t)))
    if "llms" in only:
        jobs.append(("llms.txt", fill((TEMPLATE / "llms.txt").read_text(encoding="utf-8"), t)))
    if "citation" in only:
        jobs.append(("CITATION.cff", fill((TEMPLATE / "CITATION.cff").read_text(encoding="utf-8"), t)))
    if "meta" in only:
        meta = json.loads((TEMPLATE / ".github" / "repo-meta.json").read_text(encoding="utf-8"))
        meta.update({"description": v["seo_description"], "topics": v["topics"]})
        meta["homepage"] = v["entry"].get("homepage") or HUB_URL
        jobs.append((".github/repo-meta.json", json.dumps(meta, indent=2, ensure_ascii=False) + "\n"))
    if "agents" in only and (repo / "AGENTS.md").is_file():
        agents = (repo / "AGENTS.md").read_text(encoding="utf-8")
        if "Made by " not in "\n".join(agents.splitlines()[:12]):
            lines = agents.splitlines()
            ident = f'{v["title"]} is an open-source AI agent skill. Made by {MAKER["name"]}. Source: https://github.com/{v["owner"]}/{v["name"]}. Apache-2.0. See NOTICE.'
            at = 1 if lines and lines[0].startswith("# ") else 0
            lines[at:at] = ["", ident]
            jobs.append(("AGENTS.md", "\n".join(lines) + "\n"))
    for rel, text in jobs:
        self_check(v["name"], rel, text)
        out = repo / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        report["written"].append(rel)
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repos", nargs="*")
    ap.add_argument("--all", metavar="WORKERS_DIR")
    ap.add_argument("--catalog", action="append", default=[])
    ap.add_argument("--only", default=",".join(PARTS))
    ap.add_argument("--date")
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seo-only", action="store_true",
                    help="update only the search blocks (repo-meta.json, README H1, definition, Use it with, platform FAQ, "
                         "llms.txt summary and Use it with, CITATION keywords); with --dry-run print the diff instead")
    ap.add_argument("--print-gh", metavar="REPO")
    ap.add_argument("--banner-only", metavar="ASSETS_DIR", help="write only the three images, from --title --tagline --cmd --slug")
    ap.add_argument("--title")
    ap.add_argument("--tagline")
    ap.add_argument("--cmd")
    ap.add_argument("--slug")
    ap.add_argument("--wordmark", default="Bhawesh Tibrewal's AI Crew")
    args = ap.parse_args()
    if args.banner_only:
        if not (args.title and args.tagline and args.cmd and args.slug):
            sys.exit("apply_seo: --banner-only needs --title, --tagline, --cmd and --slug")
        ext, tool = banner_set(pathlib.Path(args.banner_only).expanduser().resolve(), args.slug, args.title, args.tagline,
                               args.cmd, args.slug, not args.no_png, args.wordmark)
        print(f"{args.slug}: banners written as {ext}, renderer {tool}")
        return 0
    if args.print_gh:
        print(gh_line(pathlib.Path(args.print_gh).expanduser().resolve()))
        return 0
    only = {p.strip() for p in args.only.split(",") if p.strip()}
    if not only <= set(PARTS):
        sys.exit("apply_seo: --only takes " + ", ".join(PARTS))
    if args.date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
        sys.exit("apply_seo: --date must be YYYY-MM-DD")
    repos = [pathlib.Path(r).expanduser().resolve() for r in args.repos]
    if args.all:
        root = pathlib.Path(args.all).expanduser().resolve()
        repos += sorted(p for p in root.iterdir() if (p / ".claude-plugin" / "plugin.json").is_file())
    if not repos:
        sys.exit("apply_seo: give at least one REPO or --all WORKERS_DIR")
    catalog = load_catalog(args.catalog or [str(HUB / "catalog" / "skills.json")])
    if not MAKER:
        sys.exit("apply_seo: the catalogue needs a maker object with a full name (first and last)")
    failed, derived = 0, []
    for repo in repos:
        try:
            if args.seo_only:
                r = apply_seo_only(repo, catalog, args.date, args.dry_run)
            else:
                r = apply(repo, catalog, only, not args.no_png, args.date, args.dry_run)
        except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
            warn(f"{repo.name}: FAILED: {exc}")
            failed += 1
            continue
        if r["derived"]:
            derived.append(f'{r["name"]} ({", ".join(r["derived"])})')
        if args.seo_only:
            verb = "would change" if args.dry_run else "changed"
            print(f'{r["name"]}: {verb} {", ".join(r["written"]) or "nothing"}')
            for note in r["notes"]:
                print(f'  note: {note}')
            if r["diff"]:
                sys.stdout.write(r["diff"])
        else:
            print(f'{r["name"]}: wrote {len(r["written"])} parts, renderer {r["renderer"]}')
    if derived:
        print("DERIVED (write real values in the catalogue, then run again):")
        for d in derived:
            print("  " + d)
    print(f"apply_seo: {len(repos) - failed} of {len(repos)} repos done. Next: run tools/check_repo.py in each repo, then commit.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
