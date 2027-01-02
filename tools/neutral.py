#!/usr/bin/env python3
"""Tool-neutral public text: a crew repo's faces name no AI product, model or vendor (his rule, 1 Jan 2027 23:21).

    python3 -I tools/neutral.py check FILE_OR_REPO ...      # print every name left, exit 1 when any
    python3 -I tools/neutral.py fix REPO [--dry-run]        # rewrite README.md, llms.txt, AGENTS.md, CITATION.cff, repo-meta

repo_face.py build runs readme()/text() on every face file, so a build can never bring a name back. The words used
instead: "any AI assistant or agent". A fixed file-format path (.claude-plugin/, CLAUDE.md and the like) stays where the
format needs it and is not counted. Standard library only.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

NAMES = (r"Claude|ChatGPT|GPT|Gemini|Grok|Codex|Cursor|Copilot|OpenCode|OpenClaw|Open Claw|OpenAI|Anthropic|Google AI|Windsurf|"
         r"Devin|Perplexity|DeepSeek|Mistral|Llama|Cline|Aider|Kiro|Sonnet|Haiku|Bard|Qwen|Kimi|Antigravity")
# Whole words, as written. A distinctive name also counts in lower case (claude, chatgpt); a common word (cursor, goose,
# llama, haiku) counts only with its capital, so "cursor pagination" is not a name.
LOWER = r"claude|chatgpt|gemini|codex|copilot|opencode|openclaw|openai|anthropic|windsurf|perplexity|deepseek|antigravity"
NAME = re.compile(rf"(?<![A-Za-z0-9])({NAMES}|{LOWER}|CLAUDE|GEMINI|CHATGPT)(?![A-Za-z])")
PATHS = re.compile(r"\.claude-plugin|\.claude/|\.codex/|\.cursor/|\.gemini/|CLAUDE\.md|GEMINI\.md|AGENTS\.md")
FACES = ("README.md", "llms.txt", "AGENTS.md", "CITATION.cff", ".github/repo-meta.json", ".claude-plugin/plugin.json",
         ".claude-plugin/marketplace.json")
ANY = "any AI assistant or agent"
# topics that name a tool, and what stands in their place (GitHub allows 20 topics)
NAMED_TOPIC = re.compile(r"(^|-)(claude|chatgpt|gpt|gemini|grok|codex|cursor|copilot|opencode|openclaw|openai|anthropic|windsurf|devin|perplexity)(-|$)")
NEW_TOPICS = ["ai-assistant", "agent-skill", "skill-md", "ai-coding-agent"]


def names(text: str) -> list[str]:
    """Every name on the public text, fixed format paths left out."""
    return [m[1] for line in text.splitlines() for m in NAME.finditer(PATHS.sub("", line))]


def _section(text: str, head: str, body: str) -> str:
    """Replace the body under `head` (a whole heading line) up to the next heading of the same or a higher level,
    a closing </details> or the end."""
    level = head.split(" ")[0]
    stop = "|".join("#" * i + " " for i in range(1, len(level) + 1))
    return re.sub(rf"^{re.escape(head)}\n.*?(?=^(?:{stop})|^</details>|\Z)", lambda _: head + "\n\n" + body.strip("\n") + "\n\n",
                  text, count=1, flags=re.M | re.S)


_CATALOG = json.loads((pathlib.Path(__file__).resolve().parents[1] / "catalog/skills.json").read_text(encoding="utf-8"))
HUB, MARKET = _CATALOG["hub"], _CATALOG["marketplace"]  # owner read from the catalogue, never typed here (names gate)


def use_it_with(name: str, title: str, owner: str = HUB.split("/")[0], market: str = MARKET,
                hub: str = HUB) -> str:
    folder = f"skills/{name}/"
    return "\n".join([
        f"{title} is one folder in the open Agent Skills format (`{folder}SKILL.md`), so {ANY} that loads that format "
        "can use it as a skill. This repo's CI checks the format with the Agent Skills validator.",
        "",
        "| Where you work | How to add it |",
        "| --- | --- |",
        f"| A coding agent that loads skills | Copy `{folder}` into `.agents/skills/` in the project or `~/.agents/skills/` for every project, or into the skills folder your agent's docs name |",
        f"| An assistant with a plugin marketplace | `/plugin marketplace add {hub}` then `/plugin install {name}@{market}` |",
        f"| A chat assistant that takes skill uploads | Upload the folder, a `.zip` of it (ready on the [latest release](https://github.com/{owner}/{name}/releases/latest)) or `SKILL.md` as a skill, with code execution on where it asks |",
        "| A chat assistant without skills | Add `SKILL.md` to a project and ask it to follow the file |",
        f"| Any assistant that speaks MCP | Add `npx -y {owner}-crew --only {name}` as an MCP server |",
        "| A local agent on a local model | Copy the folder into the agent's skills folder, the same way as a coding agent |",
        "| Any other agent | Point it at `AGENTS.md`, or paste `SKILL.md` into its instructions |",
        "",
        "One copy into the shared `.agents/skills/` folder serves every agent that reads it:",
        "",
        "```bash",
        f"git clone https://github.com/{owner}/{name}",
        f"mkdir -p ~/.agents/skills && cp -R {name}/{folder.rstrip('/')} ~/.agents/skills/",
        "```",
        "",
        "Helper scripts run only where the agent can run code. Some hosted assistants give them no internet access.",
    ])


FAQ_DROP = [r"Is [^\n]+ a Claude skill\?", r"Does [^\n]+ work with ChatGPT and Gemini\?", r"Does [^\n]+ work with Codex, Cursor[^\n]*\?",
            r"Does [^\n]+ work outside Claude Code\?"]  # one line each: a question never runs past its own heading


def faq_any(title: str) -> tuple[str, str]:
    """The one FAQ entry that stands for the old per-tool questions (apply_seo writes it too)."""
    return (f"Does {title} work with my AI assistant?",
            f"Yes. {title} is a skill in the open Agent Skills format, so {ANY} that loads `SKILL.md` folders can use it: "
            "coding agents, chat assistants that take skill uploads and local agents. One that does not load skills can follow "
            "`AGENTS.md`. Every route is under [Use it with](#use-it-with).")


def faq_local(title: str) -> tuple[str, str]:
    return (f"Can {title} run with a local model?",
            "Yes, through any local agent that loads skills. Copy the folder into `~/.agents/skills/` (or the folder "
            "that agent's docs name), then start the agent on a local model.")


def faq(text: str, title: str) -> str:
    def entry(q: str) -> re.Pattern:
        return re.compile(rf"^### {q}\n.*?(?=^#{{1,3}} |^</details>|\Z)", re.M | re.S)
    first = not re.search(r"^### Does [^\n]+ work with my AI assistant\?$", text, re.M)  # a second pass adds no second one

    def repl(_m):
        nonlocal first
        if not first:
            return ""
        first = False
        q, a = faq_any(title)
        return f"### {q}\n\n{a}\n\n"
    for q in FAQ_DROP:
        text = entry(q).sub(repl, text)
    text = re.sub(r"^(### Can [^\n]+ run with a local model\?)\n.*?(?=^#{1,3} |^</details>|\Z)",
                  lambda m: m[1] + "\n\n" + faq_local(title)[1] + "\n\n", text, count=1, flags=re.M | re.S)
    return text


# (pattern, replacement), applied in order to every face file. Each one is a sentence the generators wrote.
LINES = [
    (r"(an )?AI agent skill for Claude, ChatGPT and Gemini\. Works in Claude Code, Codex, Cursor and GitHub Copilot too\.",
     lambda m: (m[1] or "") + f"AI agent skill for {ANY}."),
    (r"(an )?AI agent skill for Claude, ChatGPT, Gemini, Codex, Cursor and GitHub Copilot", lambda m: (m[1] or "") + f"AI agent skill for {ANY}"),
    (r": AI agent skill for Claude, ChatGPT and Gemini", ": AI agent skill for any AI assistant"),
    (r"AI agent skill for Claude, ChatGPT and Gemini", f"AI agent skill for {ANY}"),
    (r"Use it with Claude, ChatGPT, Gemini, Codex, Cursor, GitHub Copilot and local agents", f"Use it with {ANY}"),
    (r"It works in any agent that loads the open Agent Skills format: Claude Code and the Claude apps, ChatGPT, Gemini, Codex, "
     r"Cursor, GitHub Copilot and local agents", f"It works in {ANY} that loads the open Agent Skills format, local agents included"),
    (r"for Claude Code and any coding agent that reads `AGENTS\.md`", f"for {ANY}, including any coding agent that reads `AGENTS.md`"),
    (r"It works as a Claude skill and a Claude Code plugin\. The routes for ChatGPT, Gemini, Codex, Cursor, GitHub Copilot\s+and local "
     r"agents are under \[Use it with\]\(#use-it-with\)\.", f"It works in {ANY} that loads the open Agent Skills format. The routes are "
     "under [Use it with](#use-it-with)."),
    (r"It works as a Claude Code skill and plugin, and as plain instructions for other coding agents \(see `AGENTS\.md`\)\.",
     (f"It works as a skill in {ANY} that loads the Agent Skills format, and as plain instructions for any other agent (see `AGENTS.md`).")),
    (r"into any MCP client \(Claude Code, Claude Desktop, Cursor, Codex,\s+Gemini CLI and more\)", f"into {ANY} that speaks MCP"),
    (r"claude mcp add [\w.-]+ -- (npx -y [\w.-]+(?: --only [\w.-]+)?)", r"\1"),
    (r"Setup lines for other clients are in the", "Add the line as an MCP server in your assistant's settings. Setup lines for each kind of client are in the"),
    (r"the Claude Code plugin marketplace, a manual copy or `AGENTS\.md`", "a plugin marketplace, a manual copy or `AGENTS.md`"),
    (r"### 5\. Codex, (Gemini CLI, )?Cursor(, Copilot)? and other agents", "### 5. Any other AI assistant or agent"),
    (r"The route for each\ntool is under \[Use it with\]\(#use-it-with\)", "The routes are\nunder [Use it with](#use-it-with)"),
    (r"The route for each tool is under", "The routes are under"),
    (r"cp -R ([\w./-]+) ~/\.claude/skills/", r"cp -R \1 ~/.agents/skills/"),
    (r"For one project only, copy into `<project>/\.claude/skills/` instead\.",
     "For one project only, copy into `<project>/.agents/skills/` instead. An agent that reads skills from another folder names it in its docs."),
    (r"The Claude Code plugin route, the manual copy and", "The plugin marketplace route, the manual copy and"),
    (r"\. In Claude Code:\n", ". In an assistant with a plugin marketplace:\n"),
    (r"\[!\[Claude Code plugin\]\(https://img\.shields\.io/badge/Claude%20Code-plugin-30363d\)\]", "[![plugin](https://img.shields.io/badge/agent-plugin-30363d)]"),
    # llms.txt
    (r"- Claude Code, the Claude apps and the Claude API: load (`[^`]+`) \(Agent Skills format\)", rf"- {ANY[0].upper() + ANY[1:]} that loads the Agent Skills format: load \1"),
    (r"- ChatGPT \(Business, Enterprise, Healthcare and Edu\) and the Gemini app: upload the skill folder as a skill",
     "- A chat assistant that takes skill uploads: upload the skill folder as a skill"),
    (r"- Codex, Antigravity, Gemini CLI, Cursor \(now Grok Build\), GitHub Copilot, Devin Desktop, OpenCode and goose: copy the folder into",
     "- A coding agent or a local agent: copy the folder into"),
    (r"- Claude Code: `/plugin marketplace add", "- A plugin marketplace: `/plugin marketplace add"),
    # AGENTS.md
    (r"to agents that do not read Claude Code skills \(Codex, Cursor,\s+Gemini, Aider and others\)\.", "to agents that do not load Agent Skills folders."),
    (r"`claude mcp add crew -- npx -y ([\w.-]+)`", r"add `npx -y \1` as an MCP server in the user's AI assistant"),
    # CITATION.cff abstract
    (r"for Claude Code and any agent that reads AGENTS\.md\.", f"for {ANY}, including any that reads AGENTS.md."),
    (r"Works in Claude Code and any agent that reads AGENTS\.md\.", f"Works in {ANY} that loads Agent Skills or reads AGENTS.md."),
]


# One repo's own prose that names a tool as the host (his rule) or as a single tested format (his 02:19 pick: that fact lives
# in the one "## Requirements" line from the catalogue "requires" field). Literal program input and output (`--uses gemini`,
# a captured `[Claude]` line, the key types a scanner finds) stays as it is: relabelling it would make the README false.
# Words are matched across a line break. (old, new), applied in order after LINES.
REQ = "one coding agent's session logs (see Requirements)"
PRICES = "one model maker's list prices"
REPO_LINES = {
    "frontier-mode": [("One skill and ten hooks for Claude Code.", "One skill and ten hooks for a coding agent that runs plugin hooks (see Requirements)."),
                      ("who run long Claude Code sessions with helper agents", "who run long coding agent sessions with helper agents"),
                      ("into any MCP client (Claude Code, Claude Desktop, Cursor, Codex and more) with the", "into any MCP client with the"),
                      ("so in Claude Code add them with:", "so in an agent that runs plugin hooks (see Requirements) add them with:"),
                      ("`env` block of your Claude Code `settings.json`", "`env` block of your agent's `settings.json`"),
                      ("| Hook | Claude Code event |", "| Hook | Agent event |"),
                      ("compared with an unmanaged Claude Code session", "compared with an unmanaged coding agent session"),
                      ("a free, open-source plugin for Claude Code published", "a free, open-source agent plugin published"),
                      ("How do I stop Claude Code ending a turn", "How do I stop a coding agent ending a turn"),
                      ("handle context compaction in Claude Code?", "handle context compaction?"),
                      ("How many subagents should a Claude Code task use?", "How many subagents should a coding agent task use?"),
                      ("### Claude Code plugin marketplace", "### Plugin marketplace"),
                      ("### Other agents (Codex, Cursor and more)", "### Other agents"),
                      ("write your real Claude Code files.", "write your real agent files."),
                      ("never end a turn idle. For Claude Code. Apache-2.0.", "never end a turn idle. Apache-2.0."),
                      ("It is a Claude Code plugin: one skill", "It is an agent plugin: one skill"),
                      ("which hook runs on which Claude Code event", "which hook runs on which agent event"),
                      ("agents that read `AGENTS.md` (Codex, Cursor and others).", "agents that read `AGENTS.md`."),
                      ("Claude Code users get the same method as a skill plus hooks.", "An agent that runs plugin hooks gets the same method as a skill plus hooks.")],
    "launch-video-agent": [("It works as a Claude Code skill and subagent, and as plain instructions for other coding agents",
                            (f"It works as a skill and subagent in {ANY} that loads them, and as plain instructions for any other agent")),
                           ("It runs inside a coding agent such as Claude Code and", "It runs inside any coding agent and"),
                           ("### 1. Claude Code plugin marketplace", "### 1. A plugin marketplace"),
                           ("### 4. Codex, Cursor and other agents", "### 4. Any other AI assistant or agent"),
                           ("(`AGENTS.md` for Codex, a rule file for Cursor)", "(`AGENTS.md`, or the rule file your agent reads)"),
                           ("the workflow (Claude Code skill)", "the workflow (Agent Skills format)"),
                           ("Claude Code subagent", "subagent file"),
                           ("For Claude Code and any agent that reads AGENTS.md.", f"For {ANY}, including any that reads AGENTS.md.")],
    "head-of-legal-agent": [("You build on OpenAI, Claude or Gemini. Which of their rules do you break today?",
                             "You build on an AI model provider's API. Which of its rules do you break today?"),
                            ("We build on Gemini and OpenAI. Anything in their terms we break?", "We build on two AI model APIs. Anything in their terms we break?")],
    "ai-performance-coach-agent": [("I keep telling Claude the same thing", "I keep telling my AI assistant the same thing"),
                                   ("reads Claude Code logs or a chat export", f"reads {REQ} or a chat export")],
    "ai-visibility-analyst-agent": [("Which brands does ChatGPT recommend instead of us?", "Which brands do AI assistants recommend instead of us?"),
                                    ("Perplexity says the wrong thing about our pricing", "An AI answer engine says the wrong thing about our pricing"),
                                    ("Does it call ChatGPT, Perplexity or other AI engines itself?", "Does it call AI answer engines itself?")],
    "context-engineer-agent": [("Claude forgets rules that are in my memory file", "My AI assistant forgets rules that are in my memory file"),
                               ("follows Claude Code's own loading rules", "follows one coding agent's loading rules (see Requirements)")],
    "developer-relations-lead-agent": [("works from Cursor using the MCP server", "works from an AI coding agent using the MCP server")],
    "generative-image-director-agent": [("what OpenAI, Google and FLUX themselves advise", "what three image model makers themselves advise"),
                                        ("what OpenAI, Google and FLUX advise", "what three image model makers advise")],
    "head-of-seo-agent": [("Why does ChatGPT never mention our site?", "Why do AI assistants never mention our site?"),
                          ("show up in ChatGPT and Perplexity answers", "show up in AI assistants' answers"),
                          ("We want ChatGPT and Perplexity to name us.", "We want AI answer engines to name us.")],
    "knowledge-base-engineer-agent": [("to Claude Code, Codex and clients with a JSON settings file", "to coding agents and to clients with a JSON settings file"),
                                      ("Claude Code 2.1.331 on 31 Dec 2026. Other clients were not tried.", "one MCP client on 31 Dec 2026 (see Requirements)."),
                                      ("to Claude Code and Codex and prove that both give", "to two coding agents and prove that both give"),
                                      ("prints the lines for Claude Code, Codex and other", "prints the setup lines for coding agents and other")],
    "product-marketing-manager-agent": [("ChatGPT describes us wrongly. What should it say?", "AI assistants describe us wrongly. What should they say?")],
    "talent-operations-agent": [("a folder of Claude Code agents", "a folder of one coding agent's agent files (see Requirements)"),
                                ("Claude keeps picking the wrong agent.", "My coding agent keeps picking the wrong agent.")],
    "token-optimization-lead-agent": [("What is eating my Claude Code tokens?", "What is eating my coding agent's tokens?"),
                                      ("It reads Claude Code logs or a usage CSV", f"It reads {REQ} or a usage CSV"),
                                      ("Claude list prices", PRICES)],
    "token-usage-analyst-agent": [("It reads Claude Code logs of this folder only", f"It reads {REQ} of this folder only"),
                                  ("Claude list prices", PRICES),
                                  (", for Claude Code usage and similar agent tools.", "."),
                                  ("a weekly token report for Claude Code or a similar agent tool", "a weekly token report for an AI coding agent")],
    "usage-metering-engineer-agent": [("It reads Claude Code logs, prints counts only", f"It reads {REQ}, prints counts only"),
                                      ("Ships Claude list prices", "Ships " + PRICES),
                                      ("as Claude Code session transcripts write. Other formats are untested;",
                                       "as one coding agent's session transcripts write (see Requirements). Other formats are untested;"),
                                      ("Claude list prices", PRICES)],
}


# SKILL.md bodies: only the crew-loading line is rewritten (dispatcher DECISION 2 Jan 2027 04:14 IST, within his 1 Jan 23:21
# "pls dont name any ai tool" and 23:56 "YESSS"). Functional lines stay: the one format a single-tool agent reads, literal
# program input and output plus format paths. Each changed SKILL.md needs its catalog/approved.txt line.
CREW_LOAD_OLD = "`claude mcp add crew -- npx -y {pkg}`"
CREW_LOAD_NEW = "add `npx -y {pkg}` as an MCP server in the user's AI assistant"
CREW_LOAD = re.compile(r"`claude mcp add crew -- npx -y ([\w.-]+)`")
CREW_LOAD_BACK = re.compile(r"add `npx -y ([\w.-]+)` as an MCP server in the user's AI assistant")


def skill_text(t: str) -> str:
    return CREW_LOAD.sub(lambda m: CREW_LOAD_NEW.format(pkg=m[1]), t)


def skill_key_text(t: str) -> str:
    """The same SKILL.md for the test keys whichever crew line it carries, so a words-only change reruns nothing."""
    return CREW_LOAD_BACK.sub(lambda m: CREW_LOAD_OLD.format(pkg=m[1]), t)


def repo_text(t: str, name: str) -> str:
    for old, new in REPO_LINES.get(name, []):
        t = re.sub(r"\s+".join(map(re.escape, old.split(" "))), lambda _m, n=new: n, t)
    return t


def text(t: str) -> str:
    for old, new in LINES:
        t = re.sub(old, new, t)
    return t


def readme(t: str, name: str, title: str) -> str:
    t = repo_text(text(t), name)
    if re.search(r"^## Use it with\n", t, re.M):
        t = _section(t, "## Use it with", use_it_with(name, title))
    return faq(t, title)


def keywords(words: list[str]) -> list[str]:
    out = []
    for w in words:
        w = re.sub(r"^Claude Code (skill|plugin)( for )?", lambda m: "AI agent skill" + (m[2] or ""), w)
        if not names(w) and w not in out:
            out.append(w)
    return out


def topics(ts: list[str]) -> list[str]:
    out = [t for t in ts if not NAMED_TOPIC.search(t)]
    for t in NEW_TOPICS:
        if len(out) >= 20:
            break
        if t not in out:
            out.insert(max(0, len(out) - 2), t) if out[-2:] == ["open-source", "xtarvrse"] else out.append(t)
    return out[:20]


def citation(t: str) -> str:
    t = text(t)
    lines, out, seen = t.split("\n"), [], set()
    for line in lines:
        m = re.match(r'^(\s*- )"(.*)"$', line)
        if m:
            k = keywords([m[2]])
            if not k or k[0] in seen:
                continue
            seen.add(k[0])
            line = f'{m[1]}"{k[0]}"'
        out.append(line)
    return "\n".join(out)


def fix_repo(repo: pathlib.Path, dry=False, title: str = "") -> dict[str, int]:
    """title: the catalogue title, as repo_face build passes it; alone, the README's H1 stands in."""
    name = json.loads((repo / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["name"]
    left = {}
    for rel in FACES:
        p = repo / rel
        if not p.is_file():
            continue
        t = p.read_text(encoding="utf-8")
        if rel == "README.md":
            m = re.search(r"^# ([^\n:]+)", t, re.M)
            new = readme(t, name, title or (m[1].strip() if m else name))
        elif rel == "CITATION.cff":
            new = repo_text(citation(t), name)
        elif rel == ".github/repo-meta.json":
            d = json.loads(t)
            if isinstance(d.get("topics"), list):
                d["topics"] = topics(d["topics"])
            if isinstance(d.get("description"), str):
                d["description"] = repo_text(text(d["description"]), name)
            new = json.dumps(d, indent=2, ensure_ascii=False) + "\n"
        else:
            new = repo_text(text(t), name)
            if rel.endswith(".json"):
                d = json.loads(new)
                for obj in [d] + list(d.get("plugins", [])):
                    if isinstance(obj.get("keywords"), list):
                        obj["keywords"] = [k for k in keywords(obj["keywords"]) if not NAMED_TOPIC.search(k.replace(" ", "-").lower())]
                new = json.dumps(d, indent=2, ensure_ascii=False) + "\n" if d != json.loads(t) else t
        if new != t and not dry:
            p.write_text(new, encoding="utf-8")
        if n := len(names(new)):
            left[rel] = n
    return left


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("check", "fix"):
        print(__doc__)
        return 2
    bad = 0
    for a in argv[1:]:
        if a.startswith("--"):
            continue
        p = pathlib.Path(a)
        if argv[0] == "fix":
            left = fix_repo(p, "--dry-run" in argv)
            bad += sum(left.values())
            print(p.name, "left:", left or 0)
        else:
            files = [p / f for f in FACES if (p / f).is_file()] if p.is_dir() else [p]
            for f in files:
                for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                    if names(line):
                        bad += 1
                        print(f"{f}:{i}: {line.strip()[:200]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
