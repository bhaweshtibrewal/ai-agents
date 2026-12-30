#!/usr/bin/env python3
"""Put released versions of crew members into catalog/skills.json: the version, the skill_description and the live status.

    python3 -I tools/pin_release.py --repos-root DIR [--repos-root DIR ...] [--only a,b] [--live a,b] [--check]

For each live member it takes the newest vX.Y.Z tag of the local checkout. skill_description is the description of
skills/<name>/SKILL.md at that tag, word for word, folded to one line. It must be there and hold "Use when".
A version never goes down. --live also sets a coming-soon member live. --check writes nothing and exits 1 when
something would change. Everything is read from git objects at the tag, never from the working tree.

Next: build_manifest.py, build_readme.py, repo_face.py hub, build_site.py. The Action auto-publish does all of it by
itself (tools/auto_publish.py), with the same functions. Standard library only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TAG = re.compile(r"v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
MAX_DESCRIPTION = 1024


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BM = _load("build_manifest")
ManifestError = BM.ManifestError


def number(version: str) -> tuple[int, int, int]:
    """1.2.3 or v1.2.3 as numbers. Anything else, a pre-release included, is refused."""
    m = TAG.fullmatch("v" + version.removeprefix("v"))
    if not m:
        raise ManifestError("a version must look like 1.2.3")
    return tuple(int(x) for x in m.groups())


def skill_description(text: str) -> str:
    """The description in the front matter of a SKILL.md, folded to one line."""
    m = re.match(r"---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.S)
    found = re.findall(r"^description:[ \t]*(.*(?:\n(?:[ \t]+\S.*|[ \t]*(?=\n[ \t]+\S)))*)", m[1], re.M) if m else []
    if len(found) != 1:
        raise ManifestError("SKILL.md has no single description in its front matter")
    head, *more = found[0].splitlines()
    lines = more if re.fullmatch(r"[>|][+-]?[ \t]*", head) else [head, *more]
    said = " ".join(" ".join(lines).split())
    if said[:1] in ("'", '"'):
        quote, said = said[0], said[1:-1] if said[-1:] == said[0] else ""
        if "\\" in said or quote in said:
            raise ManifestError("the description uses escapes, write it as plain text or as a folded block")
    if "Use when" not in said:
        raise ManifestError('the description in SKILL.md does not say "Use when"')
    if len(said) > MAX_DESCRIPTION or any(BM.bad_char(c) for c in said):
        raise ManifestError(f"the description in SKILL.md is over {MAX_DESCRIPTION} characters or holds an invisible one")
    return said


def set_release(entry: dict, version: str, text: str) -> dict:
    """The catalogue entry at this version. Only version, status and skill_description change."""
    number(version)
    return entry | {"version": version.removeprefix("v"), "status": "live", "skill_description": skill_description(text)}


def skill_text(repo: pathlib.Path, ref: str, name: str) -> str:
    try:
        return BM._git(repo, "show", f"{ref}:skills/{name}/SKILL.md").decode("utf-8")
    except UnicodeDecodeError:
        raise ManifestError("SKILL.md is not UTF-8") from None


def dumps(catalog: dict) -> str:
    return json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos-root", action="append", required=True, type=pathlib.Path, metavar="DIR")
    ap.add_argument("--only", default="", help="these members and no other")
    ap.add_argument("--live", default="", help="coming-soon members to set live")
    ap.add_argument("--check", action="store_true", help="write nothing, exit 1 when something would change")
    a = ap.parse_args(argv)
    only, go_live = ({x for x in s.split(",") if x} for s in (a.only, a.live))
    catalog = BM.BR.load_catalog()
    names = {s["name"] for s in catalog["skills"]}
    if unknown := (only | go_live) - names:
        print("pin_release: not in the catalogue: " + ", ".join(sorted(unknown)), file=sys.stderr)
        return 1
    roots, errors, changed = [r.expanduser().resolve() for r in a.repos_root], [], []
    for i, s in enumerate(catalog["skills"]):
        name = s["name"]
        if (only and name not in only) or (s["status"] != "live" and name not in go_live):
            continue
        try:
            repo = BM.find_repo(s["repo"], roots)
            tags = [t for t in BM._git(repo, "tag", "--list", "v*").decode().split() if TAG.fullmatch(t)]
            if not tags:
                raise ManifestError("no vX.Y.Z tag")
            tag = max(tags, key=number)
            if s.get("version") and number(tag) < number(s["version"]):
                raise ManifestError(f"the newest tag {tag} is lower than the catalogue's {s['version']}")
            new = set_release(s, tag, skill_text(repo, f"refs/tags/{tag}", name))
        except ManifestError as e:
            errors.append(f"{name}: {e}")
            continue
        if new != s:
            changed.append(f"{name}: {s.get('version')} -> {new['version']}")
            catalog["skills"][i] = new
    if errors:
        print("pin_release: refused, nothing written:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 1
    if changed and not a.check:
        BM.BR.CATALOG.write_text(dumps(catalog), encoding="utf-8")
    print("\n".join([*changed, f"pin_release: {len(changed)} {'would change' if a.check else 'changed'}"]))
    return 1 if a.check and changed else 0


if __name__ == "__main__":
    sys.exit(main())
