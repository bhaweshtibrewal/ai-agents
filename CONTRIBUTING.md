# How to help

Thank you. This is the start page of the AI crew. Every agent has its own repository. You do not need to be a programmer, most of it is plain text.

## Where does it go?

| You want to | Do this |
|---|---|
| Say that an agent got something wrong | [Open the form](https://github.com/bhaweshtibrewal/ai-agents/issues/new?template=agent-got-it-wrong.yml) here or on the page of that agent. Three questions |
| Suggest an agent or a skill | [Open the form](https://github.com/bhaweshtibrewal/ai-agents/issues/new?template=request-an-agent.yml) |
| Say that something is broken | [Open the form](https://github.com/bhaweshtibrewal/ai-agents/issues/new?template=bug.yml) |
| Fix the words of an agent | In that agent's repository, in your browser: see below |
| Find something small to do | [Good first issues](https://github.com/bhaweshtibrewal/ai-agents/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22), each with a hint |
| Report a security problem | [SECURITY.md](SECURITY.md). Never a public issue |

There is no wrong door. If it belongs somewhere else, we move it. Every issue gets an answer or a fix within 15 days.

## Fix the words of an agent in your browser

1. Open the agent's page on GitHub and look for "Make this agent better". The link there opens its text, `skills/<name>/SKILL.md`.
2. GitHub offers to make your own copy: say yes.
3. Change the words. One thing at a time is best.
4. Press **Commit changes**, then **Propose changes**, then **Create pull request**. Say in one or two sentences what was wrong.

Nothing to install, nothing to run, no second file to change. Your name goes on the agent's page.

## Change something in this repository

You need Python 3.12 or later, and Node.js for the tests of the search. From a fresh copy:

```bash
git clone https://github.com/bhaweshtibrewal/ai-agents
cd ai-agents
python3 -I tools/check_all.py
```

One command, two to three minutes. It runs what our checks on GitHub run and says in plain words what it left out.

An example from start to end, the search on the agents page:

1. Somebody types "write my resume" and the search answers with the wrong agent.
2. The words people type are in `catalog/search-words.json`, in the list `say`. The test sentences are in `tests/fixtures/search-sentences.json`.
3. Add your sentence to the test file, run `python3 -I tests/test_search.py`: it is red. Change the words until it is green.

| Do not edit by hand | Because |
|---|---|
| `docs/` | made by `tools/build_site.py` |
| `catalog/manifest.json`, `catalog/page-days.json` | made from the released agents |
| `.claude-plugin/marketplace.json` and the tables in `README.md` | made from `catalog/skills.json` by `tools/build_readme.py` |
| `catalog/approved.txt` | the maintainer's yes to a release |

## Suggest a new agent

Open the form first. Say which job it does, who it is for and what a good result looks like. If it fits, we build it together: `tools/new_skill.py`
makes the empty repository.

## What happens next

- **The checks wait.** On your first pull request GitHub waits until one of us starts them. That is a safety setting and says nothing about your change.
- **"Lint skipped" is normal.** One check needs a private word list. We run it for you.
- **We read every line** before we merge. If we say no, we say why.

## Style

Short, plain sentences. No long dashes and no comma before the last "and" or "or" in a list. Nobody's personal data. Your own words, never text
copied from somebody else's skill. If a comma is wrong we fix it, please do not worry about it.

## Licence

By contributing you agree that your work is released under the Apache License 2.0 (see `LICENSE`).
