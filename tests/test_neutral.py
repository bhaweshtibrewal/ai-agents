#!/usr/bin/env python3
"""tools/neutral.py: the generated faces name no AI tool, and a build can not bring one back. Run: python3 -I tests/test_neutral.py"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import neutral as nt  # noqa: E402

FAIL = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        FAIL.append(what)


OLD = """# Demo Agent: AI agent skill for Claude, ChatGPT and Gemini

AI demo agent: an AI agent skill for Claude, ChatGPT and Gemini. Works in Claude Code, Codex, Cursor and GitHub Copilot too.

**Demo Agent** is a free, open-source AI agent skill. It works in any agent that loads the open Agent Skills format: Claude Code and the Claude apps, ChatGPT, Gemini, Codex, Cursor, GitHub Copilot and local agents (see [Use it with](#use-it-with)).

## Quick install

It works as a Claude skill and a Claude Code plugin. The routes for ChatGPT, Gemini, Codex, Cursor, GitHub Copilot
and local agents are under [Use it with](#use-it-with). Every install route is under [Install](#install).

## Use it over MCP

Load this agent, or the whole AI crew, into any MCP client (Claude Code, Claude Desktop, Cursor, Codex,
Gemini CLI and more) with the free local MCP server [x-crew](https://github.com/x/x-crew).

```bash
claude mcp add demo -- npx -y x-crew --only demo-agent
claude mcp add crew -- npx -y x-crew
```

<details>
<summary><b>Use it with Claude, ChatGPT, Gemini, Codex, Cursor, GitHub Copilot and local agents</b></summary>

## Use it with

| Claude Code | copy into `~/.claude/skills/` | [Skills](https://code.claude.com/docs/en/skills) |
| Cursor (now Grok Build) | copy | x |

Helper scripts run only where the agent can run code. The Gemini app and the Claude API give them no internet access.

</details>

## FAQ

### What is Demo Agent?

A demo.

### Is Demo Agent a Claude skill?

Yes, a Claude skill.

### Does Demo Agent work with ChatGPT and Gemini?

Yes, ChatGPT.

### Does Demo Agent work with Codex, Cursor, GitHub Copilot or Gemini CLI?

Yes, Codex.

### Can Demo Agent run with a local model?

Yes, OpenCode or goose.

### How is Demo Agent installed?

Run it. The other routes are under [Install](#install): the Claude Code plugin marketplace, a manual copy or `AGENTS.md`.

## Install

### 4. Manual copy

```bash
cp -R demo-agent/skills/demo-agent ~/.claude/skills/
```

For one project only, copy into `<project>/.claude/skills/` instead.

### 5. Codex, Gemini CLI, Cursor, Copilot and other agents

The route for each
tool is under [Use it with](#use-it-with).

## Repo layout

.claude-plugin/plugin.json        plugin manifest
"""

new = nt.readme(OLD, "demo-agent", "Demo Agent")
check(nt.names(new) == [], "README: no AI tool left " + repr(nt.names(new)))
check(".claude-plugin/plugin.json" in new, "README: a fixed format path stays")
check(new.count("### Does Demo Agent work with my AI assistant?") == 1, "FAQ: three platform entries become one")
check("### What is Demo Agent?" in new and "### How is Demo Agent installed?" in new, "FAQ: other entries kept")
check("npx -y x-crew --only demo-agent" in new and "claude mcp" not in new, "MCP: the command stays, the tool's CLI goes")
check("`/plugin install demo-agent@bhaweshtibrewal`" in new, "Use it with: the marketplace route stays")
check(new.count("## Use it with") == 1 and "</details>" in new, "Use it with: replaced inside its fold")
check(nt.readme(new, "demo-agent", "Demo Agent") == new, "README: a second pass changes nothing")
check(nt.names("bounds reads with cursor pagination, a goose and a llama") == [], "common words are not names")
check(nt.names("Claude Code, chatgpt, CLAUDE_PLUGIN_ROOT") == ["Claude", "chatgpt", "CLAUDE"], "names in any case of a distinctive name")
check(nt.names("copy into .claude-plugin/ and CLAUDE.md") == [], "fixed format paths are not counted")
t = nt.topics(["seo", "claude-code", "claude-code-skill", "chatgpt-skills", "ai-agent", "open-source", "xtarvrse"])
check(not any(nt.NAMED_TOPIC.search(x) for x in t) and t[-2:] == ["open-source", "xtarvrse"] and "ai-assistant" in t and len(t) <= 20, f"topics {t}")
check(nt.keywords(["Claude Code skill for sales", "Claude skill", "ChatGPT skill", "sales agent"]) == ["AI agent skill for sales", "sales agent"], "keywords")
cit = nt.citation('abstract: "X. Works in Claude Code and any agent that reads AGENTS.md. Free."\nkeywords:\n  - "Claude Code skill"\n  - "Gemini skill"\n  - "AI agent skill"\n')
check(nt.names(cit) == [] and cit.count('"AI agent skill"') == 1, "CITATION: keywords and abstract " + cit)
agents = nt.text("to agents that do not read Claude Code skills (Codex, Cursor,\nGemini, Aider and others). Load: `claude mcp add crew -- npx -y x-crew`.")
check(nt.names(agents) == [], "AGENTS.md lines " + agents)
for f in ("README.md", "llms.txt", "AGENTS.md"):
    t = (ROOT / "templates/skill-repo" / f).read_text(encoding="utf-8")
    check(nt.names(t) == [], f"template {f} names no AI tool")
cat = json.loads((ROOT / "catalog/skills.json").read_text(encoding="utf-8"))
left = [s["name"] for s in cat["skills"] if s["name"] != "opinion-police-agent"
        and nt.names(" ".join(str(s.get(k, "")) for k in ("tagline", "description", "seo_description", "keywords")))
        + [x for x in s.get("topics", []) if nt.NAMED_TOPIC.search(x)]]
check(left == [], f"catalogue: no AI tool in public fields {left}")
# skill_description is not the hub's text: a build copies it from the SKILL.md at each member's pin.
# These three still name one tool there, each for a reason; take a name out when its release lands.
SKILL_NAMED = {
    "frontier-mode": "its hooks run in one tool only, said in its Requirements line",
    "token-usage-analyst-agent": "reads one tool's session logs; the neutral SKILL.md release is still to ship",
    "generative-image-director-agent": "the image model is a literal option of its script; on an upgrade branch",
}
named = [s["name"] for s in cat["skills"] if s["name"] != "opinion-police-agent"
         and s["name"] not in SKILL_NAMED and nt.names(str(s.get("skill_description", "")))]
check(named == [], f"catalogue: no AI tool in skill_description outside the known three {named}")
wrapped = nt.readme("## Notes\n\nfrom the invented logs. It reads\nClaude Code logs, prints counts only. Ships Claude list prices.\n", "usage-metering-engineer-agent", "U")
check(nt.names(wrapped) == [] and "(see Requirements)" in wrapped, "one repo's prose, across a line break " + wrapped)
meta = nt.repo_text("It measures how a team of AI agents spends tokens, for Claude Code usage and similar agent tools. Apache-2.0. "
                    "Use it: a weekly token report for Claude Code or a similar agent tool, what one run cost.", "token-usage-analyst-agent")
check(nt.names(meta) == [] and "spends tokens. Apache-2.0." in meta and "report for an AI coding agent, what" in meta, "token-usage description " + meta)
kept = nt.readme("$ provider_rules.py check --uses gemini,openai\n", "head-of-legal-agent", "H")
check("--uses gemini,openai" in kept, "literal program input stays")
check(all(nt.REPO_LINES[k] for k in nt.REPO_LINES) and "fact-checker-agent" not in nt.REPO_LINES, "repo lines")
line = "- If the user asks how to load the crew: `claude mcp add crew -- npx -y bhaweshtibrewal-crew`.\n"
fixed = nt.skill_text(line + "Reads Claude Code logs today.\n")
check(nt.names(fixed.splitlines()[0]) == [] and "add `npx -y bhaweshtibrewal-crew` as an MCP server" in fixed, "SKILL.md crew line " + fixed)
check("Reads Claude Code logs today." in fixed and nt.skill_text(fixed) == fixed, "SKILL.md functional line kept, idempotent")
check(nt.skill_key_text(fixed) == nt.skill_key_text(line + "Reads Claude Code logs today.\n"), "test key ignores the crew line form")
print("FAILED" if FAIL else "ALL PASS", len(FAIL), FAIL if FAIL else "")
sys.exit(1 if FAIL else 0)
