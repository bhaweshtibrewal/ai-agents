"""check_repo fails closed on what it is asked to scan: the right file list, every path name, no entry dropped.

Each test is a regression test for one security-review finding on the hardened lint:
(a) git's list only when the scan root is the work tree top, and 0 scanned files is a failure;
(b) the name check runs on every path, binary and skipped ones included, in git mode and in the walk;
(c) a symlink's path and target are checked and never followed; other odd entries are reported.

Run standalone: python3 -I tests/test_check_repo.py
"""
from __future__ import annotations

import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

HUB = pathlib.Path(__file__).resolve().parent.parent
WORD = "zzprivatezz"
EM = chr(0x2014)
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"


def git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def make(root: pathlib.Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def lint(scan_root: pathlib.Path, tmp: pathlib.Path, words_bytes: bytes | None = None,
         allow: str | None = None, timeout: float | None = None) -> subprocess.CompletedProcess:
    words = tmp / "words.txt"
    words.write_bytes(words_bytes if words_bytes is not None else (WORD + "\n").encode("utf-8"))
    env = {k: v for k, v in os.environ.items() if k not in ("LVA_NOTES", "CHECK_ALLOW_PATTERNS")}
    env["CHECK_BANNED_WORDS"] = str(words)
    if allow is not None:
        (tmp / "allow.txt").write_text(allow, encoding="utf-8")
        env["CHECK_ALLOW_PATTERNS"] = str(tmp / "allow.txt")
    return subprocess.run([sys.executable, "-I", str(HUB / "tools/check_repo.py"), "--generic", "--root", str(scan_root)],
                          capture_output=True, text=True, env=env, timeout=timeout)


def repo(tmp: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    root = tmp / "repo"
    root.mkdir()
    git(root, "init", "-q")
    make(root, files)
    return root


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


# (a) ------------------------------------------------------------------------------------------------------------

def test_a_subfolder_that_git_ignores_is_walked_not_skipped():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = repo(tmp, {".gitignore": "out/\n", "ok.md": "Fine.\n", "out/page.html": f"a {EM} b\n"})
        git(root, "add", "-A")
        r = lint(root / "out", tmp)
        assert r.returncode == 1 and "page.html:1: em-dash" in r.stdout, out(r)


def test_a_subfolder_of_a_repo_scans_its_untracked_files_too():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = repo(tmp, {"ok.md": "Fine.\n", "sub/keep.md": "Fine.\n"})
        git(root, "add", "-A")
        make(root, {"sub/new.md": f"x {EM} y\n"})
        r = lint(root / "sub", tmp)
        assert r.returncode == 1 and "new.md:1: em-dash" in r.stdout, out(r)


def test_a_zero_files_scanned_is_a_failure():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        empty = tmp / "empty"
        empty.mkdir()
        r = lint(empty, tmp)
        assert r.returncode == 1 and "0 files" in r.stderr, out(r)
        only_binary = tmp / "bin"
        only_binary.mkdir()
        (only_binary / "logo.png").write_bytes(PNG)  # a real image header: binary by its content, not its name
        r = lint(only_binary, tmp)
        assert r.returncode == 1, out(r)


def test_a_clean_repo_still_passes():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = repo(tmp, {"ok.md": "Fine.\n", "assets/logo.png": "x"})
        git(root, "add", "-A")
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)


# (b) ------------------------------------------------------------------------------------------------------------

def test_b_a_name_in_a_binary_or_skipped_path_fails_in_git_mode():
    for rel in (f"assets/{WORD}.png", f"node_modules/{WORD}/index.js", f"{WORD}/package-lock.json"):
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            root = repo(tmp, {"ok.md": "Fine.\n", rel: "x\n"})
            git(root, "add", "-A")
            r = lint(root, tmp)
            assert r.returncode == 1 and ": names: [redacted]" in r.stdout and WORD not in out(r), (rel, out(r))


def test_b_a_name_in_a_binary_path_fails_in_the_walk():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n", f"img/{WORD}.png": "x"})
        r = lint(root, tmp)
        assert r.returncode == 1 and ": names: [redacted]" in r.stdout and WORD not in out(r), out(r)


# (c) ------------------------------------------------------------------------------------------------------------

def test_c_a_symlink_target_holding_a_name_fails_even_when_dangling():
    for in_git in (True, False):
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            root = repo(tmp, {"ok.md": "Fine.\n"}) if in_git else tmp / "plain"
            make(root, {"ok.md": "Fine.\n"})
            (root / "docs").mkdir()
            os.symlink(f"../{WORD}.md", root / "docs/link.md")  # target does not exist
            if in_git:
                git(root, "add", "-A")
            r = lint(root, tmp)
            assert r.returncode == 1 and "docs/link.md: names: [redacted]" in r.stdout and WORD not in out(r), (in_git, out(r))


def test_c_a_symlink_to_a_home_folder_fails_and_is_never_followed():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        outside = tmp / "outside.md"
        outside.write_text(f"secret {EM} text\n", encoding="utf-8")
        root = repo(tmp, {"ok.md": "Fine.\n"})
        os.symlink("/" + "Users" + "/someone/notes.md", root / "a.md")
        os.symlink(str(outside), root / "b.md")
        git(root, "add", "-A")
        r = lint(root, tmp)
        assert r.returncode == 1 and "a.md: path: symlink target" in r.stdout, out(r)
        assert "b.md:1: em-dash" not in r.stdout, "the lint read through a symlink to a file outside the repo: " + out(r)


def test_c_a_symlinked_folder_is_checked_in_the_walk():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        os.symlink(f"/tmp/{WORD}", root / "vendor")
        r = lint(root, tmp)
        assert r.returncode == 1 and "vendor: names: [redacted]" in r.stdout, out(r)


def test_c_a_tracked_entry_that_is_not_a_file_is_reported_and_a_deleted_one_is_not():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = repo(tmp, {"ok.md": "Fine.\n", "a.md": "Fine.\n", "gone.md": "Fine.\n"})
        git(root, "add", "-A")
        (root / "a.md").unlink()
        (root / "a.md").mkdir()  # the index says file, the work tree holds a folder
        (root / "gone.md").unlink()  # deleted from the work tree: not a hit
        r = lint(root, tmp)
        assert r.returncode == 1 and "a.md: unreadable: not a regular file" in r.stdout, out(r)
        assert "gone.md" not in r.stdout, out(r)


def test_c_a_root_of_only_symlinks_scans_0_files_and_fails():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        root.mkdir()
        os.symlink("elsewhere.md", root / "a.md")
        r = lint(root, tmp)
        assert r.returncode == 1 and "0 files scanned" in r.stderr, out(r)


# (d) false positives the crew dry run found once every listed file was read (2 Jan 2027) ------------------------

def test_d_iso_date_times_are_not_phone_numbers_but_phones_still_are():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"t.csv": "T-101,question,,2026-10-05 10:10,2026-10-05 11:00\n1\tTest 1\t2026-12-03 08:00:00+00\n"
                             "acc-001,2026-01-06T22:07:00Z\n"})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)
        make(root, {"p.csv": "2026-10-05 10:10,call +44 161 " + "496 0000\n"})
        r = lint(root, tmp)
        assert r.returncode == 1 and "p.csv:1: phone" in r.stdout, out(r)


def test_d_reserved_example_domains_are_not_emails_but_real_looking_ones_are():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"a.csv": "ana@company-a.example,h01@example.com,x@mail.example.org,y@shop.test,z@q.invalid\n"})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)
        make(root, {"b.csv": "ana" + "@company-a.com\n", "c.csv": "ana" + "@example.com.evil.io\n"})
        r = lint(root, tmp)
        assert r.returncode == 1 and "b.csv:1: email" in r.stdout and "c.csv:1: email" in r.stdout, out(r)


def test_d_svg_markup_and_csv_fields_are_not_oxford_commas_but_svg_text_is():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        svg = ('<svg><text font-family="Inter, Helvetica, sans-serif" font-size="17">retypes an invoice, and\n'
               'then files it</text></svg>\n')
        make(root, {"row.svg": svg, "places.csv": 'a,b,0,"free,' + ' or paid"\n'})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)
        make(root, {"bad.svg": '<svg><text font-family="Inter">red, green,' + ' and blue</text></svg>\n'})
        r = lint(root, tmp)
        assert r.returncode == 1 and "bad.svg:1: oxford" in r.stdout, out(r)


def zipbytes(members: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in members.items():
            z.writestr(name, text)
    return buf.getvalue()


def test_d_office_files_are_read_as_zips_and_their_names_are_checked():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        for ext in ("pptx", "docx", "xlsx", "key"):
            (root / f"deck.{ext}").write_bytes(zipbytes({"docProps/core.xml": "<cp:coreProperties><dc:creator>Ana"
                                                          "</dc:creator></cp:coreProperties>", "media/a.png": "x"}))
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)
        (root / f"{WORD}.pptx").write_bytes(zipbytes({"a.xml": "<a/>"}))
        r = lint(root, tmp)
        assert r.returncode == 1 and ": names: [redacted]" in r.stdout and WORD not in out(r), out(r)


def test_d_a_verbatim_licence_file_is_exempt_from_style_checks():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"tools/fonts/Font-OFL.license": "This Font Software is licensed under the SIL Open Font License, Version 1.1.\n"
                                                  "PATENT, TRADEMARK," + " OR OTHER RIGHT\n", "LICENSE": "A, B," + " and C\n"})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)
        make(root, {"notes.md": "A, B," + " and C\n"})
        r = lint(root, tmp)
        assert r.returncode == 1 and "notes.md:1: oxford" in r.stdout, out(r)


# (e) fix round on 31f8023: the ten review findings of 2 Jan 2027 (check_repo-review-findings.md) ----------------

ZW = "\u200b"  # zero-width space, a format (Cf) character
SHY = "\u00ad"  # soft hyphen, also Cf


def leak_free(r: subprocess.CompletedProcess, *variants: str) -> bool:
    text = out(r)
    return all(v not in text for v in (WORD, *variants))


def test_e01_office_members_are_read_for_names_paths_and_phones():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        half = len(WORD) // 2
        cases = {
            "core.docx": {"docProps/core.xml": f"<cp:coreProperties><dc:creator>{WORD}</dc:creator></cp:coreProperties>"},
            # Word splits a run of text across elements: the name is only whole once the tags are gone
            "split.docx": {"word/document.xml": f"<w:p><w:r><w:t>{WORD[:half]}</w:t></w:r><w:r><w:t>{WORD[half:]}</w:t></w:r></w:p>"},
            "link.pptx": {"ppt/slides/_rels/slide1.xml.rels": '<Relationship Target="file:///' + 'Users/someone/a.png"/>'},
            "cell.xlsx": {"xl/sharedStrings.xml": "<sst><si><t>call 98765" + "43210 today</t></si></sst>"},
        }
        for name, members in cases.items():
            (root / name).write_bytes(zipbytes(members))
        (root / "bad.pptx").write_bytes(b"PK\x03\x04 not a real zip")
        # chart values sit in separate elements: separate numbers, never one phone
        (root / "chart.pptx").write_bytes(zipbytes({"ppt/charts/chart1.xml": "<c:pt><c:v>86</c:v></c:pt><c:pt><c:v>94</c:v>"
                                                    "</c:pt><c:pt><c:v>101</c:v></c:pt><c:pt><c:v>112</c:v></c:pt><c:v>121</c:v>"}))
        (root / "plain.docx").write_text(f"not a zip at all {EM} so it is text\n", encoding="utf-8")
        r = lint(root, tmp)
        so = r.stdout
        assert r.returncode == 1 and leak_free(r, WORD[:half] + WORD[half:]), out(r)
        assert "core.docx!docProps/core.xml" in so and "split.docx!word/document.xml" in so, out(r)
        assert "link.pptx!ppt/slides/_rels/slide1.xml.rels:1: path" in so, out(r)
        assert "cell.xlsx!xl/sharedStrings.xml:1: phone" in so, out(r)
        assert "bad.pptx: unreadable" in so and "plain.docx:1: em-dash" in so and "chart.pptx" not in so, out(r)


def test_e02_a_phone_grouped_like_a_date_is_still_a_phone():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"a.md": "call +44 9876-54-" + "32 now\n", "b.md": "ref 1234-56-78-" + "9012\n",
                    "c.md": "at 2026-10-05 9876" + "543210 call\n"})
        r = lint(root, tmp)
        so = r.stdout
        assert "a.md:1: phone" in so and "b.md:1: phone" in so and "c.md:1: phone" in so, out(r)
        make(root, {"a.md": "ok\n", "b.md": "ok\n", "c.md": "from 2026-10-05--2026-10-09, at 2026-10-05T08:00:00+05:30\n"})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)


def test_e03_tracked_files_in_build_folders_and_lock_files_are_read():
    for rel in ("out/page.html", "dist/a.js", "build/b.txt", "node_modules/x/index.js", ".venv/c.py",
                "__pycache__/d.txt", "package-lock.json"):
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            root = repo(tmp, {"ok.md": "Fine.\n", rel: f"text {EM} here\n"})
            git(root, "add", "-A")
            r = lint(root, tmp)
            assert r.returncode == 1 and f"{rel}:1: em-dash" in r.stdout, (rel, out(r))


def test_e04_content_not_the_extension_decides_what_is_binary():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n", "notes.png": f"really text {EM} here\n", "font.woff2": "a /" + "Users/x path\n"})
        (root / "real.png").write_bytes(whole_png() + b" a, b," + b" and c")
        r = lint(root, tmp)
        so = r.stdout
        assert "notes.png:1: em-dash" in so and "font.woff2:1: path" in so and "real.png" not in so, out(r)


def test_e05_utf16_and_nul_padded_text_cannot_hide_a_name():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        body = f"Notes by {WORD} here.\n"
        (root / "le.txt").write_bytes(body.encode("utf-16-le"))  # no BOM
        (root / "be.txt").write_bytes(body.encode("utf-16-be"))
        (root / "bom.txt").write_bytes(body.encode("utf-16"))
        (root / "blob.dat").write_bytes(b"\x00\x01\x02\x03" + WORD.encode() + b"\x00\xff\xfe\x00" * 4)
        r = lint(root, tmp)
        so = r.stdout
        for f in ("le.txt", "be.txt", "bom.txt"):
            assert f"{f}:1: names: [redacted]" in so, (f, out(r))
        assert "blob.dat:1: names: [redacted]" in so, out(r)
        assert r.returncode == 1 and leak_free(r), out(r)


def test_e06_windows_paths_with_one_backslash_and_home_folders_in_any_case():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"a.md": "C:\\" + "Users\\ana\\x\n", "b.md": "c:\\" + "users\\ana\n", "c.md": "/" + "home/Ana/x\n"})
        r = lint(root, tmp)
        so = r.stdout
        assert "a.md:1: path" in so and "b.md:1: path" in so and "c.md:1: path" in so, out(r)
        make(root, {"a.md": "GET /users/123 on the API\n", "b.md": "ok\n", "c.md": "ok\n"})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)


def test_e07_phones_after_tel_sms_and_wa_me_and_at_a_sentence_end():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"a.md": "[call](tel:98765" + "43210)\n", "b.md": "https://wa.me/9198765" + "43210\n",
                    "c.md": "Call 98765" + "43210.\n", "d.md": "tel:+91 98765 " + "43210\n"})
        r = lint(root, tmp)
        so = r.stdout
        for f in ("a.md", "b.md", "c.md", "d.md"):
            assert f"{f}:1: phone" in so, (f, out(r))
        make(root, {"a.md": "status/1234567890123456789 and urn:li:activity:1234567890123\n", "b.md": "v1.2345678901\n",
                    "c.md": "ok\n", "d.md": "ok\n"})
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)


def test_e08_a_bom_in_the_word_list_is_read_and_a_non_plain_word_stops_the_run():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"a.md": f"by {WORD}\n"})
        r = lint(root, tmp, words_bytes=b"\xef\xbb\xbf" + WORD.encode() + b"\n")
        assert r.returncode == 1 and "a.md:1: names: [redacted]" in r.stdout and leak_free(r), out(r)
        bad = WORD[:3] + ZW + WORD[3:]
        r = lint(root, tmp, words_bytes=(bad + "\n").encode())
        assert r.returncode != 0 and "not a plain word" in r.stderr and leak_free(r, bad), out(r)


def test_e09_hidden_characters_width_tricks_and_wrapped_names_are_found():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        wide = "".join(chr(ord(c) + 0xFEE0) for c in WORD)  # fullwidth letters: NFKC turns them back
        zw = WORD[:3] + ZW + WORD[3:]
        shy = WORD[:4] + SHY + WORD[4:]
        ent = "&#" + str(ord(WORD[0])) + ";" + WORD[1:]
        make(root, {"a.md": f"by {zw}\n", "b.md": f"by {shy}\n", "c.md": f"by {wide}\n", "d.svg": f"<text>{ent}</text>\n",
                    "e.md": f"a /" + f"tmp/x and {zw}, b," + " and c\n", "f.md": "ok\n"})
        r = lint(root, tmp)
        so = r.stdout
        for f in ("a.md", "b.md", "c.md", "d.svg"):
            assert f"{f}:1: names: [redacted]" in so, (f, out(r))
        assert "e.md:1: oxford: [redacted]" in so and leak_free(r, zw, shy, wide), out(r)
        two = b"zzalpha zzomega\n"  # a two-word entry: wrapped or double-spaced it must still match
        make(root, {"a.md": "by zzalpha\nzzomega here\n", "b.md": "by zzalpha   zzomega\n", "c.md": "ok\n", "d.svg": "<t/>\n",
                    "e.md": "ok\n"})
        r = lint(root, tmp, words_bytes=two)
        so = r.stdout
        assert "a.md:1: names: [redacted]" in so and "b.md:1: names: [redacted]" in so, out(r)
        assert "zzalpha" not in out(r), out(r)


def test_e10_svg_cdata_em_dash_entities_and_only_real_licence_files_are_exempt():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"a.svg": "<svg><text><![CDATA[red, green," + " and blue]]></text></svg>\n",
                    "b.html": "a &" + "mdash; b\n", "c.html": "a &#" + "8212; b\n", "d.html": "a &#x" + "2014; b\n",
                    "e.json": '{"t": "a \\' + 'u2014 b"}\n', "notes.license": f"not a licence {EM} at all\n",
                    # a dash stripper names the character by its escape: code, not shown text
                    "strip.py": 're.sub("[\\' + 'u2013\\' + 'u2014]", "-", text)\n'})
        r = lint(root, tmp)
        so = r.stdout
        assert "a.svg:1: oxford" in so and "notes.license:1: em-dash" in so, out(r)
        for f in ("b.html", "c.html", "d.html", "e.json"):
            assert f"{f}:1: em-dash" in so, (f, out(r))
        assert "strip.py" not in so, out(r)


def test_e11_allow_spans_written_for_the_plain_form_still_work_but_never_excuse_a_hidden_name():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        allow = "hello&#64;" + WORD + r"\.com" + "\n" + r"https://wa\.me/919876543210(?![0-9])" + "\n"
        make(root, {"a.html": f'<a href="mailto:hello&#64;{WORD}.com">hello&#64;{WORD}.com</a>\n',
                    "b.html": '<a href="https://wa.me/91987654' + '3210">WhatsApp</a>\n'})
        r = lint(root, tmp, allow=allow)
        assert r.returncode == 0, out(r)
        hidden = "&#" + str(ord(WORD[0])) + ";" + WORD[1:]
        make(root, {"c.html": f'<a href="mailto:hello&#64;{WORD}.com">by {hidden}</a>\n',
                    "d.html": '<a href="https://wa.me/91987654' + '32109">x</a> tel:98765' + '43219\n'})
        r = lint(root, tmp, allow=allow)
        so = r.stdout
        assert "c.html:1: names: [redacted]" in so and "d.html:1: phone" in so and leak_free(r, hidden), out(r)



# (f) final round on 81b7b1b: items 11-14 of check_repo-review-findings.md and the entity-hidden email ------------
# Design rule (same as away_guard): what the lint cannot fully read is a HIT ("unreadable"), never a skip.

def bmp_1x1() -> bytes:
    import struct
    pixels = b"\x00\x00\xff\x00"
    dib = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    return b"BM" + struct.pack("<IHHI", 14 + len(dib) + len(pixels), 0, 0, 14 + len(dib)) + dib + pixels


def pe_stub() -> bytes:
    head = bytearray(b"MZ" + b"\x00" * 0x3e)
    head[0x3c:0x40] = (0x40).to_bytes(4, "little")
    return bytes(head) + b"PE\x00\x00" + b"\x4c\x01" + b"\x00" * 30


def test_f11_nul_padded_text_gets_every_check_and_other_nul_content_is_unreadable():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.dat").write_bytes(b"call 98765\x0043" + b"210 now\x00\x00\n")  # phone once the NULs are out
        (root / "b.dat").write_bytes(f"x {EM} y\x00\n".encode())
        (root / "c.dat").write_bytes(b"red, green,\x00 and" + b" blue\n")
        (root / "d.dat").write_bytes(b"\x00\x81\x82 not utf-8 \xc3\x28\n")  # NULs, no known type, not UTF-8
        r = lint(root, tmp)
        so = r.stdout
        assert "a.dat:1: phone" in so and "b.dat:1: em-dash" in so and "c.dat:1: oxford" in so, out(r)
        assert "d.dat: unreadable" in so and r.returncode == 1, out(r)


def test_f12_office_members_that_are_not_text_are_unreadable_hits():
    import plistlib
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "m.docx").write_bytes(zipbytes({"word/document.xml": PNG + b"\x00" * 8}))
        (root / "n.docx").write_bytes(zipbytes({"word/document.xml": b"<w:t>\x81\x82 bad</w:t>"}))
        # a binary plist (iWork keeps its metadata in one) is read, never reported as unreadable
        (root / "ok.key").write_bytes(zipbytes({"Index/Metadata.plist": plistlib.dumps({"a": "Ana"}, fmt=plistlib.FMT_BINARY)}))
        (root / "named.key").write_bytes(zipbytes({"Index/Metadata.plist": plistlib.dumps({"a": f"by {WORD}"},
                                                                                       fmt=plistlib.FMT_BINARY)}))
        r = lint(root, tmp)
        so = r.stdout
        assert "m.docx!word/document.xml: unreadable" in so and "n.docx!word/document.xml: unreadable" in so, out(r)
        assert "ok.key" not in so and "named.key!Index/Metadata.plist:" in so and leak_free(r), out(r)


def test_f13_short_magics_and_text_extensions_cannot_hide_text():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.md").write_bytes(b"BM\x00call 98765" + b"43210 today\n")
        (root / "b.txt").write_bytes(b"MZ\x00" + f"x {EM} y\n".encode())
        (root / "c.mp3").write_bytes(b"ID3\x00 red, green," + b" and blue\n")
        (root / "d.md").write_bytes(PNG + b"\x00 just notes\n")  # a text type whose content sniffs binary
        (root / "e.png").write_bytes(PNG + b"\x00\x00 /" + b"Users/ana/x \x00 ana" + b"@company-a.com \x00")
        r = lint(root, tmp)
        so = r.stdout
        assert "a.md:1: phone" in so and "b.txt:1: em-dash" in so and "c.mp3:1: oxford" in so, out(r)
        assert "d.md: unreadable" in so, out(r)
        lines = so.splitlines()  # a line number inside binary bytes is only where the \n bytes fall
        assert any(l.startswith("e.png:") and ": path: (binary content)" in l for l in lines), out(r)
        assert any(l.startswith("e.png:") and ": email: (binary content)" in l for l in lines), out(r)
        # real headers of those short types stay binary and pass
        real = tmp / "real"
        make(real, {"ok.md": "Fine.\n"})
        (real / "a.bmp").write_bytes(bmp_1x1())
        (real / "b.mp3").write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x0a" + b"\x00" * 10 + b"\xff\xfb\x90\x00" + b"\x00" * 64)
        (real / "c.exe").write_bytes(pe_stub())
        (real / "d.png").write_bytes(whole_png())
        r = lint(real, tmp)
        assert r.returncode == 0, out(r)


def test_f14_office_xml_paths_and_emails_split_by_tags_and_names_across_lines():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "e.docx").write_bytes(zipbytes({"word/document.xml": "<w:p><w:r><w:t>ana</w:t></w:r><w:r><w:t>@company-a"
                                                                     ".com</w:t></w:r></w:p>"}))
        (root / "p.docx").write_bytes(zipbytes({"word/document.xml": "<w:t>/Us</w:t><w:t>" + "ers/ana/x</w:t>"}))
        (root / "h.docx").write_bytes(zipbytes({"word/document.xml": "<w:t>ana&#" + "64;company-a.com</w:t>"}))
        r = lint(root, tmp)
        so = r.stdout
        assert "e.docx!word/document.xml:1: email" in so and "p.docx!word/document.xml:1: path" in so, out(r)
        assert "h.docx!word/document.xml:1: email" in so, out(r)
        make(root, {"ok.md": "Fine.\n"})
        for f in ("e.docx", "p.docx", "h.docx"):
            (root / f).unlink()
        (root / "n.docx").write_bytes(zipbytes({"word/document.xml": "<w:p><w:t>by zzalpha</w:t></w:p>\n"
                                                                     "<w:p><w:t>zzomega here</w:t></w:p>"}))
        r = lint(root, tmp, words_bytes=b"zzalpha zzomega\n")
        assert "n.docx!word/document.xml:1: names: [redacted]" in r.stdout and "zzalpha" not in out(r), out(r)


def test_f15_an_email_behind_an_entity_is_caught_and_the_allowed_address_still_passes_by_its_pattern():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        allow = "hello&#64;" + WORD + r"\.com" + "\n"
        make(root, {"ok.html": f'<a href="mailto:hello&#64;{WORD}.com">hello&#64;{WORD}.com</a>\n'})
        r = lint(root, tmp, allow=allow)
        assert r.returncode == 0, out(r)
        make(root, {"a.html": "write to ana&#" + "64;company-a.com\n", "b.html": "ana&#x" + "40;company-a.com\n",
                    "c.md": "ana&com" + "mat;company-a.com\n",
                    "d.html": f"hello&#64;{WORD}.com or ana&#" + "64;company-a.com\n",
                    "e.html": "call 98765&#" + "52;3210\n", "f.html": "&#47;" + "Users&#47;ana\n"})
        r = lint(root, tmp, allow=allow)
        so = r.stdout
        for f in ("a.html", "b.html", "c.md", "d.html"):
            assert f"{f}:1: email" in so, (f, out(r))
        assert "e.html:1: phone" in so and "f.html:1: path" in so and "ok.html" not in so, out(r)


def png_file(chunks: list) -> bytes:
    import struct, zlib
    body = b"".join(struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d)) for k, d in chunks)
    return b"\x89PNG\r\n\x1a\n" + body


def whole_png() -> bytes:
    import zlib
    return png_file([(b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"),
                     (b"IDAT", zlib.compress(b"\x00" * 4)), (b"IEND", b"")])


def test_f16_image_pixels_are_noise_but_image_metadata_and_trailing_bytes_are_read():
    import struct, zlib
    noise = b"xx ana" + b"@company-a.com xx " + WORD.encode() + b" xx /" + b"Users/ana xx"  # inside compressed pixels
    ihdr = (b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.png").write_bytes(png_file([ihdr, (b"IDAT", zlib.compress(noise)[:7]), (b"IDAT", zlib.compress(noise)[7:]),
                                               (b"IEND", b"")]))
        jpeg = (b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
                + b"\xff\xda" + struct.pack(">H", 8) + b"\x01\x01\x00\x00\x3f\x00" + noise + b"\xff\x00\xff\xd9")
        (root / "b.jpg").write_bytes(jpeg)
        r = lint(root, tmp)
        assert r.returncode == 0, out(r)
        (root / "c.png").write_bytes(png_file([ihdr, (b"tEXt", b"Author\x00by " + WORD.encode()), (b"IDAT", b"x"),
                                               (b"IEND", b"")]))
        (root / "d.png").write_bytes(png_file([ihdr, (b"zTXt", b"Comment\x00\x00" + zlib.compress(b"ana" + b"@company-a.com")),
                                               (b"IEND", b"")]))
        (root / "e.png").write_bytes(png_file([ihdr, (b"IEND", b"")]) + b"\n/" + b"Users/ana/notes\n")
        (root / "g.png").write_bytes(png_file([ihdr, (b"IDAT", noise), (b"IEND", b"")]))  # not pixels: text in IDAT is read
        (root / "f.jpg").write_bytes(b"\xff\xd8\xff\xe1" + struct.pack(">H", 20) + b"Exif\x00\x00/" + b"Users/ana/x"
                                     + b"\xff\xd9")
        r = lint(root, tmp)
        lines = r.stdout.splitlines()
        for f, kind in (("c.png", "names"), ("d.png", "email"), ("e.png", "path"), ("f.jpg", "path"), ("g.png", "names")):
            assert any(l.startswith(f + ":") and f": {kind}: " in l for l in lines), (f, out(r))
        assert not any(l.startswith(("a.png", "b.jpg")) for l in lines) and leak_free(r), out(r)


def test_f17_office_members_are_read_by_content_not_by_name():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        # text stored under an image name, and the workbook behind a chart holding a name of its own
        (root / "a.docx").write_bytes(zipbytes({"word/document.xml": "<w:t>ok</w:t>", "word/media/image1.png": f"by {WORD}\n"}))
        inner = zipbytes({"xl/sharedStrings.xml": f"<sst><si><t>by {WORD}</t></si></sst>"})
        (root / "b.pptx").write_bytes(zipbytes({"ppt/slides/slide1.xml": "<p:sld/>",
                                                "ppt/embeddings/Microsoft_Excel_Worksheet1.xlsx": inner}))
        (root / "c.docx").write_bytes(zipbytes({"word/document.xml": "<w:t>ok</w:t>", "word/media/image2.png": whole_png(),
                                                "customXml/item1": "<?xml version='1.0'?><a>fine</a>"}))
        r = lint(root, tmp)
        so = r.stdout
        assert "a.docx!word/media/image1.png:1: names: [redacted]" in so, out(r)
        assert "b.pptx!ppt/embeddings/Microsoft_Excel_Worksheet1.xlsx!xl/sharedStrings.xml:1: names: [redacted]" in so, out(r)
        assert "c.docx" not in so and leak_free(r), out(r)


def timed_lint(root: pathlib.Path, tmp: pathlib.Path) -> subprocess.CompletedProcess:
    try:
        return lint(root, tmp, timeout=60)
    except subprocess.TimeoutExpired:
        raise AssertionError("the lint did not finish in 60 s")


def test_f18_an_inflate_error_or_a_cut_stream_is_unreadable_and_its_prefix_is_read():
    import zlib
    ihdr = (b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    cut = zlib.compress(b"by " + WORD.encode() + b" " + b"a" * 2000)[:-8]
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.png").write_bytes(png_file([ihdr, (b"zTXt", b"Comment\x00\x00" + cut), (b"IEND", b"")]))
        (root / "b.png").write_bytes(png_file([ihdr, (b"zTXt", b"Comment\x00\x00not a zlib stream"), (b"IEND", b"")]))
        r = timed_lint(root, tmp)
        lines = r.stdout.splitlines()
        assert any(l.startswith("a.png:") and ": names: " in l for l in lines), out(r)
        for f in ("a.png", "b.png"):
            assert any(l.startswith(f + ": unreadable: ") for l in lines), (f, out(r))
        assert leak_free(r), out(r)


def test_f19_one_byte_and_member_budget_per_file_shared_by_chunks_and_nested_archives():
    import zlib
    ihdr = (b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        # 30 MB of text chunk plus 240 MB of pixels: each under its own cap, over one budget for the file
        (root / "a.png").write_bytes(png_file([ihdr, (b"zTXt", b"Comment\x00\x00" + zlib.compress(bytes(30 << 20))),
                                               (b"IDAT", zlib.compress(bytes(240 << 20))), (b"IEND", b"")]))
        inner = zipbytes({f"x/{i}.xml": "<a/>" for i in range(2600)})
        outer = {f"word/{i}.xml": "<a/>" for i in range(2600)}
        outer["word/embeddings/oleObject1.bin"] = inner
        (root / "b.docx").write_bytes(zipbytes(outer))
        r = timed_lint(root, tmp)
        lines = r.stdout.splitlines()
        for f in ("a.png", "b.docx"):
            assert any(l.startswith(f) and ": unreadable: " in l for l in lines), (f, out(r))


def test_f20_plist_shared_objects_are_walked_once_and_bytes_values_are_read():
    import plistlib
    deep = ["by " + WORD]
    for _ in range(40):
        deep = [deep, deep]  # 2**40 paths, 41 objects
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.plist").write_bytes(plistlib.dumps(deep, fmt=plistlib.FMT_BINARY))
        (root / "b.plist").write_bytes(plistlib.dumps({"k": ("by " + WORD).encode()}, fmt=plistlib.FMT_BINARY))
        (root / "c.plist").write_bytes(plistlib.dumps({"k": png_file([(b"tEXt", b"Author\x00by " + WORD.encode())])},
                                                      fmt=plistlib.FMT_BINARY))
        (root / "d.plist").write_bytes(plistlib.dumps({"k": ["x" * 100] * 300000}, fmt=plistlib.FMT_BINARY))
        r = timed_lint(root, tmp)
        lines = r.stdout.splitlines()
        for f in ("a.plist", "b.plist", "c.plist"):
            assert any(l.startswith(f + ":") and ": names: " in l for l in lines), (f, out(r))
        assert any(l.startswith("d.plist: unreadable: ") for l in lines), out(r)
        assert leak_free(r), out(r)


def test_f21_zip_directory_entries_are_read_and_nested_archives_go_by_magic():
    import gzip
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", "<w:t>ok</w:t>")
            z.writestr(zipfile.ZipInfo("word/extra/"), ("by " + WORD).encode())
        (root / "a.docx").write_bytes(buf.getvalue())
        (root / "b.docx").write_bytes(zipbytes({"word/document.xml": "<w:t>ok</w:t>",
                                                "word/embeddings/oleObject1.bin": zipbytes({"x.xml": f"<t>by {WORD}</t>"})}))
        (root / "c.docx").write_bytes(zipbytes({"word/document.xml": "<w:t>ok</w:t>",
                                                "word/media/a.gz": gzip.compress(b"fine text")}))
        r = timed_lint(root, tmp)
        so = r.stdout
        assert "a.docx!word/extra/:1: names: [redacted]" in so, out(r)
        assert "b.docx!word/embeddings/oleObject1.bin!x.xml:1: names: [redacted]" in so, out(r)
        assert "c.docx!word/media/a.gz: unreadable: " in so and leak_free(r), out(r)


def test_g01_a_top_level_zip_is_opened_whatever_its_extension():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "notes.zip").write_bytes(zipbytes({"notes.txt": f"Written by {WORD} for the team.\n"}))
        (root / "book.epub").write_bytes(zipbytes({"mimetype": "application/epub+zip",
                                                   "OEBPS/ch1.xhtml": f"<p>Story by {WORD}</p>"}))
        (root / "spanned.bin").write_bytes(b"PK\x07\x08" + zipbytes({"a.txt": f"by {WORD}\n"}))
        r = timed_lint(root, tmp)
        so = r.stdout
        assert r.returncode == 1 and "notes.zip!notes.txt:1: names: [redacted]" in so, out(r)
        assert "book.epub!OEBPS/ch1.xhtml:1: names: [redacted]" in so, out(r)
        assert "spanned.bin!a.txt:1: names: [redacted]" in so and leak_free(r), out(r)


def test_g02_a_top_level_tar_gz_is_unreadable_and_a_harmless_zip_passes():
    import gzip
    import tarfile
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "fine.zip").write_bytes(zipbytes({"readme.txt": "Nothing private here.\n", "data/": ""}))
        r = timed_lint(root, tmp)
        assert r.returncode == 0, out(r)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            body = f"by {WORD}\n".encode()
            info = tarfile.TarInfo("notes.txt")
            info.size = len(body)
            t.addfile(info, io.BytesIO(body))
        (root / "bundle.tar.gz").write_bytes(gzip.compress(buf.getvalue()))
        r = timed_lint(root, tmp)
        assert r.returncode == 1 and "bundle.tar.gz: unreadable: [redacted]" in r.stdout and leak_free(r), out(r)


def test_g03_a_zip_archive_comment_is_read():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("readme.txt", "Nothing private here.\n")
            z.comment = f" packed by {WORD} ".encode()
        (root / "pack.zip").write_bytes(buf.getvalue())
        r = timed_lint(root, tmp)
        assert r.returncode == 1 and "pack.zip:" in r.stdout and ": names: [redacted]" in r.stdout, out(r)
        assert leak_free(r), out(r)


def test_g04_a_member_name_holding_an_email_is_a_hit_in_a_nested_zip_too():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        addr = "ana" + chr(64) + "company-a.com"
        inner = zipbytes({f"to-{addr}.txt": "Nothing private here.\n"})
        (root / "outer.zip").write_bytes(zipbytes({"inner.bin": inner}))
        r = timed_lint(root, tmp)
        assert r.returncode == 1 and f"outer.zip!inner.bin!to-{addr}.txt: email: member name" in r.stdout, out(r)


def test_g05_a_text_extension_holding_a_zip_is_unreadable_and_still_read():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "notes.md").write_bytes(zipbytes({"a.txt": f"by {WORD}\n"}))
        r = timed_lint(root, tmp)
        so = r.stdout
        assert r.returncode == 1 and "notes.md: unreadable: [redacted]" in so, out(r)
        assert "notes.md!a.txt:1: names: [redacted]" in so and leak_free(r), out(r)


def test_g06_a_spanned_zip_nested_in_a_zip_is_opened():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        inner = b"PK\x07\x08" + zipbytes({"a.txt": f"by {WORD}\n"})
        (root / "outer.zip").write_bytes(zipbytes({"inner.bin": inner}))
        r = timed_lint(root, tmp)
        assert r.returncode == 1 and "outer.zip!inner.bin!a.txt:1: names: [redacted]" in r.stdout, out(r)
        assert leak_free(r), out(r)


def test_g07_an_empty_zip_is_opened_and_passes():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        root.mkdir()
        (root / "empty.zip").write_bytes(zipbytes({}))
        r = timed_lint(root, tmp)
        assert r.returncode == 0 and "1 files scanned, 0 hits" in r.stderr, out(r)


def test_wrapped_name_redacts_every_line_and_excerpt():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        body = "zzfirst\nzzmiddle\nzzlast, apples," + " and pears " + EM + " ana" + chr(64) + "company-a.com"
        make(root, {"a.md": body})
        (root / "b.docx").write_bytes(zipbytes({"word/document.xml": f"<t>{body}</t>"}))
        r = lint(root, tmp, b"zzfirst zzmiddle zzlast\n")
        assert r.returncode == 1 and "zzlast" not in out(r), out(r)
        for path in ("a.md", "b.docx!word/document.xml"):
            for i in range(1, 4):
                assert f"{path}:{i}: names: [redacted]" in r.stdout, out(r)
            assert f"{path}:3: email: [redacted]" in r.stdout, out(r)
        for kind in ("oxford", "em-dash"):
            assert f"a.md:3: {kind}: [redacted]" in r.stdout, out(r)

        phrase = "zzfirst zzmiddle zzlast"
        r = lint(root, tmp, phrase.encode(), allow=phrase)
        assert r.returncode == 1 and "names:" not in out(r) and "zzlast" not in out(r), out(r)


def test_git_listing_failure_never_walks():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = repo(tmp, {"ok.md": "fine"})
        (root / ".git/index").write_bytes(b"broken")
        r = lint(root, tmp)
        assert r.returncode and "git" in r.stderr.lower(), out(r)


def synthetic_scanner(tmp):
    import runpy
    from unittest.mock import patch
    words = tmp / "words.txt"
    words.write_text(WORD)
    with patch.dict(os.environ, {"CHECK_BANNED_WORDS": str(words)}, clear=True):
        return runpy.run_path(str(HUB / "tools/check_repo.py"))


def test_walk_reports_each_unreadable_directory():
    import contextlib
    from unittest.mock import patch

    def walk(root, onerror=None):
        if onerror:
            for name in ("one", "two"):
                onerror(PermissionError(13, "denied", str(root / name)))
        yield root, [], ["ok.md"]

    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        scanner = synthetic_scanner(tmp)
        make(tmp, {"ok.md": "fine"})
        output = io.StringIO()
        with patch.object(os, "walk", walk), patch.object(sys, "argv", ["lint", "--generic", "--root", d]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            status = scanner["main"]()
        assert status and all(f"{name}: unreadable" in output.getvalue() for name in ("one", "two")), output.getvalue()


def test_truncated_inflate_spends_budget_and_stops():
    import zlib
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        scanner = synthetic_scanner(pathlib.Path(d))
        budget = scanner["Budget"]()
        budget.bytes = 4
        blob = zlib.compress(b"abcd")
        assert scanner["_inflate"](blob[:-1], budget) == (b"abcd", False)
        assert budget.bytes == 0
        with patch.object(zlib, "decompressobj") as start:
            assert scanner["_inflate"](blob, budget) == (b"", False)
            start.assert_not_called()


# (h) allow spans excuse a long dash or a serial comma only where one span on that line holds the whole match -------
# A demo that shows the mistake on purpose (a lint's "before" example) needs them; no allow pattern = no change.

BS = chr(92)
ESC = BS + "u2014"  # the JSON escape form, six characters on the line
SERIAL = "red, green," + " and blue"


def test_h01_an_allowed_long_dash_passes_in_escape_and_character_form_and_an_unallowed_one_still_hits():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        allow = ('(?<="t": ")runs ' + BS + BS + 'u2014 upgrade(?=")\n'
                 f"^Alpha {EM} beta(?= ok)\n")
        make(root, {"a.json": '{"t": "runs ' + ESC + ' upgrade"}\n',
                    "b.json": '{"t": "other ' + ESC + ' text"}\n',
                    "c.md": f"Alpha {EM} beta ok\n",
                    "d.md": f"Gamma {EM} delta\n",
                    "e.md": f"Alpha {EM} beta ok, then x {EM} y\n"})
        r = lint(root, tmp, allow=allow)
        so = r.stdout
        assert "a.json" not in so and "c.md:1" not in so, out(r)
        for f in ("b.json", "d.md", "e.md"):
            assert f"{f}:1: em-dash" in so, (f, out(r))


def test_h02_an_allowed_serial_comma_passes_and_an_unallowed_one_still_hits():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        allow = SERIAL + "(?= are fine)\n"
        make(root, {"a.md": SERIAL + " are fine\n",
                    "b.md": "cats, dogs," + " or fish\n"})
        r = lint(root, tmp, allow=allow)
        so = r.stdout
        assert "a.md" not in so and "b.md:1: oxford" in so, out(r)


def test_h03_an_allow_pattern_for_one_line_does_not_excuse_another_line():
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        allow = ('(?<="a": ")x ' + BS + BS + 'u2014 y(?=")\n' + SERIAL + "(?= are fine)\n")
        make(root, {"a.json": '{"a": "x ' + ESC + ' y",\n "b": "x ' + ESC + ' y"}\n',
                    "m.md": SERIAL + " are fine\n\n" + SERIAL + " are not\n"})
        r = lint(root, tmp, allow=allow)
        so = r.stdout
        assert "a.json:1:" not in so and "a.json:2: em-dash" in so, out(r)
        assert "m.md:1:" not in so and "m.md:3: oxford" in so, out(r)


# (i) four ways past the lint found on 2 Jan 2027: a broken PNG, UTF-16, a zip behind other bytes, bzip2 and LZMA ---
IHDR = (b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")


def hit(r: subprocess.CompletedProcess, start: str, kind: str) -> bool:
    return any(l.startswith(start) and f": {kind}: " in l for l in r.stdout.splitlines())


def test_i01_a_broken_png_is_unreadable_and_its_inflated_text_is_still_read():
    import struct, zlib
    ztxt = (b"zTXt", b"Comment\x00\x00" + zlib.compress(b"x" * 50 + b" by " + WORD.encode() + b" " + b"y" * 50))
    itxt = (b"iTXt", b"Comment\x00\x01\x00\x00\x00" + zlib.compress(b"ana" + b"@company-a.com " + b"y" * 50))
    cut_chunk = struct.pack(">I", 5000) + b"IDAT" + b"short"  # says 5000 bytes, holds 5
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.png").write_bytes(png_file([IHDR, ztxt]))  # no IEND
        (root / "b.png").write_bytes(png_file([IHDR, ztxt, itxt]) + cut_chunk)
        (root / "c.png").write_bytes(png_file([IHDR]))  # nothing private, still not whole
        (root / "d.png").write_bytes(png_file([IHDR, (b"IEND", b"")]).replace(b"\r\n", b"\n", 1))  # signature damaged
        (root / "e.docx").write_bytes(zipbytes({"word/media/i.png": png_file([IHDR, ztxt])}))
        (root / "whole.png").write_bytes(whole_png())
        r = timed_lint(root, tmp)
        for f in ("a.png", "b.png", "c.png", "d.png", "e.docx!word/media/i.png"):
            assert hit(r, f + ":", "unreadable"), (f, out(r))
        for f in ("a.png", "b.png", "e.docx!word/media/i.png"):
            assert hit(r, f + ":", "names"), (f, out(r))
        assert hit(r, "b.png:", "email") and "whole.png" not in out(r) and leak_free(r), out(r)


def test_i02_bytes_taken_as_utf16_are_scanned_as_written_too():
    plain = (f"by {WORD} /" + "Users/ana/x ana" + "@company-a.com ").encode()
    plain += b" " * (len(plain) % 2)
    half = b"".join(bytes((c, 0)) for c in b"ordinary words here, nothing else. " * 20)  # no byte order mark
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "le.txt").write_bytes(b"\xff\xfe" + plain)  # one-byte text behind a mark: reads as other characters
        (root / "be.txt").write_bytes(b"\xfe\xff" + plain)
        (root / "none.txt").write_bytes(half + plain)
        (root / "m.docx").write_bytes(zipbytes({"word/document.xml": b"\xff\xfe" + plain}))
        (root / "fine.txt").write_bytes("Nothing private: café, नमस्ते.\n".encode("utf-16"))
        r = timed_lint(root, tmp)
        for f in ("le.txt", "be.txt", "none.txt", "m.docx!word/document.xml"):
            for kind in ("names", "path", "email"):
                assert hit(r, f + ":", kind), (f, kind, out(r))
        assert "fine.txt" not in out(r) and leak_free(r), out(r)


def test_i03_a_zip_behind_other_bytes_is_opened_whatever_the_file_looks_like():
    import plistlib
    inner = zipbytes({"notes.txt": "a" * 300 + f"\nby {WORD}\n"})
    assert WORD.encode() not in inner  # packed: no strings scan can see it
    png = whole_png()
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        (root / "a.png").write_bytes(png + inner)
        (root / "b.gif").write_bytes(b"GIF89a\x01\x00\x01\x00" + inner)
        (root / "c.pyz").write_bytes(b"#!/usr/bin/env python3\n" + inner)
        (root / "d.docx").write_bytes(zipbytes({"word/media/i.png": png + inner}))
        (root / "e.plist").write_bytes(plistlib.dumps({"k": png + inner}, fmt=plistlib.FMT_BINARY))
        (root / "f.png").write_bytes(png + inner.replace(b"PK\x01\x02", b"PK\x01\x00"))  # a zip that does not open
        (root / "fine.png").write_bytes(png + b"\x00 trailing bytes, no zip PK")
        r = timed_lint(root, tmp)
        for f in ("a.png!notes.txt:2", "b.gif!notes.txt:2", "c.pyz!notes.txt:2", "d.docx!word/media/i.png!notes.txt:2"):
            assert f"{f}: names: [redacted]" in r.stdout, (f, out(r))
        for f in ("e.plist", "f.png"):
            assert hit(r, f + ":", "unreadable"), (f, out(r))
        assert "fine.png" not in out(r) and leak_free(r), out(r)


def test_i04_a_hidden_zip_spends_the_budget_of_its_file():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        scanner = synthetic_scanner(pathlib.Path(d))
        data = b"GIF89a\x01\x00" + zipbytes({"a.txt": "a" * 5000, "b.txt": "b" * 5000})
        budget = scanner["Budget"]()
        budget.bytes = 6000
        hits = scanner["office_hits"]("x.gif", data, budget)
        assert hits and "unreadable" in hits[0] and budget.bytes < 6000, hits
        with patch.dict(scanner["main"].__globals__, {"OFFICE_MAX_TOTAL": 6000}), \
                patch.object(sys, "argv", ["lint", "--generic", "--root", d]):
            (pathlib.Path(d) / "x.gif").write_bytes(data)
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                status = scanner["main"]()
        assert status == 1 and "x.gif: unreadable: " in output.getvalue(), output.getvalue()


def test_i05_a_member_packed_with_bzip2_or_lzma_is_refused_unopened_and_the_rest_is_read():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        root = tmp / "plain"
        make(root, {"ok.md": "Fine.\n"})
        for f, method in (("bz.zip", zipfile.ZIP_BZIP2), ("lz.zip", zipfile.ZIP_LZMA)):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("big.txt", bytes(1 << 20), compress_type=method)
                z.writestr("notes.txt", f"by {WORD}\n")
            (root / f).write_bytes(buf.getvalue())
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            z.writestr("plain.txt", "Stored and fine.\n")
        (root / "stored.zip").write_bytes(buf.getvalue())
        r = timed_lint(root, tmp)
        for f in ("bz.zip", "lz.zip"):
            assert f"{f}!big.txt: unreadable: [redacted]" in r.stdout, (f, out(r))
            assert f"{f}!notes.txt:1: names: [redacted]" in r.stdout, (f, out(r))
        assert "stored.zip" not in out(r) and leak_free(r), out(r)
        scanner = synthetic_scanner(tmp)
        with patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("unpacked")):
            one = (root / "bz.zip").read_bytes()
            infos = zipfile.ZipFile(io.BytesIO(one)).infolist()[:1]
            with patch.object(zipfile.ZipFile, "infolist", lambda self: infos):
                members = scanner["office_members"](one, scanner["Budget"]())
        assert [m[:2] for m in members] == [("big.txt", "unreadable")], members



def test_i06_emails_are_found_as_the_pattern_finds_them_and_a_long_run_stays_fast():
    import random
    import time
    with tempfile.TemporaryDirectory() as d:
        scanner = synthetic_scanner(pathlib.Path(d))
        rng = random.Random(7)
        for _ in range(20000):
            text = "".join(rng.choice("ab1.-_@@ ,co\u00e9") for _ in range(rng.randrange(40)))
            want = [m.span() for m in scanner["RE_EMAIL"].finditer(text)]
            assert [m.span() for m in scanner["emails"](text)] == want, text
        began = time.monotonic()
        assert scanner["strings_hits"]("x", b"\xff\xfe" + b"a" * 400000 + b"!") == []
        assert time.monotonic() - began < 10  # the pattern alone needs minutes


if __name__ == "__main__":
    failed = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"ok   {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL {name}: {str(e)[:400]}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
