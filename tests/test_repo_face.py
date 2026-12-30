#!/usr/bin/env python3
"""Tests for tools/repo_face.py, face_spec.py and crew_face.py. Run: python3 -I tests/test_repo_face.py"""
import json
import pathlib
import sys
import tempfile

HUB = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB / "tools"))
import crew_face as cf  # noqa: E402
import face_spec as fs  # noqa: E402
import repo_face as rf  # noqa: E402

OLD = "xtarvrse-" + "skills"
README = f"""<div align="center">

# X Agent: does x

</div>

**X Agent** does x. See [Install](#install).

## What it does

Things.

## First run

```bash
## not a heading
```

## Install

/plugin marketplace add {rf.OWNER}/{OLD}
/plugin install x-agent@{OLD}

## Odd one

Kept.

## Licence

Apache.
"""


def test_rename():
    out = rf.rename(README)
    assert OLD not in out and f"add {rf.HUB_REPO}" in out and f"x-agent@{rf.MARKET}" in out


def test_readme_keeps_everything():
    old = rf.rename(README)
    spec = {"agent": "x-agent", "promise": "It does x.", "demo": {"alt": "A run."}, "rows": []}
    new = rf.readme(old, spec, {"title": "X Agent", "tagline": "Does x", "badges": [], "row_w": 470}, HUB)
    assert rf.lost(old, new) == []
    assert "## Quick install" in new and "<b>More</b>" in new and "<b>First run</b>" in new
    assert rf.lost(old, new.replace("Kept.", "")) == ["text: Kept."]


def test_wont_line_comes_from_the_agent():
    d = "Use when x. Does y. Not for writing the pages (use content-writer-agent) or for screens (use app-frontend-engineer-agent)."
    line = rf.wont({"description": d})[0]
    assert line.startswith("**What it won't do:** writing the pages (use the [Content Writer Agent](https://github.com/")
    assert ") or screens (use the [" in line and "or for" not in line and line.endswith(").")
    assert rf.wont({"description": d, "wont": "push."})[0] == "**What it won't do:** push."
    assert rf.wont({"description": "Use when x."}) == []


def test_window_title_never_meets_its_label():
    small = 40 + 50 * 14 * .602
    assert cf.window_title("qa-agent · run.py", small) == "qa-agent · run.py"
    assert cf.window_title("sales-development-representative-agent · sequence_check.py", small) == "sequence_check.py"
    cut = cf.window_title("a" * 60, small)
    assert 42 + len(cut) * 7.83 < small - 20 - 12 * 8.2


def test_only_the_first_cursor_waits_on_screen():
    svg = cf.term_svg([{"note": "n", "cmd": "ls", "out": ["a"], "exit": 0}, {"cmd": "pwd", "out": ["b"], "exit": 0}], "t", "#fff", 30, 14)
    assert "animation-delay:-" in svg and svg.index("animation-delay") < svg.index("prefers-reduced-motion")  # first frame = the finished run
    frames = rf.re.findall(r"@keyframes c\d+\{0%,[\d.]+%\{transform:translateX\(0\);opacity:(\d)", svg)
    assert frames == ["1", "0"], frames


def test_a_long_note_wraps():
    svg = cf.term_svg([{"note": "a note that is a good deal longer than one phone line", "cmd": "ls", "out": []}], "t", "#fff", 30, 14, False)
    assert svg.count(">#") >= 2 and all(len(l) <= 30 for l in rf.re.findall(r">(# [^<]*)<", svg))


def test_inbox_is_the_hub():
    old = "- GitHub route: the user forks https://github.com/o/x-agent and opens a pull request that adds the\n  text to `skills/x-agent/references/crew-learnings.md`. Never.\n- The maker reviews."
    new = rf.improve_route(old, "x-agent")
    assert rf.HUB_URL in new and "learnings/x-agent.md" in new and "crew-learnings" not in new and new.endswith("- The maker reviews.")


def test_a_gate_without_its_tool_is_skipped_not_passed():
    assert rf.skipped({"gitleaks": []}) == ["skill format"]


def test_legal_lines():
    line = f"The AI Crew, Copyright 2026 {rf.MAKER}."
    assert (HUB / "NOTICE").read_text(encoding="utf-8").startswith(line) and line in (HUB / "README.md").read_text(encoding="utf-8")
    mark = (HUB / "TRADEMARK.md").read_text(encoding="utf-8")
    assert f'"Xtarvrse", "The AI Crew by {rf.MAKER}", "Xtarvrse Labs" and the Xtarvrse logo' in mark


def test_props_are_pinned_and_distinct():
    skills = cf.catalogue()
    props = cf.assign_props(skills)
    assert all(s.get("prop") for s in skills), "run tools/crew_face.py pin"
    assert len({(s["area"], props[s["name"]]) for s in skills}) == len(skills)
    more = cf.assign_props(skills + [{"name": "aaa-new-agent", "area": skills[0]["area"]}])
    assert all(more[k] == v for k, v in props.items())


def test_quotes_must_be_real():
    text = fs.flat("- The **first** line\n  goes on.\n- `code` here")
    assert fs.check_quote("The first line goes on.", text) is None
    assert fs.check_quote("code here", text) is None
    assert fs.check_quote("The first line stops.", text) and fs.check_quote("The first li", text)


def test_runs_cannot_leave_the_copy():
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        repo, folder, mark = base / "repo", base / "spec", pathlib.Path.home() / ".face-spec-test-marker"
        repo.mkdir(), folder.mkdir()
        spec = {"agent": "x", "cwd": "root", "runs": {"a": {"cmd": f"touch '{mark}'; echo $HOME | grep -c {pathlib.Path.home().name}"}, "b": {"cmd": "touch made && ls"}}}
        got = fs.capture_once(spec, folder, repo)
        assert got["b"]["out"] == ["made"] and not (repo / "made").exists()
        if fs.sandbox(base, False):
            assert not mark.exists()
        assert got["a"]["exit"] == 1


if __name__ == "__main__":
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        fn()
        print("ok  ", name)
