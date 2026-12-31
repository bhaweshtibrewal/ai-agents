#!/usr/bin/env python3
"""A change from outside survives the next build of the page. No network, no real agent, throwaway repos only."""
import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile

HUB = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB / "tools"))
import bring_back as bb  # noqa: E402
import repo_face as rf  # noqa: E402

A = "x-agent"
OURS, ASHA = ("@".join((n, "users.noreply.github.com")) for n in ("1+" + rf.OWNER, "77+asha-example"))
SPEC = {"agent": A, "promise": "It does the first thing for you.", "description": "Use when x is late. Not for y.", "demo": {"alt": "A run of the thing.", "runs": ["a"]},
        "runs": {"a": {"cmd": "ls the first row says it"}}, "rows": [{"title": "One title & more", "sentence": "The first row says it.", "runs": ["a"]}]}
META = {"title": "X Agent", "tagline": "Does x", "badges": [], "row_w": 470}
SKILL = "---\nname: x-agent\ndescription: >-\n  Use when x is late. Not for y.\n---\n\n# X\n\n- Count the days before you write.\n- Keep it short and plain.\n"


def g(repo, *a, who=(rf.MAKER, OURS)):
    env = dict(os.environ, GIT_AUTHOR_NAME=who[0], GIT_AUTHOR_EMAIL=who[1], GIT_COMMITTER_NAME=who[0], GIT_COMMITTER_EMAIL=who[1], GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True, env=env).stdout.strip()


@contextlib.contextmanager
def crew():
    """GitHub (a bare repo), our checkout, a stranger's copy, our specs and our list of helpers."""
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        hubfile, helpers = t / "hub/catalog/helpers.json", bb.HELPERS
        hubfile.parent.mkdir(parents=True)
        hubfile.write_text(json.dumps({"helpers": {}, "let_go": []}))
        (t / "specs" / A).mkdir(parents=True)
        (t / "specs" / A / "spec.json").write_text(json.dumps(SPEC))
        ours = t / "workers" / A
        (ours / "skills" / A).mkdir(parents=True)
        (ours / "skills" / A / "SKILL.md").write_text(SKILL)
        (ours / "AGENTS.md").write_text("# X\n\n- Count the days before you write.\n")
        (ours / "CHANGELOG.md").write_text("# Changelog\n\n## 0.1.0\n\n- First.\n")
        (ours / "README.md").write_text(page(SPEC, "# X Agent: x\n\nLead.\n\n## FAQ\n\nA line kept in the fold.\n\n## Licence\n\nApache.\n"))
        g(t, "init", "-q", "-b", "main", str(ours)), g(ours, "add", "-A"), g(ours, "commit", "-qm", "v0.1.0")
        g(t, "clone", "-q", "--bare", str(ours), str(t / "github.git")), g(ours, "remote", "add", "origin", str(t / "github.git"))
        g(t, "clone", "-q", str(t / "github.git"), str(t / "stranger"))
        g(ours, "config", "user.name", rf.MAKER), g(ours, "config", "user.email", OURS)
        old_env, bb.HELPERS, old_people = os.environ.get("CREW_WORKERS"), hubfile, rf.people
        rf.people = lambda: json.loads(hubfile.read_text())
        os.environ["CREW_WORKERS"] = str(t / "workers")
        try:
            yield t, ours, t / "stranger"
        finally:
            bb.HELPERS, rf.people = helpers, old_people
            os.environ.pop("CREW_WORKERS") if old_env is None else os.environ.update(CREW_WORKERS=old_env)


def page(spec, old):
    return rf.readme(rf.unface(old, f"{rf.OWNER}/{A}"), spec, META, HUB)


def edit(repo, file, a, b, subject="Say it better (#7)", who=("Asha Example", ASHA)):
    p = repo / file
    assert a in p.read_text(), (file, a)
    p.write_text(p.read_text().replace(a, b))
    g(repo, "add", "-A"), g(repo, "commit", "-qm", subject, who=who), g(repo, "push", "-q", "origin", "HEAD:main")


def built(t, ours):
    """The next build as repo_face makes it: the page from the spec, the description from the spec, the rest as it is."""
    out = t / "built"
    subprocess.run(["rm", "-rf", str(out)], check=True)
    subprocess.run(["cp", "-R", str(ours), str(out)], check=True)
    spec = json.loads((t / "specs" / A / "spec.json").read_text())
    (out / "README.md").write_text(page(spec, (ours / "README.md").read_text()))
    s = out / "skills" / A / "SKILL.md"
    s.write_text(rf.re.sub(r"^description:.*?(?=^\S)", lambda _: f"description: >-\n  {spec['description']}\n", s.read_text(), count=1, flags=rf.re.M | rf.re.S))
    return out


def run(t, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return bb.bring(A, t / "specs", **k)


def test_today_a_changed_row_is_lost_and_the_gate_sees_it():
    with crew() as (t, ours, stranger):
        edit(stranger, "README.md", "The first row says it.", "The first row says it in plain words.")
        g(ours, "pull", "-q", "--ff-only", "origin", "main")
        bad = rf.outside_words(ours, built(t, ours))
        assert any("would be lost" in x and "plain words" in x for x in bad) and any("would come back" in x for x in bad), bad


def test_brought_back_it_stays():
    with crew() as (t, ours, stranger):
        edit(stranger, "README.md", "The first row says it.", "The first row says it in plain words.")
        edit(stranger, "README.md", "One title &amp; more", "One title &amp; two more")
        edit(stranger, f"skills/{A}/SKILL.md", "Use when x is late.", "Use when x is late or lost.")
        edit(stranger, f"skills/{A}/SKILL.md", "Count the days before you write.", "Count the working days before you write.")
        assert run(t, write=True) == []
        spec = json.loads((t / "specs" / A / "spec.json").read_text())
        assert spec["rows"][0]["sentence"] == "The first row says it in plain words." and spec["rows"][0]["title"] == "One title & two more"
        assert spec["description"] == "Use when x is late or lost. Not for y." and spec["runs"] == SPEC["runs"]
        assert "working days" in (ours / "AGENTS.md").read_text()
        out = built(t, ours)
        assert rf.outside_words(ours, out) == []
        said = (out / "README.md").read_text()
        assert "**Made better by:**" in said and "[Asha Example](https://github.com/asha-example): Say it better" in said and "/pull/7)" in said
        assert "Thanks to Asha Example, pull request 7." in (ours / "CHANGELOG.md").read_text()
        assert g(ours, "log", "origin/main", "-1", "--format=%an") == "Asha Example", "the credit stays with the person"
        assert g(ours, "status", "--porcelain") == ""
        assert run(t, write=True) == [], "a second run finds nothing new"
        assert (ours / "CHANGELOG.md").read_text().count("Thanks to Asha") == 4


def test_show_writes_nothing():
    with crew() as (t, ours, stranger):
        edit(stranger, "README.md", "The first row says it.", "The first row says it in plain words.")
        was = g(ours, "rev-parse", "HEAD")
        run(t)
        assert g(ours, "rev-parse", "HEAD") == was and json.loads((t / "specs" / A / "spec.json").read_text()) == SPEC


def test_a_kept_part_needs_no_spec():
    with crew() as (t, ours, stranger):
        edit(stranger, "README.md", "A line kept in the fold.", "A better line in the fold.")
        g(ours, "pull", "-q", "--ff-only", "origin", "main")
        assert rf.outside_words(ours, built(t, ours)) == []


def test_shared_files_are_named():
    with crew() as (t, ours, stranger):
        (stranger / "tools").mkdir()
        (stranger / "tools/check_repo.py").write_text("print('a better lint')\n")
        g(stranger, "add", "-A"), g(stranger, "commit", "-qm", "Lint", who=("Asha", "@".join(("a", "example.org")))), g(stranger, "push", "-q", "origin", "HEAD:main")
        login, bb.login_of = bb.login_of, lambda *a: ""
        try:
            assert any("tools/check_repo.py" in x for x in run(t, write=True))
        finally:
            bb.login_of = login


def test_let_go_and_own_commits_do_not_count():
    with crew() as (t, ours, stranger):
        edit(ours, "README.md", "The first row says it.", "Our own other words here.", who=(rf.MAKER, "@".join(("x", "example.org"))))
        assert rf.outside_words(ours, built(t, ours)) == []
        g(stranger, "pull", "-q", "--ff-only")
        edit(stranger, "README.md", "Our own other words here.", "Words from outside we replace.")
        g(ours, "pull", "-q", "--ff-only", "origin", "main")
        assert rf.outside_words(ours, built(t, ours))
        bb.HELPERS.write_text(json.dumps({"helpers": {}, "let_go": [g(ours, "rev-parse", "HEAD")]}))
        assert rf.outside_words(ours, built(t, ours)) == []


def test_a_checkout_with_changes_is_refused():
    with crew() as (t, ours, stranger):
        (ours / "AGENTS.md").write_text("half done")
        try:
            run(t, write=True)
        except bb.Stop as e:
            assert "has changes" in str(e)
        else:
            raise AssertionError("not refused")


def test_words_from_outside_carry_no_markup():
    assert bb.plain("Fix <b>it</b> [x](https://evil.example) @team\nnow", 99) == "Fix bit/b x( team now"


if __name__ == "__main__":
    bad = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_"):
            try:
                f()
                print("ok  ", n)
            except Exception as e:
                import traceback
                traceback.print_exc()
                bad += 1
                print("FAIL", n, e)
    sys.exit(1 if bad else 0)
