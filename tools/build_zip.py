#!/usr/bin/env python3
"""The two ready zips of one agent, for the "upload a skill" pages of Claude and of Gemini.

    python3 -I tools/build_zip.py REPO_DIR --ref v1.2.3 --out DIR

Claude wants the skill folder at the root of the zip, Gemini wants SKILL.md itself there (their help pages, read on
31 December 2026), so one file cannot serve both:

    <agent>.zip          <agent>/SKILL.md, <agent>/references/...
    <agent>-gemini.zip   SKILL.md, references/...

Both are made from git objects at the ref, never from the working files. The bytes depend on nothing but those objects:
sorted names, one fixed date, fixed rights and no compression, because compressed bytes differ between zlib versions. Prints
"<sha256>  <file>" for each. Stops when a limit of the two pages is broken. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import pathlib
import re
import subprocess
import sys
import zipfile

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# What Gemini's page tells people to take out, and what no skill needs.
GEMINI_NO = {".cs", ".kt", ".kts", ".php", ".r", ".rb", ".scala", ".swift", ".ts", ".jsx", ".tsx", ".sql", ".doc", ".xls", ".ppt", ".skill",
             ".zip", ".tar", ".gz", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".mp4", ".mov", ".wav", ".pyc"}
MAX_FILES, MAX_BYTES, MAX_DESCRIPTION, MAX_NAME = 100, 100 * 1024 * 1024, 1024, 64


def git(repo: pathlib.Path, *args: str) -> bytes:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    if r.returncode:
        raise SystemExit(f"build_zip: git {args[0]} failed in {repo.name}: {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout


def skill_files(repo: pathlib.Path, ref: str) -> tuple[str, dict[str, bytes]]:
    """(name, {path inside the skill folder: bytes}) at the ref, with the licence and the notice beside the skill."""
    commit = git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
    rows = [r.split("\t", 1) for r in git(repo, "ls-tree", "-r", "-z", commit).decode().split("\0") if r]
    modes = {path: meta.split()[0] for meta, path in rows}
    names = {p.split("/")[1] for p in modes if p.startswith("skills/") and p.count("/") == 2 and p.endswith("/SKILL.md")}
    if len(names) != 1:
        raise SystemExit(f"build_zip: {repo.name} has {len(names)} skills at {ref}, one is needed")
    name = names.pop()
    base = f"skills/{name}/"
    files = {}
    for path, mode in modes.items():
        if path.startswith(base):
            if mode not in ("100644", "100755"):
                raise SystemExit(f"build_zip: {path} is not a plain file")
            files[path[len(base):]] = git(repo, "show", f"{commit}:{path}")
    for extra in ("LICENSE", "NOTICE"):
        if extra in modes:
            files.setdefault(f"{extra}.txt", git(repo, "show", f"{commit}:{extra}"))
    return name, files


def check(name: str, files: dict[str, bytes]) -> None:
    head = re.match(r"---\n(.*?)\n---", files["SKILL.md"].decode("utf-8"), re.S)
    said = re.search(r"^name:\s*(\S+)\s*$", head[1], re.M) if head else None
    text = re.search(r"^description:[ \t]*(?:[>|][+-]?)?[ \t]*(.*(?:\n[ \t]+.*)*)", head[1], re.M) if head else None
    problems = []
    if not NAME.fullmatch(name) or len(name) > MAX_NAME or not said or said[1] != name:
        problems.append("the folder and the name in SKILL.md must be the same short name")
    if not text or not 1 <= len(" ".join(text[1].split())) <= MAX_DESCRIPTION:
        problems.append(f"the description must have 1 to {MAX_DESCRIPTION} characters")
    if len(files) > MAX_FILES or sum(map(len, files.values())) > MAX_BYTES:
        problems.append(f"more than {MAX_FILES} files or {MAX_BYTES} bytes")
    if problems:
        raise SystemExit(f"build_zip: {name}: " + ". ".join(problems))


def packed(files: dict[str, bytes], prefix: str = "") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for path in sorted(files):
            info = zipfile.ZipInfo(prefix + path, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system, info.external_attr = 3, 0o100644 << 16
            z.writestr(info, files[path])
    return out.getvalue()


def build(repo: pathlib.Path, ref: str) -> dict[str, bytes]:
    name, files = skill_files(repo, ref)
    check(name, files)
    gemini = {p: b for p, b in files.items() if pathlib.PurePosixPath(p).suffix.lower() not in GEMINI_NO}
    return {f"{name}.zip": packed(files, f"{name}/"), f"{name}-gemini.zip": packed(gemini)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", type=pathlib.Path)
    ap.add_argument("--ref", required=True, help="the release tag or commit to read")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    a = ap.parse_args()
    made = build(a.repo.resolve(), a.ref)
    a.out.mkdir(parents=True, exist_ok=True)
    for file, data in made.items():
        (a.out / file).write_bytes(data)
        print(f"{hashlib.sha256(data).hexdigest()}  {file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
