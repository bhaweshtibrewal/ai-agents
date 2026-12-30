#!/usr/bin/env python3
"""Scaffold a new Bhawesh Tibrewal's AI Crew crew repo from templates/skill-repo/.

Usage:
    python3 tools/new_skill.py NAME --title TITLE --description TEXT --area AREA [--out DIR]
                               [--git] [--register]

  NAME           lowercase words joined by hyphens, 64 chars max (the repo, plugin and skill name)
  --title        human name, for example "Token meter"
  --description  what the skill does and when to use it (1024 chars max, no line breaks)
  --area         catalogue area, for example seo, review, security
  --out          parent folder for the new repo (default: the folder above this hub)
  --git          run git init in the new repo (no commit, no remote)
  --git-name / --git-email  with --git, set this repo's commit identity (keeps a personal global email out)
  --register     add the skill to catalog/skills.json as "coming-soon"

What it writes into OUT/NAME:
  every file in templates/skill-repo/ with {{name}}, {{owner}}, {{maker}}, {{maker_given}},
  {{maker_family}}, {{title}}, {{description}}, {{area}} and {{year}} filled in ({{description_json}}
  is the JSON-escaped description; owner and maker come from catalog/skills.json), the skill folder
  renamed to skills/NAME/, SKILL.md.tmpl renamed to SKILL.md, plus LICENSE and
  tools/check_repo.py copied from this hub so every repo runs the same lint.
  It then runs tools/apply_seo.py on the new repo (README skin, llms.txt, CITATION.cff,
  .github/repo-meta.json and assets/).

It refuses to write into a folder that already exists. Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import re
import shutil
import subprocess
import sys

HUB = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = HUB / "templates" / "skill-repo"
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TOKEN_RE = re.compile(r"\{\{(name|owner|maker|maker_given|maker_family|title|description|description_json|area|year)\}\}")
COPIED = {"LICENSE": HUB / "LICENSE", "tools/check_repo.py": HUB / "tools" / "check_repo.py"}


def fail(msg: str) -> None:
    sys.exit(f"new_skill: {msg}")


def validate(args: argparse.Namespace) -> None:
    if not NAME_RE.match(args.name) or len(args.name) > 64:
        fail("NAME must be lowercase letters, digits and single hyphens, 64 chars max")
    if not args.description.strip() or len(args.description) > 1024 or "\n" in args.description or "\r" in args.description:
        fail("--description must be one line, 1 to 1024 chars")
    if "|" in args.description:
        fail("--description cannot contain '|' (it breaks the catalogue table)")
    if not NAME_RE.match(args.area):
        fail("--area must be lowercase words joined by hyphens")
    if not args.title.strip():
        fail("--title cannot be empty")
    if "\n" in args.title or "\r" in args.title:
        fail("--title must be one line")


def fill(text: str, values: dict[str, str]) -> str:
    return TOKEN_RE.sub(lambda m: values[m.group(1)], text)


def register(args: argparse.Namespace) -> None:
    path = HUB / "catalog" / "skills.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if any(s["name"] == args.name for s in data["skills"]):
        print(f"new_skill: {args.name} is already in the catalogue, left as is", file=sys.stderr)
        return
    data["skills"].append({
        "name": args.name,
        "title": args.title,
        "repo": f"{data['hub'].split('/')[0]}/{args.name}",
        "description": args.description,
        "area": args.area,
        "status": "coming-soon",
        "version": None,
    })
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("new_skill: added to catalog/skills.json; run python3 tools/build_readme.py", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--title", required=True)
    ap.add_argument("--description", required=True)
    ap.add_argument("--area", required=True)
    ap.add_argument("--out", default=str(HUB.parent))
    ap.add_argument("--git", action="store_true")
    ap.add_argument("--git-name", help="with --git: set user.name in the new repo only")
    ap.add_argument("--git-email", help="with --git: set user.email in the new repo only (use a noreply address)")
    ap.add_argument("--register", action="store_true")
    args = ap.parse_args()
    validate(args)

    dest = pathlib.Path(args.out).expanduser().resolve() / args.name
    if dest.exists():
        fail(f"{dest.name} already exists in the output folder; pick another name or folder")
    cat = json.loads((HUB / "catalog" / "skills.json").read_text(encoding="utf-8"))
    maker = (cat.get("maker") or {}).get("name", "").strip()
    if " " not in maker:
        fail("catalog/skills.json needs a maker object with a full name (first and last)")
    values = {
        "name": args.name,
        "owner": cat["hub"].split("/")[0],
        "maker": maker,
        "maker_given": maker.rsplit(" ", 1)[0],
        "maker_family": maker.rsplit(" ", 1)[1],
        "title": args.title.strip(),
        "description": args.description.strip(),
        "description_json": json.dumps(args.description.strip(), ensure_ascii=False)[1:-1],
        "area": args.area,
        "year": str(datetime.date.today().year),
    }

    written = 0
    for src in sorted(TEMPLATE.rglob("*")):
        if src.is_dir() or src.name == ".DS_Store":
            continue
        rel = src.relative_to(TEMPLATE).as_posix().replace("__NAME__", args.name)
        if rel.endswith(".tmpl"):
            rel = rel[: -len(".tmpl")]
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(fill(src.read_text(encoding="utf-8"), values), encoding="utf-8")
        written += 1
    for rel, src in COPIED.items():
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)
        written += 1

    leftovers = [p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file() and TOKEN_RE.search(p.read_text(encoding="utf-8", errors="ignore"))]
    if leftovers:
        fail("unfilled placeholders in: " + ", ".join(leftovers))

    if args.register:
        register(args)
    # Design and search skin: fills the README tokens, llms.txt, CITATION.cff, repo-meta.json and the banners.
    subprocess.run([sys.executable, "-I", str(HUB / "tools" / "apply_seo.py"), str(dest)], check=True)

    if args.git:
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=dest, check=True)
        for key, val in (("user.name", args.git_name), ("user.email", args.git_email)):
            if val:
                if "\n" in val or len(val) > 200:
                    fail(f"--git-{key.split('.')[1]} must be one short line")
                subprocess.run(["git", "config", key, val], cwd=dest, check=True)
    print(f"new_skill: wrote {written} files to {dest.name}/ (next: fill the TODOs in SKILL.md, AGENTS.md and README.md)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
