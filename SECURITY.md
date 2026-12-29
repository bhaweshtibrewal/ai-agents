# Security

## Report a problem

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: open the **Security** tab of the affected repo and click
**Report a vulnerability**. If the problem is in one skill, report it in that skill's repo. If it is in the hub,
the catalogue or the marketplace list, report it here.

Tell us what you found, how to reproduce it and what an attacker could do with it. We aim to reply within
7 days and to fix confirmed problems before we talk about them in public.

## Skills are text: read before you install

A skill is a set of instructions your agent follows, sometimes with scripts. A skill can tell an agent to run
commands, so treat it like code:

- Read `SKILL.md` and any scripts before you install a skill.
- Install from the official repos listed in `catalog/skills.json`. A fork with a similar name is not ours.
- Pin a release tag if you need the same files every time.
- Run new skills in a project you can throw away first.

## What we check before a release

- A lint for leaked names, ids, contact details and local paths (`tools/check_repo.py`).
- A secret scan (gitleaks).
- Format validation with the Agent Skills reference validator (`pip install skills-ref`, then `agentskills validate`).
- One independent review of every new or changed skill.

These checks lower the risk. They do not remove it. Reading a skill before you install it is still the best
defence.
