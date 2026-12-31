#!/usr/bin/env python3
"""Regenerate the skills table in README.md and the plugin list in marketplace.json.

The single source of truth is catalog/skills.json. This script writes only:

  README.md                         the whole file, from tools/readme-template.md: the line holding only
                                    {{skills}} becomes the skills table and the line holding only {{install}}
                                    becomes the install block. {{crew_n}} is the number of live crew members and
                                    {{skills_n}} the same without the operating mode: a count is never typed.
                                    README.md has no markers and no HTML comments.
  llms.txt, CITATION.cff and        only the number in "The AI Crew: N free"
  .github/repo-meta.json
  .claude-plugin/marketplace.json   the "plugins" array (live skills only). Each plugin source is pinned to
                                    the commit recorded in catalog/manifest.json ("sha"), so an install gets
                                    exactly the hashed files. Run tools/build_manifest.py first. A live skill
                                    missing from the manifest (or listed there with another repo or version)
                                    stops the run. --check fails when a pin differs from the manifest.

A live skill with an "install_note" (one line: what it changes in the user's agent) is left out of
the install-everything loop and listed under it with its own install line and that note.

Usage:
    python3 tools/build_readme.py           write the files
    python3 tools/build_readme.py --check   exit 1 if either file is out of date

Only the Python standard library is used. Safe to run twice.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog" / "skills.json"
README = ROOT / "README.md"
MARKET = ROOT / ".claude-plugin" / "marketplace.json"
MANIFEST = ROOT / "catalog" / "manifest.json"
SHA_RE = re.compile(r"[0-9a-f]{40}")

# Every value that reaches the generated shell line or a URL is checked with re.fullmatch (a "$" anchor
# with re.match would also accept a trailing newline). Each part starts with a letter or digit: no
# value can begin with "-" and be read as an option. A repo segment is never "." or "..".
NAME_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9.]+)?")
STATUSES = {"live", "coming-soon"}
# Allowed catalogue areas ("test" is for the tool tests). A new area is added here on purpose, never by a typo.
# Areas are the crew's departments.
AREAS = {
    "customer-success", "design", "engineering", "finance", "legal", "marketing", "operations", "people", "product", "sales", "security", "test",
}
TYPES = {"crew", "operating-mode"}
FIELDS = ("name", "repo", "description", "area", "status", "version")


def load_catalog() -> dict:
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    seen: set[str] = set()
    problems: list[str] = []
    if not isinstance(data, dict):
        sys.exit("build_readme: catalog must be a JSON object")
    if not ok(REPO_RE, data.get("hub")):
        problems.append("hub must look like owner/repo (letters, digits, '-', '_' and '.')")
    if not ok(NAME_RE, data.get("marketplace"), 64):
        problems.append("marketplace must be lowercase words joined by hyphens, 64 chars max")
    if not isinstance(data.get("skills"), list):
        problems.append("skills must be a list")
        data["skills"] = []
    for i, s in enumerate(data["skills"]):
        where = f"skills[{i}]"
        if not isinstance(s, dict):
            problems.append(f"{where}: must be an object")
            continue
        for f in FIELDS:
            if f not in s:
                problems.append(f"{where}: missing field '{f}'")
        name = s.get("name", "")
        if not ok(NAME_RE, name, 64):
            problems.append(f"{where}: name must be lowercase words joined by hyphens, 64 chars max")
        if name in seen:
            problems.append(f"{where}: duplicate name")
        seen.add(name if isinstance(name, str) else repr(name))
        if not ok(REPO_RE, s.get("repo")) or any(part in (".", "..") for part in str(s.get("repo")).split("/")):
            problems.append(f"{where}: repo must look like owner/name")
        if not ok(NAME_RE, s.get("area"), 64):
            problems.append(f"{where}: area must be lowercase words joined by hyphens")
        elif s.get("area") not in AREAS:
            problems.append(f"{where}: area '{s.get('area')}' is not in the allowed list (AREAS in tools/build_readme.py)")
        if s.get("version") is not None and not ok(VERSION_RE, s.get("version"), 32):
            problems.append(f"{where}: version must look like 1.2.3")
        if "install_note" in s and (not isinstance(s["install_note"], str) or not s["install_note"].strip()
                                    or "\n" in s["install_note"] or "\r" in s["install_note"]
                                    or "|" in s["install_note"] or len(s["install_note"]) > 400):
            problems.append(f"{where}: install_note must be one line of text, no '|', 400 chars max")
        for f in ("title", "description"):
            if f in s and (not isinstance(s[f], str) or "\n" in s[f] or "\r" in s[f]):
                problems.append(f"{where}: {f} must be one line of text")
        if "type" in s and s["type"] not in TYPES:
            problems.append(f"{where}: type must be one of {sorted(TYPES)}")
        if "install_cmd" in s and not install_ok(s):
            problems.append(f"{where}: install_cmd must be 'npx skills add <its repo>' or '/plugin marketplace add <its repo>' and '/plugin install <its name>@<marketplace>'")
        if "owner" in s and not ok(re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"), s["owner"], 39):
            problems.append(f"{where}: owner must be a GitHub user or organisation name")
        if "job_title" in s and (not isinstance(s["job_title"], str) or "\n" in s["job_title"] or "|" in s["job_title"]):
            problems.append(f"{where}: job_title must be one line of text, no '|'")
        if s.get("status") not in STATUSES:
            problems.append(f"{where}: status must be one of {sorted(STATUSES)}")
        if s.get("status") == "live" and not s.get("version"):
            problems.append(f"{where}: a live skill needs a version")
        if "|" in s.get("description", "") or len(s.get("description", "")) > 1024:
            problems.append(f"{where}: description must have no '|' and be 1024 chars max")
    if problems:
        sys.exit("build_readme: catalog problems:\n  " + "\n  ".join(problems))
    return data


def install_ok(s: dict) -> bool:
    """True when install_cmd names this member and its own repo, and holds nothing else."""
    repo, name = re.escape(str(s.get("repo"))), re.escape(str(s.get("name")))
    return ok(re.compile(rf"npx skills add {repo}|/plugin marketplace add {repo}\n/plugin install {name}@{NAME_RE.pattern}"), s["install_cmd"], 400)


def ok(pattern: re.Pattern, value: object, max_len: int = 200) -> bool:
    """True when value is a string of at most max_len chars that the whole pattern matches."""
    return isinstance(value, str) and len(value) <= max_len and pattern.fullmatch(value) is not None


def live(data: dict) -> list[dict]:
    return [s for s in data["skills"] if s["status"] == "live"]


# Department headings for the crew list, in reading order. A department with no skills is left out.
DEPARTMENTS = [
    ("engineering", "Engineering"), ("security", "Security"), ("product", "Product"), ("design", "Design"),
    ("marketing", "Marketing"), ("sales", "Sales"), ("customer-success", "Customer success"),
    ("operations", "Operations"), ("finance", "Finance"), ("legal", "Legal"), ("people", "People"), ("test", "Test"),
]


def _row(s: dict, data: dict) -> str:
    title = s.get("title") or s["name"]
    if s["status"] == "live":
        name = f"[{title}](https://github.com/{s['repo']})"
        status = f"Live, v{s['version']}"
        install = f"`/plugin install {s['name']}@{data['marketplace']}`"
    else:
        name, status, install = title, "Coming soon", ""
    return f"| {name} | {s['description']} | {status} | {install} |"


def table(data: dict) -> str:
    """The crew by department: one H3 and one table per department, live skills first. Frontier Mode, the operating mode, sits in its own area (operations)."""
    head = ["| Crew member | What it does | Status | Install |", "|---|---|---|---|"]
    order = lambda s: (s["status"] != "live", s["name"])  # noqa: E731
    out: list[str] = []
    known = [a for a, _ in DEPARTMENTS]
    extra = sorted({s["area"] for s in data["skills"]} - set(known))  # never drop a department that has no heading yet
    for area, label in DEPARTMENTS + [(a, a.replace("-", " ").capitalize()) for a in extra]:
        crew = sorted((s for s in data["skills"] if s["area"] == area), key=order)
        if not crew:
            continue
        n = len(crew)
        if out:
            out.append("")
        out += [f"### {label} skills ({n})", "", *head]
        out += [_row(s, data) for s in crew]
    return "\n".join(out)


def install_block(data: dict) -> str:
    """The install-everything line, then each skill with an install_note on its own line."""
    mk = data["marketplace"]
    plain = [s["name"] for s in live(data) if not s.get("install_note")]
    noted = [s for s in live(data) if s.get("install_note")]
    line = f'claude plugin marketplace add {data["hub"]}'
    if plain:
        line += f' && for p in {" ".join(plain)}; do claude plugin install "$p@{mk}"; done'
    out = ["```bash", line, "```"]
    if noted:
        out += ["", "Not in the line above, because each one also changes how your agent works. Read its note, then install it on",
                "its own if you want it:", ""]
        for s in noted:
            out += [f"- **{s.get('title') or s['name']}**: {s['install_note'].strip()}", "",
                    "  ```bash", f"  claude plugin install {s['name']}@{mk}", "  ```"]
    return "\n".join(out)


START = ROOT / "catalog" / "start-here.json"
TEMPLATE = ROOT / "tools" / "readme-template.md"
SLOTS = ("start", "install", "skills")


def start_block(data: dict) -> str:
    """Five jobs to start with (catalog/start-here.json): one line each and a ready prompt GitHub shows a copy button for."""
    by = {s["name"]: s for s in live(data)}
    jobs = json.loads(START.read_text(encoding="utf-8"))["jobs"]
    if missing := [j["name"] for j in jobs if j["name"] not in by]:
        sys.exit("build_readme: catalog/start-here.json names agents that are not live: " + ", ".join(missing))
    refs = manifest_refs(data)  # stops the build when a pinned commit is missing
    out = ["## Five jobs to start with", "", "No installation. Open one in Claude or copy its prompt into ChatGPT or Gemini with web browsing on.", ""]
    for i, j in enumerate(jobs, 1):
        s = by[j["name"]]
        text = (f"Read https://github.com/{s['repo']}/blob/{refs[s['name']]}/skills/{s['name']}/SKILL.md and work as that agent. {j['prompt']} "
                "If you cannot open that address, say so and do not guess what it holds.")  # the same words as NO_GUESS in build_site.py
        out += [f"{i}. **{j['job']}** with [{s['title']}](https://github.com/{s['repo']}). {j['line']} "
                f"[Open in Claude](https://claude.ai/new?q={urllib.parse.quote(text, safe='/:')})", "", "   ```text", f"   {text}", "   ```", ""]
    return "\n".join(out)


def render_readme(template: str, blocks: dict[str, str]) -> str:
    """Fill each {{slot}} line of the template with its generated block. The README itself carries no markers."""
    for slot in SLOTS:
        token = "{{" + slot + "}}"
        if template.count(token) != 1 or not re.search(r"(?m)^" + re.escape(token) + r"$", template):
            sys.exit(f"build_readme: tools/readme-template.md needs exactly one line holding only {token}")
        template = template.replace(token, blocks[slot].strip("\n"))
    if "<!--" in template:
        sys.exit("build_readme: no HTML comments in README.md (remove them from tools/readme-template.md)")
    return template


def numbers(template: str, data: dict) -> str:
    """The crew counts, from the catalogue."""
    crew = live(data)
    return (template.replace("{{crew_n}}", str(len(crew)))
            .replace("{{more_n}}", str(len(crew) - 3)))  # the text names three of them


COUNTED = ("llms.txt", "CITATION.cff", ".github/repo-meta.json")


def recount(text: str, data: dict) -> str:
    return re.sub(r"(The AI Crew: )\d+( free)", rf"\g<1>{len(live(data))}\g<2>", text)


def manifest_refs(data: dict) -> dict[str, str]:
    """name -> pinned commit for every live skill, read from catalog/manifest.json. Exits on any mismatch."""
    try:
        man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit("build_readme: catalog/manifest.json is missing or not JSON. Run tools/build_manifest.py first")
    entries = {e.get("name"): e for e in man.get("skills", []) if isinstance(e, dict)} if isinstance(man, dict) else {}
    refs, problems = {}, []
    for s in live(data):
        e = entries.get(s["name"])
        if not e:
            problems.append(f"{s['name']}: not in the manifest")
        elif e.get("repo") != s["repo"] or e.get("version") != s["version"]:
            problems.append(f"{s['name']}: manifest repo or version differs from the catalogue")
        elif not isinstance(e.get("ref"), str) or not SHA_RE.fullmatch(e["ref"]):
            problems.append(f"{s['name']}: manifest ref is not a 40-hex commit")
        else:
            refs[s["name"]] = e["ref"]
    if problems:
        sys.exit("build_readme: manifest problems (run tools/build_manifest.py first):\n  " + "\n  ".join(problems))
    return refs


def market_json(data: dict) -> str:
    current = json.loads(MARKET.read_text(encoding="utf-8")) if MARKET.exists() else {}
    current.setdefault("name", data["marketplace"])
    maker = data.get("maker") if isinstance(data.get("maker"), dict) else {}
    if maker.get("name"):
        current["owner"] = {"name": maker["name"]}
    current["description"] = ("The AI Crew: a free, open-source AI crew. Each crew member is a skill with a job title in its "
                              "own repo, and Frontier Mode is the operating mode the crew runs in.")
    refs = manifest_refs(data)
    current["plugins"] = [
        {
            "name": s["name"],
            "source": {"source": "github", "repo": s["repo"], "sha": refs[s["name"]]},
            "description": s["description"],
            "category": s["area"],
        }
        for s in live(data)
    ]
    return json.dumps(current, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if README.md or marketplace.json is out of date")
    args = ap.parse_args()
    data = load_catalog()
    readme_old = README.read_text(encoding="utf-8")
    readme_new = render_readme(numbers(TEMPLATE.read_text(encoding="utf-8"), data), {"start": start_block(data), "skills": table(data), "install": install_block(data)})
    market_old = MARKET.read_text(encoding="utf-8") if MARKET.exists() else ""
    market_new = market_json(data)
    files = [(README, readme_old, readme_new), (MARKET, market_old, market_new)]
    for p in (ROOT / f for f in COUNTED):
        if p.is_file():
            files.append((p, was := p.read_text(encoding="utf-8"), recount(was, data)))
    stale = [p.name for p, old, new in files if old != new]
    if args.check:
        if stale:
            print("build_readme: out of date: " + ", ".join(stale) + ". Run python3 tools/build_readme.py", file=sys.stderr)
            return 1
        print(f"build_readme: up to date ({len(data['skills'])} skills, {len(live(data))} live)", file=sys.stderr)
        return 0
    for p, old, new in files:
        if old != new:
            p.write_text(new, encoding="utf-8")
    print(f"build_readme: wrote {', '.join(stale) or 'nothing (already up to date)'}; "
          f"{len(data['skills'])} skills, {len(live(data))} live", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
