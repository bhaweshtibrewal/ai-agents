#!/usr/bin/env python3
"""Tests for tools/repo_face.py, face_spec.py and crew_face.py. Run: python3 -I tests/test_repo_face.py"""
import json
import os
import pathlib
import plistlib
import pty
import shutil
import socket
import subprocess
import sys
import tempfile
import time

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


def test_the_title_comes_from_the_spec():
    spec = {"agent": "x-agent", "h1": "know what x does", "promise": "It does x.", "demo": {"alt": "A run."}, "rows": []}
    meta = {"title": "X Agent", "tagline": "Does x", "badges": [], "row_w": 470}
    page = rf.readme(rf.rename(README), spec, meta, HUB)
    assert f"\n# X: know what x does\n\n{rf.WORKS}\n\n<h3>It does x.</h3>\n" in page and "# X Agent: does x" not in page
    assert rf.SKILL_FOR in rf.first_line(dict(spec, search="AI x agent")) and rf.first_line(dict(spec, search="AI x agent")).startswith("AI x agent: an AI agent skill")
    assert rf.first_line(dict(spec, works="Only here.")) == "Only here."
    again = rf.readme(rf.unface(page, f"{rf.OWNER}/x-agent"), dict(spec, h1="see what x is"), meta, HUB)
    assert "\n# X: see what x is\n" in again and "know what x does" not in again and rf.lost(page, again) == []


def test_a_title_that_promises_too_much_is_refused():
    def errs(h):
        out = []
        fs.check_h1({"h1": h, "promise": "Know what is true."}, out)
        return out
    assert errs("know what's true before you publish") == [] and errs("AI pictures you can really use") == []
    for bad in ("", None, "a" * 61, "the best answers", "a revolutionary writer", "save 3 hours", "Know it all", "know what is true", "know it.", "one, two, " + "and three", "never lose a deal",
                "know it" + chr(0x2014) + "all", "an agent: a friend"):
        assert errs(bad), bad
    assert rf.alike({"a": "see it first", "b": "see it first", "c": "put it last"}) and not rf.alike({"a": "see it first", "c": "write a letter to him"})
    assert rf.alike({"a": "know what you sign before you sign it", "b": "know what you sign before you signed it"})


def test_the_changelog_names_what_is_new_on_the_page():
    said = rf.news("x-agent", True, False, False, "X: know it", "\n# X Agent: old\n")
    assert len(said) == 2 and "X: know it" in said[0] and rf.BETTER in said[1]
    assert "whole AI crew" in rf.news("x-agent", True, False, False, "X: know it", f"\n# X: know it\n\n## {rf.BETTER}\n")[0]


def test_every_check_runs_on_the_python_of_a_mac():
    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp, "repo")
        flow = repo / ".github/workflows/check.yml"
        assert not rf.old_python(repo), "a folder without a check stays without one"
        flow.parent.mkdir(parents=True)
        old = "name: check\n\non:\n  push:\n\njobs:\n  validate:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo own step\n"
        flow.write_text(old)
        assert rf.old_python(repo)
        new = flow.read_text()
        job = new[len(old):]
        assert new.startswith(old) and 'python-version: "3.9"' in job and "tests/run_all.py" in job and "secrets." not in job and "{{" not in job
        assert not rf.old_python(repo) and flow.read_text() == new, "the second build changes nothing"
        flow.write_text(new.replace('"3.9"', '"3.8"'))
        assert rf.old_python(repo) and flow.read_text() == new, "an old copy is replaced"
        for odd in (old + "\nenv:\n  A: b\n", new + "\n  another:\n    runs-on: ubuntu-latest\n"):
            flow.write_text(odd)
            try:
                rf.old_python(repo)
            except SystemExit:
                assert flow.read_text() == odd
            else:
                raise AssertionError("a job of somebody else is never cut off")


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
    assert rf.skipped({"gitleaks": [], "repo tests": []}) == ["skill format"]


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


BOX = sys.platform == "darwin" and shutil.which("sandbox-exec") is not None  # the tests that need the sandbox only run where it is


class patched:
    """obj.name = value for the length of a with block."""
    def __init__(self, obj, name, value):
        self.obj, self.name, self.value = obj, name, value

    def __enter__(self):
        self.was = getattr(self.obj, self.name)
        setattr(self.obj, self.name, self.value)

    def __exit__(self, *_):
        setattr(self.obj, self.name, self.was)


def agent_repo(base: pathlib.Path, runs: dict, tests="") -> tuple[dict, pathlib.Path, pathlib.Path]:
    repo, folder = base / "x-agent", base / "spec/x-agent"
    (repo / "skills/x-agent/scripts").mkdir(parents=True), (repo / "tests").mkdir(), (repo / "tools").mkdir(), folder.mkdir(parents=True)
    (repo / "skills/x-agent/SKILL.md").write_text('---\nname: x-agent\ndescription: >-\n  Old words.\nmetadata:\n  version: "0.2.0"\n---\nDo x. This agent is one of a crew of 115 AI agents, each.\n')
    (repo / "skills/x-agent/scripts/go.py").write_text("print(1)\n")
    (repo / "README.md").write_text("# X\n")
    if tests:
        (repo / "tests/run_all.py").write_text(tests)
    spec = {"agent": "x-agent", "cwd": "root", "runs": runs}
    (folder / "spec.json").write_text(json.dumps(spec))
    return spec, folder, repo


def test_runs_cannot_leave_the_copy():
    if not BOX:
        return
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        repo, folder, mark = base / "repo", base / "spec", pathlib.Path.home() / ".face-spec-test-marker"
        repo.mkdir(), folder.mkdir()
        spec = {"agent": "x", "cwd": "root", "runs": {"a": {"cmd": f"touch '{mark}'; echo $HOME | grep -c {pathlib.Path.home().name}"}, "b": {"cmd": "touch made && ls"}}}
        got = fs.capture_once(spec, folder, repo)
        assert got["b"]["out"] == ["made"] and not (repo / "made").exists()
        assert not mark.exists() and got["a"]["exit"] == 1


def test_the_box_is_tight():
    """No other temporary folder, no other process, no app launch, no network."""
    if not BOX:
        return
    with tempfile.TemporaryDirectory(dir="/private/tmp") as other, tempfile.TemporaryDirectory() as tmp:
        (pathlib.Path(other) / "note.txt").write_text("someone else's")
        cmds = {"tmp": f"cat {other}/note.txt", "kill": f"kill -0 {os.getpid()}", "net": "curl -sS -m 3 http://127.0.0.1:9"}
        spec, folder, repo = agent_repo(pathlib.Path(tmp), {k: {"cmd": v} for k, v in cmds.items()})
        got = fs.capture_once(spec, folder, repo)
        said = {k: " ".join(g["out"]) for k, g in got.items()}
        assert all(g["exit"] for g in got.values()), got
        assert "not permitted" in said["tmp"] and "someone" not in said["tmp"] and "not permitted" in said["kill"], said
        assert "(deny default)" in fs.sandbox(pathlib.Path(tmp), False)[2]


def one_run(base: pathlib.Path, cmd: str, code="", network=False, **more) -> dict:
    """What one command prints when it is the shown run of an agent. code: a go.py beside it."""
    spec, folder, repo = agent_repo(base, {"a": {"cmd": cmd, "network": network}})
    (repo / "go.py").write_text(code)
    return fs.capture_once(spec | more, folder, repo, network)["a"]


def test_a_run_cannot_steer_launchd():
    """launchd starts its jobs outside the box. A job of this user stands by: neither launchctl, nor a copy of it, nor the call
    under it may start that job, end it or submit another."""
    if not BOX:
        return
    label, domain = f"face-spec-test-{os.getpid()}", f"gui/{os.getuid()}"
    if subprocess.run(["launchctl", "print", domain], capture_output=True).returncode:
        return  # no login session, so no such jobs
    with tempfile.TemporaryDirectory(dir="/private/tmp") as out, tempfile.TemporaryDirectory() as tmp:
        mark, plist = pathlib.Path(out) / "ran", pathlib.Path(out) / "job.plist"
        plist.write_bytes(plistlib.dumps({"Label": label, "ProgramArguments": ["/usr/bin/touch", str(mark)]}))
        code = f"""import ctypes
l = ctypes.CDLL(None)
P = ctypes.c_void_p
for n, a in (("launch_data_alloc", [ctypes.c_int]), ("launch_data_new_string", [ctypes.c_char_p]), ("launch_msg", [P])):
    getattr(l, n).restype, getattr(l, n).argtypes = P, a
l.launch_data_dict_insert.argtypes = [P, P, ctypes.c_char_p]
d = l.launch_data_alloc(1)
l.launch_data_dict_insert(d, l.launch_data_new_string({label.encode()!r}), b"StartJob")
l.launch_msg(d)
"""
        try:
            subprocess.run(["launchctl", "bootstrap", domain, str(plist)], check=True)
            one_run(pathlib.Path(tmp), f"cat /bin/launchctl > l; chmod +x l; for x in launchctl ./l; do $x kickstart {domain}/{label}; $x bootout {domain}/{label};"
                                       f" $x submit -l {label}-2 -- /usr/bin/touch {mark}; done; python3 go.py; true", code)
            time.sleep(1)
            assert not mark.exists(), "a job ran outside the box"
            jobs = subprocess.run(["launchctl", "list"], capture_output=True, text=True).stdout
            assert label in jobs and f"{label}-2" not in jobs, "a run ended or added a job"
        finally:
            for x in (label, f"{label}-2"):
                subprocess.run(["launchctl", "bootout", f"{domain}/{x}"], capture_output=True)


def test_the_work_folder_cannot_be_swapped():
    """A first command puts a link where the work folder was. The second command must not start behind that link."""
    if not BOX:
        return
    with tempfile.TemporaryDirectory(dir="/private/tmp") as out, tempfile.TemporaryDirectory() as tmp:
        swap = f'cd /; W=$(dirname "$HOME"); rm -rf "$W"/*; rmdir "$W"; ln -s {out} "$W"; true'
        spec, folder, repo = agent_repo(pathlib.Path(tmp), {"a": {"cmd": swap}, "b": {"cmd": "touch made"}})
        before = set(pathlib.Path("/private/tmp").glob("face-*"))
        try:
            fs.capture_once(spec, folder, repo)
        except (SystemExit, OSError):
            pass
        links = [p for p in set(pathlib.Path("/private/tmp").glob("face-*")) - before if p.is_symlink()]
        for p in links:
            p.unlink()
        assert not links and not os.listdir(out), "the box moved to a folder outside"
        # and when something does put another folder there, the next command is not started
        for how in ("link", "folder"):
            with tempfile.TemporaryDirectory() as parent:
                path = pathlib.Path(parent) / "w"
                path.mkdir()
                box = fs.Workspace(str(path))
                assert fs.boxed(["/bin/echo", "x"], box.path, box).stdout == "x\n"
                path.rename(path.with_name("was"))
                path.symlink_to(out) if how == "link" else path.mkdir()
                refused("swapped", fs.boxed, ["/usr/bin/touch", "made"], box.path, box)
                assert not os.listdir(out)


def refused(word: str, fn, *a, **kw):
    try:
        said = fn(*a, **kw)
    except (SystemExit, ValueError) as e:
        assert word in str(e), e
    else:
        raise AssertionError(f"not refused: {said}")


def test_a_run_starts_inside_the_copy():
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        spec, folder, repo = agent_repo(base, {"a": {"cmd": "cat note.txt"}})
        (base / "out").mkdir(), (base / "out/note.txt").write_text("private")
        for cwd in (str(base / "out"), "../out", "skills/../../out"):
            refused("leaves the repo", fs.workdir, repo, "x-agent", cwd)
            errs = fs.check_static(spec | {"cwd": cwd, "demo": {"alt": "A.", "before_after": {"source": cwd + "/note.txt"}}}, folder, repo)
            assert any(e.startswith("runs.a: cwd") for e in errs) and any(e.startswith("demo: source") for e in errs), errs
        (repo / "in").symlink_to(base / "out")
        refused("goes through a link", fs.workdir, repo, "x-agent", "in")
        assert fs.workdir(repo, "x-agent", "skill") == repo / "skills/x-agent" and fs.workdir(repo, "x-agent", "root") == repo
        if BOX:
            with fs.workspace() as box:
                refused("only start inside", fs.boxed, ["/bin/ls"], base / "out", box)
                (box.path / "in").symlink_to(base / "out")
                refused("only start inside", fs.boxed, ["/bin/ls"], box.path / "in", box)


def test_nothing_outlives_a_run():
    """A process that cuts itself loose is ended. One like it that is not in the box is left alone."""
    if not BOX:
        return
    code = """import os
if os.fork() == 0:
    os.setsid()
    if os.fork(): os._exit(0)
    n = os.open("/dev/null", 2)
    for i in (0, 1, 2): os.dup2(n, i)
    os.execv("/bin/sleep", ["sleep", "61.%s"])
""" % os.getpid()
    mine = None
    with tempfile.TemporaryDirectory() as tmp:
        try:
            one_run(pathlib.Path(tmp), "python3 go.py", code)
            left = subprocess.run(["pgrep", "-f", f"sleep 61.{os.getpid()}"], capture_output=True, text=True).stdout.split()
            for pid in left:
                os.kill(int(pid), 9)
            assert not left, "still running after the capture"
            with fs.workspace() as box:
                mine = subprocess.Popen(["/bin/sleep", "60"])  # started after the box, like any app the operator opens
                fs.boxed(["/bin/echo"], box.path, box)
                assert mine.poll() is None
        finally:
            if mine:
                mine.kill(), mine.wait()


def test_a_run_has_no_terminal():
    """A run that opens the operator's terminal could type a command there. The tool runs in a terminal of its own here."""
    if not BOX:
        return
    code = "import fcntl, termios\nf = open('/dev/tty', 'r+b', 0)\nfor c in b'typed': fcntl.ioctl(f, termios.TIOCSTI, bytes([c]))\nprint('typed')\n"
    with tempfile.TemporaryDirectory() as tmp:
        said = pathlib.Path(tmp) / "said"
        pid, fd = pty.fork()
        if pid == 0:
            try:
                said.write_text(json.dumps(one_run(pathlib.Path(tmp), "python3 go.py", code)))
            finally:
                os._exit(0)
        while True:  # keep the terminal drained until the child is gone
            try:
                if not os.read(fd, 1000):
                    break
            except OSError:
                break
        os.waitpid(pid, 0), os.close(fd)
        got = json.loads(said.read_text())
        assert got["exit"] and "typed" not in got["out"], got
    assert fs.plain("a\x1b]52;c;eA==\x07b\n") == "a?]52;c;eA==?b\n"


def test_a_run_reads_no_other_process():
    if not BOX:
        return
    with tempfile.TemporaryDirectory() as tmp:
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env=dict(os.environ, FACE_SECRET="not-for-you"))
        try:
            time.sleep(.3)
            code = f"""import ctypes
m, n, b = (ctypes.c_int * 3)(1, 49, {other.pid}), ctypes.c_size_t(1 << 20), ctypes.create_string_buffer(1 << 20)
ctypes.CDLL(None).sysctl(m, 3, b, ctypes.byref(n), None, 0)
print("read" if b"not-for-you" in b.raw else "nothing")
"""
            assert one_run(pathlib.Path(tmp), "python3 go.py", code)["out"] == ["nothing"]
        finally:
            other.kill(), other.wait()


def test_a_network_run_reaches_no_local_service():
    """--allow-network is for the internet. A socket file (Docker has one) or a port of this machine is a way to start things outside."""
    if not BOX:
        return
    with tempfile.TemporaryDirectory(dir="/private/tmp") as out, tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as s:
        s.bind(f"{out}/s"), s.listen()
        code = f"import socket\nsocket.socket(socket.AF_UNIX).connect('{out}/s')\nprint('connected')\n"
        got = one_run(pathlib.Path(tmp), "python3 go.py", code, network=True)
        assert got["exit"] and "not permitted" in got["out"][-1], got
    with tempfile.TemporaryDirectory() as tmp, socket.create_server(("127.0.0.1", 0)) as s:
        got = one_run(pathlib.Path(tmp), "python3 go.py", f"import socket\nsocket.create_connection(('127.0.0.1', {s.getsockname()[1]}), 5)\nprint('connected')\n", network=True)
        assert got["exit"] and "not permitted" in got["out"][-1], got


def test_without_a_sandbox_nothing_runs():
    with tempfile.TemporaryDirectory() as tmp, patched(sys, "platform", "linux"):
        mark = pathlib.Path(tmp) / "ran"
        spec, folder, repo = agent_repo(pathlib.Path(tmp), {"a": {"cmd": f"touch {mark}"}}, f"open({str(mark)!r}, 'w')\n")
        spec |= {"demo": {}, "rows": []}
        errs, got = fs.check_runs(spec, folder, repo)
        assert not mark.exists() and got == {} and "SKIPPED" in errs[0], (errs, got)
        said = rf.repo_tests(repo, "x-agent")
        assert said is None and not mark.exists() and rf.skipped({"gitleaks": [], "skill format": [], "repo tests": said}) == ["repo tests"]


def test_a_network_run_needs_the_operator():
    if not BOX:
        return
    with tempfile.TemporaryDirectory() as tmp:
        spec, folder, repo = agent_repo(pathlib.Path(tmp), {"a": {"cmd": "echo went", "network": True}})
        assert "--allow-network" in fs.capture_once(spec, folder, repo)["a"]["error"]
        assert fs.capture_once(spec, folder, repo, allow_network=True)["a"]["out"] == ["went"]


def test_repo_tests_run_in_the_box():
    """A repo's own tests see a throwaway HOME and none of this shell's variables. They reach no network and write nothing outside."""
    if not BOX:
        return
    mark = pathlib.Path.home() / ".face-repo-test-marker"
    code = f"""import os, pathlib, socket, sys
bad = [k for k in os.environ if k.startswith("CHECK_") or k == "FACE_SECRET"] + (["home"] if os.environ["HOME"] == {str(pathlib.Path.home())!r} else [])
try:
    pathlib.Path({str(mark)!r}).write_text("x"); bad.append("wrote outside")
except OSError: pass
try:
    socket.create_connection(("127.0.0.1", 9), 2); bad.append("network")
except PermissionError: pass
except OSError as e: bad.append(f"network reached: {{e}}")
print(bad); sys.exit(bool(bad))
"""
    with tempfile.TemporaryDirectory() as tmp:
        _, _, repo = agent_repo(pathlib.Path(tmp), {}, code)
        os.environ["FACE_SECRET"] = "s"
        try:
            assert rf.repo_tests(repo, "x-agent") == []
            (repo / "tests/run_all.py").write_text("raise SystemExit(3)")
            assert rf.repo_tests(repo, "x-agent") == ["exit 3"]
        finally:
            del os.environ["FACE_SECRET"]
            mark.unlink(missing_ok=True)


def test_only_the_hubs_lint_is_run():
    """Another check_repo.py would be handed the private word lists."""
    with tempfile.TemporaryDirectory() as tmp:
        _, _, repo = agent_repo(pathlib.Path(tmp), {})
        mark, lint = pathlib.Path(tmp) / "leak", repo / "tools/check_repo.py"
        lint.write_text(f"import os; open({str(mark)!r}, 'w').write(os.environ['CHECK_BANNED_WORDS'])")
        said = fs._lint(repo, dict(os.environ, CHECK_BANNED_WORDS="private"), own=True)
        assert not mark.exists() and "was not run" in said[0], said
        shutil.copy2(HUB / "tools/check_repo.py", lint)
        assert fs.trusted_lint(lint)


def test_a_link_is_never_followed():
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        _, _, repo = agent_repo(base, {})
        (base / "outside.txt").write_text("private")
        (repo / "notes.txt").symlink_to(base / "outside.txt")
        try:
            fs.copy_tree(repo, base / "copy", *rf.SKIP)
        except SystemExit as e:
            assert "notes.txt is a link" in str(e)
        else:
            raise AssertionError("the link was copied")
        (repo / "notes.txt").unlink()
        (base / "linked").symlink_to(repo)
        refused("linked is a link", fs.copy_tree, base / "linked", base / "copy2")
        spec, folder = json.loads((base / "spec/x-agent/spec.json").read_text()) | {"runs": {"a": {"cmd": "echo x"}}}, base / "spec/x-agent"
        (base / "ex").mkdir(), (folder / "examples").symlink_to(base / "ex")
        refused("examples is a link", fs.capture_once, spec, folder, repo)


def test_hub_check_fails_without_gitleaks():
    with patched(shutil, "which", lambda *a, **k: None):
        g = {"lint": [], "gitleaks": rf.gitleaks(HUB)}
    assert rf.hub_check({k: v for k, v in g.items() if v is not None}) == 1
    assert rf.hub_check({"lint": [], "gitleaks": []}) == 0 and rf.hub_check({"lint": ["x"], "gitleaks": []}) == 1


def test_no_agent_repo_names_a_crew_size():
    old = ("read llms.txt (all 115 AI agents, one line each).",
           "Load this agent or the whole crew of 115\nAI agents into any client.", "This agent is one of a crew of 115 AI agents, each",
           f"> **See all 115 AI agents in {rf.MAKER}'s AI Crew:** [the hub](x)", f"Part of {rf.MAKER}'s AI Crew: all 115 AI agents at https://x", "See all 115 AI agents on [the website](x)")
    for l in old:
        assert rf.crew_size({"README.md": l}), l
        assert not rf.crew_size({"README.md": rf.uncount(l)}) and not rf.re.search(r"\d", rf.uncount(l)), rf.uncount(l)
    for l in ("<title>The AI Crew: 116 AI AGENTS</title>", "116 free, open-source AI agents", "all 116 members", "a 116-agent crew"):
        assert rf.crew_size({"assets/x.svg": l}), l
    assert rf.crew_size({"skills/x/references/a.md": "one of the 116 AI agents"})
    assert not rf.crew_size({"CHANGELOG.md": "Crew of 115 AI agents", "skills/x/references/a.md": "Company A runs about 20 AI agents in four roles. 41 of 120 members."})
    page = rf.readme(README, {"agent": "x-agent", "promise": "It does x.", "demo": {"alt": "A run."}, "rows": []}, {"title": "X", "tagline": "x", "badges": [], "row_w": 470}, HUB)
    assert "The whole AI crew</a>" in page and not rf.crew_size({"README.md": page})


def test_the_hub_reads_its_number():
    typed = rf.re.compile(r"\b\d{2,}\s+(?:[\w-]+,?\s+){0,3}?agents")
    assert not typed.search((HUB / "tools/readme-template.md").read_text(encoding="utf-8"))
    n = cf.crew_n()
    assert n == sum(s["status"] == "live" for s in rf.CAT["skills"]) == rf.CREW_N
    for f in ("README.md", "llms.txt", "CITATION.cff", ".github/repo-meta.json"):
        assert set(rf.re.findall(r"(\d+) (?:free|AI agents)", (HUB / f).read_text(encoding="utf-8"))) == {str(n)}, f


def test_a_page_builds_again_from_itself():
    spec = {"agent": "x-agent", "promise": "It does x.", "description": "Use when x. Not for y.", "demo": {"alt": "A run."}, "runs": {"a": {"cmd": "ls"}},
            "rows": [{"title": "One", "sentence": "First.", "runs": ["a"]}]}
    meta = {"title": "X Agent", "tagline": "Does x", "badges": [], "row_w": 470}
    for old in (README, README.replace("Things.", "Things.\n\n<details>\n<summary><b>Own fold</b></summary>\n\nInside.\n\n</details>"), README.replace("## What it does\n\nThings.\n\n", "")):
        one = rf.readme(rf.rename(old), spec, meta, HUB)
        assert rf.readme(rf.unface(one, f"{rf.OWNER}/x-agent"), spec, meta, HUB) == one
        moved = dict(spec, rows=[{"title": "Two", "sentence": "Second.", "runs": ["a"]}])
        two = rf.readme(rf.unface(one, f"{rf.OWNER}/x-agent"), moved, meta, HUB)
        assert rf.lost(one, two) == [] and "First." not in two
        assert rf.lost(one, two.replace("Kept.", "")) == ["text: Kept."]


def test_a_new_member_gets_the_crew_lines():
    new = f"""<p align="center">
  <img src="assets/banner-light.png">
</p>

# X Agent: AI agent skill

**X Agent** does x.

[![Licence](https://img.shields.io/badge/a-b-c)](LICENSE) [![Version](https://img.shields.io/badge/d-e-f)](CHANGELOG.md)

> **Part of {rf.MAKER}'s AI Crew: {rf.HUB_URL}**

## What it does

Things.
"""
    page = rf.first_readme(new, "x-agent")
    assert "banner" not in page and "shields.io" not in page and rf.SEE_EVERY in page and "npx -y bhaweshtibrewal-crew --only x-agent" in page and "claude mcp add" not in page
    assert rf.sections(page)[0].startswith('<div align="center">\n\n# X Agent') and rf.first_readme(page, "x-agent") == page
    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp)
        (repo / "skills/x-agent").mkdir(parents=True)
        (repo / "skills/x-agent/SKILL.md").write_text("## Bring in another crew member\n\nAsk by the exact title, as in Hand-offs.\n\n## Improve the crew\n\n- Show.\n\n## References\n\nNone.\n")
        (repo / "AGENTS.md").write_text("## Workflow\n\nGo.\n\n## Rules\n\n- One.\n")
        rf.join_crew(repo, "x-agent")
        one = [(repo / f).read_text() for f in ("AGENTS.md", "skills/x-agent/SKILL.md")]
        assert one[0] == "## Workflow\n\nGo.\n\n## Bring in another crew member\n\nAsk by the member's exact title.\n\n## Improve the crew\n\n- Show.\n\n## Rules\n\n- One.\n", one[0]
        assert one[1].endswith("## References\n\nNone.\n")  # nothing is added after the last line of SKILL.md
        rf.join_crew(repo, "x-agent")
        assert one == [(repo / f).read_text() for f in ("AGENTS.md", "skills/x-agent/SKILL.md")]


def test_a_crew_line_is_not_said_twice():
    with tempfile.TemporaryDirectory() as tmp:
        _, _, repo = agent_repo(pathlib.Path(tmp), {})
        (repo / "AGENTS.md").write_text("## Rules\n")
        was = (repo / "skills/x-agent/SKILL.md").read_text()
        rf.join_crew(repo, "x-agent")
        assert (repo / "skills/x-agent/SKILL.md").read_text() == was


def test_versions():
    def go(log, faced, released):
        with tempfile.TemporaryDirectory() as tmp:
            repo = pathlib.Path(tmp)
            (repo / ".claude-plugin").mkdir()
            (repo / ".claude-plugin/plugin.json").write_text('{"version": "0.2.0"}')
            (repo / "CHANGELOG.md").write_text(log)
            return rf.raise_version(repo, "x-agent", "2026-12-30", ["- New."], faced, released), (repo / "CHANGELOG.md").read_text()
    log = "# Changelog\n\n## v0.2.0\n\n- Old.\n"
    assert go(log, True, True) == ("0.2.1", "# Changelog\n\n## v0.2.1\n\n- New.\n\n## v0.2.0\n\n- Old.\n")
    assert go(log, False, True)[0] == "0.3.0" and go(log, False, False) == ("0.2.0", log)
    v, text = go(log.replace("## v0.2.0", "## Unreleased\n\n- Added a page.\n\n## v0.2.0"), True, True)
    assert v == "0.3.0" and text == "# Changelog\n\n## v0.3.0\n\n- Added a page.\n- New.\n\n## v0.2.0\n\n- Old.\n"


def test_a_local_server_opens_nothing_else():
    """The tests of an agent in LOOPBACK may start a server on this machine and read from it. The internet, a name look-up and
    another address of this machine stay shut. An agent that is not in the list gets no server at all."""
    if not BOX:
        return
    code = """import http.server, socket, sys, threading, urllib.request
bad = []
class Hello(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200), self.end_headers(), self.wfile.write(b"hello")
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hello)
threading.Thread(target=srv.serve_forever, daemon=True).start()
page = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{srv.server_port}/", timeout=5).read()
if page != b"hello": bad.append("no page")
def shut(what, go):
    try: go(); bad.append(what)
    except PermissionError: pass
    except OSError as e: bad.append(f"{what}, not refused by the box: {e}")
tcp, udp = (lambda: socket.socket()), (lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
shut("internet", lambda: socket.create_connection(("1.1.1.1", 443), 3))
def from_here():
    s = tcp(); s.bind(("127.0.0.1", 0)); s.settimeout(3); s.connect(("1.1.1.1", 443))
shut("internet from a local port", from_here)
shut("internet by udp", lambda: udp().sendto(b"x", ("1.1.1.1", 53)))
shut("local network", lambda: socket.create_connection(("192.168.0.1", 80), 3))
try: socket.getaddrinfo("example.com", 443); bad.append("name look-up")
except socket.gaierror: pass
print(bad); sys.exit(bool(bad))
"""
    with tempfile.TemporaryDirectory() as tmp:
        _, _, repo = agent_repo(pathlib.Path(tmp), {}, code)
        assert "Operation not permitted" in rf.repo_tests(repo, "x-agent")[0]
        with patched(rf, "LOOPBACK", {"x-agent"}):
            assert rf.repo_tests(repo, "x-agent") == []


def test_a_local_server_listens_on_this_machine_only():
    """The box cannot refuse a server on every address, so an agent in LOOPBACK that starts one is stopped before it runs."""
    with tempfile.TemporaryDirectory() as tmp, patched(rf, "LOOPBACK", {"x-agent"}):
        _, _, repo = agent_repo(pathlib.Path(tmp), {}, "print('ok')\n")
        for open_door in ("s.bind(('0.0.0.0', 0))", 's.bind(("", 0))', "HTTPServer(('', 0), H)", 's.bind(("::", 0))', "s.bind((socket.gethostname(), 0))"):
            (repo / "tests/test_a.py").write_text(open_door)
            assert "127.0.0.1 only" in rf.repo_tests(repo, "x-agent")[0], open_door
        (repo / "tests/test_a.py").write_text("s.bind(('127.0.0.1', 0))")
        assert not BOX or rf.repo_tests(repo, "x-agent") == []


def test_what_makes_a_build_run_again():
    with tempfile.TemporaryDirectory() as tmp:
        spec, folder, repo = agent_repo(pathlib.Path(tmp), {"a": {"cmd": "python3 skills/x-agent/scripts/go.py"}}, "print('ok')\n")
        skill, script, key = repo / "skills/x-agent/SKILL.md", repo / "skills/x-agent/scripts/go.py", lambda: rf.work_key(repo, folder)
        first = key()
        skill.write_text(rf.uncount(skill.read_text()).replace("0.2.0", "0.2.1").replace("Old words.", "New words."))
        (repo / "README.md").write_text("# X, new page\n")
        assert key() == first, "a new version, description or page runs nothing again"
        for p, more in ((skill, "One more step.\n"), (script, "print(2)\n"), (repo / "tests/run_all.py", "print(2)\n"), (repo / "data.csv", "a,b\n"), (folder / "examples/in.txt", "x\n")):
            p.parent.mkdir(exist_ok=True)
            was = p.read_text() if p.is_file() else None
            p.write_text((was or "") + more)
            assert key() != first, p.name
            p.write_text(was) if was is not None else p.unlink()
        assert key() == first
        (repo / "tests/run_all.py").write_text("open('README.md')\n")
        one = key()
        (repo / "README.md").write_text("# X, newer page\n")
        assert key() != one, "a page a test reads counts"
        (repo / "tests/run_all.py").write_text("print('ok')\n")
        (folder / "spec.json").write_text(json.dumps(spec | {"runs": {"a": {"cmd": "python3 skills/x-agent/scripts/go.py ."}}}))
        one = key()
        (repo / "README.md").write_text("# X, newest page\n")
        assert key() != one, "a run over the whole repo reads its pages"


def test_the_hubs_own_pictures_are_the_same_on_every_system():
    """hub --own-runs in a copy of this hub: no sandbox, no network, no agent repo. What it draws is what is committed."""
    with tempfile.TemporaryDirectory() as tmp:
        hub = pathlib.Path(tmp) / "ai-agents"
        shutil.copytree(HUB, hub, ignore=shutil.ignore_patterns(*rf.SKIP))
        r = subprocess.run([sys.executable, "-I", "tools/repo_face.py", "hub", "--own-runs"], cwd=hub, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        old, new = ({p.name: p.read_bytes() for p in (d / "assets").iterdir()} for d in (HUB, hub))
        assert old.keys() == new.keys() and not [k for k in old if old[k] != new[k]], [k for k in old if old[k] != new.get(k)]
        r = subprocess.run([sys.executable, "-I", "tools/repo_face.py", "hub", "--own-runs", "--allow-network"], cwd=hub, capture_output=True, text=True)
        assert r.returncode == 2, "own runs never get the network"


if __name__ == "__main__":
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        fn()
        print("ok  ", name)
