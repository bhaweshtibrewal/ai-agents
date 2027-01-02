#!/usr/bin/env python3
"""Tests for the --seo-only mode of tools/apply_seo.py and the composed search values. Plain asserts, standard library only.

Run: python3 -I tests/test_apply_seo.py   (exit 0 when every test passes)

Each test builds a throwaway skill repo in a temp folder: an older README with a hand-written section and a
hand-written FAQ entry, an llms.txt with an extra line, a CITATION.cff and a repo-meta.json. The SEO mode must change
only its own blocks and keep every other line, in order.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import pathlib
import re
import sys
import tempfile
import traceback

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("apply_seo", ROOT / "tools" / "apply_seo.py")
seo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seo)
nt = seo.nt

TMP = tempfile.TemporaryDirectory()
NAME = "demo-reviewer-agent"
TITLE = "Demo Reviewer Agent"
OLD_DEF = (f"**{TITLE}** is a free, open-source AI agent skill for Claude Code and any coding agent that reads "
           "`AGENTS.md`. It reviews drafts against a checklist and writes one fix list.")
HAND_SECTION = ["## Field notes", "", "Hand-written: keep this line exactly.", "", "- and this bullet"]
HAND_FAQ = ["### Does it send anything anywhere?", "", "No. It only reads local files."]
README = "\n".join([
    "<p align=\"center\">banner</p>", "", f"# {TITLE}: AI draft reviewer", "", OLD_DEF, "", "[badges]", "",
    "> **Part of Bhawesh Tibrewal's AI Crew**", "", "## Quick install", "", "```bash", f"npx skills add owner1/{NAME}", "```", "",
    seo.QUICK_OLD, "", "## What it does", "", "1. Reads the draft.", "2. Writes the fix list.", "",
    *HAND_SECTION, "", "## FAQ", "", f"### What is {TITLE}?", "", "A reviewer.", "",
    f"### Does {TITLE} work outside Claude Code?", "", "Old answer.", "", *HAND_FAQ, "",
    f"### Is {TITLE} free?", "", "Yes.", "", "## Install", "", seo.INSTALL5_OLD, "", "## Licence", "", "Apache-2.0.", "",
])
LLMS = "\n".join([f"# {TITLE}", "", "> old summary", "", "Made by someone.", "", "## Docs", "",
                  "- [README](x): what it does", "- [helper.py](y): standard-library helper script", "",
                  "## Optional", "", "- [LICENSE](z)", ""])
CFF = "\n".join(["cff-version: 1.2.0", 'title: "Demo Reviewer Agent"', "version: \"0.1.0\"", "date-released: 2026-12-30",
                 "keywords:", '  - "AI draft reviewer"', '  - "draft review checklist"', ""])
META = {"description": "old", "homepage": "https://example.invalid/hub", "topics": ["old"], "social_preview": "assets/x.png"}
CATALOG_ENTRY = {
    "name": NAME, "title": TITLE, "repo": f"owner1/{NAME}", "area": "product", "status": "live", "version": "0.1.0",
    "type": "crew", "description": "Reviews drafts against a checklist and writes one fix list.",
    "keywords": ["AI draft reviewer", "draft review checklist", "fix list"],
    "topics": ["draft-review", "editing", "checklist", "ai-agent", "claude-code", "claude-skills", "open-source", "xtarvrse"],
    "seo_description": "Demo Reviewer Agent: AI draft reviewer.", "tagline": "Review drafts",
}


def make_repo(root: pathlib.Path, entry_type: str = "crew") -> tuple[pathlib.Path, dict]:
    repo = root / NAME
    (repo / ".claude-plugin").mkdir(parents=True)
    (repo / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": NAME, "version": "0.1.0"}), encoding="utf-8")
    (repo / "skills" / NAME).mkdir(parents=True)
    (repo / "skills" / NAME / "SKILL.md").write_text(f"---\nname: {NAME}\ndescription: Reviews drafts.\n---\n# {TITLE}\n", encoding="utf-8")
    (repo / "README.md").write_text(README, encoding="utf-8")
    (repo / "llms.txt").write_text(LLMS, encoding="utf-8")
    (repo / "CITATION.cff").write_text(CFF, encoding="utf-8")
    (repo / ".github").mkdir()
    (repo / ".github" / "repo-meta.json").write_text(json.dumps(META, indent=2) + "\n", encoding="utf-8")
    cat = root / "skills.json"
    entry = dict(CATALOG_ENTRY, type=entry_type)
    cat.write_text(json.dumps({"maker": {"name": "Test Maker"}, "skills": [entry]}), encoding="utf-8")
    return repo, seo.load_catalog([str(cat)])


def run(repo: pathlib.Path, catalog: dict, dry: bool = False) -> dict:
    with contextlib.redirect_stderr(io.StringIO()):
        return seo.apply_seo_only(repo, catalog, "2026-12-30", dry)


def fresh(entry_type: str = "crew") -> tuple[pathlib.Path, dict]:
    root = pathlib.Path(tempfile.mkdtemp(dir=TMP.name))
    return make_repo(root, entry_type)


def is_subsequence(small: list[str], big: list[str]) -> bool:
    it = iter(big)
    return all(any(x == y for y in it) for x in small)


def test_readme_keeps_every_other_line_in_order() -> None:
    repo, cat = fresh()
    run(repo, cat)
    new = (repo / "README.md").read_text(encoding="utf-8").split("\n")
    managed = {f"# {TITLE}: AI draft reviewer", OLD_DEF, *seo.QUICK_OLD.split("\n"), *seo.INSTALL5_OLD.split("\n"),
               f"### Does {TITLE} work outside Claude Code?", "Old answer."}
    kept = [x for x in README.split("\n") if x not in managed and x.strip()]
    assert is_subsequence(kept, new), "a line outside the SEO blocks was dropped or moved"
    text = "\n".join(new)
    for line in HAND_SECTION + HAND_FAQ:
        assert line in new, f"hand-written line lost: {line!r}"
    assert "## Field notes" in text and text.index("## Field notes") < text.index("## FAQ")


def test_readme_blocks_written() -> None:
    repo, cat = fresh()
    run(repo, cat)
    text = (repo / "README.md").read_text(encoding="utf-8")
    assert text.count("## Use it with") == 1
    assert text.index("## Field notes") < text.index("## Use it with") < text.index("## FAQ")
    assert f"Does {TITLE} work outside Claude Code?" not in text
    for q, _ in seo.seo_faq({"title": TITLE, "name": NAME}):
        assert text.count(f"### {q}") == 1, f"FAQ entry missing or doubled: {q}"
    assert text.index(f"### What is {TITLE}?") < text.index(f"### Does {TITLE} work with my AI assistant?") < text.index("### Does it send anything anywhere?")
    assert seo.PLATFORM_LINE in text and "It reviews drafts against a checklist" in text
    assert seo.QUICK_NEW in text and seo.QUICK_OLD not in text
    assert seo.INSTALL5_NEW.format(name=NAME) in text
    assert nt.names(text) == [], f"an AI tool is named: {nt.names(text)}"  # his rule, 1 Jan 2027


def test_second_run_changes_nothing() -> None:
    repo, cat = fresh()
    run(repo, cat)
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    r = run(repo, cat)
    assert r["written"] == [], f"second run wrote {r['written']}"
    assert before == {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}


def test_dry_run_writes_nothing_and_prints_diff() -> None:
    repo, cat = fresh()
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    r = run(repo, cat, dry=True)
    assert before == {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    assert "+## Use it with" in r["diff"] and set(r["written"]) == {"README.md", "llms.txt", "CITATION.cff", ".github/repo-meta.json"}


def test_llms_keeps_extra_lines() -> None:
    repo, cat = fresh()
    run(repo, cat)
    text = (repo / "llms.txt").read_text(encoding="utf-8")
    assert "- [helper.py](y): standard-library helper script" in text and "Made by someone." in text
    assert "> old summary" not in text and "any AI assistant or agent" in text.split("\n")[2]
    assert text.index("## Use it with") < text.index("## Docs")


def test_citation_only_keywords_change() -> None:
    repo, cat = fresh()
    run(repo, cat)
    text = (repo / "CITATION.cff").read_text(encoding="utf-8")
    assert text.startswith(CFF.split("keywords:")[0])
    kws = re.findall(r'^  - "(.*)"$', text, re.M)
    assert kws[:2] == ["AI draft reviewer", "draft review checklist"]
    for k in ("AI agent skill", "AI assistant skill", "coding agent skill", "AGENTS.md"):
        assert k in kws
    assert len(kws) == len({k.lower() for k in kws})


def test_meta_keeps_other_keys() -> None:
    repo, cat = fresh()
    run(repo, cat)
    meta = json.loads((repo / ".github" / "repo-meta.json").read_text(encoding="utf-8"))
    assert meta["homepage"] == META["homepage"] and meta["social_preview"] == META["social_preview"]
    assert meta["description"].startswith(f"{TITLE}: AI draft reviewer, an AI agent skill for any AI assistant or agent")
    assert meta["topics"][:3] == ["draft-review", "editing", "checklist"] and meta["topics"][-1] == "xtarvrse"


def test_no_html_comment_or_em_dash_added() -> None:
    repo, cat = fresh()
    run(repo, cat)
    for rel in ("README.md", "llms.txt", "CITATION.cff", ".github/repo-meta.json"):
        text = (repo / rel).read_text(encoding="utf-8")
        assert "<!--" not in text, rel
        assert chr(0x2014) not in text, rel


def test_hand_written_definition_kept() -> None:
    repo, cat = fresh()
    readme = repo / "README.md"
    hand = "This reviewer was written by hand and must stay."
    readme.write_text(readme.read_text(encoding="utf-8").replace(OLD_DEF, hand), encoding="utf-8")
    r = run(repo, cat)
    text = readme.read_text(encoding="utf-8")
    assert hand in text and text.count(seo.PLATFORM_LINE) == 1 and "local agents included" in seo.PLATFORM_LINE  # the platform line is written tool-neutral
    assert any("hand-written" in n for n in r["notes"])


def test_repo_missing_from_catalogue_is_skipped() -> None:
    repo, _ = fresh()
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    r = run(repo, {})
    assert r["written"] == [] and any("not in the catalogue" in n for n in r["notes"])
    assert before == {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}


def test_faq_section_added_when_missing() -> None:
    repo, cat = fresh()
    readme = repo / "README.md"
    text = readme.read_text(encoding="utf-8")
    start, end = text.index("## FAQ"), text.index("## Install")
    readme.write_text(text[:start] + text[end:], encoding="utf-8")
    r = run(repo, cat)
    new = readme.read_text(encoding="utf-8")
    assert new.count("## FAQ") == 1 and new.index("## Use it with") < new.index("## FAQ") < new.index("## Install")
    assert f"### Does {TITLE} work with my AI assistant?" in new and any("FAQ" in n for n in r["notes"])
    assert run(repo, cat)["written"] == []


def test_marketplace_route_adds_the_marketplace_first() -> None:
    repo, cat = fresh()
    run(repo, cat)
    text = (repo / "README.md").read_text(encoding="utf-8")
    row = next(x for x in text.split("\n") if x.startswith("| An assistant with a plugin marketplace |"))
    assert row.index("/plugin marketplace add") < row.index(f"/plugin install {NAME}@bhaweshtibrewal")


def test_operating_mode_is_skipped() -> None:
    repo, cat = fresh("operating-mode")
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    r = run(repo, cat)
    assert r["written"] == [] and r["notes"]
    assert before == {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}


def test_every_catalog_entry_fits_github_limits() -> None:
    data = json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))
    for s in data["skills"]:
        if s.get("type", "crew") != "crew":
            continue
        title, kw = s["title"], s.get("keywords") or [title]
        desc = seo.compose_description(title, kw[0], s["description"], bool(s.get("keywords")))
        assert len(desc) <= 350, f"{s['name']}: description {len(desc)} chars"
        assert "AI agent skill" in desc and seo.PLATFORM_LIST in desc, s["name"]
        assert chr(0x2014) not in desc, s["name"]
        topics = seo.compose_topics([t.lower() for t in s.get("topics", [])], s["name"])
        assert len(topics) <= 20 and len(set(topics)) == len(topics), s["name"]
        assert all(seo.TOPIC_RE.fullmatch(t) for t in topics), s["name"]
        assert set(seo.PLATFORM_TOPICS) <= set(topics), s["name"]


def main() -> int:
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except Exception as e:  # noqa: BLE001 - report every failure, keep going
                failures += 1
                print(f"FAIL {name}: {e}")
                traceback.print_exc()
    print(f"{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
