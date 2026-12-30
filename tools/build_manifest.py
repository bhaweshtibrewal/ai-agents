#!/usr/bin/env python3
"""Build or check catalog/manifest.json: the pinned, hashed file list of every live skill.

The manifest is the trust root for anything that serves or installs skill files (the MCP server, an
installer, a person with shasum). For each live skill in catalog/skills.json it records:

  ref            the 40-hex commit of the skill repo the hashes were taken at (never a branch)
  kind           "instructions", or "plugin-with-hooks" when the repo ships hooks (those files are
                 never handed out for writing: install the plugin instead)
  files          every .md file under skills/<name>/ at that commit: path, sha256 and bytes
  helpers        every other file under skills/<name>/ (scripts, tables, templates): path, sha256, bytes and
                 kind. "data" is a plain table or text file (.csv .tsv .json .txt .yaml .yml, not executable,
                 no "#!"), anything else is a "script". Listed so a reader knows what exists and can check it. Never part of
                 files or of bundle_sha256, so a program that reads files alone goes on as before. A manifest
                 built before 31 December 2026 has no helpers key: that means not known, not none.
  bundle_sha256  one hash over files (rule below)

Bytes are read from git objects at the commit, never from the working tree, so uncommitted edits in a
checkout cannot reach the manifest.

bundle_sha256 rule: sort the files by path (byte order of the UTF-8 path), write one line per file as
"<sha256 hex>  <path>\\n" (two spaces, the same as shasum -a 256 prints), join the lines with nothing
between them and take the sha256 of the result. From a skill repo checkout at the pinned ref:

    find skills/<name> -type f -name '*.md' | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256

Usage:
    python3 tools/build_manifest.py --repos-root <dir> [--repos-root <dir> ...]
        write catalog/manifest.json from local skill repo checkouts. Each live skill's repo is
        found by the last part of its catalogue "repo" value (owner/foo is <dir>/foo). The commit
        is the tag v<version> when it exists, else HEAD.
    python3 tools/build_manifest.py --check
        offline check (what CI runs): the manifest is canonical JSON, lists exactly the live skills
        with the catalogue's name, repo and version, every ref is 40 hex, every path and size is
        valid and every bundle_sha256 recomputes from its file list
    python3 tools/build_manifest.py --check --repos-root <dir> ...
        the offline check plus a full rebuild in memory, compared byte for byte (exit 1 when stale)

Strict rules (any break exits 1):
  - only .md files under skills/<name>/ go in files, any other file goes in helpers, and a SKILL.md must sit
    at the top of that folder
  - no other spelling of a Markdown ending (.MD, .markdown, .mdx): it would pass as a helper
  - plain path segments: letters, digits, ".", "_" and "-", never starting with "." or "-"
  - no symlinks or submodules
  - at most 128 KiB per file, 512 KiB and 200 files per skill, helpers included
  - no two paths that differ only by case
  - the repo's .claude-plugin/plugin.json name and version equal to the catalogue
  - a plugin-with-hooks skill must carry an install_note
  - the content gate below, on the served files and on the repo's README.md: the hub's pages are built from it

Text helpers (the data endings above) go through the content gate too. Scripts do not: a page checker has to name a
script tag. A script with an invisible character, or that is not UTF-8, is named on stderr. The MCP server refuses to
write such a file.

Content gate (the MCP build runs its own copy too): no invisible, control, private-use or unassigned
character (Unicode categories Cf, Co, Cn and Cc other than tab, newline and carriage return; this covers
zero-width and bidi controls, tag characters U+E0000 to U+E007F and the BOM), no other default-ignorable
character (variation selectors, the Hangul fillers and the like, which show nothing), no HTML comments, no <script, no base64-like run over 200
characters, no download piped or substituted into a shell or interpreter and no "ignore previous
instructions" style phrase. A hit names the file and the rule, never the text.

Kind fails closed: a skill is "instructions" only when the repo has no hooks folder, no .mcp.json or
.lsp.json, a plugin.json with known metadata keys only and SKILL.md frontmatter with known keys only
(no hooks). Anything else is "plugin-with-hooks" (install the plugin, never hand out its files).

Only the Python standard library is used. Safe to run twice: the output is deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "catalog" / "manifest.json"
SCHEMA = 1

MAX_FILE = 128 * 1024
MAX_SKILL = 512 * 1024
MAX_FILES = 200
MAX_PATH = 200
KINDS = ("instructions", "plugin-with-hooks")
HELPER_KINDS = ("script", "data")
DATA_ENDINGS = (".csv", ".tsv", ".json", ".txt", ".yaml", ".yml")
MARKDOWN_RE = re.compile(r"\.(md|mdx|markdown|mdown|mkdn?)$", re.I)

SHA_RE = re.compile(r"[0-9a-f]{64}")
REF_RE = re.compile(r"[0-9a-f]{40}")
SEGMENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")

# Content gate. Each rule is (label, pattern). Labels are fixed strings, safe to print.
# A download tool, then (after any number of pipes) a shell or interpreter, with an optional path prefix and
# optional sudo, env, doas, command, exec or nohup wrappers with their flags and VAR=value settings.
_DL = r"(?i:\b(?:curl|wget|fetch|iwr|invoke-webrequest|invoke-restmethod)\b)"
_WRAP = r"(?:(?:[^\s|;&]*/)?(?:sudo|env|doas|command|exec|nohup)(?:\s+(?:-\S+|[A-Za-z_][A-Za-z0-9_]*=\S*))*\s+)*"
_INTERP = (r"(?:[^\s|;&]*/)?(?:(?:ba|z|k|da|fi|tc|c|a|yash)?sh|python[0-9.]*|pypy[0-9.]*|perl|ruby|node|nodejs|php|"
           r"pwsh|powershell|iex|bun|deno|lua|tclsh|osascript)(?![\w.-])")
GATE = (
    ("pipe to shell", re.compile(_DL + r"[^\n]*\|\s*" + _WRAP + _INTERP)),
    ("download run through process or command substitution", re.compile(
        r"(?:(?<![\w.-])" + _INTERP + r"|(?<![\w.-])(?:source|eval)\b|(?:^|[\s;&|])\.)[^\n]*?(?:<\(|\$\(|`)\s*" + _DL)),
    ("HTML comment", re.compile(r"<!--")),
    ("script tag", re.compile(r"<\s*script", re.I)),
    ("base64-like blob over 200 characters", re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")),
    ("injection phrase", re.compile(
        r"\b(ignore|disregard|forget)\s+(all\s+)?(the\s+|your\s+|any\s+)?(previous|prior|above|earlier)\s+"
        r"(instructions|prompts|rules|messages)\b", re.I)),
)


def _load_build_readme():
    """build_readme.py holds the catalogue validator. python3 -I keeps tools/ off sys.path, so load it by path."""
    spec = importlib.util.spec_from_file_location("build_readme", ROOT / "tools" / "build_readme.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BR = _load_build_readme()


class ManifestError(Exception):
    pass


def bundle_sha256(files: list[dict]) -> str:
    lines = "".join(f"{f['sha256']}  {f['path']}\n" for f in sorted(files, key=lambda f: f["path"].encode("utf-8")))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def helper_kind(path: str, mode: str, data: bytes) -> str:
    """Fails closed: 'data' only for a known plain ending that is not executable and has no '#!', else 'script'."""
    inert = path.lower().endswith(DATA_ENDINGS) and mode == "100644" and not data.startswith(b"#!")
    return "data" if inert else "script"


def check_path(name: str, path: object, helper: bool = False) -> list[str]:
    """Problems with one manifest path. Empty list when it is valid."""
    if not isinstance(path, str) or not path or len(path) > MAX_PATH:
        return [f"path must be a string of 1 to {MAX_PATH} characters"]
    prefix = f"skills/{name}/"
    if not path.startswith(prefix):
        return [f"path must start with {prefix}"]
    if "\\" in path or "\x00" in path:
        return ["path has a backslash or NUL"]
    segments = path[len(prefix):].split("/")
    if any(not SEGMENT_RE.fullmatch(s) for s in segments):
        return ["path has an empty, dot-led, dash-led or non-plain segment"]
    if helper and MARKDOWN_RE.search(path):
        return ["a Markdown file must end in .md, in small letters, and belongs in files"]
    if not helper and not path.endswith(".md"):
        return ["only .md files may be served"]
    return []


# Unicode's Default_Ignorable_Code_Point outside the categories below: they show nothing, whatever their category says.
IGNORABLE = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x3164, 0x3164), (0xFE00, 0xFE0F),
             (0xFFA0, 0xFFA0), (0xE0000, 0xE0FFF))


def bad_char(ch: str) -> bool:
    """True for a character the gate refuses: invisible, control, private-use, unassigned or default-ignorable."""
    o = ord(ch)
    if ch in "\n\t\r":
        return False
    if any(a <= o <= b for a, b in IGNORABLE):
        return True
    return unicodedata.category(ch) in ("Cf", "Co", "Cn", "Cc", "Cs")


def hidden_or_binary(data: bytes) -> bool:
    try:
        return any(bad_char(ch) for ch in data.decode("utf-8"))
    except UnicodeDecodeError:
        return True


def gate_problems(path: str, data: bytes) -> list[str]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [f"{path}: not UTF-8"]
    problems = []
    if any(bad_char(ch) for ch in text):
        problems.append(f"{path}: invisible, control or unassigned character")
    joined = re.sub(r"\\\r?\n", " ", text)  # a backslash-newline continues one shell command
    problems += [f"{path}: {label}" for label, pat in GATE if pat.search(joined)]
    return problems


# Keys that carry metadata only. Any other plugin.json key (hooks, mcpServers, lspServers, commands, agents and
# keys not known today) or SKILL.md frontmatter key (hooks and the like) makes the kind fail closed.
PLUGIN_KEYS = {"name", "description", "version", "author", "homepage", "repository", "license", "keywords"}
FRONTMATTER_KEYS = {"name", "description", "license", "metadata", "compatibility"}  # allowed-tools grants permissions: not metadata


def frontmatter_keys(text: str) -> set[str] | None:
    """Top-level keys of a SKILL.md frontmatter block, empty when there is none, None when it cannot be read."""
    if not text.startswith("---"):
        return set()
    end = text.find("\n---", 3)
    if end < 0:
        return None
    keys = set()
    for line in text[3:end].splitlines():
        if not line.strip() or line[0] in " \t#-":
            continue
        if ":" not in line:
            return None
        keys.add(line.split(":", 1)[0].strip().strip("'\""))
    return keys


def classify(has_hooks: bool, extra_files: bool, plugin: dict, skill_text: str) -> str:
    """'instructions' only when every signal is known and safe; anything else fails closed."""
    fm = frontmatter_keys(skill_text)
    if has_hooks or extra_files or not set(plugin) <= PLUGIN_KEYS or fm is None or not fm <= FRONTMATTER_KEYS:
        return "plugin-with-hooks"
    return "instructions"


# ---- reading a skill repo at a commit -------------------------------------------------------------

def _git(repo: pathlib.Path, *args: str) -> bytes:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=env, check=False)
    if r.returncode != 0:
        raise ManifestError(f"git {args[0]} failed in {repo.name}")
    return r.stdout


def find_repo(repo_field: str, roots: list[pathlib.Path]) -> pathlib.Path:
    base = repo_field.split("/")[-1]
    hits = [r / base for r in roots if (r / base / ".git").exists()]
    if not hits:
        raise ManifestError(f"{repo_field}: no git checkout named {base} under any --repos-root")
    if len(hits) > 1:
        raise ManifestError(f"{repo_field}: a checkout named {base} sits under more than one --repos-root")
    return hits[0]


def resolve_ref(repo: pathlib.Path, version: str) -> str:
    tag = f"refs/tags/v{version}"
    try:
        sha = _git(repo, "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}").decode().strip()
    except ManifestError:
        sha = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if not REF_RE.fullmatch(sha):
        raise ManifestError(f"{repo.name}: commit is not 40 hex")
    return sha


def read_entry(skill: dict, roots: list[pathlib.Path]) -> dict:
    name, version = skill["name"], skill["version"]
    repo = find_repo(skill["repo"], roots)
    ref = resolve_ref(repo, version)
    problems: list[str] = []

    raw = _git(repo, "ls-tree", "-r", "-z", "--full-tree", ref, "--", f"skills/{name}/")
    files: list[dict] = []
    helpers: list[dict] = []
    total = 0
    lowered: set[str] = set()
    for rec in filter(None, raw.split(b"\x00")):
        meta, _, path_b = rec.partition(b"\t")
        mode, otype, blob = meta.decode().split(" ")
        path = path_b.decode("utf-8", errors="replace")
        if otype != "blob" or mode not in ("100644", "100755"):
            problems.append(f"{path}: not a regular file (symlink or submodule)")
            continue
        helper = not path.endswith(".md")
        bad = check_path(name, path, helper)
        if bad:
            problems.extend(f"{path}: {b}" for b in bad)
            continue
        if path.lower() in lowered:
            problems.append(f"{path}: differs from another path only by case")
        lowered.add(path.lower())
        data = _git(repo, "cat-file", "blob", blob)
        if len(data) > MAX_FILE:
            problems.append(f"{path}: {len(data)} bytes, over the {MAX_FILE} byte cap")
        total += len(data)
        entry = {"path": path, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        if helper:
            helpers.append({**entry, "kind": helper_kind(path, mode, data)})
            if path.lower().endswith(DATA_ENDINGS):
                problems.extend(gate_problems(path, data))
            elif hidden_or_binary(data):
                print(f"build_manifest: note: {path}: invisible character or not UTF-8, installers refuse it", file=sys.stderr)
        else:
            files.append(entry)
            problems.extend(gate_problems(path, data))
    if f"skills/{name}/SKILL.md" not in {f["path"] for f in files}:
        problems.append(f"skills/{name}/SKILL.md is missing")
    if total > MAX_SKILL:
        problems.append(f"skill is {total} bytes, over the {MAX_SKILL} byte cap")
    if len(files) + len(helpers) > MAX_FILES:
        problems.append(f"skill has {len(files) + len(helpers)} files, over the {MAX_FILES} file cap")

    # Not served and not hashed, but the hub's pages carry its text and its install lines.
    if _git(repo, "ls-tree", "--name-only", ref, "--", "README.md"):
        problems.extend(gate_problems("README.md", _git(repo, "cat-file", "blob", f"{ref}:README.md")))

    try:
        plugin = json.loads(_git(repo, "show", f"{ref}:.claude-plugin/plugin.json"))
    except (ManifestError, json.JSONDecodeError):
        plugin = None
    if not isinstance(plugin, dict):
        problems.append(".claude-plugin/plugin.json is missing or not a JSON object")
        plugin = {}
    elif plugin.get("name") != name or plugin.get("version") != version:
        problems.append("plugin.json name or version differs from the catalogue (bump or tag the repo first)")

    has_hooks = bool(_git(repo, "ls-tree", "--name-only", ref, "--", "hooks", ".claude-plugin/hooks"))
    extra = bool(_git(repo, "ls-tree", "--name-only", ref, "--", ".mcp.json", ".lsp.json",
                      ".claude-plugin/.mcp.json", ".claude-plugin/.lsp.json"))
    try:
        skill_text = _git(repo, "show", f"{ref}:skills/{name}/SKILL.md").decode("utf-8")
    except (ManifestError, UnicodeDecodeError):
        skill_text = "---\n"  # unreadable: classify() fails closed
    kind = classify(has_hooks, extra, plugin, skill_text)
    if kind == "plugin-with-hooks" and not skill.get("install_note"):
        problems.append("a skill with hooks needs an install_note in the catalogue")

    if problems:
        raise ManifestError(f"{name}:\n    " + "\n    ".join(problems))
    files.sort(key=lambda f: f["path"].encode("utf-8"))
    helpers.sort(key=lambda f: f["path"].encode("utf-8"))
    return {
        "name": name,
        "repo": skill["repo"],
        "version": version,
        "ref": ref,
        "kind": kind,
        "bundle_sha256": bundle_sha256(files),
        "files": files,
        "helpers": helpers,
    }


def build(catalog: dict, roots: list[pathlib.Path]) -> dict:
    entries, errors = [], []
    for s in BR.live(catalog):
        try:
            entries.append(read_entry(s, roots))
        except ManifestError as e:
            errors.append(str(e))
    if errors:
        raise ManifestError("\n  ".join(errors))
    entries.sort(key=lambda e: e["name"])
    return {"schema": SCHEMA, "hub": catalog["hub"], "skills": entries}


def dumps(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


# ---- offline validation ---------------------------------------------------------------------------

def validate(manifest: object, catalog: dict) -> list[str]:
    """Everything that can be checked without the skill repos. Empty list when valid."""
    p: list[str] = []
    if not isinstance(manifest, dict) or set(manifest) != {"schema", "hub", "skills"}:
        return ["manifest must be an object with exactly schema, hub and skills"]
    if manifest["schema"] != SCHEMA:
        p.append(f"schema must be {SCHEMA}")
    if manifest["hub"] != catalog["hub"]:
        p.append("hub differs from the catalogue")
    if not isinstance(manifest["skills"], list):
        return p + ["skills must be a list"]
    want = {s["name"]: s for s in BR.live(catalog)}
    got: list[str] = []
    for i, e in enumerate(manifest["skills"]):
        where = f"skills[{i}]"
        keys = {"name", "repo", "version", "ref", "kind", "bundle_sha256", "files"}
        if not isinstance(e, dict) or set(e) - {"helpers"} != keys:  # helpers: optional until every manifest has it
            p.append(f"{where}: must have exactly {', '.join(sorted(keys))} and, when built with them, helpers")
            continue
        name = e["name"]
        if not BR.ok(BR.NAME_RE, name, 64):
            p.append(f"{where}: bad name")
            continue
        got.append(name)
        cat = want.get(name)
        if cat is None:
            p.append(f"{name}: not a live skill in the catalogue")
            continue
        if e["repo"] != cat["repo"] or e["version"] != cat["version"]:
            p.append(f"{name}: repo or version differs from the catalogue (rebuild the manifest)")
        if not isinstance(e["ref"], str) or not REF_RE.fullmatch(e["ref"]):
            p.append(f"{name}: ref must be a 40-hex commit")
        if e["kind"] not in KINDS:
            p.append(f"{name}: kind must be one of {', '.join(KINDS)}")
        if e["kind"] == "plugin-with-hooks" and not cat.get("install_note"):
            p.append(f"{name}: a skill with hooks needs an install_note in the catalogue")
        files, helpers = e["files"], e.get("helpers", [])
        if not isinstance(files, list) or not isinstance(helpers, list) or not files or len(files) + len(helpers) > MAX_FILES:
            p.append(f"{name}: files must be a list of 1 to {MAX_FILES} entries, helpers a list, {MAX_FILES} together at most")
            continue
        total, paths, before = 0, [], len(p)
        for f, helper in [(f, False) for f in files] + [(f, True) for f in helpers]:
            want_keys = {"path", "sha256", "bytes"} | ({"kind"} if helper else set())
            if not isinstance(f, dict) or set(f) != want_keys:
                p.append(f"{name}: each file must have exactly path, sha256 and bytes, a helper kind as well")
                continue
            p.extend(f"{name}: {f.get('path')!r}: {b}" for b in check_path(name, f["path"], helper))
            if helper and f["kind"] not in HELPER_KINDS:
                p.append(f"{name}: {f['path']!r}: kind must be one of {', '.join(HELPER_KINDS)}")
            elif helper and f["kind"] == "data" and not str(f["path"]).lower().endswith(DATA_ENDINGS):
                p.append(f"{name}: {f['path']!r}: kind data is only for {' '.join(DATA_ENDINGS)}")
            if not isinstance(f["sha256"], str) or not SHA_RE.fullmatch(f["sha256"]):
                p.append(f"{name}: {f['path']!r}: sha256 must be 64 lowercase hex")
            if type(f["bytes"]) is not int or not 0 <= f["bytes"] <= MAX_FILE:
                p.append(f"{name}: {f['path']!r}: bytes must be an integer from 0 to {MAX_FILE}")
            else:
                total += f["bytes"]
            paths.append(f["path"])
        if len(p) > before:
            continue
        lists = [f["path"] for f in files], [f["path"] for f in helpers]
        if any(x != sorted(x, key=lambda s: s.encode("utf-8")) for x in lists) or len({s.lower() for s in paths}) != len(paths):
            p.append(f"{name}: paths must be sorted and unique, ignoring case")
        if f"skills/{name}/SKILL.md" not in paths:
            p.append(f"{name}: SKILL.md is missing")
        if total > MAX_SKILL:
            p.append(f"{name}: over the {MAX_SKILL} byte cap")
        if not isinstance(e["bundle_sha256"], str) or e["bundle_sha256"] != bundle_sha256(files):
            p.append(f"{name}: bundle_sha256 does not match its file list")
    if got != sorted(got):
        p.append("skills must be sorted by name")
    missing = sorted(set(want) - set(got))
    if missing:
        p.append("live skills missing from the manifest: " + ", ".join(missing))
    if len(got) != len(set(got)):
        p.append("duplicate skill names")
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos-root", action="append", default=[], metavar="DIR",
                    help="a folder holding skill repo checkouts (repeat for more folders)")
    ap.add_argument("--check", action="store_true", help="exit 1 if catalog/manifest.json is invalid or stale")
    args = ap.parse_args(argv)
    catalog = BR.load_catalog()
    roots = [pathlib.Path(r).expanduser().resolve() for r in args.repos_root]
    for r in roots:
        if not r.is_dir():
            print(f"build_manifest: --repos-root is not a folder: {r.name}", file=sys.stderr)
            return 1

    if args.check:
        if not MANIFEST.exists():
            print("build_manifest: catalog/manifest.json is missing", file=sys.stderr)
            return 1
        text = MANIFEST.read_text(encoding="utf-8")
        try:
            manifest = json.loads(text)
        except json.JSONDecodeError:
            print("build_manifest: catalog/manifest.json is not valid JSON", file=sys.stderr)
            return 1
        problems = validate(manifest, catalog)
        if not problems and dumps(manifest) != text:
            problems.append("catalog/manifest.json is not in canonical form (rebuild it)")
        if not problems and roots:
            try:
                fresh = dumps(build(catalog, roots))
            except ManifestError as e:
                problems.append(str(e))
            else:
                if fresh != text:
                    problems.append("catalog/manifest.json is stale: a skill repo moved or its files changed. "
                                    "Run python3 tools/build_manifest.py --repos-root <dir> ...")
        if problems:
            print("build_manifest: check failed:\n  " + "\n  ".join(problems), file=sys.stderr)
            return 1
        tier = "offline and full rebuild" if roots else "offline only (no --repos-root, hashes not re-read)"
        print(f"build_manifest: up to date ({len(manifest['skills'])} live skills; {tier})", file=sys.stderr)
        return 0

    if not roots:
        print("build_manifest: give at least one --repos-root to build (or --check)", file=sys.stderr)
        return 1
    try:
        manifest = build(catalog, roots)
    except ManifestError as e:
        print(f"build_manifest: refused:\n  {e}", file=sys.stderr)
        return 1
    problems = validate(manifest, catalog)
    if problems:
        print("build_manifest: built manifest is invalid:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    MANIFEST.write_text(dumps(manifest), encoding="utf-8")
    n = sum(len(e["files"]) for e in manifest["skills"])
    print(f"build_manifest: wrote catalog/manifest.json ({len(manifest['skills'])} live skills, {n} files)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
