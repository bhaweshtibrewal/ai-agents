#!/usr/bin/env python3
"""Write catalog/page-days.json: the day of the commit each member is pinned to. The sitemap prints it as lastmod.

  python3 -I tools/page_days.py [--crew-root DIR]   DIR holds workers/ and the outside repos (default: the folder beside the hub)

Run it after tools/build_manifest.py. The day is the committer's day in git, never today. A member whose pinned commit is not in the
local clone keeps its old row; build_site.py then prints no day for it, because the row names another commit.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def day(repo: pathlib.Path, ref: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), "show", "-s", "--format=%cs", f"{ref}^{{commit}}"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crew-root", default=str(ROOT.parent))
    root = pathlib.Path(ap.parse_args().crew_root)
    path = ROOT / "catalog" / "page-days.json"
    old = json.loads(path.read_text(encoding="utf-8"))["days"] if path.is_file() else {}
    out, missing = {}, []
    for e in json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))["skills"]:
        repo = next((p for p in (root / "workers" / e["name"], root / e["name"]) if (p / ".git").exists()), None)
        d = day(repo, e["ref"]) if repo else ""
        if d:
            out[e["name"]] = {"ref": e["ref"], "day": d}
        else:
            missing.append(e["name"])
            if e["name"] in old:
                out[e["name"]] = old[e["name"]]
    rows = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(out.items()))
    path.write_text('{\n "about": "The day of the commit each member is pinned to. Made by tools/page_days.py, do not edit.",\n "days": {\n'
                    + rows + "\n }\n}\n", encoding="utf-8")
    print(f"page_days: {len(out)} rows" + (f", no commit found for {', '.join(missing)}" if missing else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
