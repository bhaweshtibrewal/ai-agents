#!/usr/bin/env python3
"""Check merged crew learnings (learnings/<agent>.md) and carry them to the crew repos and the local MCP server.

Usage:
    python3 -I tools/sync_learnings.py --check
        working tree check (what CI runs, also on a suggestion's pull request): every file in learnings/ belongs to a
        live crew member, is small enough and passes the content gate of tools/build_manifest.py
    python3 -I tools/sync_learnings.py --repos-root <dir> [--repos-root <dir> ...] [--write] [--ref origin/main]
        copy each learnings/<agent>.md at --ref to <agent repo>/skills/<agent>/references/crew-learnings.md. Without
        --write it only lists what would change. It never commits and never pushes
    python3 -I tools/sync_learnings.py --bundle <file> [--ref origin/main]
        write one JSON file with every learnings file at --ref (the MCP server's catalog/learnings.json) and print its
        sha256 for pin.json (learnings_sha256)

The copy and the bundle read git objects at --ref, so an unmerged suggestion or a local edit cannot reach a crew repo.
Only the Python standard library is used. Safe to run twice: the output is deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FOLDER = "learnings"
README = "README.md"
MAX_BYTES = 64 * 1024


def _load_build_manifest():
    spec = importlib.util.spec_from_file_location("build_manifest", ROOT / "tools" / "build_manifest.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BM = _load_build_manifest()


def live_repos() -> dict[str, str]:
    """name -> owner/repo of every live crew member."""
    return {s["name"]: s["repo"] for s in BM.BR.live(BM.BR.load_catalog())}


def problems(files: dict[str, bytes], names: set[str]) -> list[str]:
    """What is wrong with a set of {file name: bytes}. Names the file and the rule, never the text."""
    out = []
    for fn, data in sorted(files.items()):
        path = f"{FOLDER}/{fn}"
        if not fn.endswith(".md") or fn[:-3] not in names:
            out.append(f"{path}: not the name of a live crew member")
            continue
        if len(data) > MAX_BYTES:
            out.append(f"{path}: over {MAX_BYTES} bytes")
        out += BM.gate_problems(path, data)
    return out


def from_tree(root: pathlib.Path) -> tuple[dict[str, bytes], list[str]]:
    files, bad = {}, []
    for p in sorted((root / FOLDER).iterdir()) if (root / FOLDER).is_dir() else []:
        if p.name == README and p.is_file() and not p.is_symlink():
            continue
        if p.is_symlink() or not p.is_file():
            bad.append(f"{FOLDER}/{p.name}: not a plain file")
        else:
            files[p.name] = p.read_bytes()
    return files, bad


def from_ref(root: pathlib.Path, ref: str) -> tuple[dict[str, bytes], list[str]]:
    files, bad = {}, []
    listing = BM._git(root, "ls-tree", "-z", f"{ref}:{FOLDER}").decode("utf-8")
    for row in filter(None, listing.split("\0")):
        meta, fn = row.split("\t", 1)
        mode, _kind, oid = meta.split()
        if fn == README:
            continue
        if mode not in ("100644", "100755"):
            bad.append(f"{FOLDER}/{fn}: not a plain file")
        else:
            files[fn] = BM._git(root, "cat-file", "blob", oid)
    return files, bad


def bundle(files: dict[str, bytes]) -> str:
    rows = [{"name": fn[:-3], "text": data.decode("utf-8")} for fn, data in sorted(files.items())]
    return json.dumps({"schema": 1, "learnings": rows}, indent=2, ensure_ascii=False) + "\n"


def sync(files: dict[str, bytes], repos: dict[str, str], roots: list[pathlib.Path], write: bool) -> int:
    changed = 0
    for fn, data in sorted(files.items()):
        name = fn[:-3]
        repo = BM.find_repo(repos[name], roots)
        skill = repo / "skills" / name
        target = skill / "references" / "crew-learnings.md"
        if not (skill / "SKILL.md").is_file() or any(p.is_symlink() for p in (skill, target.parent, target)):
            raise BM.ManifestError(f"{name}: no plain skills/{name}/ folder with a SKILL.md in its checkout")
        if target.is_file() and target.read_bytes() == data:
            continue
        changed += 1
        print(f"{'updated' if write else 'would update'} {repo.name}/skills/{name}/references/crew-learnings.md")
        if write:
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(data)
    print(f"sync_learnings: {len(files)} learnings file(s), {changed} {'updated' if write else 'to update'}")
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--repos-root", action="append", metavar="DIR")
    mode.add_argument("--bundle", metavar="FILE")
    ap.add_argument("--write", action="store_true", help="with --repos-root: write the files")
    ap.add_argument("--ref", default="origin/main", help="the merged commit to read (not used by --check)")
    ap.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.ref.startswith("-"):
        ap.error("--ref must be a commit, tag or branch")
    root = pathlib.Path(args.root).resolve()
    try:
        repos = live_repos()
        files, bad = from_tree(root) if args.check else from_ref(root, args.ref)
        bad += problems(files, set(repos))
        if bad:
            print("\n".join(bad), file=sys.stderr)
            return 1
        if args.check:
            print(f"sync_learnings: OK, {len(files)} learnings file(s)")
        elif args.bundle:
            text = bundle(files)
            pathlib.Path(args.bundle).write_text(text, encoding="utf-8")
            print(f"{len(files)} learnings file(s), learnings_sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()}")
        else:
            sync(files, repos, [pathlib.Path(r).resolve() for r in args.repos_root], args.write)
    except BM.ManifestError as err:
        print(f"sync_learnings: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
