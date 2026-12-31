<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/header-dark.png">
  <img src="assets/header-light.png" alt="The AI Crew: {{crew_n}} AI agents, one character for each department." width="100%">
</picture>

# The AI Crew: a whole company of AI agents, free for everyone

Free AI agent skills for Claude, ChatGPT and Gemini. They work in Claude Code, Codex, Cursor and GitHub Copilot too.

<h3>{{crew_n}} AI agents, each one the lead for its own job.</h3>

<a href="LICENSE"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/badge-licence-dark.svg"><img src="assets/badge-licence-light.svg" alt="Licence: Apache-2.0" height="30"></picture></a> <a href="#the-crew"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/badge-crew-dark.svg"><img src="assets/badge-crew-light.svg" alt="Crew: {{crew_n}} AI agents" height="30"></picture></a> <a href="https://www.npmjs.com/package/bhaweshtibrewal-crew"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/badge-mcp-dark.svg"><img src="assets/badge-mcp-light.svg" alt="MCP: on npm" height="30"></picture></a> <a href="https://bhaweshtibrewal.com/ai-agents/"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/badge-site-dark.svg"><img src="assets/badge-site-light.svg" alt="Website of the crew" height="30"></picture></a>

<h3><a href="#install-everything">Install</a> &nbsp;·&nbsp; <a href="https://bhaweshtibrewal.com/ai-agents/">See all {{crew_n}} AI agents</a> &nbsp;·&nbsp; <a href="https://github.com/bhaweshtibrewal/ai-agents/issues/new?template=request-an-agent.yml">Suggest an agent</a></h3>

<p><picture><source media="(max-width: 600px)" srcset="assets/demo-phone.svg"><img src="assets/demo.svg" alt="A captured run in the hub: the crew counted by department from the catalogue." width="100%"></picture></p>

</div>

{{start}}

**The AI Crew** is a free, open-source crew of {{crew_n}} AI agents, each one the lead for its own job:
Copy Editor, QA Lead, Head of SEO and {{more_n}} more. One of them, Frontier Mode, is the operating mode the others can
run in: it plans, delegates, saves context and keeps going. Every skill is one folder in the
open Agent Skills format (`SKILL.md`), so the same file works as a Claude skill in Claude Code and the Claude apps. It
also works as a ChatGPT or Gemini skill on the plans that have skills, and in Codex, Cursor, GitHub Copilot and local
agents. Each repo also ships an `AGENTS.md` copy for any other coding agent. This repo is the front door: it lists the
whole crew by department and installs it in Claude Code in one line.

## What you get

<h3>Every file pinned and hashed</h3>

<img align="right" src="assets/row-1.svg" alt="Every file pinned and hashed: a captured run" width="470">

The manifest pins each agent to a commit and a hash, so what you install is what was checked.

<br clear="all">

<h3>Make your own agent</h3>

<img align="right" src="assets/row-2.svg" alt="Make your own agent: a captured run" width="470">

One command scaffolds a new agent repo from the same template the crew uses, lint included.

<br clear="all">

<h3>One MCP server for the whole crew</h3>

<img align="right" src="assets/row-3.svg" alt="One MCP server for the whole crew: a captured run" width="470">

Load all {{crew_n}} agents, or only the ones you name, into any MCP client. It runs on your own machine.

<br clear="all">

## Install everything

One line in your terminal adds the crew marketplace to Claude Code and installs every live skill that only
adds instructions. A skill that also changes how your agent behaves (hooks, standing habits) is listed under the
line with a note and is never installed by it:

{{install}}

Or load the whole crew into any MCP client (Claude Code, Claude Desktop, Cursor, Codex, Gemini CLI and more) with the
free local MCP server [bhaweshtibrewal-crew](https://github.com/bhaweshtibrewal/bhaweshtibrewal-crew), listed on the
official MCP registry. It runs on your own machine; add `--only <agent>` to load one agent:

```bash
claude mcp add crew -- npx -y bhaweshtibrewal-crew
```

Or pick skills one at a time from inside a Claude Code session:

```text
/plugin marketplace add bhaweshtibrewal/ai-agents
/plugin install launch-video-agent@bhaweshtibrewal
```

Run `/plugin` to browse the marketplace. New skills show up there as they go live.

## Make an agent better

An agent gave you a wrong answer? A job is missing? You can help from your browser. No terminal and no setup.

- **Tell us what went wrong:** [three short questions](https://github.com/bhaweshtibrewal/ai-agents/issues/new?template=agent-got-it-wrong.yml).
- **Suggest an agent or a skill:** [open the form](https://github.com/bhaweshtibrewal/ai-agents/issues/new?template=request-an-agent.yml).
- **Fix the words yourself:** every agent's page has a link that opens its text. GitHub makes your copy and the pull request.
- **Take a small task:** [good first issues](https://github.com/bhaweshtibrewal/ai-agents/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22), each with a hint.

Every issue gets an answer or a fix within 15 days. The names of the people who helped stand on the agent's page. [How it works](CONTRIBUTING.md).

## Is it safe?

Skills are plain text that your agent follows. Read a skill before you install it, the same way you would read a
script before you run it. Every live skill passes the same gate before release: a lint for leaks and house style,
a secret scan, a validation run and one independent review. Skills that ship hooks also ship tests for those
hooks. Coming-soon skills have not been through the gate yet. See `SECURITY.md` to report a problem.

<details>
<summary><b>The crew: all {{crew_n}} AI agents by department</b></summary>

## The crew

Every crew member is an AI agent skill with one job, grouped by department below: Claude skills, ChatGPT skills and
Gemini skills for engineering, security, product, design, marketing, sales, customer success, operations, finance,
legal and people work. Each name links to its own repo.

{{skills}}

This README is built from `tools/readme-template.md` and `catalog/skills.json`. Do not edit it by hand: change those two
files and run `python3 tools/build_readme.py`.

</details>

<details>
<summary><b>Which AI agents can use these skills and official releases</b></summary>

## Which AI agents can use these skills?

Any agent that loads the open Agent Skills format can use every skill here. The table lists the tools whose own docs
say they load `SKILL.md` folders today, and how to add a skill to each one. Each skill repo has the same table with its
own paths, under "Use it with".

| Tool | How to add a skill | Docs |
|---|---|---|
| Claude Code | The install line above, or copy `skills/<skill>/` into `~/.claude/skills/` | [Skills](https://code.claude.com/docs/en/skills) |
| Claude apps (web, desktop, mobile) | Zip the skill folder and upload it, with code execution on | [Using skills](https://support.claude.com/en/articles/12512180-using-skills-in-claude) |
| Claude API | Upload the folder with the Skills API (`/v1/skills`) | [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview) |
| ChatGPT (Business, Enterprise, Healthcare and Edu) | Skills, then Add, then Upload from your computer | [Skills in ChatGPT](https://help.openai.com/en/articles/20001066-skills-in-chatgpt) |
| ChatGPT (other plans) | Add `SKILL.md` to a Project (or as a skill where your plan has them) and ask it to follow the file | n/a |
| Gemini app (web, Mac, mobile; 18 or over) | Upload `SKILL.md`, the folder or a `.zip` of it on the Skills page | [Skills for Gemini Apps](https://support.google.com/gemini/answer/17094296) |
| Codex (CLI, IDE extension, app) | Copy the folder into `.agents/skills/` or `~/.agents/skills/` | [Codex skills](https://learn.chatgpt.com/docs/build-skills) |
| Antigravity and Gemini CLI | Copy the folder into `.agents/skills/` or `~/.agents/skills/` | [Antigravity skills](https://antigravity.google/docs/skills), [Gemini CLI skills](https://geminicli.com/docs/cli/skills/) |
| Cursor (now Grok Build) | Copy the folder into `.agents/skills/` or `~/.cursor/skills/` | [Skills](https://docs.grok.com/build/agents-window/skills) |
| GitHub Copilot (VS Code, CLI, cloud agent, JetBrains) | Copy the folder into `.github/skills/`, `.agents/skills/` or `~/.copilot/skills/` | [About agent skills](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) |
| Windsurf (now Devin Desktop) | Copy the folder into `.agents/skills/` or `~/.agents/skills/` | [Skills](https://docs.devin.ai/desktop/cascade/skills) |
| OpenCode, goose and other local agents | Copy the folder into `.agents/skills/`; on a local model run `ollama launch opencode` | [OpenCode skills](https://opencode.ai/docs/skills/), [goose skills](https://goose-docs.ai/docs/guides/context-engineering/using-skills), [Ollama](https://docs.ollama.com/integrations) |
| Any other agent | Point it at the skill's `AGENTS.md`, or paste `SKILL.md` into its instructions | [AGENTS.md](https://agents.md) |

Each skill repo checks the format in CI with the Agent Skills validator. For every other tool the route follows that
tool's linked docs. Frontier Mode is the exception: its hooks run in Claude Code only.

## Official releases

All official crew members, Frontier Mode and this hub live at github.com/bhaweshtibrewal. Each official `SKILL.md`
names its source repo, publisher and licence in its front matter. It also ends with one line that says so. A copy
from anywhere else is not an official release: read it before you trust it. Forks are welcome under Apache-2.0, but
the Xtarvrse name and logo are not covered by the licence (see `TRADEMARK.md`).

</details>

<details>
<summary><b>Other ways to install</b></summary>

## Other ways to install

Every skill repo also works on its own.

- **Open skills installer.** `npx skills add` with the skill's own repo, for example `npx skills add bhaweshtibrewal/launch-video-agent`.
  Run it against the skill's own repo, not this hub.
- **Shared skills folder.** Clone the skill repo and copy `skills/<skill>/` into `~/.agents/skills/`. Codex,
  Antigravity, Gemini CLI, GitHub Copilot, Devin Desktop, OpenCode and goose all read that folder.
- **Claude Code by hand.** Copy `skills/<skill>/` into `~/.claude/skills/` (all projects) or
  `<project>/.claude/skills/` (one project).
- **Upload.** The Claude apps, ChatGPT (Business, Enterprise, Healthcare and Edu) and the Gemini app take an
  uploaded skill folder. See [Which AI agents can use these skills?](#which-ai-agents-can-use-these-skills)
- **Other agents.** Each skill repo has an `AGENTS.md` with the same workflow in plain instructions. Point your
  agent at it.

Installer commands change between versions. If one fails, check it against your tool's docs.

</details>

<details>
<summary><b>Make your own, repo layout and the manifest</b></summary>

## Make your own

`tools/new_skill.py` scaffolds a new skill repo with the same layout, licence, lint and CI as every agent of
the crew:

```bash
python3 tools/new_skill.py my-skill --title "My skill" --description "What it does and when to use it." --area review --out ../
```

See `CONTRIBUTING.md` for how to propose a skill for this catalogue.

## Repo layout

```text
README.md                         this page (the table is generated)
catalog/skills.json               every skill: name, repo, description, area, status, version
catalog/manifest.json             every live skill pinned: commit, file hashes, bundle hash (generated)
.claude-plugin/marketplace.json   the Claude Code marketplace (generated from the catalogue)
tools/build_readme.py             rebuilds the table, the install line and the marketplace list
tools/build_manifest.py           builds and checks catalog/manifest.json from the skill repos
tools/page_days.py                writes the day of each pinned commit for the sitemap (catalog/page-days.json)
tools/pin_release.py              puts released versions of the agents into catalog/skills.json
tools/auto_publish.py             brings new agent releases into this hub every hour (.github/workflows/auto-publish.yml)
catalog/approved.txt              releases with changed code that the maintainer approved by hand, one commit a line
tools/bring_back.py               keeps a change from outside when the pages are built again
tools/check_all.py                runs every check of this repo with one command
tools/new_skill.py                scaffolds a new skill repo from templates/skill-repo/
tools/apply_seo.py                applies the README design and search skin (--seo-only: search blocks only)
tools/check_repo.py               lint: leaks, ids, contact details, house style
templates/skill-repo/             the skill repo template
llms.txt, CITATION.cff            a map for coding agents and the citation file
assets/                           banners and the social preview (SVG sources and PNG renders)
.github/repo-meta.json            GitHub About text, homepage and topics for the publish step
```

### The manifest

`catalog/manifest.json` pins each live skill to one commit of its repo and lists every file under
`skills/<name>/` with its sha256 and size, plus one `bundle_sha256` for the whole set. Anything that serves or
installs skill files checks the bytes against it. Rebuild it after a live skill changes its version, then check:

```bash
python3 tools/build_manifest.py --repos-root .. --repos-root ../workers   # folders holding the skill repo checkouts
python3 tools/build_manifest.py --check --repos-root .. --repos-root ../workers
```

An hourly job does this by itself for every agent with a newer release: it takes the release only when that repo's own
CI is green and its files pass the content checks, runs every check of this hub and tags the next `catalog-vN`. A tag
that moved after it was pinned is refused.

Hashes come from the commit (the tag `v<version>` when it exists, else HEAD), never from uncommitted files. The
build lists only the `.md` files under `skills/<name>/` (scripts and tests stay in the skill repo and ship
with the plugin install or a clone) and refuses non-plain paths, symlinks, files over 128 KiB, skills over 512 KiB, a plugin version that
differs from the catalogue and hidden or risky content. CI runs `--check` without the repos: it checks the refs,
paths, sizes and bundle hashes. To check a bundle yourself from a skill repo at the pinned commit:

```bash
find skills/<name> -type f -name '*.md' | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256
```

The GitHub repo for this hub must be named exactly `ai-agents` (so `bhaweshtibrewal/ai-agents`). The catalogue's `hub` field,
the marketplace add command and every skill repo's link back all point there; under any other name they break.

</details>

<details>
<summary><b>FAQ</b></summary>

## FAQ

### What is The AI Crew?

The AI Crew is a free, open-source crew of {{crew_n}} AI agents, each one the lead for its own job. One of them, Frontier Mode, is the operating mode the others can run in. Each crew member is a small
repo with a `SKILL.md` workflow, an `AGENTS.md` copy for other agents and a Claude Code plugin manifest. This hub
lists them all and works as one Claude Code marketplace.

### What is an agent skill?

An agent skill is a folder with a `SKILL.md` file: written instructions that an AI coding agent loads when a task
matches the skill's description. It can carry reference files and templates that load only when a step needs them.

### How are all the skills installed at once?

Run the one line under [Install everything](#install-everything). It adds the crew marketplace to Claude Code
and installs every live skill that only adds instructions. Skills that also add hooks are listed under that line
with a note and are installed one by one.

### Are these Claude skills?

Yes. Every crew member is a Claude skill in the open Agent Skills format: Claude Code, the Claude apps and the Claude
API all load `SKILL.md` folders. The hub is also a Claude Code plugin marketplace, so one line installs the crew.

### Do the skills work with ChatGPT and Gemini?

Yes, on the plans that have skills. ChatGPT Business, Enterprise, Healthcare and Edu workspaces can upload a skill
folder. The Gemini app (web, Mac and mobile, signed in, 18 or over) takes a `SKILL.md`, folder or `.zip` upload. On other
ChatGPT plans, add `SKILL.md` to a Project (or as a skill where your plan has them) and ask it to follow the file.

### Which AI agents can load these skills?

Claude Code, the Claude apps, the Claude API, ChatGPT, the Gemini app, Codex, Antigravity, Gemini CLI, Cursor (now
Grok Build), GitHub Copilot, Devin Desktop (once Windsurf), OpenCode and goose each say in their own docs that they
load Agent Skills folders. The routes and doc links are in [the table above](#which-ai-agents-can-use-these-skills).
Any other coding agent can follow a skill's `AGENTS.md` file.

### Can the skills run with a local model?

Yes, through a local agent that loads skills, such as OpenCode or goose. Copy a skill into `~/.agents/skills/`, then
start the agent on a local model, for example with `ollama launch opencode`.

### Are the skills free?

Yes. Every skill is licensed under Apache-2.0.

</details>

## Star the hub

If a skill saved you time, star this repo. Stars help other people find the catalogue, and they tell us which
skills to build next. Watch the repo to hear when a new skill goes live.

## About the maker

Built by **Bhawesh Tibrewal**, an AI entrepreneur helping the world adapt to AI. His ventures:

- **[Xtarvrse](https://xtarvrse.com)**: starts and runs AI companies, one for each problem people face with AI.
- **[Quayutec](https://quayutec.com)**: one room where AI agents, tools and people work together.
- **[Xtarwall](https://xtarwall.com)**: agentic security for everything you ship.

Want help getting more from this skill, or a version tuned to your team? Connect with Bhawesh on
[LinkedIn](https://www.linkedin.com/in/bhaweshtibrewal), [GitHub](https://github.com/bhaweshtibrewal) or
[bhaweshtibrewal.com](https://bhaweshtibrewal.com).

## Licence

Code and skill text: Apache License 2.0. See `LICENSE` and `NOTICE`. To cite this repo, use `CITATION.cff`. The Xtarvrse name and logo are not covered
by the licence. See `TRADEMARK.md`.

The AI Crew, Copyright 2026 Bhawesh Tibrewal.
