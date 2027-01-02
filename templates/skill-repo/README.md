<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.{{banner_ext}}">
    <img src="assets/banner-light.{{banner_ext}}" alt="{{banner_alt}}" width="100%">
  </picture>
</p>

# {{h1}}

{{definition}}

{{badges}}

> **Part of Bhawesh Tibrewal's AI Crew: https://github.com/bhaweshtibrewal/ai-agents**

## Quick install

```bash
{{install_cmd}}
```

{{quick_install_note}}

## What it does

{{what_it_does}}

{{when_to_use_section}}

## Example prompts

{{example_prompts}}

## How it works

{{how_it_works}}

{{compare_section}}

{{rules_section}}

{{not_for_section}}

{{use_it_with}}

## FAQ

{{faq}}

## Install

### 1. From the crew marketplace (all agents)

```text
/plugin marketplace add bhaweshtibrewal/ai-agents
/plugin install {{name}}@bhaweshtibrewal
```

### 2. From this repo alone

```text
/plugin marketplace add {{owner}}/{{name}}
/plugin install {{name}}@{{name}}
```

### 3. `npx skills add`

```bash
npx skills add {{owner}}/{{name}}
```

### 4. Manual copy

```bash
git clone https://github.com/{{owner}}/{{name}}
cp -R {{name}}/skills/{{name}} ~/.claude/skills/
```

For one project only, copy into `<project>/.agents/skills/` instead. An agent that reads skills from another folder names it in its docs.

{{install_other}}

Installer commands change between versions. If one fails, check it against your tool's docs.

## Repo layout

{{repo_layout}}

## Checking the repo

```bash
export CHECK_BANNED_WORDS=path/to/banned-words.txt   # your own private list, one word per line, never committed
python3 tools/check_repo.py --generic   # --generic: the video-study checks (post ids, view counts, captions) are off
gitleaks detect --source .
{{tests_line}}pip install skills-ref && agentskills validate skills/{{name}}   # the skills-ref package installs agentskills
```

In CI the word list comes from the `CHECK_BANNED_WORDS` repo secret (the words themselves, one per line) and the
allow list from the `CHECK_ALLOW_PATTERNS` repo secret (one pattern per line).

## About the maker

Built by **Bhawesh Tibrewal**, an AI entrepreneur helping the world adapt to AI. His ventures:

- **[Xtarvrse](https://xtarvrse.com)**: starts and runs AI companies, one for each problem people face with AI.
- **[Quayutec](https://quayutec.com)**: one room where AI agents, tools and people work together.
- **[Xtarwall](https://xtarwall.com)**: agentic security for everything you ship.

Want help getting more from this skill, or a version tuned to your team? Connect with Bhawesh on
[LinkedIn](https://www.linkedin.com/in/bhaweshtibrewal), [GitHub](https://github.com/bhaweshtibrewal) or
[bhaweshtibrewal.com](https://bhaweshtibrewal.com).

## Licence

Apache License 2.0. See `LICENSE` and `NOTICE`. To cite this repo, use `CITATION.cff`.

{{title}}, Copyright {{year}} {{maker}}.

> **Part of Bhawesh Tibrewal's AI Crew: https://github.com/bhaweshtibrewal/ai-agents**
