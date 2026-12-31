#!/usr/bin/env python3
"""Tests for the search on the agents page (tools/search.js with catalog/search-words.json). Standard library, plus node.

Run: python3 -I tests/test_search.py   (exit 0 when every test passes, skipped when node is not installed)

Everyday founder sentences must put the right agent first, no search may end empty and every name in the word list
must be in the catalogue. tests/fixtures/search-sentences.json holds the sentences the search was measured with. The
installer carries the same file, the same search and the same words, so change all three in both repos.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
bs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bs)
SENTENCES = json.loads((ROOT / "tests" / "fixtures" / "search-sentences.json").read_text(encoding="utf-8"))
LIVE = [s for s in json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))["skills"] if s["status"] == "live"]
NAMES = {s["name"] for s in LIVE}

# what a founder types -> the agent that must come first (without the -agent ending)
FIRST = {
    # the four of the outside reviews
    "Describe what my product is and who it is for": "positioning-strategist",
    "Plan a launch in two weeks with no budget": "launch-planner",
    "Answer an angry customer who wants a refund": "customer-support",
    "refund": "customer-support",
    # every refund wording
    "an angry customer wants their money back": "customer-support",
    "customer asks for refunds": "customer-support",
    "refund request": "customer-support",
    "should I refund this customer": "customer-support",
    "refunding a customer who was charged twice": "customer-support",
    "how do I reply to a complaint": "customer-support",
    # everyday sentences
    "launch": "launch-planner",
    "we launch in 5 days and I have no money": "launch-planner",
    "how much should I charge": "pricing-analyst",
    "price": "pricing-analyst",
    "pricing": "pricing-analyst",
    "I want to raise my prices": "pricing-analyst",
    "help me hire my first developer": "head-of-people",
    "I need to raise money from investors": "investor-relations",
    "write an update for my investors": "investor-relations",
    "there is a bug in my app": "qa-engineer",
    "look over the code my developer wrote": "code-reviewer",
    "nobody understands what we do": "positioning-strategist",
    "my homepage does not convert": "homepage-messaging-strategist",
    "fix the words on my landing page": "homepage-messaging-strategist",
    "find my first customers": "sales-development-representative",
    "write a cold email": "sales-development-representative",
    "check if these facts are true": "fact-checker",
    "did I leak an api key": "secrets-security-engineer",
    "is my website safe from hackers": "security-engineer",
    "show up on google": "head-of-seo",
    "how long will my money last": "finance-manager",
    "check a contract before I sign it": "contracts-manager",
    "what should we build next": "core-product-manager",
    "write a blog post": "content-writer",
    "fix typos in my text": "copy-editor",
    "who are my competitors": "market-research-analyst",
    "translate my website": "localization-engineer",
    "customers keep cancelling": "customer-success-manager",
    "make slides for a pitch": "presentation-designer",
    "my server is down": "site-reliability-engineer",
    "design a logo": "brand-designer",
    "how do I get more people to sign up": "homepage-messaging-strategist",
    "my website is slow": "website-frontend-engineer",
    "customer says the app lost his data": "customer-support",
    "write a job post for a designer": "head-of-people",
    "how do I tell people about my product": "launch-planner",
    "get my first 10 users": "sales-development-representative",
    "invoice a customer": "finance-manager",
    "stop spending so much on aws": "cloud-cost-controller",
    "move my site from wordpress": "website-migration-specialist",
    # job titles and half words
    "copy editor": "copy-editor",
    "fact check": "fact-checker",
    "positio": "positioning-strategist",
    "qa lead": "qa-lead",
    "frontier mode": "frontier-mode",
    "Launch Planner Agent": "launch-planner",
}
NEVER_EMPTY = ["xyzzy", "qqq", "the", "for me please", "?", "zeitgeist", "launhc", "hjkl uiop", "horse", "ünïcode", "week", "custommer", "__proto__", "constructor"]


def full(short: str) -> str:
    return short if short in NAMES else short + "-agent"


def run(queries: list[str]) -> dict[str, dict]:
    items = bs.search_items(LIVE)
    js = bs._js("search.js") + "\nvar d=JSON.parse(require('fs').readFileSync(0,'utf8')),r=crewSearch(d.items,d.words),o=Object.create(null);" \
        "d.q.forEach(function(q){var x=r(q);o[q]={close:x.close,note:x.note,hits:x.hits.map(function(h){return d.items[h.i].name})}});" \
        "process.stdout.write(JSON.stringify(Object.entries(o)))"
    r = subprocess.run(["node", "-e", js], input=json.dumps({"items": items, "words": bs.search_words(), "q": queries}),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return dict(json.loads(r.stdout))


def test_founder_sentences() -> None:
    assert len(FIRST) >= 25
    got = run(list(FIRST))
    wrong = {q: (want, got[q]["hits"][:4]) for q, want in FIRST.items() if got[q]["hits"][0] != full(want) or got[q]["close"]}
    assert not wrong, "\n".join(f"{q}: want {w}, got {g}" for q, (w, g) in wrong.items())


def test_never_empty() -> None:
    got = run(NEVER_EMPTY)
    for q in NEVER_EMPTY:
        hits = got[q]["hits"]
        assert hits, q
        if got[q]["close"]:
            assert len(hits) == 3, (q, hits)
    assert got["xyzzy"]["close"] and got["horse"]["close"], got
    assert got["launhc"]["hits"][0].startswith("launch"), got["launhc"]


def test_title_beats_job_beats_words() -> None:
    hits = run(["seo"])["seo"]["hits"]
    titled = [s["name"] for s in LIVE if "SEO" in s["title"]]
    assert set(hits[:len(titled)]) == set(titled), hits


def test_word_list_names_are_real() -> None:
    names = {n for _, a in bs.search_words()["say"] for n in a.split()}
    assert names <= NAMES, names - NAMES
    start = json.loads((ROOT / "catalog" / "start-here.json").read_text(encoding="utf-8"))["jobs"]
    assert len(start) == 5 and {j["name"] for j in start} <= NAMES


def test_what_people_type() -> None:
    """Right agent first, right agent in the first three, wrong and confident. The floors sit just under what was measured."""
    for name in ("own-work", "own-locked", "blind-work", "blind-locked"):
        rows = SENTENCES[name]
        got = run([r[0] for r in rows])
        first = three = wrong = 0
        missed = []
        for q, *fine in rows:
            hits, close, note = got[q]["hits"], got[q]["close"], got[q]["note"]
            ok = hits[0] in fine if fine[0] else close
            first += ok
            three += any(h in fine for h in hits[:3]) if fine[0] else close
            # a note names the second agent too, so only a miss of both is a wrong answer given with confidence
            wrong += not ok and not close and not (note and len(hits) > 1 and hits[1] in fine)
            if not ok:
                missed.append(f"{q} -> {hits[:3]}")
        n = len(rows)
        said = f"{name}: first {first}, first three {three}, wrong and sure {wrong} of {n}"
        print("     " + said)
        assert first >= n * 0.95 and three >= n * 0.98 and wrong <= n * 0.02, said + "\n" + "\n".join(missed)


def test_it_says_when_nothing_fits_and_when_there_are_two_jobs() -> None:
    got = run([r[0] for r in SENTENCES["nothing-fits"]])
    loud = [q for q, r in got.items() if not r["close"]]
    assert len(loud) <= len(got) * 0.15, loud
    assert all(len(r["hits"]) == 3 and "No agent clearly fits" in r["note"] for r in got.values() if r["close"])
    jobs = run([r[0] for r in SENTENCES["two-jobs"]])
    right = [q for q, a, b in SENTENCES["two-jobs"] if jobs[q]["hits"][:2] == [a, b] and "More than one job" in jobs[q]["note"]]
    assert len(right) >= len(jobs) - 3, set(jobs) - set(right)


JOBS = {
    # what people type -> the page that starts with that job. Some stand in the say list of catalog/outcomes.json too
    "should i sign this": "check-a-contract",
    "Check a contract": "check-a-contract",
    "check a contract before I sign it": "check-a-contract",
    "a customer sent me a contract, is it ok": "check-a-contract",
    "what are the red flags in this contract": "check-a-contract",
    "they want me to sign by friday": "check-a-contract",
    "Answer an angry customer": "angry-customer-refund",
    "angry customer wants a refund what do i say": "angry-customer-refund",
    "an angry customer wants their money back": "angry-customer-refund",
    "should I refund this customer": "angry-customer-refund",
    "Launch alone": "launch-alone",
    "i launch next week and i am alone": "launch-alone",
    "am i ready to launch": "launch-alone",
    "Fill in a security form": "security-questionnaire",
    "they sent us a security questionnaire": "security-questionnaire",
    "we have no soc 2 and they ask for it": "security-questionnaire",
    "big company sent a security form": "security-questionnaire",
}


def jobs(queries: list[str]) -> dict[str, str]:
    """The page the search shows above the agents, or nothing. The same few lines as in tools/search-page.js."""
    js = bs._js("search.js") + "\nvar d=JSON.parse(require('fs').readFileSync(0,'utf8')),w=Object.assign({},d.words);w.say=d.jobs.map(function(j){return [j.say,j.name]});" \
        "var a=crewSearch(d.jobs,w),b=crewSearch(d.items,d.words),o=Object.create(null);d.q.forEach(function(q){var r=a(q),j=d.jobs[r.hits[0].i],t=b(q).hits.slice(0,3)" \
        ".map(function(h){return d.items[h.i].name});o[q]=!r.close&&j.agents.some(function(x){return t.indexOf(x)>=0})?j.name:''});process.stdout.write(JSON.stringify(Object.entries(o)))"
    data = json.loads(bs.search_json(LIVE))
    r = subprocess.run(["node", "-e", js], input=json.dumps({**data, "q": queries}), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return dict(json.loads(r.stdout))


def test_job_pages_come_first_when_they_fit_and_only_then() -> None:
    got = jobs(list(JOBS))
    assert not (wrong := {q: (w, got[q]) for q, w in JOBS.items() if got[q] != w}), wrong
    agents = {o["slug"]: {s["agent"] for s in o["steps"]} for o in bs.outcomes()}
    rows = [r for k in ("own-work", "own-locked", "blind-work", "blind-locked", "nothing-fits") for r in SENTENCES[k]]
    got = jobs([r[0] for r in rows])
    shown = {q: got[q] for q, *_ in rows if got[q]}
    loud = {q: got[q] for q, *fine in rows if got[q] and not agents[got[q]] & set(fine)}
    print(f"     a page for a job on {len(shown)} of {len(rows)} sentences, {len(loud)} of them for another job")
    assert len(loud) <= 2, loud


def test_the_installer_has_the_same_search() -> None:
    for key, path in (("engine", "tools/search.js"), ("words", "catalog/search-words.json")):
        sha = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        assert SENTENCES[key] == sha, f"{path} changed: copy it and the sentences file to the installer, then put {sha} in both"


def test_which_one_table_is_the_same_in_both() -> None:
    js = bs._js("search.js") + "\nvar d=JSON.parse(require('fs').readFileSync(0,'utf8')),r=crewSearch(d,{}),o={};d.forEach(function(x){" \
        "o[x.area]=r.which(x.area).map(function(w){return [w.need,d[w.take].name,d[w.not].name]})});process.stdout.write(JSON.stringify(o))"
    out = json.loads(subprocess.run(["node", "-e", js], input=json.dumps(bs.search_items(LIVE)), capture_output=True, text=True, timeout=60).stdout)
    for area, rows in out.items():
        mine = [[need, a["name"], b["name"]] for need, a, b in bs.which_rows([s for s in LIVE if s["area"] == area])]
        assert mine == rows, (area, [x for x in zip(mine, rows) if x[0] != x[1]][:2])
    assert len(out["marketing"]) > 10 and len(out["engineering"]) > 10


def test_search_file_stays_small() -> None:
    size = len(bs.search_json(LIVE).encode())
    assert size <= 180 * 1024, size


if __name__ == "__main__":
    if not shutil.which("node"):
        print("skipped: node is not installed")
        sys.exit(0)
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {str(e)[:3000]}")
    sys.exit(1 if failed else 0)
