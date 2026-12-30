#!/usr/bin/env python3
"""Build the AI crew website (GitHub Pages, served from docs/).

Usage:
    python3 -I tools/build_site.py [--out docs] [--crew-root ..] [--base https://bhaweshtibrewal.com/ai-agents/]

One static page per crew member at /<name>/, one page per department at /<department>/ and a home page with the
whole crew and a plain search box. Also sitemap.xml, robots.txt, llms.txt, llms-full.txt, 404.html and .nojekyll.

Inputs (read only): catalog/skills.json, this repo's README.md (the FAQ), and each crew repo's README.md and
skills/<name>/SKILL.md (the hand-offs). Crew repos live in ../workers/<name>/, or ../<name>/ for the repos kept outside
workers/ (launch-video-agent, frontier-mode).

The output is deterministic: no clock and sorted iteration. Files in the output folder that the build did not write
are removed, so a second run changes nothing. Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GH = "https://github.com/"
HUB_REPO = "bhaweshtibrewal/xtarvrse-skills"
RAW = "https://raw.githubusercontent.com/{repo}/main/assets/social-preview.png"
LICENSE_URL = "https://www.apache.org/licenses/LICENSE-2.0"
MAKER_NAME = json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))["maker"]["name"]
SITE = f"{MAKER_NAME}'s AI Crew"  # his pick 30 Dec 11:39: his name, and "AI agents" over "skills" in visible labels
USER = HUB_REPO.split("/")[0]
# The canonical home of every page (his pick 30 Dec 12:20): the ai-agents folder on the maker's own site. Every copy
# (GitHub Pages and the two sites) is built with this base, so canonical, og, JSON-LD and sitemap name one address.
# Links between pages stay relative, so the same files work under any folder. --base overrides it.
DEFAULT_BASE = f"https://{USER}.com/ai-agents/"
BASE = DEFAULT_BASE
PERSON = {"@type": "Person", "name": MAKER_NAME, "url": GH + USER}

DEPT_ORDER = ["engineering", "security", "product", "design", "marketing", "sales", "customer-success",
              "operations", "finance", "legal", "people"]
LABEL = {"customer-success": "Customer success"}
# Department accents, the same pairs as the repo banners (tools/repo_face.py): (on dark, on light).
ACCENT = {
    "marketing": ("#E8B25B", "#9A6A14"), "engineering": ("#6EA8FE", "#1F5FC4"), "design": ("#F08BB4", "#B03A6B"),
    "product": ("#B39CFF", "#5B3FD1"), "sales": ("#5EDB8F", "#17803F"), "security": ("#FF7D7D", "#B42323"),
    "operations": ("#4FD8C6", "#0E8273"), "finance": ("#F6C744", "#8F6A00"), "legal": ("#A9B8CC", "#475569"),
    "customer-success": ("#5CC8FA", "#0B6E9E"), "people": ("#FFA066", "#B4510F"),
}
ACRONYMS = re.compile(r"^[A-Z0-9][A-Z0-9-]*[A-Z0-9]$")

# The maker block (oss-workers-plan repo-seo/MAKER-BLOCK.md) is read from this repo's README "About the maker" section
# and rendered one HTML line per source line, so the private banned-words check can allow exactly these lines and
# nothing else: `--allow-patterns` prints one anchored pattern per line for private/allow-patterns.txt and the CI
# secret. Keeping the words out of this file keeps the file itself clean for that check.
# Site and image URLs carry the GitHub user name, so they get their own narrow patterns.
def url_patterns() -> list[str]:
    return [re.escape(BASE) + r"[A-Za-z0-9./#-]*",
            re.escape(f"https://raw.githubusercontent.com/{USER}/") + r"[a-z0-9-]+/main/assets/social-preview\.png"]
MAKER_HTML = ""  # set by build() from README.md
# Opt-in sign-up and the help form (his ask 30 Dec 11:59: opt-in only). Both stay empty until he approves the privacy
# notice and opens the endpoint; while either is empty the site renders no form at all.
SIGNUP_URL = ""   # the crew-signup Worker, for example https://signup.example.com (https only)
PRIVACY_URL = ""  # the published privacy notice the consent boxes link to (https only)
MAKER_TXT = f"Made by {MAKER_NAME} ({GH}{USER}). Help: https://www.linkedin.com/in/{USER}"

CSS = """:root{--bg:#FBFAF7;--fg:#0E0E11;--soft:#45433F;--muted:#6B675F;--panel:#F1EFEA;--line:#E2DED6;--link:#1F5FC4;--a:#9A6A14;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root{--bg:#09090B;--fg:#F6F3EC;--soft:#B9B4AA;--muted:#8C877E;--panel:#15151A;--line:#2A2A31;--link:#8DBBFF;--a:#E8B25B}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 Geist,Inter,"Helvetica Neue",Helvetica,Arial,sans-serif}
a{color:var(--link);text-underline-offset:2px}a:hover{text-decoration-thickness:2px}
code,pre{font-family:Menlo,Consolas,"DejaVu Sans Mono",monospace;font-size:.88em}
code{background:var(--panel);border:1px solid var(--line);border-radius:5px;padding:.05em .35em;overflow-wrap:anywhere}
pre{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;overflow-x:auto;line-height:1.5}
pre code{background:none;border:0;padding:0;white-space:pre-wrap;overflow-wrap:anywhere}.install pre code{white-space:pre;overflow-wrap:normal}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}.read{max-width:780px}
.top{border-bottom:1px solid var(--line)}.top .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;height:56px}
.brand{font-weight:700;color:var(--fg);text-decoration:none;letter-spacing:-.01em}.top nav a{color:var(--soft);text-decoration:none;margin-left:16px;font-size:.95em}
.crumbs{font-size:.88em;color:var(--muted);margin:18px 0 0}.crumbs a{color:var(--muted)}
.hero{padding:28px 0 8px}.hero h1{font-size:clamp(1.75rem,5.2vw,2.6rem);line-height:1.15;letter-spacing:-.02em;margin:10px 0 14px}
.lead{font-size:1.1rem;color:var(--soft);margin:0 0 18px}
.chip{display:inline-flex;align-items:center;gap:8px;font-size:.85em;color:var(--soft);border:1px solid var(--line);border-radius:999px;padding:3px 12px 3px 10px;text-decoration:none}
.dot{width:9px;height:9px;border-radius:50%;background:var(--a);display:inline-block;flex:none}
.install{margin:0 0 14px}.install pre{margin:6px 0 0}.install.chat pre code{white-space:pre-wrap;overflow-wrap:anywhere}.label{font-size:.85em;color:var(--muted);margin:0}
.btns{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0 8px}
.btn{display:inline-block;padding:10px 18px;border-radius:10px;text-decoration:none;font-weight:600;border:1px solid var(--line);color:var(--fg)}
.btn.main{background:var(--fg);color:var(--bg);border-color:var(--fg)}
main h2{font-size:1.35rem;letter-spacing:-.01em;margin:40px 0 10px;padding-top:8px}main h3{font-size:1.05rem;margin:22px 0 6px}
main li{margin:4px 0}.tw{overflow-x:auto;border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:.9em}th,td{text-align:left;vertical-align:top;padding:9px 12px;border-bottom:1px solid var(--line)}
th{background:var(--panel)}tr:last-child td{border-bottom:0}
.grid{display:grid;grid-template-columns:1fr;gap:12px;list-style:none;padding:0;margin:12px 0 0}
@media (min-width:640px){.grid{grid-template-columns:1fr 1fr}}@media (min-width:1000px){.grid{grid-template-columns:1fr 1fr 1fr}}
.card{border:1px solid var(--line);border-radius:12px;background:var(--panel);margin:0;min-width:0}
.card a{display:block;padding:14px 16px;color:var(--fg);text-decoration:none;height:100%;border-radius:12px}.card a:hover{background:var(--line)}
.card b{display:flex;align-items:center;gap:8px}.card span{display:block;color:var(--soft);font-size:.9em;margin-top:4px}
.dept h2{display:flex;align-items:center;gap:10px}.dept h2 a{color:var(--fg);text-decoration:none}.count{color:var(--muted);font-weight:400;font-size:.8em}
.search{margin:22px 0 4px}.search input{width:100%;font:inherit;padding:12px 14px;border-radius:10px;border:1px solid var(--line);background:var(--panel);color:var(--fg)}
.search p{margin:6px 0 0;font-size:.88em;color:var(--muted)}
.maker,.foot{border-top:1px solid var(--line);margin-top:48px}.foot{padding:18px 0 40px;color:var(--muted);font-size:.88em}
details summary{cursor:pointer;color:var(--link)}
"""

SEARCH_JS = """<script>
(function(){var q=document.getElementById('q'),n=document.getElementById('qn');if(!q)return;
var cards=[].slice.call(document.querySelectorAll('.card')),secs=[].slice.call(document.querySelectorAll('.dept'));
q.addEventListener('input',function(){var t=q.value.toLowerCase().trim().split(/\\s+/),c=0;
cards.forEach(function(e){var k=(e.textContent+' '+e.getAttribute('data-k')).toLowerCase(),ok=t.every(function(w){return k.indexOf(w)>-1});e.hidden=!ok;if(ok)c++});
secs.forEach(function(s){s.hidden=!s.querySelector('.card:not([hidden])')});n.textContent=c+' of '+cards.length+' agents shown'});})();
</script>"""


FORM_CSS = """<style>.crew-form{border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:16px 18px;margin:40px 0 0}
.crew-form h2{margin:0 0 6px;padding:0}.crew-form form{display:grid;gap:10px;margin-top:10px}.crew-form label{display:grid;gap:4px;font-size:.92em;color:var(--soft)}
.crew-form input,.crew-form textarea{font:inherit;padding:10px 12px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--fg)}
.crew-form .consent{display:block}.crew-form .consent input{margin-right:6px}.crew-form .hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.crew-form button{justify-self:start;font:inherit;font-weight:600;padding:10px 18px;border-radius:10px;border:1px solid var(--fg);background:var(--fg);color:var(--bg);cursor:pointer}
.crew-form .msg{margin:0;font-size:.92em;color:var(--soft)}</style>"""

FORM_JS = """<script>
(function(){var ep=%s;[].forEach.call(document.querySelectorAll('form[data-crew]'),function(f){f.addEventListener('submit',function(e){
e.preventDefault();var o={},m=f.querySelector('.msg'),k=f.getAttribute('data-crew');
[].forEach.call(f.elements,function(x){if(x.name)o[x.name]=x.type==='checkbox'?x.checked:x.value});
if(k==='lead')o.source_repo=f.getAttribute('data-repo');else o.source='site';m.textContent='Sending';
fetch(ep+'/'+k,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(o)})
.then(function(r){return r.json().catch(function(){return {}})})
.then(function(j){m.textContent=j.message||j.error||'Something went wrong. Try again later.';if(j.ok)f.reset()})
.catch(function(){m.textContent='Could not send. Try again later.'})})})})();
</script>"""


def signup_open() -> bool:
    """Forms render only when both the endpoint and the privacy notice are set (and https)."""
    return SIGNUP_URL.startswith("https://") and PRIVACY_URL.startswith("https://")


def form_js() -> str:
    return FORM_JS % json.dumps(SIGNUP_URL.rstrip("/")) if signup_open() else ""


def _hp() -> str:
    return ('<label class="hp" aria-hidden="true">Leave this empty <input type="text" name="website" tabindex="-1" '
            'autocomplete="off"></label>')


def join_box() -> str:
    """The "Get new AI agents first" opt-in. Empty string while sign-up is closed: no dead form."""
    if not signup_open():
        return ""
    priv = html.escape(PRIVACY_URL)
    return (f'{FORM_CSS}<section class="crew-form" id="get-new-agents" aria-labelledby="join-h">'
            '<h2 id="join-h">Get new AI agents first</h2>'
            '<p class="msg">One email when a new crew member joins. Nothing else.</p>'
            '<form data-crew="join">'
            '<label>Email <input type="email" name="email" required maxlength="254" autocomplete="email"></label>'
            '<label>Name (optional) <input type="text" name="name" maxlength="100" autocomplete="name"></label>'
            '<label>Company (optional) <input type="text" name="company" maxlength="120" autocomplete="organization"></label>'
            f'{_hp()}<label class="consent"><input type="checkbox" name="consent" required>I agree to get emails about new '
            f'AI agents and to the <a href="{priv}">privacy notice</a>. I can unsubscribe at any time.</label>'
            '<button type="submit">Get new agents first</button><p class="msg" aria-live="polite"></p></form></section>')


def help_heading() -> str:
    """Its own line, so the banned-words check can allow exactly this line (see allow_patterns)."""
    return f'<h2 id="help-h">Get help from {html.escape(MAKER_NAME.split()[0])}</h2>'


def lead_box(repo: str) -> str:
    """The "Get help" form on member pages. Empty string while sign-up is closed."""
    if not signup_open():
        return ""
    priv = html.escape(PRIVACY_URL)
    return (f'<section class="crew-form" id="get-help" aria-labelledby="help-h">\n{help_heading()}\n'
            '<p class="msg">Want this agent set up for your team, or something built around it? Say what you need.</p>'
            f'<form data-crew="lead" data-repo="{html.escape(repo)}">'
            '<label>Name <input type="text" name="name" required maxlength="100" autocomplete="name"></label>'
            '<label>Email <input type="email" name="email" required maxlength="254" autocomplete="email"></label>'
            '<label>Company (optional) <input type="text" name="company" maxlength="120" autocomplete="organization"></label>'
            '<label>What do you need? <textarea name="need" required maxlength="2000" rows="4"></textarea></label>'
            f'{_hp()}<label class="consent"><input type="checkbox" name="consent" required>I agree that my details are used '
            f'to reply to me, as the <a href="{priv}">privacy notice</a> says.</label>'
            '<button type="submit">Send</button><p class="msg" aria-live="polite"></p></form></section>')


# ---------------------------------------------------------------- Markdown (the small subset the READMEs use)

def slug(text: str) -> str:
    s = re.sub(r"[^\w\- ]", "", text.lower().replace("`", "")).strip()
    return re.sub(r" ", "-", s)


def plain(md: str) -> str:
    """Markdown inline text as plain text (for JSON-LD, meta and llms files)."""
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = s.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", s).strip()


class Linker:
    """Rewrites README links for a page: on-page anchors stay, other anchors and relative paths go to GitHub."""

    def __init__(self, repo: str, anchors: set[str]):
        self.repo, self.anchors = repo, anchors

    def __call__(self, url: str) -> str:
        if url.startswith(("http://", "https://", "mailto:")):
            return url
        if url.startswith("#"):
            return url if url[1:] in self.anchors else f"{GH}{self.repo}{url}"
        path = url.lstrip("./")
        return f"{GH}{self.repo}/blob/main/{path}"


def inline(md: str, link) -> str:
    out = []
    for i, part in enumerate(re.split(r"(`[^`]*`)", md)):
        if i % 2:
            out.append(f"<code>{html.escape(part[1:-1], quote=False)}</code>")
            continue
        part = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", part)
        links: list[str] = []

        def keep(m, links=links):
            links.append(f'<a href="{html.escape(link(m.group(2)))}">{m.group(1)}</a>')
            return f"\x00{len(links) - 1}\x00"
        part = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", keep, part)
        part = html.escape(part, quote=False)
        part = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", part)
        part = re.sub(r"\x00(\d+)\x00", lambda m: inline_link(links[int(m.group(1))], link), part)
        out.append(part)
    return "".join(out)


def inline_link(a: str, link) -> str:
    # the link text itself may hold bold or code
    m = re.match(r'(<a href="[^"]*">)(.*)(</a>)$', a, re.S)
    if not m:
        return a
    return m.group(1) + inline(m.group(2), link) + m.group(3)


def md_blocks(md: str, link) -> str:
    """Block-level Markdown to HTML: paragraphs, lists, fences, tables and ### headings."""
    lines = md.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("<") or s.startswith(">"):
            i += 1
            continue
        if s.startswith("```"):
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + html.escape("\n".join(body).strip("\n"), quote=False) + "</code></pre>")
            continue
        if s.startswith("### "):
            out.append(f"<h3>{inline(s[4:], link)}</h3>")
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            cells = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r[1:-1] if r.endswith("|") else r[1:])]
                     for r in rows if not re.match(r"^\|[\s|:-]+\|$", r)]
            head, body = cells[0], cells[1:]
            t = ["<div class=\"tw\"><table><thead><tr>" + "".join(f"<th>{inline(c, link)}</th>" for c in head) + "</tr></thead><tbody>"]
            for r in body:
                t.append("<tr>" + "".join(f"<td>{inline(c, link)}</td>" for c in r) + "</tr>")
            out.append("".join(t) + "</tbody></table></div>")
            continue
        m = re.match(r"^(\d+\.|[-*])\s+(.*)$", s)
        if m:
            ordered = m.group(1)[0].isdigit()
            items: list[str] = []
            while i < len(lines):
                s2 = lines[i].strip()
                m2 = re.match(r"^(\d+\.|[-*])\s+(.*)$", s2)
                if m2 and not lines[i].startswith("  "):
                    items.append(m2.group(2))
                elif s2 and lines[i].startswith(" ") and items:
                    items[-1] += " " + s2
                else:
                    break
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x, link)}</li>" for x in items) + f"</{tag}>")
            continue
        para = []
        while i < len(lines):
            s2 = lines[i].strip()
            if not s2 or s2.startswith(("```", "|", "### ", "<", ">")) or re.match(r"^(\d+\.|[-*])\s", s2):
                break
            para.append(s2)
            i += 1
        out.append(f"<p>{inline(' '.join(para), link)}</p>")
    return "\n".join(out)


def readme_sections(text: str) -> tuple[str, dict[str, str]]:
    """(intro, {heading: body}) from a README. The intro is the text after the hero block, before the first ##."""
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    head, sections = parts[0], {}
    for k in range(1, len(parts), 2):
        sections[parts[k].strip()] = parts[k + 1].strip("\n")
    if "</div>" in head:
        head = head.split("</div>", 1)[1]
    else:
        head = re.split(r"^# .*$", head, maxsplit=1, flags=re.M)[-1]
    intro = []
    for ln in head.strip().split("\n\n"):
        b = ln.strip()
        if not b or b.startswith((">", "<", "[![", "#", "**Works with")) or b.startswith("**") and b.endswith("**"):
            continue
        intro.append(b)
    return "\n\n".join(intro), sections


def faq_pairs(body: str) -> list[tuple[str, str]]:
    pairs = []
    for chunk in re.split(r"^### ", body, flags=re.M)[1:]:
        q, _, a = chunk.partition("\n")
        pairs.append((q.strip(), a.strip()))
    return pairs


def first_code(body: str) -> str:
    m = re.search(r"```[a-z]*\n(.*?)\n```", body, re.S)
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- data

def dept_label(area: str) -> str:
    return LABEL.get(area, area.replace("-", " ").capitalize())


def role_words(text: str) -> str:
    return " ".join(w if ACRONYMS.match(w) else w.lower() for w in text.split())


def fit(cands: list[str], limit: int) -> str:
    for c in cands:
        if len(c) <= limit:
            return c
    c = cands[-1]
    cut = c[:limit - 1].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "."


def crew_dir(crew_root: pathlib.Path, name: str) -> pathlib.Path | None:
    for p in (crew_root / "workers" / name, crew_root / name):
        if (p / "README.md").is_file():
            return p
    return None


def load(crew_root: pathlib.Path) -> tuple[dict, list[dict]]:
    cat = json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))
    names = {s["name"] for s in cat["skills"]}
    members, missing = [], []
    for s in cat["skills"]:
        d = crew_dir(crew_root, s["name"])
        if d is None:
            missing.append(s["name"])
            continue
        intro, secs = readme_sections((d / "README.md").read_text(encoding="utf-8"))
        skill = d / "skills" / s["name"] / "SKILL.md"
        hand = []
        if skill.is_file():
            st = skill.read_text(encoding="utf-8")
            sec = re.split(r"^## Hand-offs\s*$", st, flags=re.M)
            src = sec[1] if len(sec) > 1 else st
            for n in re.findall(r"`([a-z0-9-]+)`", src):
                if n in names and n != s["name"] and n not in hand:
                    hand.append(n)
        install = first_code(secs.get("Quick install", "")) or (s.get("install_cmd") or "") or f"npx skills add {s['repo']}"
        role = s.get("job_title") or re.sub(r" Agent$", "", s["title"])
        crew = s.get("type", "crew") == "crew"
        if crew:
            h1 = f"{s['title']}: free, open-source AI agent skill for {role_words(role)} work"
            title = fit([f"{s['title']}: free AI agent skill for Claude and ChatGPT",
                         f"{s['title']}: free Claude and ChatGPT skill",
                         f"{s['title']}: free Claude skill", s["title"]], 60)
            tail = ["A free, open-source agent skill for Claude, ChatGPT, Gemini and Codex.",
                    "A free, open-source Claude skill that also works in ChatGPT and Gemini.",
                    "A free, open-source Claude skill."]
        else:
            h1 = f"{s['title']}: free, open-source Claude Code plugin to {s['tagline'].split(': ', 1)[-1]}"
            title = fit([f"{s['title']}: free Claude Code plugin for AI agents", s["title"]], 60)
            tail = ["A free, open-source Claude Code plugin.", ""]
        tag = s["tagline"].rstrip(".")
        desc = fit([f"{tag}. {t}".strip() for t in tail] + [tag + "."], 155)
        members.append({**s, "dir": d, "intro": intro, "secs": secs, "hand": hand, "install": install, "h1": h1,
                        "page_title": title, "page_desc": desc, "crew": crew, "role": role})
    if missing:  # fail closed: a partial build would prune those pages from the site
        raise SystemExit(f"build_site: no README for {len(missing)} catalogue members (crew root {crew_root}): "
                         + ", ".join(missing[:10]))
    return cat, members


# ---------------------------------------------------------------- page shell

def ld(obj) -> str:
    txt = json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    return f'<script type="application/ld+json">\n{txt}\n</script>'


def shell(*, path: str, title: str, desc: str, image: str, body: str, lds: list, depth: int, accent: tuple | None,
          script: str = "", absolute: bool = False) -> str:
    up = BASE if absolute else "../" * depth or "./"
    canon = BASE + path
    acc = ""
    if accent:
        acc = (f"<style>:root{{--a:{accent[1]}}}@media (prefers-color-scheme:dark){{:root{{--a:{accent[0]}}}}}</style>")
    e = html.escape
    head = [
        "<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{e(title)}</title>", f'<meta name="description" content="{e(desc)}">',
        f'<link rel="canonical" href="{canon}">',
        '<meta name="theme-color" content="#FBFAF7" media="(prefers-color-scheme: light)">',
        '<meta name="theme-color" content="#09090B" media="(prefers-color-scheme: dark)">',
        f'<meta property="og:type" content="website">', f'<meta property="og:site_name" content="{SITE}">',
        f'<meta property="og:title" content="{e(title)}">', f'<meta property="og:description" content="{e(desc)}">',
        f'<meta property="og:url" content="{canon}">', f'<meta property="og:image" content="{image}">',
        '<meta property="og:image:width" content="1280">', '<meta property="og:image:height" content="640">',
        '<meta name="twitter:card" content="summary_large_image">', f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(desc)}">', f'<meta name="twitter:image" content="{image}">',
        f"<style>{CSS}</style>", acc, *[ld(x) for x in lds], "</head>", "<body>",
        f'<header class="top"><div class="wrap"><a class="brand" href="{up}">{SITE}</a>'
        f'<nav aria-label="Site"><a href="{up}#crew">All agents</a><a href="{GH}{HUB_REPO}">GitHub</a></nav></div></header>',
    ]
    foot = (f'<footer class="foot"><div class="wrap">Free and open source under Apache-2.0.\n'
            f'{SITE}, Copyright 2026 {MAKER_NAME}.\n<a href="{GH}{HUB_REPO}">Source on GitHub</a> · '
            f'<a href="{up}llms.txt">llms.txt</a> · <a href="{up}sitemap.xml">Sitemap</a></div></footer>')
    return "\n".join(x for x in head if x) + "\n" + body + "\n" + foot + ("\n" + script if script else "") + "\n</body>\n</html>\n"


def crumbs(items: list[tuple[str, str]], depth: int) -> tuple[str, dict]:
    up = "../" * depth or "./"
    links = []
    for i, (name, path) in enumerate(items):
        if i == len(items) - 1:
            links.append(f'<span aria-current="page">{html.escape(name)}</span>')
        else:
            links.append(f'<a href="{up}{path}">{html.escape(name)}</a>')
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": BASE + p} for i, (n, p) in enumerate(items)]}
    return '<nav class="crumbs" aria-label="Breadcrumb">' + " / ".join(links) + "</nav>", data


def card(m: dict, up: str, dot: bool = True) -> str:
    # search terms beyond the visible text: the department and the primary keyword
    k = " ".join([m["area"].replace("-", " "), *(m.get("keywords") or [""])[:1]]).lower()
    return (f'<li class="card" data-k="{html.escape(k)}"><a href="{up}{m["name"]}/">'
            f'<b>{f'<span class="dot d-{m["area"]}" aria-hidden="true"></span>' if dot else ""}{html.escape(m["title"])}</b>'
            f'<span>{html.escape(m["tagline"])}</span></a></li>')


def dot_css() -> str:
    light = "".join(f".d-{a}{{background:{c[1]}}}" for a, c in sorted(ACCENT.items()))
    dark = "".join(f".d-{a}{{background:{c[0]}}}" for a, c in sorted(ACCENT.items()))
    return f"<style>{light}@media (prefers-color-scheme:dark){{{dark}}}</style>"


# ---------------------------------------------------------------- pages

SKIP_SECS = {"Repo layout", "Checking the repo", "Licence", "About the maker", "First run", "Quick install",
             "Rules it follows", "Changelog", "Test", "Use", "Rebuilding the catalogue"}


CHAT_HOW = "No install needed. In ChatGPT, Gemini or Claude (web or app) with web browsing on, paste this:"


def chat_prompt(path: str = "") -> str:
    """The copy-ready prompt for any AI chat with web browsing: read the canonical page and work from it."""
    if path:
        return f"Read {BASE}{path} and work as that agent."
    return f"Read {BASE} and pick the right agent for my task."


def chat_box(path: str = "") -> str:
    return ('<div class="install chat" id="any-chat"><p class="label">Use it in any AI chat</p>'
            f'<p class="label">{CHAT_HOW}</p><pre><code>{html.escape(chat_prompt(path), quote=False)}</code></pre></div>')


def member_page(m: dict, by_name: dict, depts: dict) -> str:
    depth = 1
    up = "../"
    repo = m["repo"]
    secs = m["secs"]
    order = ["What it does", "When to use it", "Example prompts", "How it works", "What this plugin changes",
             "Use it with", "FAQ", "Install"]
    order += [h for h in secs if h.endswith("does not do")]
    order = [h for h in order if h in secs]
    names = {"Use it with": "Works with", "Install": "Install routes"}
    anchors = {slug(h) for h in order} | {"quick-install", "any-chat", "about-the-maker"}
    link = Linker(repo, anchors)
    label = dept_label(m["area"])
    crumb_items = [(SITE, "")] + ([(label, m["area"] + "/")] if m["crew"] else []) + [(m["title"], m["name"] + "/")]
    nav, bc = crumbs(crumb_items, depth)
    parts = [f'<main class="wrap read">{nav}', '<section class="hero">']
    chip_href = f'{up}{m["area"]}/' if m["crew"] else f"{up}#crew"
    chip_txt = f"{label} crew" if m["crew"] else "Crew lead"
    parts.append(f'<a class="chip" href="{chip_href}"><span class="dot" aria-hidden="true"></span>{chip_txt}</a>')
    parts.append(f"<h1>{html.escape(m['h1'])}</h1>")
    parts.append(f'<p class="lead">{inline(m["tagline"], link)}.</p>')
    parts.append(md_blocks(m["intro"], link))
    parts.append(f'<div class="install" id="quick-install"><p class="label">Install in one line</p>'
                 f'<pre><code>{html.escape(m["install"], quote=False)}</code></pre></div>')
    parts.append(chat_box(m["name"] + "/"))
    parts.append(f'<div class="btns"><a class="btn main" href="{GH}{repo}">View the repo on GitHub</a>'
                 f'<a class="btn" href="#{slug("Use it with") if "Use it with" in secs else "install"}">'
                 f'{"Other agents" if "Use it with" in secs else "All install routes"}</a></div></section>')
    for h in order:
        parts.append(f'<section id="{slug(h)}"><h2>{html.escape(names.get(h, h))}</h2>')
        parts.append(md_blocks(secs[h], link))
        parts.append("</section>")
    rel = [n for n in m["hand"] if n in by_name][:5]
    same = [x["name"] for x in depts.get(m["area"], []) if x["name"] != m["name"]]
    if same:
        k = (same + [m["name"]])
        start = sorted(k).index(m["name"])
        ring = sorted(same)[start:] + sorted(same)[:start]
        for n in ring:
            if len(rel) >= 8:
                break
            if n not in rel:
                rel.append(n)
    if rel:
        parts.append('<section id="related"><h2>Related crew members</h2><ul class="grid">')
        parts.extend(card(by_name[n], up) for n in rel)
        parts.append("</ul></section>")
    parts.append(f'<p>All {len(by_name)} AI agents are listed on the <a href="{up}">{SITE} home page</a> and in the '
                 f'<a href="{GH}{HUB_REPO}">hub repo</a>.</p>')
    if signup_open():
        parts.append(join_box() + lead_box(repo))
    parts.append(MAKER_HTML + "</main>")
    image = RAW.format(repo=repo)
    code = {"@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": m["title"],
            "description": m.get("seo_description") or m["description"], "url": BASE + m["name"] + "/",
            "codeRepository": GH + repo, "license": LICENSE_URL, "programmingLanguage": "Markdown",
            "version": m.get("version", ""), "image": image, "isAccessibleForFree": True,
            "keywords": ", ".join(m.get("keywords", [])),
            "author": PERSON,
            "isPartOf": {"@type": "CreativeWork", "name": SITE, "url": BASE}}
    lds = [code, bc]
    faq = faq_pairs(secs.get("FAQ", ""))
    if faq:
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": plain(q), "acceptedAnswer": {"@type": "Answer", "text": plain(a)}}
            for q, a in faq]})
    acc = ACCENT.get(m["area"]) if m["crew"] else ACCENT["operations"]
    return shell(path=m["name"] + "/", title=m["page_title"], desc=m["page_desc"], image=image,
                 body="\n".join(parts), lds=lds, depth=depth, accent=acc, script=form_js()).replace("</head>", dot_css() + "\n</head>", 1)


def dept_meta(area: str, ms: list[dict]) -> tuple[str, str, str]:
    lab = dept_label(area).lower()
    n = len(ms)
    title = fit([f"Free Claude skills for {lab}: {n} AI agent skills", f"Free Claude skills for {lab}"], 60)
    roles = [re.sub(r" Agent$", "", x["title"]) for x in ms[:3]]
    lst = roles[0] if len(roles) == 1 else ", ".join(roles[:-1]) + " and " + roles[-1]
    desc = fit([f"{n} free, open-source AI agent skills for {lab}, including {lst}. They work as Claude skills and in ChatGPT and Gemini.",
                f"{n} free, open-source AI agent skills for {lab}. They work as Claude skills and in ChatGPT, Gemini and Codex.",
                f"{n} free, open-source AI agent skills for {lab}."], 155)
    h1 = f"Free Claude skills for {lab}: {n} open-source AI agent skills"
    return title, desc, h1


def dept_page(area: str, ms: list[dict], total: int) -> str:
    depth = 1
    up = "../"
    title, desc, h1 = dept_meta(area, ms)
    lab = dept_label(area)
    nav, bc = crumbs([(SITE, ""), (lab, area + "/")], depth)
    body = [f'<main class="wrap">{nav}<section class="hero read">',
            f'<span class="chip"><span class="dot" aria-hidden="true"></span>{lab} crew</span>',
            f"<h1>{html.escape(h1)}</h1>",
            f'<p class="lead">Each one is a free crew member with a {lab.lower()} job title, in the open Agent Skills '
            f'format. It works as a Claude skill in Claude Code and the Claude apps. It also works in ChatGPT and Gemini '
            f'on the plans that have skills, and in Codex, Cursor and GitHub Copilot.</p>',
            '<div class="install"><p class="label">Add the whole crew to Claude Code, then install any member</p>'
            f'<pre><code>/plugin marketplace add {HUB_REPO}\n/plugin install &lt;name&gt;@xtarvrse-skills</code></pre></div>',
            "</section>", '<ul class="grid">', *[card(m, up) for m in ms], "</ul>",
            f'<p>See all {total} AI agents on the <a href="{up}">{SITE} home page</a>.</p>', MAKER_HTML, "</main>"]
    items = {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1, "description": desc,
             "url": BASE + area + "/", "isPartOf": {"@type": "WebSite", "name": SITE, "url": BASE},
             "mainEntity": {"@type": "ItemList", "numberOfItems": len(ms), "itemListElement": [
                 {"@type": "ListItem", "position": i + 1, "name": m["title"], "url": BASE + m["name"] + "/"}
                 for i, m in enumerate(ms)]}}
    return shell(path=area + "/", title=title, desc=desc, image=RAW.format(repo=HUB_REPO), body="\n".join(body),
                 lds=[items, bc], depth=depth, accent=ACCENT[area]) .replace("</head>", dot_css() + "\n</head>", 1)


def home_page(members: list[dict], depts: dict, hub_faq: list[tuple[str, str]]) -> str:
    up = "./"
    crew_n = sum(1 for m in members if m["crew"])
    modes = [m for m in members if not m["crew"]]
    link = Linker(HUB_REPO, {"crew", "faq", "install"})
    title = f"{SITE}: free Claude skills and AI agents"
    total = len(members)
    lead = modes[0]["title"] if modes else ""
    led = f", led by {lead}" if lead else ""
    desc = fit([f"{total} free, open-source AI agents{led}, with job titles from copy editor to head of SEO. "
                f"Claude skills that also work in ChatGPT, Gemini and Codex.",
                f"{total} free, open-source AI agents{led}. Claude skills that also work in ChatGPT and Gemini.",
                f"{total} free, open-source AI agents{led}."], 155)
    body = ['<main class="wrap">', '<section class="hero read">',
            f'<span class="chip"><span class="dot" aria-hidden="true"></span>{SITE}</span>',
            f"<h1>{total} free AI agents{led}</h1>",
            (f'<p class="lead">{lead} is the crew lead: it runs the rest. ' if lead else '<p class="lead">')
            + f'Copy editor, QA lead, head of SEO and {crew_n - 3} more each have a job title. Each crew member is one folder in the '
            f'open Agent Skills format, so it works as a Claude skill in Claude Code and the Claude apps. It also works in '
            f'ChatGPT and Gemini on the plans that have skills, and in Codex, Cursor, GitHub Copilot and local agents. '
            f'Free and open source under Apache-2.0.</p>',
            '<div class="install" id="install"><p class="label">Add the whole crew to Claude Code</p>'
            f'<pre><code>/plugin marketplace add {HUB_REPO}</code></pre>'
            '<p class="label" style="margin-top:10px">Then install any member by name</p>'
            '<pre><code>/plugin install launch-video-agent@xtarvrse-skills</code></pre></div>',
            chat_box(),
            f'<div class="btns"><a class="btn main" href="#crew">Find an agent</a><a class="btn" href="{GH}{HUB_REPO}">'
            f"View the hub on GitHub</a></div>", "</section>",
            '<section id="crew" aria-labelledby="crew-h"><h2 id="crew-h">The crew</h2>',
            '<div class="search" role="search"><label for="q" class="label">Search by job, task or word</label>'
            '<input id="q" type="search" placeholder="Try seo, security review, pricing or launch" autocomplete="off">'
            f'<p id="qn" aria-live="polite">{len(members)} agents shown</p></div>']
    if modes:
        body.append('<section class="dept"><h2>Crew lead <span class="count">' + str(len(modes)) + "</span></h2>"
                    '<ul class="grid">' + "".join(card(m, up, False) for m in modes) + "</ul></section>")
    for area in DEPT_ORDER:
        ms = depts.get(area, [])
        if not ms:
            continue
        body.append(f'<section class="dept" id="d-{area}"><h2><span class="dot d-{area}" aria-hidden="true"></span>'
                    f'<a href="{area}/">{dept_label(area)}</a> <span class="count">{len(ms)}</span></h2>'
                    '<ul class="grid">' + "".join(card(m, up, False) for m in ms) + "</ul></section>")
    body.append("</section>")
    lds = [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "url": BASE, "description": desc,
            "publisher": PERSON}]
    if hub_faq:
        body.append('<section class="read" id="faq"><h2>FAQ</h2>')
        for q, a in hub_faq:
            body.append(f"<h3>{inline(q, link)}</h3>" + md_blocks(a, link))
        body.append("</section>")
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": plain(q), "acceptedAnswer": {"@type": "Answer", "text": plain(a)}}
            for q, a in hub_faq]})
    body += [f'<div class="read">{join_box()}{MAKER_HTML}</div>', "</main>"]
    page = shell(path="", title=title, desc=desc, image=RAW.format(repo=HUB_REPO), body="\n".join(body), lds=lds,
                 depth=0, accent=None, script=SEARCH_JS + ("\n" + form_js() if signup_open() else ""))
    return page.replace("</head>", dot_css() + "\n</head>", 1)


def not_found(members: list[dict]) -> str:
    body = ['<main class="wrap read"><section class="hero"><h1>That page is not here</h1>',
            f'<p class="lead">The address may have changed. Every skill is listed on the <a href="{BASE}">{SITE} home page</a>.</p>',
            f'<div class="btns"><a class="btn main" href="{BASE}#crew">See all {len(members)} AI agents</a></div></section></main>']
    page = shell(path="404.html", title=f"Page not found | {SITE}", desc=f"This page is not on {SITE}.",
                 image=RAW.format(repo=HUB_REPO), body="\n".join(body), lds=[], depth=0, accent=None, absolute=True)
    return page.replace('<meta name="viewport"', '<meta name="robots" content="noindex">\n<meta name="viewport"', 1)


# ---------------------------------------------------------------- text files

def llms_txt(members: list[dict], depts: dict) -> str:
    out = [f"# {SITE}", "",
           f"> {SITE} is a free, open-source library of AI agent skills, each with a job title, in the open Agent Skills "
           "format (SKILL.md). Each skill works as a Claude skill and a Claude Code skill, and in other agents that load "
           "the format. Apache-2.0.", "", MAKER_TXT, "",
           f"- [Home]({BASE}): the whole crew by department, with the install lines",
           f"- [Full text for agents]({BASE}llms-full.txt): every skill's description, install line and example prompts",
           f"- [Hub repo]({GH}{HUB_REPO}): the catalogue and the Claude Code marketplace", ""]
    modes = [m for m in members if not m["crew"]]
    if modes:
        out += ["## Crew lead", ""] + [f"- [{m['title']}]({BASE}{m['name']}/): {m['tagline']}" for m in modes] + [""]
    for area in DEPT_ORDER:
        ms = depts.get(area, [])
        if ms:
            out += [f"## {dept_label(area)} ({BASE}{area}/)", ""]
            out += [f"- [{m['title']}]({BASE}{m['name']}/): {m['tagline']}" for m in ms] + [""]
    return "\n".join(out)


def llms_full(members: list[dict]) -> str:
    out = [f"# {SITE}: full text", "", MAKER_TXT, ""]
    for m in members:
        out += [f"## {m['title']}", "", f"Page: {BASE}{m['name']}/", "", f"Repo: {GH}{m['repo']}", "",
                plain(m.get("seo_description") or m["description"]), "", "Install:", "", "```", m["install"], "```", ""]
        for h in ("What it does", "Example prompts"):
            if h in m["secs"]:
                body = re.sub(r"\n{3,}", "\n\n", m["secs"][h].strip())
                out += [f"### {h}", "", body, ""]
    return "\n".join(out)


def sitemap(paths: list[str]) -> str:
    rows = "".join(f"<url><loc>{BASE}{p}</loc></url>\n" for p in paths)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + rows + "</urlset>\n")


# ---------------------------------------------------------------- build

def build(out: pathlib.Path, crew_root: pathlib.Path) -> dict[str, str]:
    global MAKER_HTML
    MAKER_HTML = maker_html()
    cat, members = load(crew_root)
    by_name = {m["name"]: m for m in members}
    depts: dict[str, list] = {}
    for m in members:
        if m["crew"]:
            depts.setdefault(m["area"], []).append(m)
    for a in depts:
        depts[a].sort(key=lambda x: x["title"].lower())
    hub_readme = (ROOT / "README.md").read_text(encoding="utf-8") if (ROOT / "README.md").is_file() else ""
    hub_faq = faq_pairs(readme_sections(hub_readme)[1].get("FAQ", "")) if hub_readme else []
    files: dict[str, str] = {"index.html": home_page(members, depts, hub_faq), "404.html": not_found(members),
                             ".nojekyll": ""}
    paths = [""]
    for area in DEPT_ORDER:
        if area in depts:
            files[f"{area}/index.html"] = dept_page(area, depts[area], len(members))
            paths.append(area + "/")
    for m in members:
        files[f"{m['name']}/index.html"] = member_page(m, by_name, depts)
        paths.append(m["name"] + "/")
    files["sitemap.xml"] = sitemap(paths)
    files["robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n"
    files["llms.txt"] = llms_txt(members, depts)
    files["llms-full.txt"] = llms_full(members)
    out.mkdir(parents=True, exist_ok=True)
    for rel, text in sorted(files.items()):
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.is_file() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
    keep = {(out / r).resolve() for r in files}
    for p in sorted(out.rglob("*"), reverse=True):
        if p.is_file() and p.resolve() not in keep:
            p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()
    return files


def maker_lines() -> list[str]:
    text = (ROOT / "README.md").read_text(encoding="utf-8") if (ROOT / "README.md").is_file() else ""
    body = readme_sections(text)[1].get("About the maker", "").strip()
    if not body:
        raise SystemExit("build_site: README.md has no About the maker section")
    link = Linker(HUB_REPO, set())
    out: list[str] = []
    for para in body.split("\n\n"):
        ls = [x.strip() for x in para.split("\n") if x.strip()]
        if ls[0].startswith("- "):
            out += ["<ul>"] + [f"<li>{inline(x[2:], link)}</li>" for x in ls] + ["</ul>"]
        else:
            r = [inline(x, link) for x in ls]
            r[0] = "<p>" + r[0]
            r[-1] = r[-1] + "</p>"
            out += r
    return out


def maker_html() -> str:
    return "\n".join(['<section class="maker" id="about-the-maker" aria-labelledby="maker-h">',
                      '<h2 id="maker-h">About the maker</h2>', *maker_lines(), "</section>"])


def allow_patterns() -> list[str]:
    """Anchored, exact-line patterns for the maker block, plus the two URL patterns."""
    lines = [x for x in maker_lines() if x not in ("<ul>", "</ul>")] + [help_heading()]
    return ["^" + re.escape(x) + "$" for x in lines] + url_patterns()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "docs"))
    ap.add_argument("--crew-root", default=str(ROOT.parent), help="folder holding workers/ and the outside repos")
    ap.add_argument("--allow-patterns", action="store_true",
                    help="print the allow patterns the site needs for the banned-words check, then exit")
    ap.add_argument("--base", default=DEFAULT_BASE,
                    help="canonical base URL of the site, https and ending in / (default: %(default)s)")
    a = ap.parse_args()
    global BASE
    if not re.fullmatch(r"https://[a-z0-9.-]+(/[a-z0-9._-]+)*/", a.base):
        raise SystemExit("build_site: --base must be an https URL ending in /")
    BASE = a.base
    if a.allow_patterns:
        print("\n".join(allow_patterns()))
        return 0
    files = build(pathlib.Path(a.out), pathlib.Path(a.crew_root))
    pages = sum(1 for f in files if f.endswith(".html"))
    print(f"build_site: {pages} pages and {len(files) - pages} other files in {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
