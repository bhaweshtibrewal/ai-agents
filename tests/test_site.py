#!/usr/bin/env python3
"""Tests for tools/build_site.py. Plain asserts, standard library only.

Run: python3 -I tests/test_site.py   (exit 0 when every test passes)

Builds the site twice into temporary folders and checks: every catalogue member has a page, the build is
deterministic, titles and descriptions are unique and within length, every JSON-LD block parses, the sitemap lists
every page, pages stay under the size budget (80 KB before images), the design pieces are there, no em dash and no Oxford comma in the site's own copy. When
CHECK_BANNED_WORDS (and optionally CHECK_ALLOW_PATTERNS) are set, it also runs tools/check_repo.py on the built site.
"""
from __future__ import annotations

import filecmp
import html
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)

if bs.crew_dir(ROOT.parent, json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))["skills"][0]["name"]) is None:
    print("skipped: the crew repos are not next to this checkout (the site builds from ../workers)")
    sys.exit(0)
TMP = pathlib.Path(tempfile.mkdtemp(prefix="site-test-"))
OUT = TMP / "a"
FILES = bs.build(OUT, ROOT.parent)
CATALOG = json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))
PAGES = {k: v for k, v in FILES.items() if k.endswith("index.html")}
EM = chr(0x2014)
HOME_KB = 110


def test_every_member_has_a_page() -> None:
    missing = [s["name"] for s in CATALOG["skills"] if f"{s['name']}/index.html" not in FILES]
    assert not missing, missing
    for s in CATALOG["skills"]:
        page = FILES[f"{s['name']}/index.html"]
        h1 = re.sub(r"<[^>]+>", "", re.search(r"<h1>(.*?)</h1>", page, re.S).group(1))
        assert h1.startswith(html.escape(s["title"]) + ": "), (s["name"], h1)
        assert f'href="https://github.com/{s["repo"]}"' in page, s["name"]
        assert 'id="about-the-maker"' in page, s["name"]


def test_deterministic() -> None:
    second = TMP / "b"
    bs.build(second, ROOT.parent)
    cmp = filecmp.dircmp(OUT, second)
    stack, diffs = [cmp], []
    while stack:
        c = stack.pop()
        diffs += c.left_only + c.right_only
        diffs += [f for f in c.common_files if not filecmp.cmp(pathlib.Path(c.left) / f, pathlib.Path(c.right) / f, shallow=False)]
        stack += c.subdirs.values()
    assert not diffs, diffs
    again = bs.build(OUT, ROOT.parent)  # building over an existing folder writes the same set
    assert sorted(again) == sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file())


def meta(page: str) -> tuple[str, str]:
    t = html.unescape(re.search(r"<title>(.*?)</title>", page).group(1))
    d = html.unescape(re.search(r'<meta name="description" content="([^"]*)">', page).group(1))
    return t, d


def test_titles_and_descriptions() -> None:
    titles, descs = [], []
    for rel, page in PAGES.items():
        t, d = meta(page)
        assert 10 <= len(t) <= 60, (rel, t)
        assert 50 <= len(d) <= 155, (rel, d)
        assert page.count("<h1>") == 1, rel
        assert f'<link rel="canonical" href="{bs.BASE}{rel[:-len("index.html")]}">' in page, rel
        for tag in ("og:title", "og:description", "og:image", "og:url"):
            assert f'property="{tag}"' in page, (rel, tag)
        assert 'name="twitter:card" content="summary_large_image"' in page, rel
        titles.append(t)
        descs.append(d)
    assert len(set(titles)) == len(titles), "duplicate titles"
    assert len(set(descs)) == len(descs), "duplicate descriptions"


def test_json_ld_parses() -> None:
    for rel, page in FILES.items():
        if not rel.endswith(".html"):
            continue
        for block in re.findall(r'<script type="application/ld\+json">\n(.*?)\n</script>', page, re.S):
            data = json.loads(block.replace("<\\/", "</"))
            assert data["@context"] == "https://schema.org", rel
    for s in CATALOG["skills"]:
        page = FILES[f"{s['name']}/index.html"]
        types = [json.loads(b.replace("<\\/", "</"))["@type"]
                 for b in re.findall(r'<script type="application/ld\+json">\n(.*?)\n</script>', page, re.S)]
        assert "SoftwareSourceCode" in types and "BreadcrumbList" in types, (s["name"], types)
    # the FAQPage questions are the visible FAQ questions
    page = FILES["account-executive-agent/index.html"]
    faq = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">\n(.*?)\n</script>', page, re.S)]
    faq = next(x for x in faq if x["@type"] == "FAQPage")
    for q in faq["mainEntity"]:
        assert f"<h3>{html.escape(q['name'], quote=False)}</h3>" in page, q["name"]


def test_sitemap_lists_every_page() -> None:
    locs = re.findall(r"<loc>(.*?)</loc>", FILES["sitemap.xml"])
    want = sorted(bs.BASE + rel[:-len("index.html")] for rel in PAGES)
    assert sorted(locs) == want, set(want) ^ set(locs)
    assert f"Sitemap: {bs.BASE}sitemap.xml" in FILES["robots.txt"]
    for f in ("404.html", ".nojekyll", "llms.txt", "llms-full.txt"):
        assert f in FILES, f
    for s in CATALOG["skills"]:
        assert f"{bs.BASE}{s['name']}/" in FILES["llms.txt"], s["name"]


def test_sitemap_days_are_those_of_the_pinned_commits() -> None:
    days = json.loads((ROOT / "catalog" / "page-days.json").read_text(encoding="utf-8"))["days"]
    pins = {e["name"]: e["ref"] for e in json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))["skills"]}
    for s in CATALOG["skills"]:
        if s["status"] != "live":
            continue
        row = days.get(s["name"])
        m = re.search(rf"<loc>{re.escape(bs.BASE + s['name'])}/</loc>(?:<lastmod>([^<]+)</lastmod>)?</url>", FILES["sitemap.xml"])
        assert m and m.group(1) == (row["day"] if row and row["ref"] == pins[s["name"]] else None), s["name"]
    assert bs.day_of({"ref": "a", "day": "2026-01-01"}, {"ref": "b"}) == "", "a day of another commit"
    assert f"<loc>{bs.BASE}privacy/</loc></url>" in FILES["sitemap.xml"]


def test_faq_data_has_no_markup() -> None:
    seen = 0
    for rel, page in FILES.items():
        for b in re.findall(r'<script type="application/ld\+json">\n(.*?)\n</script>', page, re.S) if rel.endswith(".html") else []:
            for q in json.loads(b).get("mainEntity", []) if '"FAQPage"' in b else []:
                seen += 1
                text = q["acceptedAnswer"]["text"]
                assert text and not re.search(r"</?(?:details|summary|b|table)\b", text), (rel, text[-80:])
    assert seen > 100, seen


def test_page_words() -> None:
    w = json.loads((ROOT / "catalog" / "page-words.json").read_text(encoding="utf-8"))
    names = {s["name"] for s in CATALOG["skills"]}
    for n, row in w["pages"].items():
        assert n in names, n
        page = FILES[f"{n}/index.html"]
        if row.get("title"):
            assert f"<title>{html.escape(row['title'])}</title>" in page and row["job"], n
        for g in row.get("guides", []):
            assert f'href="https://bhaweshtibrewal.com/resources/{g}"' in page and w["guide_titles"][g], (n, g)


def test_other_members_are_linked_on_this_site() -> None:
    page = FILES["launch-planner-agent/index.html"]
    assert 'href="../product-marketing-manager-agent/">' in page
    assert f'href="{bs.GH}bhaweshtibrewal/product-marketing-manager-agent"' not in page


def test_size_budget() -> None:
    # the home page also carries the search words of every agent and the five ready texts twice, so it has its own budget
    big = {rel: len(p.encode()) for rel, p in FILES.items()
           if rel.endswith(".html") and len(p.encode()) > (HOME_KB if rel == "index.html" else 80) * 1024}
    assert not big, big


def test_house_style() -> None:
    for rel, text in FILES.items():
        if rel.endswith("/agent.txt"):
            continue  # the agent's own file word for word: its repo has its own lint, and it may quote what it warns about
        assert EM not in text, rel
        assert "<em>" not in text and "<i>" not in text, rel
        assert "border-left" not in text, rel
    # the site's own framing copy: no Oxford comma
    oxford = re.compile(r"[^,.;:!?()\n|]+,[^,.;:!?()\n|]+,\s+(and|or)\s", re.I)
    for name in ("index.html", "engineering/index.html", "404.html"):
        flat = re.sub(r"<[^>]+>", " ", FILES[name])
        assert not oxford.search(flat), (name, oxford.search(flat).group(0)[-80:])
    # the Xtarvrse MCP is not published yet: the site never offers it as a route
    for rel, text in FILES.items():
        assert not re.search(r"xtarvrse mcp|mcp\.xtarvrse|xtarvrse-mcp|mcp server from xtarvrse", text, re.I), rel


def test_markdown_render() -> None:
    link = bs.Linker("o/r", {"faq"})
    out = bs.md_blocks("Some **bold** and `<paste>` with [a](#faq), [b](#x) and [c](LICENSE).\n\n- one\n  more\n- two", link)
    assert "<b>bold</b>" in out and "<code>&lt;paste&gt;</code>" in out, out
    assert 'href="#faq"' in out and 'href="https://github.com/o/r#x"' in out, out
    assert 'href="https://github.com/o/r/blob/main/LICENSE"' in out, out
    assert "<li>one more</li>" in out, out


def test_allow_patterns_are_exact_lines() -> None:
    lines = bs.maker_lines()
    pats = [re.compile(p) for p in bs.allow_patterns()]
    for line in lines:
        if line not in ("<ul>", "</ul>"):
            assert any(p.fullmatch(line) for p in pats), line
            assert line in FILES["index.html"], line
    assert not any(p.search("someone else " + lines[0]) for p in pats[:-2])
    first = bs.MAKER_NAME.split()[0]
    named = [x for x in bs.privacy_lines() if first in x]
    assert named, "the notice names the maker"
    for line in named:
        assert any(p.fullmatch(line) for p in pats), line
        assert line in FILES["privacy/index.html"], line


def test_signup_open_with_real_urls() -> None:
    """Sign-up is open (privacy notice approved 30 Dec 13:31): the Worker on its custom domain, the notice on the site."""
    assert bs.SIGNUP_URL == "https://signup.xtarvrse.com"
    assert bs.PRIVACY_URL == bs.BASE + "privacy/"
    home = FILES["index.html"]
    assert 'data-crew="join"' in home and '"https://signup.xtarvrse.com"' in home
    assert f'href="{bs.PRIVACY_URL}"' in home
    member = CATALOG["skills"][0]["name"]
    assert 'data-crew="lead"' in FILES[f"{member}/index.html"]


def test_privacy_page() -> None:
    page = FILES["privacy/index.html"]
    assert f'<link rel="canonical" href="{bs.BASE}privacy/">' in page
    assert "<h1>Privacy notice: getting new AI agents first, and asking for help</h1>" in page
    assert f"<p>Contact: {bs.CONTACT_HTML}.</p>" in page and "{" + "CONTACT}" not in page and "{" + "FIRST}" not in page and "{" + "SITE}" not in page
    assert "<form" not in page and EM not in page and "border-left" not in page
    # crew learnings paragraph (approved 30 Dec 14:22), word for word, bold lead kept
    assert ("<p><strong>Improvements you choose to send.</strong> If you choose to send an improvement from an AI agent, "
            "we receive only the text you approve before sending, plus the agent&#x27;s name and the date. We remove emails, "
            "keys and links from it automatically. It may be published as a public suggestion on GitHub for review. We never "
            "receive your files, code or chats.</p>") in page.replace("'", "&#x27;")
    assert f"<loc>{bs.BASE}privacy/</loc>" in FILES["sitemap.xml"]
    for rel, text in FILES.items():
        if rel.endswith(".html"):
            assert 'privacy/">Privacy notice for the agents</a></nav></footer>' in text, rel


def test_forms_when_signup_open() -> None:
    old = (bs.SIGNUP_URL, bs.PRIVACY_URL)
    try:
        bs.SIGNUP_URL, bs.PRIVACY_URL = "https://signup.example.com/", "https://example.com/privacy/"
        files = bs.build(TMP / "open", ROOT.parent)
    finally:
        bs.SIGNUP_URL, bs.PRIVACY_URL = old
    home = files["index.html"]
    assert 'data-crew="join"' in home and 'data-crew="lead"' not in home
    assert '"https://signup.example.com"' in home, "endpoint without the trailing slash"
    member = CATALOG["skills"][0]
    page = files[f"{member['name']}/index.html"]
    assert 'data-crew="join"' in page and f'data-crew="lead" data-repo="{html.escape(member["repo"])}"' in page
    # JavaScript off: no GET with the email in the address. Buttons start disabled; FORM_JS enables them after its
    # submit handler is on. The forms post to the Worker (which refuses a plain form post without reading it).
    assert 'method="post" action="https://signup.example.com/join"' in home
    assert 'method="post" action="https://signup.example.com/lead"' in page
    for text in (home, page):
        assert text.count("<form") == text.count('method="post"'), "every form posts"
        assert text.count('<button type="submit" disabled>') == text.count("<form"), "submit buttons start disabled"
        assert text.count(bs.NOSCRIPT) == text.count("<form")
        js = text[text.rindex("<script>"):]
        assert js.index("addEventListener('submit'") < js.index("disabled=false")
    for text in (home, page):
        assert text.count('href="https://example.com/privacy/"') >= 1
        assert 'name="consent" required' in text and 'name="website"' in text
        # the one outside script: Cloudflare Turnstile, exactly once, only on pages with a form
        assert text.count(bs.TURNSTILE_TAG) == 1, "Turnstile script once"
        assert "<script src" not in text.replace(bs.TURNSTILE_TAG, ""), "no other external scripts"
        assert text.count('class="cf-turnstile"') == text.count("<form"), "a Turnstile check in every form"
        assert "o.turnstile=o['cf-turnstile-response']" in text and "turnstile.reset(w)" in text
        assert len(text.encode()) <= (HOME_KB if text is home else 80) * 1024
        assert EM not in text and "border-left" not in text
    # a half-open config (endpoint but no privacy notice) still renders nothing
    try:
        bs.SIGNUP_URL, bs.PRIVACY_URL = "https://signup.example.com", ""
        half = bs.build(TMP / "half", ROOT.parent)
    finally:
        bs.SIGNUP_URL, bs.PRIVACY_URL = old
    assert not any("<form" in t for name, t in half.items() if name.endswith(".html"))


def test_any_chat_prompt() -> None:
    """Every member page carries the no-install chat prompt, before the install tabs. It names the SKILL.md at the commit
    the manifest pins, never a live page."""
    refs = {e["name"]: e["ref"] for e in json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))["skills"]}
    for s in CATALOG["skills"]:
        page = FILES[f"{s['name']}/index.html"]
        want = f"<pre><code>Read https://github.com/{s['repo']}/blob/{refs[s['name']]}/skills/{s['name']}/SKILL.md and work as that agent."
        assert want in page and bs.NO_GUESS + "</code></pre>" in page, s["name"]
        assert f'<link rel="canonical" href="{bs.BASE}{s["name"]}/">' in page, s["name"]
        assert page.index('id="what-it-does"') < page.index('id="any-chat"') < page.index('id="quick-install"') < page.index('id="example-prompts"'), s["name"]
        assert page.count('id="any-chat"') == 1, s["name"]
    home = FILES["index.html"]
    assert f"<pre><code>Read {bs.BASE} and pick the right agent for my task.</code></pre>" in home
    assert bs.CHAT_HOW in home and "Use it in any AI chat" in home


def test_start_and_search_on_the_home_page() -> None:
    """Five jobs to start with come first, each with a ready prompt at a pinned commit. One number for the crew. The search
    has a place for its hits and says so when they are only close."""
    home = FILES["index.html"]
    n = len(CATALOG["skills"])
    start = home[home.index('id="start"'):home.index('id="crew"')]
    assert "Five jobs to start with" in start and "No installation" in start and start.count('<li class="row">') == 5
    for s in re.findall(r"<code hidden>(.*?)</code>", start):
        assert re.match(r"Read https://github\.com/[\w./-]+/blob/[0-9a-f]{40}/skills/[a-z-]+/SKILL\.md and work as that agent\. ", s), s
    assert home.index('id="start"') < home.index('id="crew"') < home.index('id="install"')
    assert f'<h1>What do you need today? <span class="h1s">{n} AI agents I built, free and open source. Each one knows one job.</span></h1>' in home
    assert '<details class="fold" id="install">' in home, "the ways to install stay one click away"
    assert home.index('id="q"') < home.index('id="found"') < home.index('id="start"')
    assert 'id="hits"' in home and "closest matches" in home and "function crewSearch(" in home


def test_pages_that_start_with_a_job() -> None:
    """At most three steps, every agent at its pinned commit, a true example in short and whole, links both ways, plain data."""
    jobs = bs.outcomes()
    pins = bs.pinned_commits()
    home = FILES["index.html"]
    assert len(jobs) == 4 and home.index('id="do"') < home.index('id="start"')
    for o in jobs:
        rel = f"do/{o['slug']}/"
        page, whole = FILES[rel + "index.html"], FILES[rel + "agent.txt"]
        prompt = html.unescape(re.search(r'id="any-chat">.*?<code>(.*?)</code>', page, re.S).group(1))
        assert 1 <= len(o["steps"]) <= 3 and len(o["need"]) <= 3 and len(o["faq"]) == 5 and any(s.get("stop") for s in o["steps"]), rel
        for s in o["steps"]:
            assert f"/blob/{pins[s['agent']]}/skills/{s['agent']}/SKILL.md" in prompt and s["do"] in prompt and s["do"] in whole, (rel, s["agent"])
            assert s.get("stop", "") in prompt and html.escape(s.get("stop", "")) in page, rel
            assert f'href="../../{s["agent"]}/"' in page and f'href="../{rel}"' in FILES[f"{s['agent']}/index.html"], (rel, s["agent"])
        assert "Copy the start text</button>" in page and html.escape(prompt, quote=False) in page, (rel, "the button copies the start text")
        assert bs.NO_GUESS in prompt and whole.rstrip().endswith("[Write or paste it here]") and len(whole) < 30_000, rel
        assert "npx" not in whole and "suggest_improvement" not in whole, (rel, "a chat has no use for these parts")
        assert "is invented" in page or "are invented" in page, rel
        text = bs.squash(page)
        for line in bs.example_files(o)[0].split("\n"):
            assert bs.squash(line) in text, (rel, line)
        # every word of the run is on the page
        got = re.findall(r"\w+", re.sub(r"^@@", "", bs.example_files(o)[1], flags=re.M))
        have = set(re.findall(r"\w+", html.unescape(re.sub(r"<[^>]+>", " ", page))))
        assert not (lost := [w for w in got if w not in have]), (rel, lost[:8])
        data = [json.loads(b.replace("<\\/", "</")) for b in re.findall(r'<script type="application/ld\+json">\n(.*?)\n</script>', page, re.S)]
        assert [d["@type"] for d in data] == ["Article", "BreadcrumbList"] and data[0]["datePublished"] <= data[0]["dateModified"], rel
        assert f"<loc>{bs.BASE}{rel}</loc><lastmod>{o['changed']}</lastmod>" in FILES["sitemap.xml"] and f"{bs.BASE}{rel}" in FILES["llms.txt"], rel
        for never in ("better than ChatGPT", "success rate", "in minutes"):
            assert never.lower() not in text, (rel, never)
        assert f'href="./{rel}"' in home, rel


def test_first_screen_of_every_agent() -> None:
    """What you give, a real short result and the button, for every agent. The result is in the agent's own files."""
    first = json.loads((ROOT / "catalog" / "first-screen.json").read_text(encoding="utf-8"))["agents"]
    assert sorted(first) == sorted(s["name"] for s in CATALOG["skills"])
    for name, f in first.items():
        head = FILES[f"{name}/index.html"].split('id="what-it-does"')[0].split('<main id="main"')[1]
        assert "<h2>You give it</h2>" in head and "<h2>You get, for example</h2>" in head, (name, "the example is not in the agent's files")
        assert 10 <= len(f["give"]) <= 100 and not f["give"].endswith(".") and f["give"][0] == f["give"][0].lower() or f["give"].startswith("CSV"), (name, f["give"])
        assert set(f) <= {"give", "code", "from", "to", "result"} and ("result" in f) != ("from" in f and "to" in f), name
        assert 'data-whole="agent.txt" hidden' in head and '<a href="agent.txt">See the text</a>' in head, name
        assert ("Install it" in head if f.get("code") else "Install it" not in head) and "Copy the agent</button>" in head, name
        assert not re.search(r",\s+(and|or)\s", f["give"]), (name, "a comma before the last and")
    assert bs.from_me("a few mails you wrote yourself and your logo") == "a few mails I wrote myself and my logo"
    m = {"name": "x-agent", "dir": TMP, "first": {"give": "a text", "result": "Words nobody wrote."}}
    assert "Words nobody" not in bs.first_result(m), "a result that is not in the agent's files is never shown"


def test_whole_agent_is_the_pinned_text() -> None:
    """agent.txt: the SKILL.md of the pinned commit word for word, sized for a chat, the user's part last. A changed file stops the build."""
    man = {e["name"]: e for e in json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))["skills"]}
    for s in CATALOG["skills"]:
        text, e = FILES[f"{s['name']}/agent.txt"], man[s["name"]]
        path = f"skills/{s['name']}/SKILL.md"
        skill = subprocess.run(["git", "-C", str(bs.crew_dir(ROOT.parent, s["name"])), "show", f"{e['ref']}:{path}"], capture_output=True, check=True).stdout.decode()
        assert skill.strip() in text and text.endswith("[Write or paste it here]\n"), s["name"]
        assert len(text) <= bs.WHOLE_MAX + 1500 and "Never say that a script ran when it did not." in text, (s["name"], len(text))
        assert f"{s['name']}/agent.txt" not in FILES["sitemap.xml"], "a page's text, not a page"
    row = next(x for x in CATALOG["skills"] if x["name"] == "fact-checker-agent")
    pin = json.loads(json.dumps(man[row["name"]]))
    pin["files"][0]["sha256"] = "0" * 64
    try:
        bs.whole_agent({**row, "dir": bs.crew_dir(ROOT.parent, row["name"]), "pin": pin, "first": None})
    except SystemExit as e:
        assert "does not match" in str(e)
    else:
        raise AssertionError("built from a file that is not the pinned one")


def bs_names(text: str) -> list[str]:
    spec_ = importlib.util.spec_from_file_location("neutral", ROOT / "tools" / "neutral.py")
    nt = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(nt)
    return nt.names(text)


def test_ways_to_open_claim_only_what_is_documented() -> None:
    """No button opens one vendor's chat and no page names an AI tool (his rule, 1 Jan 2027). Every button copies the ready text."""
    vendor = re.compile(r"claude\.ai/new|chatgpt\.com|gemini\.google\.com|cursor\.com/link")
    for rel, text in FILES.items():
        if rel.endswith(".html"):
            own = text.split('id="what-it-does"')[0] if rel.count("/") == 1 and not rel.startswith(("do/", bs.DO)) else text  # member README parts follow the pinned repo
            assert not vendor.search(own), (rel, "a link to one vendor's chat")
            own = re.sub(r"<h2>You get, for example</h2>.*?</div>", " ", own, flags=re.S)  # his pick 2 Jan 02:19: a tool as the example's topic may stay
            seen = html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", own, flags=re.S))
            assert not (left := bs_names(seen)), (rel, left[:5])
    page = html.unescape(FILES["fact-checker-agent/index.html"])
    prompt = re.search(r'id="any-chat".*?<code>(.*?)</code>', page, re.S).group(1)
    assert re.search(r'<span class="copyto"><code hidden>' + re.escape(prompt) + r'</code><button class="btn cp"', page), "the first button copies the same text"
    for rel in ("index.html", "fact-checker-agent/index.html"):
        how = FILES[rel][FILES[rel].index('id="how-to-use"'):].split("</section>")[0]
        assert how.count("<details") == 5, rel
        assert all(1 <= ol.count("<li>") <= 3 for ol in re.findall(r"<ol>.*?</ol>", how, re.S)), rel
    assert bs.ZIPS_LIVE  # the zips of all releases are up since 31 December 2026, ship_repos.sh adds them to each new one
    try:
        how = bs.how_section({"name": "x-agent", "repo": "o/x-agent"})
    finally:
        bs.ZIPS_LIVE = True
    for end in ("x-agent.zip", "x-agent-gemini.zip"):
        assert f"https://github.com/o/x-agent/releases/latest/download/{end}" in how, end


def test_every_link_to_a_skill_file_is_pinned() -> None:
    """A prompt that sends an AI to a SKILL.md names the commit the manifest pins, and the build stops without one."""
    refs = {e["name"]: e["ref"] for e in json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))["skills"]}
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    seen = 0
    for rel, text in [*FILES.items(), ("README.md", readme)]:
        for ref, name in re.findall(r"Read https://(?:github\.com|raw\.githubusercontent\.com)/[\w.-]+/[\w.-]+/(?:blob/|raw/)?([^/\s]+)/skills/([a-z0-9-]+)/SKILL\.md", text):
            assert ref == refs[name], (rel, name, ref)
            seen += 1
    assert seen >= 10 + len(CATALOG["skills"]), seen
    for rel, text in [*FILES.items(), ("README.md", readme)]:
        for url in re.findall(r"Read (\S+) and work as", text):
            assert re.fullmatch(r"https://github\.com/[\w./-]+/blob/[0-9a-f]{40}/skills/[a-z0-9-]+/SKILL\.md", url), (rel, url)
    row = {"name": "ux-writer-agent", "repo": "o/r", "version": "1.0.0"}
    for bad in ({}, {"ux-writer-agent": None}, {"ux-writer-agent": "main"}, {"ux-writer-agent": "v1.0.0"}, {"ux-writer-agent": "a" * 39}):
        try:
            bs.agent_prompt(row, bad)
        except SystemExit as e:
            assert "no pinned commit" in str(e)
        else:
            raise AssertionError(f"built without a pinned commit: {bad}")


def test_design_pieces() -> None:
    """The look of the maker's own site: one inline style sheet, light only, its header, footer and phone bar on every page, its
    circuit lines as the one picture, nothing loaded from outside but its two font files."""
    banned = ("font-style:italic", "<script src", '<link rel="stylesheet"', "@import", "crew lead", "Crew lead", "<img", "Geist",
              "prefers-color-scheme", "border-right", "linear-gradient(180deg")
    for rel, page in FILES.items():
        if not rel.endswith(".html"):
            continue
        if "<form" not in page:
            assert bs.TURNSTILE_TAG not in page, (rel, "Turnstile only on pages with a form")
        for b in banned:
            assert b not in page.replace(bs.TURNSTILE_TAG, "", 1), (rel, b)
        assert page.count("<style>") <= 2 and "prefers-reduced-motion" in page, rel
        assert set(re.findall(r"url\(([^)]*)\)", page)) == {"/fonts/dm-sans-400.woff2", "/fonts/dm-sans-700.woff2"}, rel
        assert page.count('href="#main"') == 1 and page.count('<main id="main"') == 1, rel
        for name, path in bs.MENU:  # once in the wide menu, once in the phone menu
            assert len(re.findall(f'<a href="{re.escape(bs.HOME + path)}"[^>]*>{name}</a>', page)) == 2, (rel, name)
        for name, path in bs.MORE:
            assert f'<a href="{bs.HOME}{path}">{name}</a>' in page, (rel, name)
        assert page.count(f'href="{bs.BOOK}"') >= 2 and '<div class="dock">' in page, rel
        assert page.count('<svg class="lines"') == (rel != "privacy/index.html"), rel  # a plain document has none
        ids = re.findall(r'\sid="([^"]+)"', page)
        assert len(ids) == len(set(ids)), (rel, "an id twice")
        for a in re.findall(r'href="#([^"]+)"', page):
            assert a in ids, (rel, "a link to a part that is not here", a)
    home = FILES["index.html"]
    n = len(CATALOG["skills"])
    areas = {s["area"] for s in CATALOG["skills"]}
    assert f"<h2>All {n}, in {len(areas)} areas</h2>" in home
    assert home[home.index('id="crew"'):].count('<li class="ag"') == n and home.count('<section class="dept" id="d-') == len(areas)
    assert len(re.findall(r'<button class="[^"]*\bcp"', home)) == 8 and 'id="q"' in home and 'id="q0" hidden' in home
    for s in CATALOG["skills"]:
        page = FILES[f"{s['name']}/index.html"]
        assert page.count('type="radio" name="tab"') >= 1 and len(re.findall(r'<button class="[^"]*\bcp"', page)) >= 3, s["name"]
        assert page.count('id="get-help"') == 1 and page.count('id="help-h"') == 1, s["name"]
        assert page.count("<li><h3>") >= 3 and 'id="related"' in page and 'id="in-full"' in page, s["name"]
        assert "Every terminal on this page" not in page, (s["name"], "there is no terminal on this page")


def test_no_words_of_a_readme_are_lost() -> None:
    """The points, the full text, the example prompts and the limits of a README all reach its page."""
    page = FILES["copy-editor-agent/index.html"]
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", page)))
    readme = (bs.crew_dir(ROOT.parent, "copy-editor-agent") / "README.md").read_text(encoding="utf-8")
    body = readme.split("## What it does\n", 1)[1].split("<summary><b>Repeat the runs", 1)[0]
    for line in body.split("\n"):
        if line and not line.startswith(("<", "**What")) or line.startswith("<h3>"):
            want = re.sub(r"\s+", " ", bs.plain(re.sub(r"<[^>]+>", "", line))).strip()
            assert want in text, want


def test_install_tabs_match_the_readme() -> None:
    # every install line shown in a tab is in that member's own README
    m = next(x for x in CATALOG["skills"] if x["name"] == "ux-writer-agent")
    readme = (bs.crew_dir(ROOT.parent, m["name"]) / "README.md").read_text(encoding="utf-8")
    page = FILES["ux-writer-agent/index.html"]
    for code in re.findall(r'<div class="pane" id="p\d"><p class="fine">[^<]*</p><div class="cmd"><pre><code>(.*?)</code>', page, re.S):
        for line in html.unescape(code).split("\n"):
            assert line in readme, line


def test_install_lines_come_from_the_catalogue_and_coming_soon_has_no_page() -> None:
    root, crew, real = TMP / "hub", TMP / "crew", bs.ROOT
    row = {k: v for k, v in next(x for x in CATALOG["skills"] if x["name"] == "ux-writer-agent").items() if k != "install_cmd"}
    (root / "catalog").mkdir(parents=True), (crew / row["name"]).mkdir(parents=True)
    (root / "catalog" / "skills.json").write_text(json.dumps({"skills": [row, row | {"name": "ghost-agent", "status": "coming-soon"}]}), encoding="utf-8")
    fence = "```bash\nnpx skills add someone/else && cp x ~/.agents/skills\n```\n"
    (crew / row["name"] / "README.md").write_text(f"# X\n\n## Quick install\n\n{fence}\n## Use it with\n\n{fence}", encoding="utf-8")
    bs.ROOT = root
    try:
        _, (m,) = bs.load(crew)
    finally:
        bs.ROOT = real
    assert m["install"] == f"npx skills add {row['repo']}"
    box = bs.install_box(m)
    assert "someone/else" not in box and box.count('class="pane"') == 3, box


def test_check_repo_on_site() -> None:
    if not os.environ.get("CHECK_BANNED_WORDS"):
        print("  skipped: CHECK_BANNED_WORDS not set")
        return
    r = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "check_repo.py"), "--generic", "--root", str(OUT)],
                       capture_output=True, text=True, env=os.environ.copy())
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-500:]


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {str(e)[:600]}")
    sys.exit(1 if failed else 0)
