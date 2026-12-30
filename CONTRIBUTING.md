# Contributing

Thanks for helping. Issues and pull requests are welcome.

## What we take

- **Fixes to a skill.** Open the pull request in that skill's own repo. This hub only lists skills.
- **Fixes to the hub.** The catalogue, the tools, the template and the docs live here.
- **A new skill for the catalogue.** Open an issue first. Say what job it does, who it is for and how you tested
  it. If it fits, scaffold it with `tools/new_skill.py` and we will talk about where it lives.

## Sign your commits (DCO)

Every commit must carry a Developer Certificate of Origin sign-off. It says you wrote the change, or have the
right to submit it under this repo's licence. Read the certificate at https://developercertificate.org.

Sign off with the `-s` flag:

```bash
git commit -s -m "Fix the table sort"
```

Git adds a `Signed-off-by` line with the name and address from your git config. Pull requests without it cannot
be merged. To sign off commits you already made, run `git rebase --signoff main` and push again.

## Before you open a pull request

```bash
python3 tools/build_readme.py --check        # the table and marketplace match the catalogue
python3 tools/build_manifest.py --check     # the manifest is valid for the live skills
python3 tests/test_build_manifest.py        # the manifest tool's tests
python3 tools/sync_learnings.py --check     # crew learnings are clean (learnings/README.md)
export CHECK_BANNED_WORDS=path/to/words.txt  # your own word list, one per line, never committed
python3 tools/check_repo.py                  # leaks, ids, contact details, house style
gitleaks detect --source .                   # secrets
```

## House style

- Short, plain sentences.
- No em dashes. No comma before the last "and" or "or" in a list.
- No personal data: no names, emails, phone numbers, ids or local paths.
- Never paste text, code or examples from someone else's skill. Ideas are fine. Words are not.

## Licence

By contributing you agree that your work is released under the Apache License 2.0 (see `LICENSE`).
