# Crew learnings

General improvements that users chose to send for a crew member, one file per member (`learnings/<name>.md`).
Each one arrives as a pull request with the label `crew-learning`. The maker reads it and merges it or closes it.
Nothing merges on its own.

After a merge:

1. `python3 -I tools/sync_learnings.py --repos-root <dir>` lists the crew repos whose
   `skills/<name>/references/crew-learnings.md` is behind. Add `--write` to copy the file in.
2. `python3 -I tools/sync_learnings.py --bundle <file>` writes the bundle that the local MCP server ships in its pinned
   catalogue. `get_skill` then shows it under "Crew learnings".

Both read merged files from git (`--ref`, default `origin/main`), never the working tree.

Do not write client names, code, data, emails, links or keys here.
