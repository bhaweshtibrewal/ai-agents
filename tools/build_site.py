#!/usr/bin/env python3
"""Build the AI crew website (GitHub Pages, served from docs/).

Usage:
    python3 -I tools/build_site.py [--out docs] [--crew-root ..] [--base https://bhaweshtibrewal.com/ai-agents/]

One static page per crew member at /<name>/, one page per department at /<department>/ and a home page with the
whole crew and a plain search box. Pages that start with a job stand under /do/ (catalog/outcomes.json). Beside each member page stands agent.txt, the whole agent as one text for a chat. Also
search.json, sitemap.xml, robots.txt, llms.txt, llms-full.txt, 404.html and .nojekyll.

Inputs (read only): catalog/skills.json, catalog/outcomes.json with its examples, this repo's README.md (the FAQ), and each crew repo's README.md and
skills/<name>/SKILL.md (the hand-offs). Crew repos live in ../workers/<name>/, or ../<name>/ for the repos kept outside
workers/ (launch-video-agent, frontier-mode).

The output is deterministic: no clock and sorted iteration. Files in the output folder that the build did not write
are removed, so a second run changes nothing. Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import pathlib
import re
import subprocess
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
GH = "https://github.com/"
HUB_REPO = "bhaweshtibrewal/ai-agents"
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
# One person, one id: the Person of the home page of his own site, so search engines join the two.
PERSON = {"@type": "Person", "@id": f"https://{USER}.com/#person", "name": MAKER_NAME, "url": f"https://{USER}.com/", "sameAs": [GH + USER]}

# The header, the footer and the phone bar are those of the maker's own site (its src/content/chrome.ts and site.ts), with
# the same addresses in full, so a copy of these pages on another host leads to the same places.
HOME = f"https://{USER}.com/"
BOOK = f"https://cal.com/{USER}/discovery"
WHATSAPP = "https://wa.me/918296525914"
LINKEDIN = f"https://www.linkedin.com/in/{USER}/"
MAIL = f"hello&#64;{USER}.com"  # the entity: see CONTACT_HTML
MENU = (("Work", "work"), ("Products", "ventures"), ("AI agents", "ai-agents/"), ("Resources", "resources"), ("About", "about"),
        ("Hire me", "hire-me"))
MORE = (("Marketing", "marketing"), ("Product", "product"), ("AI tech", "tech"), ("Business Ops", "ops"),
        ("Entrepreneur", "founder"), ("What I\u2019ve built", "built"), ("Free Photo Editor", "tools/free-photoeditor"),
        ("Contact", "contact"), ("RSS", "resources/rss.xml"), ("Privacy", "privacy"))
DEPT_ORDER = ["engineering", "security", "product", "design", "marketing", "sales", "customer-success",
              "operations", "finance", "legal", "people"]
LABEL = {"customer-success": "Customer success"}
ACRONYMS = re.compile(r"^[A-Z0-9][A-Z0-9-]*[A-Z0-9]$")

# The maker block (oss-workers-plan repo-seo/MAKER-BLOCK.md) is read from this repo's README "About the maker" section
# and rendered one HTML line per source line, so the private banned-words check can allow exactly these lines and
# nothing else: `--allow-patterns` prints one anchored pattern per line for private/allow-patterns.txt and the CI
# secret. Keeping the words out of this file keeps the file itself clean for that check.
# Site and image URLs carry the GitHub user name, so they get their own narrow patterns.
def url_patterns() -> list[str]:
    pages = "|".join(re.escape(h) for _, h in (*MENU, *MORE) if h != "ai-agents/")
    return [re.escape(HOME) + f'(?:{pages})?(?=")', re.escape(BOOK) + '(?=")', re.escape(LINKEDIN) + '(?=")', re.escape(MAIL),
            re.escape(BASE) + r"[A-Za-z0-9./#-]*",
            re.escape(f"https://raw.githubusercontent.com/{USER}/") + r"[a-z0-9-]+/main/assets/social-preview\.png"]
# Opt-in sign-up and the help form (his ask 30 Dec 11:59: opt-in only; privacy notice approved 30 Dec 13:31, "privacy
# ok"). While either is empty the site renders no form at all.
# Cloudflare Turnstile (managed mode, widget "AI agents forms", hostnames: the main site and the GitHub Pages copy).
# The site key is public. Its script is the one outside script the site loads, and only on pages with a form.
TURNSTILE_SITE_KEY = "0x4AAAAAAHJNrl0sUdFnrGQz"
TURNSTILE_TAG = '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>'
SIGNUP_URL = "https://signup.xtarvrse.com"  # the crew-signup Worker on its custom domain (https only)
PRIVACY_PATH = "privacy/"
PRIVACY_URL = DEFAULT_BASE + PRIVACY_PATH    # the published notice the consent boxes link to; follows --base
PRIVACY_SRC = ROOT / "tools" / "privacy_notice.txt"  # the approved words, with {SITE} {MAKER} {FIRST} {CLI} {CONTACT}
# The approved contact address, written with the &#64; entity. Every browser shows the plain address; simple address
# harvesters miss it and this public repo stays free of raw addresses (tools/check_repo.py).
CONTACT_HTML = "hello&#64;xtarvrse.com"
MAKER_TXT = f"Made by {MAKER_NAME} ({GH}{USER}). Help: https://www.linkedin.com/in/{USER}"

def _min(css: str) -> str:
    """Collapse the readable style sheet below to one line (the pages carry it inline)."""
    s = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*([{};,>])\s*", r"\1", s)
    s = re.sub(r":\s+", ":", s)
    return s.replace(";}", "}").strip() + "\n"


CSS = _min(r"""
/* The look of the agent pages: the maker's own site since 31 Dec 2026. White, one blue, DM Sans in two weights, light
   only. Tokens, header, footer, buttons, rows and the phone bar are his src/styles/site.css and inner.css, so a visitor who
   clicks "AI agents" stays on the same site. build_site.py puts this in every page as one line.
   The two font files are the site's own (/fonts/). On another host the system sans takes over. */
@font-face{font-family:DM;src:url(/fonts/dm-sans-400.woff2) format("woff2");font-weight:400;font-display:swap}
@font-face{font-family:DM;src:url(/fonts/dm-sans-700.woff2) format("woff2");font-weight:700;font-display:swap}
:root{color-scheme:light;--ink:#101521;--blue:#164bee;--deep:#0f3bc4;--text:#455066;--line:#d3dce9;--line2:#b4c2da;--ice:#f3f7fe;
  --h2:clamp(32px,3.2vw,44px);--l:24px;--m:20px;--b:18px;--s:16px;--xs:14px;
  --gutter:max(20px,5.7vw);--air:clamp(64px,7.4vw,104px);--head:76px;--ease:cubic-bezier(.16,1,.3,1)}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:24px;accent-color:var(--blue);-webkit-text-size-adjust:100%}
body,h1,h2,h3,p,ul,ol{margin:0}
ul,ol{padding:0;list-style:none}
body{background:#fff;color:var(--ink);font:var(--s)/1.5 DM,Arial,sans-serif;letter-spacing:-.01em;-webkit-font-smoothing:antialiased}
::selection{background:var(--blue);color:#fff}
a{color:inherit;text-decoration:none}
:focus-visible{outline:3px solid var(--blue);outline-offset:3px;border-radius:6px}
main:focus{outline:0}
svg{display:block;max-width:100%}
button,input,textarea{font:inherit;color:inherit;letter-spacing:inherit}
button,summary{cursor:pointer}
summary{list-style:none}
summary::-webkit-details-marker{display:none}
[hidden]{display:none!important}
h1,h2,h3{text-wrap:balance;letter-spacing:-.04em;line-height:1.1}
h2{font-size:var(--h2)}
h3{font-size:var(--l);letter-spacing:-.03em;line-height:1.2}
p{text-wrap:pretty;color:var(--text);max-width:62ch}
.wrap{width:min(calc(100% - 2 * var(--gutter)),1216px);margin-inline:auto}
.sr,.skip:not(:focus){position:absolute!important;clip-path:inset(50%);width:1px;height:1px;overflow:hidden;white-space:nowrap}
.skip:focus{position:fixed;top:12px;left:12px;z-index:30;background:#fff;padding:12px}
.icon{flex:none;width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:14px;min-height:54px;padding:12px 22px;border-radius:8px;border:2px solid var(--blue);
  background:var(--blue);color:#fff;font-weight:700;line-height:1.2;white-space:nowrap;transition:background .15s,border-color .15s,scale .12s var(--ease)}
.btn:hover{background:var(--deep);border-color:var(--deep)}
.btn:active{scale:.975}
.btn.dark{min-height:46px;padding:9px 18px;background:var(--ink);border-color:var(--ink)}
.btn.dark:hover{background:var(--blue);border-color:var(--blue)}
.btn.line{background:#fff;color:var(--ink);border-color:var(--line2)}
.btn.line:hover{border-color:var(--blue);color:var(--deep)}
.btn.small{min-height:46px;padding:8px 18px}
.textlink{display:inline-flex;align-items:center;gap:8px;min-height:44px;font-weight:700;color:var(--deep);white-space:nowrap}
.textlink:hover{text-decoration:underline;text-underline-offset:5px;text-decoration-thickness:2px}
.lead{font-size:var(--m);line-height:1.45}
.sub{font-size:var(--b);margin-top:12px;text-wrap:balance}
.fine{font-size:var(--xs);line-height:1.45}
.actions{display:flex;flex-wrap:wrap;gap:12px;margin-top:26px}

/* header, footer and phone bar */
.top{border-bottom:1px solid var(--line);position:relative;z-index:9;background:#fff}
.mast{height:var(--head);display:flex;align-items:center;justify-content:space-between}
.brand{display:flex;align-items:center;gap:11px;font-size:var(--m);font-weight:700;letter-spacing:-.04em}
.bt{width:36px;color:var(--blue)}
.wide{display:flex;gap:clamp(18px,2.3vw,36px);font-weight:700}
.wide a{padding:10px 0}
.wide a:hover,.menu nav a:hover{color:var(--blue)}
.menu{display:none}
.end{border-top:1px solid var(--line)}
.foot{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 30px;padding:22px 0;color:var(--text)}
.foot a{display:inline-block;padding:8px 0;margin-left:24px;color:var(--ink)}
.foot span:first-child{padding:8px 0}
.foot a:hover,.more a:hover{color:var(--blue)}
.more{display:flex;flex-wrap:wrap;align-items:center;gap:0 24px;margin-top:-12px;padding-bottom:22px;font-size:var(--xs);color:var(--text)}
.more a{display:inline-flex;align-items:center;min-height:36px}
.dock{display:none}

/* the top of a page, with the site's circuit lines */
.head{position:relative;overflow:hidden;border-bottom:1px solid var(--line)}
.head:before{content:"";position:absolute;inset:0 0 0 52%;background-image:linear-gradient(#e6edfb 1px,transparent 1px),linear-gradient(90deg,#e6edfb 1px,transparent 1px);
  background-size:36px 36px;-webkit-mask-image:radial-gradient(closest-side at 62% 46%,#000 30%,transparent 100%);mask-image:radial-gradient(closest-side at 62% 46%,#000 30%,transparent 100%)}
.head .wrap{position:relative;padding-block:clamp(48px,5.4vw,80px) clamp(44px,5vw,72px)}
.head h1{font-size:clamp(38px,4.4vw,60px);line-height:1.04;max-width:15em}
.head .lead{margin-top:18px;max-width:36em}
.head .wrap>*:not(.lines){position:relative}
.lines{position:absolute;right:calc((100% - 100vw)/2);top:0;height:100%;width:min(46vw,680px);max-width:none;pointer-events:none}
.ln{display:block}
.h1s{display:block;margin-top:14px;font-size:var(--b);font-weight:400;line-height:1.4;letter-spacing:-.01em;color:var(--text);text-wrap:pretty}
.h1s:first-letter{text-transform:uppercase}
.crumbs{display:flex;flex-wrap:wrap;gap:4px 10px;color:var(--text);margin-bottom:22px}
.crumbs a{display:inline-block;padding:10px 0;margin:-10px 0}
.crumbs a:hover{color:var(--blue)}
.agent .wrap{padding-block:clamp(32px,3.4vw,48px) clamp(36px,3.8vw,52px)}
.agent h1{max-width:12em}
.agent .h1s+*{margin-top:18px}
.agent .lead{color:var(--ink);max-width:33em}

.first{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,480px);gap:32px clamp(32px,5vw,80px);align-items:start}
.first .actions{margin-top:22px}
.first .fine{margin-top:14px;max-width:54ch}
.first .fine a,.how .fine a{color:var(--deep);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}
.shot{border:1px solid var(--line);border-radius:12px;background:#fff;padding:24px 26px}
.shot h2{font-size:var(--s);letter-spacing:-.01em;line-height:1.4}
.shot h2:not(:first-child){margin-top:18px;padding-top:18px;border-top:1px solid var(--line)}
.shot p{color:var(--ink);overflow-wrap:anywhere}
.shot h2+p{margin-top:4px}
.shot .was,.shot .fine{color:var(--text)}
.shot .fine{margin-top:10px}
.shot .fine+p{margin-top:2px}
.shot .big{font-size:var(--b);font-weight:700;line-height:1.4}
.need{margin-top:20px}
.need h2{font-size:var(--s);letter-spacing:-.01em;line-height:1.4}
.need ul{display:grid;gap:4px;margin-top:6px;padding-left:20px;list-style:disc;color:var(--text)}
.need li::marker{color:var(--blue)}
.shot .fine a{color:var(--deep);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}
.steps{counter-reset:s;border-top:1px solid var(--line);margin:32px 0}
.steps li{counter-increment:s;display:grid;grid-template-columns:minmax(0,5fr) minmax(0,8fr);gap:8px 32px;padding:22px 0;border-bottom:1px solid var(--line)}
.steps h3{font-size:var(--m);display:flex;gap:14px}
.steps h3:before{content:counter(s);color:var(--blue)}
.steps h3 a:hover{color:var(--deep);text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:5px}
.steps p+p{margin-top:6px}
.steps .ask{color:var(--ink);font-weight:700}
.quote{border:1px solid var(--line);border-radius:8px;background:var(--ice);padding:16px 18px}
.quote>*+*{margin-top:12px}
.opens{display:flex;flex-wrap:wrap;gap:0 20px;margin-top:14px}
#do{padding-top:clamp(36px,3.6vw,52px)}
.do{display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:4px 20px}
#start .row{grid-template-columns:minmax(0,1fr) minmax(0,1.5fr) auto}
.how .prose ol{gap:10px}
.agent~.sec{padding-block:clamp(52px,5.4vw,76px)}

/* search */
.find{position:relative;margin-top:26px;max-width:620px}
.find .icon{position:absolute;left:16px;top:18px;color:var(--blue)}
.find input{width:100%;height:58px;border:2px solid var(--line2);border-radius:8px;background:#fff;padding:0 16px 0 50px;caret-color:var(--blue);-webkit-appearance:none;appearance:none}
.find input::placeholder{color:#5d6980;opacity:1}
.find input:hover{border-color:#8fa1c0}
.find input:focus{border-color:var(--blue);outline:3px solid #164bee2e;outline-offset:0}
.under{display:flex;flex-wrap:wrap;align-items:center;gap:0 28px;margin-top:8px}
.under p:empty{display:none}
#found{padding-block:clamp(36px,4vw,56px)}
#q0{margin-bottom:18px}
.which{overflow-x:auto;margin-top:24px}
.which table{width:100%;border-collapse:collapse;text-align:left}
.which th,.which td{padding:12px 24px 12px 0;border-bottom:1px solid var(--line);vertical-align:top}
.which a{color:var(--blue)}

/* sections and plain rows */
.sec{padding-block:var(--air)}
.sec+.sec{border-top:1px solid var(--line)}
.tint{background:var(--ice)}
.rows{border-top:1px solid var(--line);margin-top:32px}
.row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr) 170px;gap:6px 40px;align-items:center;padding:16px 0;border-bottom:1px solid var(--line)}
.row h3{font-size:var(--m)}
.row h3 a:hover,.dept h3 a:hover{color:var(--deep);text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:5px}
.row .btn{justify-self:end}
.ag{border-bottom:1px solid var(--line)}
.ag a{display:grid;align-items:baseline;grid-template-columns:minmax(0,5fr) minmax(0,8fr);gap:2px 32px;padding:14px 0}
.ag b{line-height:1.4}
.ag .t{color:var(--text)}
.ag a:hover b{color:var(--deep);text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:4px}
.jump{display:flex;flex-wrap:wrap;gap:8px;margin-top:26px}
.jump a{display:inline-flex;align-items:center;gap:7px;min-height:46px;border:1.5px solid var(--line2);border-radius:8px;background:#fff;padding:8px 16px;font-weight:700}
.jump a:hover{border-color:var(--blue);color:var(--deep)}
.jump small{font-size:inherit;font-weight:400;color:var(--text)}
.jump [aria-current]{background:var(--blue);border-color:var(--blue);color:#fff}
.jump [aria-current] small{color:#fff}
.dept{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,3fr);gap:8px 40px;align-items:start;margin-top:64px;scroll-margin-top:24px}
.dept>div{position:sticky;top:24px;padding-top:12px}
.dept .rows{margin-top:0}
.dept p{margin-top:4px}

/* prompts and commands */
code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
code{font-size:.88em;overflow-wrap:anywhere}
pre{margin:0;font-size:var(--xs);line-height:1.6;white-space:pre-wrap;overflow-wrap:anywhere}
pre code{font-size:inherit}
.cmd{display:flex;align-items:center;gap:12px;border:1px solid var(--line);border-radius:8px;background:#fff;padding:14px 14px 14px 18px}
.cmd pre{flex:1;min-width:0;padding:4px 0}
.cp{flex:none}
.cp.ok,.cp.ok:hover{background:#fff;border-color:var(--blue);color:var(--deep)}
.cmd .cp,.prompts .cp{min-height:44px;min-width:86px;padding:6px 14px}
.use{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,560px);gap:48px clamp(40px,6vw,96px);align-items:start}
.gets{margin-top:28px;border-top:1px solid var(--line)}
.gets li{padding:18px 0;border-bottom:1px solid var(--line)}
.gets h3{font-size:var(--m)}
.gets p{margin-top:4px}
.wont{margin-top:18px}
.ready{border-radius:12px;background:var(--ice);padding:28px}
.ready h2,.tabs h2{font-size:var(--l);letter-spacing:-.03em}
.ready .hint{margin-top:8px}
.ready .cmd{display:block;margin-top:18px;padding:0;border:0;background:none}
.ready .cmd pre{padding:0}
.ready .cmd code{font:var(--b)/1.5 DM,Arial,sans-serif}
.ready .cp{margin-top:18px;min-height:50px;padding:10px 22px;background:var(--blue);border-color:var(--blue);color:#fff}
.ready .cp:hover{background:var(--deep);border-color:var(--deep);color:#fff}
.tabs{display:flex;flex-wrap:wrap;gap:0 24px;padding:28px 0 0}
.tabs h2,.tabs .hint{flex-basis:100%}
.tabs h2{margin-bottom:8px}
.tabs input{position:absolute;opacity:0;pointer-events:none}
.tabs label{display:inline-flex;align-items:center;min-height:44px;color:var(--text);cursor:pointer}
.tabs label:hover{color:var(--blue)}
.tabs input:checked+label{color:var(--ink);font-weight:700;box-shadow:inset 0 -2px var(--blue)}
.tabs input:focus-visible+label{outline:3px solid var(--blue);outline-offset:3px;border-radius:6px}
.pane{display:none;flex-basis:100%;min-width:0;margin-top:16px}
.pane .cmd{margin-top:8px}
#t1:checked~#p1,#t2:checked~#p2,#t3:checked~#p3{display:block}
.tabs .hint{margin-top:12px}
.hint a,.wont a,.about a,.call a:not(.textlink),.crew-form .consent a,.prose a{color:var(--deep);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}
.hint a:hover,.wont a:hover,.about a:hover,.prose a:hover{text-decoration-thickness:2px}
.prompts{margin-top:32px;border-top:1px solid var(--line)}
.prompts li{display:flex;gap:32px;align-items:center;justify-content:space-between;padding:18px 0;border-bottom:1px solid var(--line)}
.prompts p{font-size:var(--b);color:var(--ink);max-width:68ch;overflow-wrap:anywhere}

/* folds: the answers, the long parts of an agent page and the ways to install */
.faq{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:32px}
.qa{border-bottom:1px solid var(--line)}
.qa:first-child{margin-top:-14px}
.qa summary{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:20px 0}
.qa summary h3{font-size:var(--m);letter-spacing:-.025em}
.qa summary:hover h3,.fold summary:hover b{color:var(--blue)}
summary .icon{color:var(--blue);transition:rotate .25s var(--ease)}
[open]>summary .icon{rotate:45deg}
.prose{padding:0 40px 28px 0;font-size:var(--b);line-height:1.6}
.prose>*+*{margin-top:16px}
.prose p,.prose li{max-width:68ch;color:#2a3244;overflow-wrap:anywhere}
.prose h3{font-size:var(--m);margin-top:28px}
.prose ul,.prose ol{display:grid;grid-template-columns:minmax(0,1fr);gap:8px;padding-left:24px;list-style:disc}
.prose ol{list-style:decimal}
.prose li::marker{color:var(--blue)}
.prose pre{border:1px solid var(--line);border-radius:8px;background:var(--ice);padding:16px 18px}
.fold{border:1px solid var(--line);border-radius:12px}
.fold summary{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:20px 24px}
.fold summary b{display:block;font-size:var(--m);letter-spacing:-.025em}
.fold summary span span{color:var(--text)}
.ways{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px 40px;padding:8px 24px 28px}
.ways .cmd{margin-top:10px}
.ways.one{grid-template-columns:minmax(0,1fr)}
.ways h3{font-size:var(--b)}
.ways .hint{margin-top:4px}
.ways>div+div+div{grid-column:1/-1}
.sec>.wrap>.fold+.jump{margin-top:32px}
table{border-collapse:collapse;width:100%;font-size:var(--s);line-height:1.5}
th,td{text-align:left;vertical-align:top;padding:14px 20px 14px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
th{font-size:var(--xs);color:var(--text)}
td:first-child{font-weight:700;width:26%}

/* help, the maker and the two forms */
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,560px);gap:48px clamp(40px,6vw,96px);align-items:start}
.about p,.about li{color:var(--text);max-width:56ch}
.about p{margin-top:16px}
.about ul{display:grid;gap:8px;margin-top:14px}
.about h2,.crew-form h2{font-size:clamp(26px,2.4vw,32px);letter-spacing:-.035em}
.call{margin-top:22px}
.crew-form form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 20px;margin-top:20px}
.crew-form h2+.msg{margin-top:12px}
.crew-form form>*{grid-column:1/-1}
.crew-form label:nth-of-type(2),.crew-form label:nth-of-type(3){grid-column:auto}
#ask-for-help label:nth-of-type(1),#ask-for-help label:nth-of-type(2){grid-column:auto}
#ask-for-help label:nth-of-type(3){grid-column:1/-1}
.crew-form label{display:grid;gap:6px;font-weight:700}
.crew-form input,.crew-form textarea{width:100%;border:2px solid var(--line2);border-radius:8px;background:#fff;padding:12px 14px;font-weight:400;caret-color:var(--blue)}
.crew-form input{height:52px}
.crew-form textarea{display:block;min-height:120px;resize:vertical}
.crew-form :is(input,textarea):hover{border-color:#8fa1c0}
.crew-form :is(input,textarea):focus{border-color:var(--blue);outline:3px solid #164bee2e;outline-offset:0}
.crew-form .consent{position:relative;display:block;padding-left:34px;font-weight:400;color:var(--text)}
.crew-form .consent input{position:absolute;left:0;top:1px;width:22px;height:22px;margin:0;padding:0}
.crew-form .hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.crew-form button{justify-self:start;min-height:54px;padding:12px 22px;border:2px solid var(--blue);border-radius:8px;background:var(--blue);color:#fff;font-weight:700}
.crew-form button:hover{background:var(--deep);border-color:var(--deep)}
.crew-form button:disabled{background:#5d6980;border-color:#5d6980;cursor:not-allowed}
.crew-form .msg:empty{display:none}

/* the privacy notice */
.doc{max-width:720px;padding-block:clamp(40px,4.6vw,68px) var(--air)}
.doc h1{font-size:clamp(34px,4.2vw,56px);line-height:1.06;margin-bottom:28px}
.doc h2{font-size:clamp(26px,2.4vw,32px);letter-spacing:-.035em;margin:52px 0 14px}
.doc p,.doc li{font-size:var(--b);line-height:1.65;color:#2a3244;max-width:none}
.doc p+p{margin-top:18px}
.doc ol,.doc ul{display:grid;gap:12px;padding-left:26px;margin:16px 0;list-style:disc}
.doc ol{list-style:decimal}
.doc li::marker{color:var(--blue);font-weight:700}
.doc li ul{gap:6px;margin:8px 0 0}

@media (max-width:1180px) and (min-width:1000px){:root{--gutter:4.2vw;--head:64px}.wide{gap:16px}}
@media (max-width:999px){
  :root{--head:64px}
  .wide{display:none}
  .menu{display:block;margin:0 -9px 0 8px}
  .mast>.btn{margin-left:auto}
  .menu summary{width:44px;height:44px;display:grid;place-items:center}
  .menu summary .icon{width:26px;height:26px;color:inherit;rotate:none}
  .menu nav{position:absolute;top:100%;left:0;right:0;background:#fff;padding:10px var(--gutter) 20px;border-bottom:1px solid var(--line);box-shadow:0 18px 30px -12px #13214726}
  .menu nav a{display:block;padding:12px 0;font-weight:700;font-size:var(--b)}
  .lines{width:70vw;opacity:.5}
  .faq,.use,.two,.dept,.first{grid-template-columns:minmax(0,1fr)}
  .dept>div{position:static;padding:0 0 8px}
}
@media (max-width:700px){
  body{padding-bottom:78px}
  .mast>.btn,.lines{display:none}
  .menu{margin-left:auto}
  .lead{font-size:var(--b)}
  .actions{margin-top:20px;gap:10px}
  .actions .btn{width:100%}
  .head:before{inset:0 0 40% 30%}
  .head .wrap{padding-block:32px 36px}
  .head h1{font-size:clamp(34px,9.6vw,44px)}
  .h1s{font-size:var(--s)}
  .rows,.prompts{margin-top:24px}
  .row{grid-template-columns:minmax(0,1fr);padding:18px 0}
  .row .btn{justify-self:start}
  #start .row,.steps li{grid-template-columns:minmax(0,1fr)}
  .do{justify-content:flex-start;margin-top:8px}
  .shot{padding:20px}
  .first{gap:0}
  .first>div:first-child{display:contents}
  .first .fine{order:1}
  .shot{margin-top:18px}
  .shot .fine{order:0}
  .ag a{grid-template-columns:minmax(0,1fr)}
  .ag .t{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .jump a{padding:8px 13px}
  .dept{margin-top:48px}
  .ready{padding:24px 20px;margin-inline:-4px}
  .ready .cp{width:100%}
  .prompts li{display:block}
  .prompts .cp{margin-top:12px}
  .prompts p{font-size:var(--s)}
  .ways{grid-template-columns:minmax(0,1fr);padding:4px 20px 24px}
  .fold summary{padding:18px 20px}
  .prose{padding-right:0;font-size:17px}
  .tw thead{display:none}
  .tw :is(table,tbody,tr,td){display:block;width:auto}
  .tw tr{padding:12px 0;border-bottom:1px solid var(--line)}
  .tw td{padding:2px 0;border:0}
  .foot,.foot span{display:block}
  .foot a{margin:0 20px 0 0}
  .more{margin-top:-8px;gap:0 20px}
  .more a{min-height:44px}
  .dock{display:grid;grid-template-columns:1.25fr 1fr;gap:8px;position:fixed;inset:auto 0 0;z-index:20;background:#fff;border-top:1px solid var(--line);
    padding:10px 16px calc(10px + env(safe-area-inset-bottom));transition:transform .25s}
  .dock .btn{padding:10px;min-height:50px;gap:8px}
  .dock.away{transform:translateY(110%);visibility:hidden}
}
@media (max-width:480px){.crew-form form>label:nth-of-type(n){grid-column:1/-1}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}*,:before,:after{animation:none!important;transition:none!important}}
""")

# Every page: copy buttons (shown only when the script runs), folds that open when their anchor is the target. A menu that
# closes and a phone bar that steps aside while the page shows its own call button (the site's src/scripts/chrome.ts).
COPY_JS = r"""<script>
(function(){var d=document,say=d.createElement('p');say.className='sr';say.setAttribute('role','status');d.body.appendChild(say);
[].forEach.call(d.querySelectorAll('.cp'),function(x){x.hidden=false;x.addEventListener('click',function(){
var b=x.parentNode,ok=done(x);if(ok)put((b.querySelector('code')||b.querySelector('p')).textContent,ok,x)})});
function done(x){var l=x.textContent;if(l==='Copied')return;
return function(){x.textContent=say.textContent='Copied';x.classList.add('ok');setTimeout(function(){x.textContent=l;say.textContent='';x.classList.remove('ok')},1600)}}
function old(t,x){var a=d.createElement('textarea'),y=false;a.value=t;a.style.position='fixed';d.body.appendChild(a);a.select();try{y=d.execCommand('copy')}catch(e){}d.body.removeChild(a);x.focus();return y}
function put(t,ok,x){var c=navigator.clipboard;function fb(){if(old(t,x))ok()}if(c&&c.writeText)c.writeText(t).then(ok,fb);else fb()}
[].forEach.call(d.querySelectorAll('a[data-copy]'),function(x){x.addEventListener('click',function(){var c=d.querySelector('#any-chat code');
if(c&&(old(c.textContent,x)||(navigator.clipboard&&navigator.clipboard.writeText(c.textContent))))say.textContent='The text is copied'})});
[].forEach.call(d.querySelectorAll('[data-whole]'),function(x){x.hidden=false;x.addEventListener('click',function(){var u=x.getAttribute('data-whole'),ok=done(x),c=navigator.clipboard;if(!ok)return;
var f=fetch(u).then(function(r){if(!r.ok)throw 0;return r.text()});function open(){location.href=u}
function two(){f.then(function(t){put(t,ok,x)}).catch(open)}
if(c&&c.write&&window.ClipboardItem)try{c.write([new ClipboardItem({'text/plain':f.then(function(t){return new Blob([t],{type:'text/plain'})})})]).then(ok,two)}catch(e){two()}else two()})});
function o(){var h=location.hash.slice(1),e=h&&d.getElementById(h),f=e;while(e){if(e.tagName==='DETAILS')e.open=true;e=e.parentElement}if(f)f.scrollIntoView()}
window.addEventListener('hashchange',o);if(location.hash)o();
var m=d.querySelector('.menu'),k=d.querySelector('.dock'),own=d.querySelectorAll('[data-dock-off]');
d.addEventListener('keydown',function(e){if(e.key==='Escape'&&m.open){m.open=false;m.querySelector('summary').focus()}});
d.addEventListener('click',function(e){if(!m.contains(e.target))m.open=false});
if(own.length&&window.IntersectionObserver){var n=[],i=new IntersectionObserver(function(es){es.forEach(function(e){n=n.filter(function(x){return x!==e.target});
if(e.isIntersecting)n.push(e.target)});k.classList.toggle('away',n.length>0)});[].forEach.call(own,function(e){i.observe(e)})}})();
</script>"""

def _js(name: str) -> str:
    """A script from tools/ without its comments and indents: the page carries it inline."""
    lines = (re.sub(r"(^|\s)// .*$", "", x).strip() for x in (ROOT / "tools" / name).read_text(encoding="utf-8").split("\n"))
    return re.sub(r"^export ", "", "\n".join(x for x in lines if x), flags=re.M)


def search_words() -> dict:
    """The everyday words of the search (catalog/search-words.json), without the note at its top."""
    d = json.loads((ROOT / "catalog" / "search-words.json").read_text(encoding="utf-8"))
    return {k: d[k] for k in ("skip", "weak", "same", "right", "say")}


def search_js() -> str:
    return f"<script>\n{_js('search.js')}\n{_js('search-page.js')}\n</script>"


def search_items(rows: list[dict]) -> list[dict]:
    """What the search knows of each agent, from its row in catalog/skills.json. The installer reads the same fields."""
    return [{"name": s["name"], "title": s["title"], "job": s["tagline"], "area": s["area"],
             "keys": ", ".join(s.get("keywords") or []), "about": s.get("skill_description") or s["description"]} for s in rows]


def search_json(members: list[dict]) -> str:
    """search.json: the page asks for it when someone goes to the search box. Until then, or when it cannot be read, the
    search knows the titles and job lines on the page."""
    names = {m["name"] for m in members}
    rows = [s for s in json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))["skills"] if s["name"] in names]
    return json.dumps({"words": search_words(), "items": search_items(rows),
                       "jobs": [{"name": o["slug"], "title": o["job"], "job": o["line"], "say": o["say"],
                                 "agents": list(dict.fromkeys(s["agent"] for s in o["steps"]))} for o in outcomes()]}, ensure_ascii=False, separators=(",", ":")) + "\n"


def which_rows(ms: list[dict]) -> list[tuple[str, dict, dict]]:
    """(what you need, the agent for it, the one it is not for) from the "Not for X (use Y)" lines of an area. One row an
    agent, the shortest line. tools/search.js has the same rule for the installer, tests/test_search.py holds them together."""
    rows = {s["name"]: s for s in json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))["skills"]}
    ms = [m for m in rows.values() if m["name"] in {x["name"] for x in ms}]
    best: dict[str, tuple[str, dict, dict]] = {}
    for m in ms:
        no = re.split(r"(?:^|[.!?]\s+)Not for\s", m.get("skill_description") or m["description"], maxsplit=1)
        for need, use in re.findall(r"(.*?)\(use ([^()]*)\)", no[1] if len(no) > 1 else "", re.S):
            need = re.sub(r"^[\s,.;]*(?:or )?(?:for )?", "", need).strip()
            for name in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)+", use):
                if name in rows and rows[name] in ms and (name not in best or len(need) < len(best[name][0])):
                    best[name] = (need, rows[name], m)
    return [best[m["name"]] for m in ms if m["name"] in best]


def which_html(ms: list[dict], up: str) -> str:
    """Many agents side by side need a "Which one?" table. A few do not."""
    rows = which_rows(ms) if len(ms) >= WHICH_FROM else []
    if len(rows) < 3:
        return ""
    short = lambda m: html.escape(re.sub(r" Agent$", "", m["title"]))
    return ('<section class="sec" id="which"><div class="wrap"><h2>Which one?</h2><div class="which"><table><thead><tr><th scope="col">You need</th>'
            '<th scope="col">Take</th><th scope="col">Not</th></tr></thead><tbody>'
            + "".join(f'<tr><td>{html.escape(need[:1].upper() + need[1:])}</td><td><a href="{up}{a["name"]}/">{short(a)}</a></td><td>{short(b)}</td></tr>'
                      for need, a, b in rows) + "</tbody></table></div></div></section>")


WHICH_FROM = 10  # agents in an area before it gets the table


FORM_JS = """<script>
(function(){var ep=%s;function rs(w){try{if(w&&window.turnstile)window.turnstile.reset(w)}catch(e){}}[].forEach.call(document.querySelectorAll('form[data-crew]'),function(f){f.addEventListener('submit',function(e){
e.preventDefault();var o={},m=f.querySelector('.msg'),k=f.getAttribute('data-crew');
[].forEach.call(f.elements,function(x){if(x.name)o[x.name]=x.type==='checkbox'?x.checked:x.value});
var w=f.querySelector('.cf-turnstile');if(w){o.turnstile=o['cf-turnstile-response']||'';delete o['cf-turnstile-response']}
if(k==='lead')o.source_repo=f.getAttribute('data-repo');else o.source='site';m.textContent='Sending';
fetch(ep+'/'+k,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(o)})
.then(function(r){return r.json().catch(function(){return {}})})
.then(function(j){m.textContent=j.message||j.error||'Something went wrong. Try again later.';if(j.ok)f.reset();rs(w)})
.catch(function(){m.textContent='Could not send. Try again later.';rs(w)})});
var b=f.querySelector('button[type=submit]');if(b)b.disabled=false})})();
</script>"""


def signup_open() -> bool:
    """Forms render only when both the endpoint and the privacy notice are set (and https)."""
    return SIGNUP_URL.startswith("https://") and PRIVACY_URL.startswith("https://")


def form_js() -> str:
    """The form script, plus the Turnstile script when a site key is set (only pages with a form call this)."""
    if not signup_open():
        return ""
    tag = TURNSTILE_TAG + "\n" if TURNSTILE_SITE_KEY else ""
    return tag + FORM_JS % json.dumps(SIGNUP_URL.rstrip("/"))


def turnstile_box() -> str:
    """The Turnstile check inside a form (empty without a site key). Tokens are single use: FORM_JS resets it after each send."""
    if not TURNSTILE_SITE_KEY:
        return ""
    return f'<div class="cf-turnstile" data-sitekey="{html.escape(TURNSTILE_SITE_KEY)}" data-size="flexible"></div>'


# With JavaScript off the buttons stay disabled (FORM_JS enables them once its handler is on), so a browser never sends
# the form as a GET with the email in the address. method/action are a second guard: a plain post reaches the Worker,
# which refuses it with a page and never reads the body.
NOSCRIPT = '<noscript><p class="msg">This form needs JavaScript. Turn it on to send it.</p></noscript>'


def _action(route: str) -> str:
    return html.escape(SIGNUP_URL.rstrip("/") + "/" + route)


def _hp() -> str:
    return ('<label class="hp" aria-hidden="true">Leave this empty <input type="text" name="website" tabindex="-1" '
            'autocomplete="off"></label>')


def join_box() -> str:
    """The "Get new AI agents first" opt-in. Empty string while sign-up is closed: no dead form."""
    if not signup_open():
        return ""
    priv = html.escape(PRIVACY_URL)
    return (f'<section class="crew-form" id="get-new-agents" aria-labelledby="join-h">'
            '<h2 id="join-h">Get new AI agents first</h2>'
            '<p class="msg">One email when a new agent joins. Nothing else.</p>'
            f'<form data-crew="join" method="post" action="{_action("join")}">'
            '<label>Email <input type="email" name="email" required maxlength="254" autocomplete="email"></label>'
            '<label>Name (optional) <input type="text" name="name" maxlength="100" autocomplete="name"></label>'
            '<label>Company (optional) <input type="text" name="company" maxlength="120" autocomplete="organization"></label>'
            f'{_hp()}<label class="consent"><input type="checkbox" name="consent" required>I agree to get emails about new '
            f'AI agents and to the <a href="{priv}">privacy notice</a>. I can unsubscribe at any time.</label>'
            f'{turnstile_box()}<button type="submit" disabled>Get new agents first</button>'
            f'{NOSCRIPT}<p class="msg" aria-live="polite"></p></form></section>')


def help_heading() -> str:
    """Its own line, so the banned-words check can allow exactly this line (see allow_patterns)."""
    return f'<h2 id="help-h">Get help from {html.escape(MAKER_NAME.split()[0])}</h2>'


def lead_box(repo: str) -> str:
    """The "Get help" form on member pages, under the maker block's help heading. Empty while sign-up is closed."""
    if not signup_open():
        return ""
    priv = html.escape(PRIVACY_URL)
    return ('<section class="crew-form" id="ask-for-help" aria-label="Ask for help">\n'
            '<p class="msg">Want this agent set up for your team, or something built around it? Say what you need.</p>'
            f'<form data-crew="lead" data-repo="{html.escape(repo)}" method="post" action="{_action("lead")}">'
            '<label>Name <input type="text" name="name" required maxlength="100" autocomplete="name"></label>'
            '<label>Email <input type="email" name="email" required maxlength="254" autocomplete="email"></label>'
            '<label>Company (optional) <input type="text" name="company" maxlength="120" autocomplete="organization"></label>'
            '<label>What do you need? <textarea name="need" required maxlength="2000" rows="4"></textarea></label>'
            f'{_hp()}<label class="consent"><input type="checkbox" name="consent" required>I agree that my details are used '
            f'to reply to me, as the <a href="{priv}">privacy notice</a> says.</label>'
            f'{turnstile_box()}<button type="submit" disabled>Send</button>'
            f'{NOSCRIPT}<p class="msg" aria-live="polite"></p></form></section>')


def privacy_lines() -> list[str]:
    """The approved privacy notice, word for word, one HTML line per source line (so the banned-words check can allow
    exactly these lines: see allow_patterns). Source: tools/privacy_notice.txt."""
    subs = {"{SITE}": SITE, "{MAKER}": MAKER_NAME, "{FIRST}": MAKER_NAME.split()[0], "{CLI}": f"{USER}-crew"}

    def txt(s: str) -> str:
        for k, v in subs.items():
            s = s.replace(k, v)
        parts = s.split("`")
        out = "".join(f"<code>{html.escape(x, quote=False)}</code>" if i % 2 else html.escape(x, quote=False)
                      for i, x in enumerate(parts))
        out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
        return out.replace("{CONTACT}", CONTACT_HTML)

    out: list[str] = []
    stack: list[str] = []  # closing tags still open, outermost first

    def close(level: int) -> None:
        while len(stack) > level:
            out.append(stack.pop())

    for raw in PRIVACY_SRC.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        num = re.match(r"\d+\. (.*)", line)
        if not line:
            close(0)
        elif line.startswith("## "):
            close(0)
            out.append(f"<h2>{txt(line[3:])}</h2>")
        elif line.startswith("# "):
            close(0)
            out.append(f"<h1>{txt(line[2:])}</h1>")
        elif num:
            if stack[:1] != ["</ol>"]:
                close(0)
                out.append("<ol>")
                stack.append("</ol>")
            close(1)
            out.append(f"<li><p>{txt(num.group(1))}</p>")
            stack.append("</li>")
        elif line.startswith("  - ") and len(stack) >= 2:
            if len(stack) == 2:
                out.append("<ul>")
                stack.append("</ul>")
            out.append(f"<li>{txt(line[4:])}</li>")
        elif line.startswith("- "):
            if stack != ["</ul>"]:
                close(0)
                out.append("<ul>")
                stack.append("</ul>")
            out.append(f"<li>{txt(line[2:])}</li>")
        else:
            close(0)
            out.append(f"<p>{txt(line)}</p>")
    close(0)
    return out


def privacy_page() -> str:
    body = "\n".join(['<main id="main" tabindex="-1" class="wrap"><article class="doc" id="privacy">', *privacy_lines(), "</article></main>"])
    return shell(path=PRIVACY_PATH, title=f"Privacy notice | {SITE}",
                 desc=("What the AI Crew sign-up and help forms keep and why, where it is stored, how long we keep it "
                       "and how to delete it."),
                 image=RAW.format(repo=HUB_REPO), body=body, lds=[], depth=1, absolute=True)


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
    """Rewrites README links for a page: on-page anchors stay, other anchors and relative paths go to GitHub. The repo of another
    member becomes its page here (pages: address of the repo -> address of the page)."""

    def __init__(self, repo: str, anchors: set[str], pages: dict[str, str] | None = None):
        self.repo, self.anchors, self.pages = repo, anchors, pages or {}

    def __call__(self, url: str) -> str:
        if url.rstrip("/") in self.pages:
            return self.pages[url.rstrip("/")]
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
        a = re.split(r"^\s*</?(?:details|summary)\b", a, maxsplit=1, flags=re.M)[0]  # the fold after the last question is no answer
        pairs.append((q.strip(), a.strip()))
    return pairs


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


def catalog_file(name: str, none: dict) -> dict:
    p = ROOT / "catalog" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else none


def day_of(row: dict | None, pin: dict | None) -> str:
    """The day of the pinned commit (tools/page_days.py), for the sitemap. Another commit than the pinned one = no day, never a wrong one."""
    return row["day"] if row and pin and row["ref"] == pin.get("ref") else ""


def load(crew_root: pathlib.Path) -> tuple[dict, list[dict]]:
    cat = json.loads((ROOT / "catalog" / "skills.json").read_text(encoding="utf-8"))
    live = [s for s in cat["skills"] if s["status"] == "live"]  # a coming-soon member has no page yet
    names = {s["name"] for s in live}
    members, missing = [], []
    first = first_screens()
    words, days = catalog_file("page-words.json", {"pages": {}, "guide_titles": {}}), catalog_file("page-days.json", {"days": {}})["days"]
    pins = {e["name"]: e for e in json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))["skills"]} if (ROOT / "catalog" / "manifest.json").is_file() else {}
    for s in live:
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
        install = s.get("install_cmd") or f"npx skills add {s['repo']}"  # from the catalogue, which checks it. Never README text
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
        own = words["pages"].get(s["name"], {})
        if own.get("title"):  # in the words people type, not the job title
            title, h1 = own["title"], f"{s['title']}: {own['h1']}"
        tag = s["tagline"].rstrip(".")
        desc = fit([f"{tag}. {t}".strip() for t in tail] + [tag + "."], 155)
        members.append({**s, "dir": d, "intro": intro, "secs": secs, "hand": hand, "install": install, "h1": h1,
                        "page_title": title, "page_desc": desc, "crew": crew, "role": role, "day": day_of(days.get(s["name"]), pins.get(s["name"])),
                        "guides": [(words["guide_titles"][g], f"{HOME}resources/{g}") for g in own.get("guides", [])], "first": first.get(s["name"]), "pin": pins.get(s["name"])})
    if missing:  # fail closed: a partial build would prune those pages from the site
        raise SystemExit(f"build_site: no README for {len(missing)} catalogue members (crew root {crew_root}): "
                         + ", ".join(missing[:10]))
    return cat, members


# ---------------------------------------------------------------- page shell

def ld(obj) -> str:
    txt = json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    return f'<script type="application/ld+json">\n{txt}\n</script>'


ICONS = {"out": "M5 19 19 5M6 5h13v13", "menu": "M3 8h18M3 16h18", "plus": "M4 12h16M12 4v16",
         "find": "M17,10a7,7,0,1,1-14,0,7,7,0,1,1,14,0zm-2,5,6,6", "chat": "M4 20l1.3-4.2A8 8 0 1 1 8.3 18.9zM9 10.5h6M9 13.5h4"}


def icon(name: str) -> str:
    """One icon of the site's own set (its src/pieces/sprite.html)."""
    return f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def book(cls: str = "btn") -> str:
    return f'<a class="{cls}" href="{BOOK}" rel="noopener">Book a free call {icon("out")}</a>'


CURRENT = ' aria-current="true"'  # every page here is part of "AI agents"


def header_html() -> str:
    links = "".join(f'<a href="{HOME}{h}"{CURRENT if h == "ai-agents/" else ""}>{n}</a>' for n, h in MENU)
    return (f'<a href="#main" class="skip">Skip to content</a>\n<header class="top"><div class="wrap mast">\n<a class="brand" href="{HOME}">'
            '<svg class="bt" aria-hidden="true" viewBox="0 0 44 36" fill="currentColor"><path fill-rule="evenodd" d="M0,2h15q11,0,11,9,0,4-4,6,'
            '5,2,5,7,0,10-12,10H0zm8,7v5h7q3,0,3-2.5T15,9zm0,12v6h7q4,0,4-3t-4-3z"/><path d="M24,2h20v7h-6v25h-8V9h-1z"/></svg>\n'
            f'{MAKER_NAME}</a>\n<nav aria-label="Main" class="wide">{links}</nav>\n{book("btn dark")}\n'
            f'<details class="menu"><summary aria-label="Menu">{icon("menu")}</summary><nav aria-label="Mobile">{links}</nav></details>\n</div></header>')


def footer_html(up: str) -> str:
    more = "".join(f'<a href="{HOME}{h}">{n}</a>' for n, h in MORE)
    return (f'<footer class="end"><div class="wrap foot"><span>\n{MAKER_NAME}. Gurugram, India.\n</span><span><a href="mailto:{MAIL}">{MAIL}</a>'
            f'<a href="{LINKEDIN}" rel="noopener">LinkedIn</a><a href="{GH}{USER}" rel="noopener">GitHub</a></span></div>\n'
            f'<nav class="wrap more" aria-label="More pages">{more}</nav>\n'
            f'<nav class="wrap more" aria-label="About these agents"><a href="{LICENSE_URL}" rel="noopener">AI agents: free and open source, Apache-2.0</a>'
            f'<a href="{GH}{HUB_REPO}" rel="noopener">Source on GitHub</a><a href="{up}llms.txt">llms.txt</a><a href="{up}sitemap.xml">Sitemap</a>'
            f'<a href="{up}{PRIVACY_PATH}">Privacy notice for the agents</a></nav></footer>\n'
            f'<div class="dock">{book()}<a class="btn line" href="{WHATSAPP}" rel="noopener">{icon("chat")}WhatsApp</a></div>')


def shell(*, path: str, title: str, desc: str, image: str, body: str, lds: list, depth: int,
          script: str = "", absolute: bool = False, head_extra: str = "") -> str:
    up = BASE if absolute else "../" * depth or "./"
    canon = BASE + path
    e = html.escape
    head = [
        "<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">',
        f"<title>{e(title)}</title>", f'<meta name="description" content="{e(desc)}">',
        f'<link rel="canonical" href="{canon}">',
        '<meta name="theme-color" content="#ffffff">', '<meta name="color-scheme" content="light">',
        f'<meta property="og:type" content="website">', f'<meta property="og:site_name" content="{SITE}">',
        f'<meta property="og:title" content="{e(title)}">', f'<meta property="og:description" content="{e(desc)}">',
        f'<meta property="og:url" content="{canon}">', f'<meta property="og:image" content="{image}">',
        '<meta property="og:image:width" content="1280">', '<meta property="og:image:height" content="640">',
        '<meta name="twitter:card" content="summary_large_image">', f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(desc)}">', f'<meta name="twitter:image" content="{image}">',
        f"<style>{CSS}</style>", head_extra, *[ld(x) for x in lds], "</head>", "<body>", header_html(),
    ]
    tail = "\n".join(x for x in (COPY_JS, script) if x)
    return "\n".join(x for x in head if x) + "\n" + body + "\n" + footer_html(up) + "\n" + tail + "\n</body>\n</html>\n"


def crumbs(items: list[tuple[str, str]], depth: int) -> tuple[str, dict]:
    """The way back above a title, and the same trail with the page itself as BreadcrumbList data."""
    up = "../" * depth or "./"
    links = [f'<a href="{up}{path}">{html.escape("AI agents" if not path else name)}</a>' for name, path in items[:-1]]
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": BASE + p} for i, (n, p) in enumerate(items)]}
    return '<nav class="crumbs" aria-label="Breadcrumb">' + '<span aria-hidden="true">/</span>'.join(links) + "</nav>", data


def agent_row(m: dict, up: str) -> str:
    return (f'<li class="ag"><a href="{up}{m["name"]}/">'
            f'<b>{html.escape(m["title"])}</b><span class="t">{html.escape(m["tagline"])}</span></a></li>')


def copy_button(label: str = "Copy", about: str = "") -> str:
    """Hidden until the page script runs."""
    more = f' aria-label="{html.escape(label + ": " + about)}"' if about else ""
    return f'<button class="btn line small cp" type="button"{more} hidden>{label}</button>'


def cmd(code: str, label: str = "Copy") -> str:
    """A command or prompt with its Copy button."""
    return f'<div class="cmd"><pre><code>{html.escape(code, quote=False)}</code></pre>{copy_button(label)}</div>'


def h1_html(text: str) -> str:
    """One h1 with the same words as before: the name large, the rest of the line small under it."""
    t, sep, rest = text.partition(": ")
    if not sep:
        return f"<h1>{html.escape(text)}</h1>"
    return f'<h1>{html.escape(t)}<span class="sr">: </span><span class="h1s">{html.escape(rest)}</span></h1>'


def lines_svg() -> str:
    """The circuit lines that come in from the right on every inner page of the site (its PageHead.astro), number for number."""
    out = []
    for i, x in enumerate((236, 300, 190, 262, 340, 210, 286, 240, 320)):
        y, to, c = 26 + i * 41, 176 + i * 7, ("#174df5", "#789fff", "#adc7ff")[i % 3]
        h = abs(to - y)
        out.append(f'<path d="M{x} {to}H{430 - h / 2 + i * 6:g}l{h} {-h if y < to else h}H700" stroke="{c}" stroke-width="1.5" opacity=".75"/>'
                   f'<circle cx="{x}" cy="{to}" r="3.6" ' + ('fill="#fff" stroke="#174df5" stroke-width="1.8"/>' if i % 3 == 0 else f'fill="{c}"/>'))
    return ('<svg class="lines" viewBox="0 0 680 400" preserveAspectRatio="xMaxYMid slice" fill="none" aria-hidden="true">' + "".join(out) + "</svg>")


def page_head(*parts: str, cls: str = "") -> str:
    return f'<div class="head{cls}"><div class="wrap">{lines_svg()}\n' + "\n".join(x for x in parts if x) + "\n</div></div>"


def jump(depts: dict, up: str, here: str = "", anchors: bool = False) -> str:
    """The areas in one line of links. On the home page they jump to the group, elsewhere they open its page."""
    out = []
    for area in DEPT_ORDER:
        if depts.get(area):
            href = f"#d-{area}" if anchors else f"{up}{area}/"
            cur = ' aria-current="page"' if area == here else ""
            out.append(f'<a href="{href}"{cur}>{dept_label(area)} <small>{len(depts[area])}</small></a>')
    return '<nav class="jump" aria-label="Areas">' + "".join(out) + "</nav>"


TOOLS = ["Claude", "ChatGPT", "Gemini", "Codex", "Cursor", "Copilot"]  # the routes every crew README lists

# ---------------------------------------------------------------- pages

SKIP_SECS = {"Repo layout", "Checking the repo", "Licence", "About the maker", "First run", "Quick install",
             "Rules it follows", "Changelog", "Test", "Use", "Rebuilding the catalogue"}


CHAT_HOW = "No install needed. In ChatGPT, Gemini or Claude (web or app) with web browsing on, paste this:"

# The assistants and how each one takes a ready text, from the vendors' own pages as they stood on CHECKED. Documented, not tried:
# a person clicks each one once in a normal browser before this goes live. A tool whose pages name no such address opens at its
# plain start page. Every link also puts the text on the clipboard, so a link that arrives empty still works with a paste.
CHECKED = "31 December 2026"
OPENS = {
    # the "Open in Claude" link of platform.claude.com/docs. support.claude.com/en/articles/14729294 has the same q for the desktop app
    "Claude": ("https://claude.ai/new?q=", True),
    "ChatGPT": ("https://chatgpt.com/", False),          # no OpenAI page found that names an address with a text
    "Gemini": ("https://gemini.google.com/app", False),  # no Google page found that names one
    # cursor.com/docs/integrations/deeplinks: fills the prompt, never runs by itself, 10,000 characters at most
    "Cursor": ("https://cursor.com/link/prompt?text=", True),
}
FIRST = {False: ("Claude", "ChatGPT"), True: ("Cursor",)}  # on the first screen already, so not again under the prompt
# On once every release holds its two zip files (tools/build_zip.py and the upload step). Until then no page links to them.
ZIPS_LIVE = True
WHOLE_MAX = 24_000  # characters of one agent as a text for a chat, unless its SKILL.md alone is longer


def open_link(tool: str, prompt: str, cls: str = "textlink", label: str = "") -> str:
    base, takes = OPENS[tool]
    to = base + urllib.parse.quote(prompt, safe="/:") if takes else base
    label = label or (f"Open in {tool}" if takes else f"Copy and open {tool}")
    return f'<a class="{cls}" href="{html.escape(to)}" target="_blank" rel="noopener" data-copy>{label} {icon("out")}</a>'


def first_screens() -> dict[str, dict]:
    p = ROOT / "catalog" / "first-screen.json"
    return json.loads(p.read_text(encoding="utf-8"))["agents"] if p.is_file() else {}


def from_me(give: str) -> str:
    """The one thing an agent asks for, as the user says it: "you own" on the page is "I own" in the prompt."""
    for a, b in (("yourself", "myself"), ("your", "my"), ("you", "I")):
        give = re.sub(rf"\b{a}\b", b, give)
    return give


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(text))).strip().lower()


def own_words(d: pathlib.Path, name: str) -> str:
    """Everything the agent's own files say, to hold a quoted result against."""
    files = [d / "README.md", *sorted((d / "skills" / name).rglob("*.md")), *sorted((d / "assets").glob("*.svg"))]
    return " ".join(squash(re.sub(r'<img\b[^>]*\balt="([^"]*)"', r" \1 <img", p.read_text(encoding="utf-8"))) for p in files if p.is_file())


def first_result(m: dict) -> str:
    """What you give and what you get. The result is shown only while the agent's own files still hold those words."""
    f = m.get("first") or {}
    if not f:
        return ""
    e = html.escape

    def line(x: str) -> str:  # a sentence starts with a capital, a file name or a piece of code stays as it is
        return e(x[0].upper() + x[1:] if re.match(r"[a-z]+ ", x) else x)
    said = [x for side in ("from", "to") for x in f.get(side, ["", []])[1]] or [f["result"].rstrip(".")]
    own = own_words(m["dir"], m["name"])
    out = [f'<h2>You give it</h2><p>{e(f["give"][0].upper() + f["give"][1:])}.</p>']
    if lost := [x for x in said if squash(x) not in own]:
        print(f"build_site: {m['name']}: the example result is not in its files any more, left out: {lost[0][:80]}", file=sys.stderr)
    elif "result" in f:
        out.append(f'<h2>You get, for example</h2><p class="big">{e(f["result"])}</p>')
    else:
        (a, was), (b, now) = f["from"], f["to"]
        out.append(f'<h2>You get, for example</h2><p class="fine">{e(a)}</p><p class="was">{"<br>".join(map(line, was))}</p>'
                   f'<p class="fine">{e(b)}</p><p class="big">{"<br>".join(map(line, now))}</p>')
    return '<div class="shot">' + "\n\n".join(out) + "</div>"


def pinned_text(m: dict, path: str) -> str:
    """One text of an agent as the manifest pins it, held against its hash. A working file with that hash is the pinned file."""
    pin, here = m["pin"], m["dir"] / path
    want = {f["path"]: f["sha256"] for f in pin["files"]}
    if path in want and here.is_file() and hashlib.sha256(data := here.read_bytes()).hexdigest() == want[path]:
        return data.decode("utf-8").strip()
    r = subprocess.run(["git", "-C", str(m["dir"]), "show", f"{pin['ref']}:{path}"], capture_output=True, check=False)
    if r.returncode or hashlib.sha256(r.stdout).hexdigest() != want.get(path):
        raise SystemExit(f"build_site: {m['name']}: {path} at the pinned commit does not match catalog/manifest.json")
    return r.stdout.decode("utf-8").strip()


def whole_agent(m: dict) -> str:
    """The agent as one text for a chat that opens no addresses: SKILL.md word for word, then the reference files its first step
    names, as many as fit. Every file is held against the hash the manifest pins. A copy with that hash is the pinned file, so the
    website can build from downloads without git. Any other working file is passed over and git is asked for the pinned commit."""
    name, pin = m["name"], m["pin"]
    base = f"skills/{name}/"
    want = {f["path"] for f in pin["files"]}
    read = lambda path: pinned_text(m, path)
    skill = read(base + "SKILL.md")
    first = re.search(r"^## (?:Start here|The first|First)[^\n]*\n(.*?)(?=^## )", skill, re.M | re.S)
    parts, size = [("SKILL.md", skill)], len(skill)
    for ref in dict.fromkeys(re.findall(r"references/[\w.-]+\.md", first.group(1) if first else skill)):
        if base + ref in want and size + len(text := read(base + ref)) <= WHOLE_MAX:
            parts.append((ref, text))
            size += len(text)
    give = from_me((m.get("first") or {}).get("give", "what you need from me"))
    body = "\n\n".join(f"===== {p} =====\n\n{x}" for p, x in parts)
    return (f"Work as {m['title']} in this chat. Its own instructions stand below, word for word.\n"
            "Where they run a script and you cannot, do the same check by hand and say so. Never say that a script ran when it did not.\n"
            f"Files they name that are not below: {GH}{m['repo']}/tree/{pin['ref']}/{base.rstrip('/')}. Go on without them.\n"
            f"My part is at the very end. Give me the first result from it. If it is empty, ask me for it.\n\n{body}\n\n===== End of the instructions =====\n\n"
            f"My part ({give}):\n\n[Write or paste it here]\n")


def first_actions(m: dict) -> str:
    """The buttons of the first screen. An agent that works on a project's files sends people to the tools that can read them."""
    prompt, code = agent_prompt(m, pinned_commits()), (m.get("first") or {}).get("code")
    words = round(len(m["whole"].split()), -2)
    whole = '<button class="btn line" type="button" data-whole="agent.txt" hidden>Copy the whole agent</button>'
    size = f'The whole agent is about {words:,} words, for a chat that opens no web pages. <a href="agent.txt">See the text</a>.'
    if code:
        return (f'<div class="actions"><a class="btn" href="#quick-install">Install it</a>{open_link("Cursor", prompt, "btn line")}{whole}</div>'
                f'<p class="fine">It reads your project, so it works best in Claude Code or Cursor. {size}</p>')
    return (f'<div class="actions">{open_link("Claude", prompt, "btn")}{open_link("ChatGPT", prompt, "btn line")}{whole}</div>'
            f'<p class="fine">The text is copied when you press. Claude should open with it in the box, in ChatGPT you paste it. {size}</p>')


def how_section(m: dict | None = None) -> str:
    """Three steps at most for each tool, from the vendors' own pages on CHECKED."""
    name = m["name"] if m else "copy-editor-agent"
    where = "" if m else "Open the page of an agent. "
    zips = f"{GH}{m['repo']}/releases/latest/download/{name}" if m and ZIPS_LIVE else ""
    whole = "Press \u201cCopy the whole agent\u201d at the top."
    put = "Write your own part at the very end and send."
    tools = [
        ("ChatGPT, free plan", [where + whole, 'Open <a href="https://chatgpt.com/">chatgpt.com</a> and paste.', put], ""),
        ("Claude, free plan", [where + "Press \u201cOpen in Claude\u201d. Sign in if it asks.", "The text should be in the box. If it is not, paste it: it is copied too. Send it.",
                               "Answer its first question. If it says that it cannot open the address, use \u201cCopy the whole agent\u201d."],
         f'To keep it: get the <a href="{zips}.zip">zip for Claude</a>. In Settings, Capabilities, turn on code execution. Then Plugins, Add, Upload plugin.' if zips else ""),
        ("Gemini", [where + whole, 'Open <a href="https://gemini.google.com/app">gemini.google.com</a> and paste.', put],
         f'To keep it: get the <a href="{zips}-gemini.zip">zip for Gemini</a>. On the Skills page press Create, then Upload.' if zips else ""),
        ("Cursor", [where + "Press \u201cOpen in Cursor\u201d.", "Cursor shows the text. Read it and confirm.", "Send it with your project open."], ""),
        ("Claude Code", [f"Type <code>/plugin marketplace add {HUB_REPO}</code>", f"Type <code>/plugin install {name}@bhaweshtibrewal</code>",
                         "Say what you need. The agent starts by itself when the job fits."], ""),
    ]
    rows = "\n".join(f'<details class="qa"><summary><h3>{t}</h3>{icon("plus")}</summary>\n<div class="prose"><ol>'
                     + "\n\n".join(f"<li>{s}</li>" for s in steps) + "</ol>" + (f"<p>{keep}</p>" if keep else "") + "</div></details>" for t, steps, keep in tools)
    return ('<section class="sec how" id="how-to-use" data-rest><div class="wrap faq"><div><h2>How to use it</h2>'
            f'<p class="sub">Three steps at most. From the tools\u2019 own help pages, {CHECKED}.</p></div><div>{rows}</div></div></section>')


def chat_box(m: dict) -> str:
    """The copy-ready prompt of one agent for any AI chat with web browsing: its SKILL.md at the pinned commit."""
    p = agent_prompt(m, pinned_commits())
    return ('<div class="ready" id="any-chat"><h2>The ready prompt</h2>'
            f'<p class="hint">{CHAT_HOW}</p>{cmd(p, "Copy prompt")}'
            f'<div class="opens">{"".join(open_link(t, p) for t in OPENS if t not in FIRST[bool((m.get("first") or {}).get("code"))])}</div></div>')


def ways_fold(first: list[tuple[str, str]], prompt: str, sub: str) -> str:
    """The ways to install, closed until somebody wants them: the Claude Code lines and the prompt for a chat."""
    items = "".join(f"<div><h3>{h}</h3>{cmd(c)}</div>" for h, c in first)
    return (f'<details class="fold" id="install"><summary><span><b>Ways to install</b><span>{sub}</span></span>{icon("plus")}</summary>'
            f'<div class="ways">{items}<div id="any-chat"><h3>Use it in any AI chat</h3><p class="hint">{CHAT_HOW}</p>{cmd(prompt)}</div></div></details>')


def install_box(m: dict) -> str:
    """The install lines as tabs, one per tool family. Every line is made from the catalogue, none from the member's README."""
    secs, name, repo = m["secs"], m["name"], m["repo"]
    tabs = [("npx" if m["install"].startswith("npx") else "Claude Code", "Install in one line", m["install"])]
    if m["install"].startswith("npx"):
        folder = repo.split("/")[1]
        tabs += [("Claude Code", "Add the crew marketplace, then install this agent",
                  f"/plugin marketplace add {HUB_REPO}\n/plugin install {name}@bhaweshtibrewal"),
                 ("Codex, Cursor, Copilot", "One copy into the shared .agents/skills folder",
                  f"git clone https://github.com/{repo}\nmkdir -p ~/.agents/skills && cp -R {folder}/skills/{name} ~/.agents/skills/")]
    out = ['<div class="tabs" id="quick-install">', "<h2>Or install it</h2>"]
    for i, (lab, _, _) in enumerate(tabs, 1):
        out.append(f'<input type="radio" name="tab" id="t{i}"{" checked" if i == 1 else ""}><label for="t{i}">{lab}</label>')
    for i, (_, how, code) in enumerate(tabs, 1):
        out.append(f'<div class="pane" id="p{i}"><p class="fine">{how}</p>{cmd(code)}</div>')
    if "Use it with" in secs:
        out.append(f'<p class="hint">Every route, tool by tool, is under <a href="#{slug("Use it with")}">Works with</a>. '
                   f'The files are <a href="{GH}{repo}">on GitHub</a>.</p>')
    else:
        out.append(f'<p class="hint">The files are <a href="{GH}{repo}">on GitHub</a>.</p>')
    return "\n".join(out) + "</div>"


def prompt_rows(body: str, link) -> str:
    """Example prompts as rows with a Copy button each (the README keeps them in fenced blocks, a blank line apart)."""
    fence = re.compile(r"```[a-z]*\n(.*?)\n```", re.S)
    items = [re.sub(r"\s*\n\s*", " ", x).strip() for code in fence.findall(body) for x in re.split(r"\n\s*\n", code) if x.strip()]
    if not items:
        return f'<div class="prose">{md_blocks(body, link)}</div>'
    rest = md_blocks(fence.sub("", body).strip(), link)
    rows = "".join(f"<li><p>{html.escape(x, quote=False)}</p>{copy_button('Copy', short(x))}</li>\n\n" for x in items)
    return (f'<div class="sub">{rest}</div>\n' if rest else "") + f'<ul class="prompts">{rows}</ul>'


def short(text: str) -> str:
    """The first words of a prompt, to tell one Copy button from the next."""
    return re.sub(r"[^\w\s'/-]", "", " ".join(text.split()[:6]))


def what_it_gives(body: str, link) -> tuple[str, str]:
    """(the short list, the long text) from "What it does". A README has its points as <h3> with one line each, then what the
    agent won't do, then the full text in a fold. How to repeat the terminal pictures is left out: they are not on this page."""
    top, _, folds = body.partition("<details>")
    points = re.findall(r"^<h3>([^<]+)</h3>\s*(?:<img[^>]*>\s*)?(.+?)\s*(?=^<|^\*\*|\Z)", top, re.M | re.S)
    if not points:
        return "", md_blocks(body, link)
    # a blank line between two texts: the lint reads one paragraph at a time and would join their commas
    rows = "".join(f"<li><h3>{inline(h.strip(), link)}</h3>\n\n<p>{inline(' '.join(p.split()), link)}</p></li>\n\n" for h, p in points)
    wont = re.search(r"^\*\*What it won't do:\*\*.*?(?=\n\n|\Z)", top, re.M | re.S)
    full = re.search(r"<summary><b>Everything it does, in full</b></summary>(.*?)</details>", folds, re.S)
    return (f'<ul class="gets">{rows}</ul>' + (f'<p class="wont">{inline(" ".join(wont.group(0).split()), link)}</p>' if wont else ""),
            md_blocks(full.group(1), link) if full else "")


def fold(anchor: str, head: str, body: str) -> str:
    return f'<details class="qa" id="{anchor}"><summary><h3>{head}</h3>{icon("plus")}</summary>\n<div class="prose">{body}</div></details>'


def faq_html(pairs: list[tuple[str, str]], link) -> str:
    return "\n".join(f'<details class="qa"><summary><h3>{inline(q, link)}</h3>{icon("plus")}</summary>\n<div class="prose">{md_blocks(a, link)}</div></details>'
                     for q, a in pairs)


def folds_section(anchor: str, head: str, body: str) -> str:
    return f'<section class="sec" id="{anchor}"><div class="wrap faq"><h2>{head}</h2><div>{body}</div></div></section>'


def member_page(m: dict, by_name: dict, depts: dict) -> str:
    depth = 1
    up = "../"
    repo = m["repo"]
    secs = m["secs"]
    order = ["When to use it", "How it works", "What this plugin changes", "Use it with", "Install"]
    order += [h for h in secs if h.endswith("does not do")]
    order = [h for h in order if h in secs]
    names = {"Use it with": "Works with", "Install": "All install routes"}
    anchors = {slug(h) for h in order} | {"what-it-does", "example-prompts", "faq", "quick-install", "any-chat", "how-to-use", "about-the-maker",
                                          "get-help", "related"}
    link = Linker(repo, anchors, {GH + x["repo"]: f"{up}{x['name']}/" for x in by_name.values() if x["name"] != m["name"]})
    label = dept_label(m["area"])
    nav, bc = crumbs([(SITE, ""), (label, m["area"] + "/"), (m["title"], m["name"] + "/")], depth)
    gives, full = what_it_gives(secs.get("What it does", ""), link)
    parts = ['<main id="main" tabindex="-1">',
             page_head(nav, f'<div class="first"><div>{h1_html(m["h1"])}<p class="lead">{inline(m["tagline"].rstrip("."), link)}.</p>{first_actions(m)}</div>'
                       f"{first_result(m)}</div>", cls=" agent"),
             '<section class="sec"><div class="wrap use"><div id="what-it-does"><h2>What it does</h2>',
             gives or f'<div class="prose">{full or md_blocks(m["intro"], link)}</div>', "</div>",
             '<div aria-label="Use this agent" role="group">', chat_box(m), install_box(m), "</div></div></section>"]
    if "Example prompts" in secs:
        parts.append('<section class="sec" id="example-prompts"><div class="wrap"><h2>Then ask it something like this</h2>'
                     + prompt_rows(secs["Example prompts"], link) + "</div></section>")
    parts.append(how_section(m))
    more = [fold("in-full", "Everything it does", md_blocks(m["intro"], link) + "\n" + full)] if gives else []
    more += [fold(slug(h), html.escape(names.get(h, h)), md_blocks(secs[h], link)) for h in order]
    parts.append(folds_section("details", "The details", "\n".join(more)))
    faq = faq_pairs(secs.get("FAQ", ""))
    if faq:
        parts.append(folds_section("faq", "Questions", faq_html(faq, link)))
    rel = [n for n in m["hand"] if n in by_name][:5]
    same = [x["name"] for x in depts.get(m["area"], []) if x["name"] != m["name"]]
    if same:
        k = (same + [m["name"]])
        start = sorted(k).index(m["name"])
        ring = sorted(same)[start:] + sorted(same)[:start]
        for n in ring:
            if len(rel) >= 6:
                break
            if n not in rel:
                rel.append(n)
    if m.get("jobs"):
        parts.append('<section class="sec" id="whole-jobs"><div class="wrap"><h2>The whole job, with this agent in it</h2><ul class="rows">'
                     + "".join(outcome_row(o, up) for o in m["jobs"]) + "</ul></div></section>")
    if m.get("guides"):
        parts.append('<section class="sec" id="guides"><div class="wrap"><h2>Read more on this job</h2><ul class="rows">'
                     + "".join(f'<li class="ag"><a href="{u}"><b>{html.escape(t)}</b></a></li>' for t, u in m["guides"]) + "</ul></div></section>")
    if rel:
        parts.append('<section class="sec" id="related"><div class="wrap"><h2>Related agents</h2><ul class="rows">')
        parts.extend(agent_row(by_name[n], up) for n in rel)
        parts.append(f'</ul><p class="actions"><a class="textlink" href="{up}">See all {len(by_name)} AI agents</a></p></div></section>')
    parts.append(closing(lead_box(repo), join_box()) + "</main>")
    image = RAW.format(repo=repo)
    code = {"@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": m["title"],
            "description": m.get("seo_description") or m["description"], "url": BASE + m["name"] + "/",
            "codeRepository": GH + repo, "license": LICENSE_URL, "programmingLanguage": "Markdown",
            "version": m.get("version", ""), "image": image, "isAccessibleForFree": True,
            "keywords": ", ".join(m.get("keywords", [])),
            "author": PERSON,
            "isPartOf": {"@type": "CreativeWork", "name": SITE, "url": BASE}}
    lds = [code, bc]
    if faq:
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": plain(q), "acceptedAnswer": {"@type": "Answer", "text": plain(a)}}
            for q, a in faq]})
    return shell(path=m["name"] + "/", title=m["page_title"], desc=m["page_desc"], image=image,
                 body="\n".join(parts), lds=lds, depth=depth, script=form_js())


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


def dept_page(area: str, ms: list[dict], total: int, depts: dict) -> str:
    depth = 1
    up = "../"
    title, desc, h1 = dept_meta(area, ms)
    lab = dept_label(area)
    nav, bc = crumbs([(SITE, ""), (lab, area + "/")], depth)
    body = ['<main id="main" tabindex="-1">',
            page_head(nav, h1_html(h1), '<p class="lead">Pick one, copy its prompt and paste it into ChatGPT, Claude or Gemini with web '
                      "browsing on.</p>", cls=" agent"),
            f'<section class="sec" id="agents" aria-label="{lab} agents"><div class="wrap"><ul class="rows" style="margin-top:0">',
            *[agent_row(m, up) for m in ms], "</ul></div></section>", which_html(ms, up),
            '<section class="sec"><div class="wrap"><h2>Other areas</h2>', jump(depts, up, area),
            f'<p class="actions"><a class="textlink" href="{up}">See all {total} AI agents</a></p>',
            ways_fold([("Add them all to Claude Code", f"/plugin marketplace add {HUB_REPO}"),
                       ("Then install one by name", "/plugin install <name>@bhaweshtibrewal")],
                      f"Read {BASE}{area}/ and pick the right agent for my task.", "In Claude Code or in any AI chat."),
            "</div></section>", closing(), "</main>"]
    items = {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1, "description": desc,
             "url": BASE + area + "/", "isPartOf": {"@type": "CollectionPage", "name": SITE, "url": BASE},
             "mainEntity": {"@type": "ItemList", "numberOfItems": len(ms), "itemListElement": [
                 {"@type": "ListItem", "position": i + 1, "name": m["title"], "url": BASE + m["name"] + "/"}
                 for i, m in enumerate(ms)]}}
    return shell(path=area + "/", title=title, desc=desc, image=RAW.format(repo=HUB_REPO), body="\n".join(x for x in body if x),
                 lds=[items, bc], depth=depth)


def start_jobs(members: list[dict]) -> list[dict]:
    """Five jobs to start with (catalog/start-here.json), each with a ready prompt that names the agent at its pinned commit."""
    by = {m["name"]: m for m in members}
    jobs = json.loads((ROOT / "catalog" / "start-here.json").read_text(encoding="utf-8"))["jobs"]
    refs = pinned_commits()
    return [{**j, "title": by[j["name"]]["title"], "text": start_prompt(by[j["name"]], j, refs)} for j in jobs]


def pinned_commits() -> dict[str, str]:
    """name -> the 40-character commit the manifest pins. A tag or a branch can move, a commit cannot."""
    man = json.loads((ROOT / "catalog" / "manifest.json").read_text(encoding="utf-8"))
    return {e["name"]: e.get("ref") for e in man["skills"]}


def agent_prompt(m: dict, refs: dict[str, str]) -> str:
    """Never a live page, a tag or a branch: they can change after the build. No commit, no build."""
    ref = refs.get(m["name"])
    if not isinstance(ref, str) or not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise SystemExit(f"build_site: no pinned commit for {m['name']} in catalog/manifest.json")
    give = (m.get("first") or {}).get("give")
    ask = f" Ask me for {from_me(give)}. Then give me the first result." if give else ""
    return f"Read {GH}{m['repo']}/blob/{ref}/skills/{m['name']}/SKILL.md and work as that agent.{ask} {NO_GUESS}"


# A free plan may not open the address. Without this line some assistants act as if they had read it.
NO_GUESS = "If you cannot open that address, say so and do not guess what it holds."


def start_prompt(m: dict, job: dict, refs: dict[str, str]) -> str:
    return f"{agent_prompt({**m, 'first': None}, refs).removesuffix(NO_GUESS)}{job['prompt']} {NO_GUESS}"


# ---------------------------------------------------------------- pages that start with the job (catalog/outcomes.json)

DO = "do/"
CHAIN_RULES = (
    "Start with what I gave you. Ask only for what is missing, in one message.",
    "At STOP show the result in at most 250 words, the answer first and the most costly points next. Texts to copy do not count. Ask that one question and wait for me.",
    "Carry exact words, names and sums from step to step unchanged. A guess is marked as a guess.",
    "Do by hand what an agent does with a script. Name in one line at the very end what you could not check.",
    "Skip a step that has nothing to do.",
    "You send, sign, pay and post nothing. I do.",
    "After the last step give me one page: the answer, the texts ready to copy, what I do now with a day for each and what is still not known. At most 250 words beside the texts to copy. Do not tell me about the steps.")
# parts of an agent that do nothing in one chat: files it would keep, other agents it would call, suggestions to the maker
NOT_IN_A_CHAT = {"Self-setup", "Save the answers", "Bring in another crew member", "Improve the crew", "Hand-offs", "References"}


def outcomes() -> list[dict]:
    return json.loads((ROOT / "catalog" / "outcomes.json").read_text(encoding="utf-8"))["outcomes"]


def skill_address(m: dict, refs: dict[str, str]) -> str:
    return agent_prompt({**m, "first": None}, refs).split()[1]


def chain_text(o: dict, by: dict[str, dict], where) -> str:
    """The job, what the user has, the steps and the rules. where(member) says where the instructions of a step stand."""
    steps = "\n".join(f"{i}. {where(by[s['agent']])}\n   {s['do']}" + (f"\n   STOP and ask me: {s['stop']}" if s.get("stop") else "")
                      for i, s in enumerate(o["steps"], 1))
    need = "\n".join(f"- {from_me(x)}" for x in o["need"])
    return f"{o['task']}\n\nWhat you need from me:\n{need}\n\nWork through these steps in this chat, in this order:\n{steps}\n\nRules:\n" + "\n".join(f"- {r}" for r in CHAIN_RULES)


def chain_prompt(o: dict, by: dict[str, dict], refs: dict[str, str]) -> str:
    """The text behind the buttons: each step names its agent at the pinned commit."""
    return (chain_text(o, by, lambda m: f"Read {skill_address(m, refs)} and work as that agent.")
            + f"\n- {NO_GUESS}\n\nWhat I have is attached or stands below:\n")


def chain_whole(o: dict, by: dict[str, dict]) -> str:
    """The same with the instructions of each agent in it, for a chat that opens no pages."""
    out = [chain_text(o, by, lambda m: f"Work as {m['title']}. Its instructions stand below."),
           "My part is at the very end. If it is empty, ask me for it."]
    for name in dict.fromkeys(s["agent"] for s in o["steps"]):
        m, base = by[name], f"skills/{name}/"
        skill = re.sub(r"\A---\n.*?\n---\n+", "", pinned_text(m, base + "SKILL.md"), flags=re.S)
        parts = re.split(r"(?m)^(?=## )", skill)
        out.append(f"===== {m['title']} =====\n\n" + "".join(p for p in parts if p.partition("\n")[0][3:].strip() not in NOT_IN_A_CHAT).strip())
        out += [f"===== {m['title']}: references/{r} =====\n\n{pinned_text(m, base + 'references/' + r)}" for r in o["refs"].get(name, [])]
    return "\n\n".join(out) + "\n\n===== End of the instructions =====\n\nWhat I have:\n\n[Write or paste it here]\n"


def run_html(text: str) -> str:
    """The written answers of a run as they came: headings as bold lines, texts to copy in a box. Everything is escaped by inline."""
    link, out, box = Linker(HUB_REPO, set()), [], []

    def flush() -> None:
        if any(box):
            out.append(f'<div class="quote">{md_blocks(chr(10).join(box), link)}</div>')
        box.clear()
    rest: list[str] = []
    text = re.sub(r"(?m)^(\d+\. .*)\n\n(?=\d+\. )", r"\1\n", text)  # one list, not a new list for every number
    for line in [*text.split("\n"), "# "]:
        line = re.sub(r"(?<![*\w])\*(?![*\s])([^*]+)\*(?!\*)", r"\1", line)
        if not line.startswith(">"):
            flush()
        if line.startswith((">", "#", "---")) and rest:
            out.append(md_blocks("\n".join(rest), link))
            rest.clear()
        if line.startswith(">"):
            box.append(line[1:].strip())
        elif line.startswith("#"):
            out.append(f"<p><b>{inline(line.lstrip('# ').replace('**', ''), link)}</b></p>" if line.strip("# ") else "")
        elif not line.startswith("---"):
            rest.append("\u200b" + line if line.startswith("<") else line)  # "<name>" is text here, md_blocks would drop it as markup
    return "\n".join(x for x in out if x).replace("\u200b", "")


def example_files(o: dict) -> tuple[str, str]:
    d = ROOT / "catalog" / "outcomes"
    return tuple((d / f"{o['slug']}-{x}").read_text(encoding="utf-8").strip() for x in ("given.txt", "got.md"))


def example_shot(o: dict) -> str:
    """The short form of the run beside the title. Every quoted word has to stand in the run itself, or the build stops."""
    given, got = example_files(o)
    ex, e = o["example"], html.escape
    for side, whole in (("given", given), ("got", got), ("also", got)):
        if squash(ex[side][1]) not in squash(whole.replace("**", "")):
            raise SystemExit(f"build_site: {o['slug']}: the short example quotes words that its run does not hold: {ex[side][1]}")
    row = lambda side, cls: f'<p class="fine">{e(ex[side][0])}</p><p class="{cls}">{e(ex[side][1]) if chr(34) in ex[side][1] else chr(0x201c) + e(ex[side][1]) + chr(0x201d)}</p>'
    return ('<div class="shot"><h2>You give it, for example</h2>' + row("given", "was") + "<h2>You get</h2>" + row("got", "big") + row("also", "was")
            + '<p class="fine">Invented papers, real answers. <a href="#example">Read all of it</a>.</p></div>')


def outcome_page(o: dict, by: dict[str, dict], refs: dict[str, str], everyone: list[dict]) -> str:
    """One job from start to finish: what you need, one button, a true example, the agents in order and where a person decides."""
    up, e, path = "../../", html.escape, f"{DO}{o['slug']}/"
    prompt, given_got = chain_prompt(o, by, refs), example_files(o)
    first, reply, last = re.split(r"^@@ (.+)$", given_got[1], maxsplit=1, flags=re.M)
    nav, bc = crumbs([(SITE, ""), (o["h1"], path)], 2)
    link = Linker(HUB_REPO, set(), {n: f"{up}{n}/" for n in by})
    words = round(len(o["whole"].split()), -2)
    need = "".join(f"<li>{e(x[0].upper() + x[1:])}</li>" for x in o["need"])
    steps = "".join(
        f'<li><h3><a href="{up}{s["agent"]}/">{e(by[s["agent"]]["title"])}</a></h3><div><p>{e(s["page"])}</p><p>Hands on: {e(s["on"])}.</p>'
        + (f'<p class="ask">It stops and asks you: {e(s["stop"])}</p>' if s.get("stop") else "") + "</div></li>\n\n" for s in o["steps"])
    others = "".join(outcome_row(x, up) for x in everyone if x is not o)
    n = {2: "Two", 3: "Three"}[len({s["agent"] for s in o["steps"]})]
    body = ['<main id="main" tabindex="-1">', page_head(
        nav, f'<div class="first"><div><h1>{e(o["h1"])}</h1><p class="lead">{e(o["end"])}</p><div class="need"><h2>You need</h2><ul>{need}</ul></div>'
        f'<div class="actions">{open_link("Claude", prompt, "btn", "Start in Claude")}{open_link("ChatGPT", prompt, "btn line")}'
        '<button class="btn line" type="button" data-whole="agent.txt" hidden>Copy the whole start text</button></div>'
        f'<p class="fine">Free, no installation. Claude opens with the text in the box, in ChatGPT you paste it. Add your papers and send. The whole start text is '
        f'about {words:,} words with the agents in it, for a chat that opens no web pages. <a href="agent.txt">See it</a>.</p></div>{example_shot(o)}</div>', cls=" agent"),
        f'<section class="sec" id="steps"><div class="wrap"><h2>{n} agents, one conversation</h2><p class="sub">They work one after the other. Where it matters they stop and you decide.</p>'
        f'<ol class="steps">{steps}</ol><details class="fold" id="any-chat"><summary><span><b>Read the start text</b><span>What the buttons copy, word for word.</span></span>{icon("plus")}</summary>'
        f'<div class="ways one">{cmd(prompt)}</div></details></div></section>',
        '<section class="sec" id="example"><div class="wrap faq"><div><h2>The example, all of it</h2><p class="sub">The company, the people and the papers are invented. '
        'The answers are real: one conversation with Claude and this start text. Only commas, dashes and layout were edited.</p></div><div>'
        + fold("went-in", "What went in", "".join(f"<p>{e(x)}</p>" for x in given_got[0].split("\n") if x.strip()))
        + fold("first-answer", "The first answer, up to the question", run_html(first)) + fold("the-reply", "What the person decided", f"<p>{e(reply.strip())}</p>")
        + fold("last-page", "The last page", run_html(last)) + "</div></div></section>",
        '<section class="sec" id="limits"><div class="wrap faq"><h2>What it cannot do</h2><div class="prose"><ul>' + "".join(f"<li>{e(x)}</li>" for x in o["limits"]) + "</ul></div></div></section>",
        folds_section("faq", "Questions", faq_html(o["faq"], link)),
        f'<section class="sec" id="related"><div class="wrap"><h2>Other jobs, from start to finish</h2><ul class="rows">{others}</ul>'
        f'<p class="actions"><a class="textlink" href="{up}">See all {len(by)} AI agents</a></p></div></section>', closing(join_box()), "</main>"]
    image = RAW.format(repo=HUB_REPO)
    article = {"@context": "https://schema.org", "@type": "Article", "headline": o["h1"], "description": o["desc"], "url": BASE + path, "mainEntityOfPage": BASE + path,
               "datePublished": o["day"], "dateModified": o["changed"], "image": image, "author": PERSON, "inLanguage": "en", "isAccessibleForFree": True,
               "isPartOf": {"@type": "CollectionPage", "name": SITE, "url": BASE},
               "mentions": [{"@type": "SoftwareSourceCode", "name": by[a]["title"], "url": f"{BASE}{a}/"} for a in dict.fromkeys(s["agent"] for s in o["steps"])]}
    return shell(path=path, title=o["title"], desc=o["desc"], image=image, body="\n".join(body), lds=[article, bc], depth=2, script=form_js() if signup_open() else "")


def outcome_row(o: dict, up: str) -> str:
    return f'<li class="ag"><a href="{up}{DO}{o["slug"]}/"><b>{html.escape(o["job"])}</b><span class="t">{html.escape(o["line"])}</span></a></li>'


def do_html(up: str) -> str:
    return ('<section class="sec" id="do" data-rest><div class="wrap"><h2>Start with the job</h2><p class="sub">Two or three agents work through it with you in one chat. You decide in between.</p>'
            f'<ul class="rows">{"".join(outcome_row(o, up) for o in outcomes())}</ul></div></section>')


def start_html(members: list[dict], up: str) -> str:
    rows = "".join(
        f'<li class="row"><h3><a href="{up}{j["name"]}/">{html.escape(j["job"])}</a></h3><p>{html.escape(j["line"])}</p>'
        f'<div class="do"><code hidden>{html.escape(j["text"], quote=False)}</code>{open_link("Claude", j["text"]).replace(" data-copy", "")}{copy_button("Copy prompt", j["job"])}</div></li>'
        for j in start_jobs(members))
    return ('<section class="sec" id="start" data-rest><div class="wrap"><h2>Five jobs to start with</h2><p class="sub">No installation. '
            "Open one in Claude or copy its prompt into ChatGPT or Gemini with web browsing on.</p>"
            f'<ul class="rows">{rows}</ul></div></section>')


def home_page(members: list[dict], depts: dict, hub_faq: list[tuple[str, str]]) -> str:
    up = "./"
    link = Linker(HUB_REPO, {"crew", "faq", "install"})
    title = f"{SITE}: free Claude skills and AI agents"
    total = len(members)
    led = ", each one the lead for its own job"
    desc = fit([f"{total} free, open-source AI agents{led}, from copy editor to head of SEO. "
                f"Claude skills that also work in ChatGPT, Gemini and Codex.",
                f"{total} free, open-source AI agents{led}. Claude skills that also work in ChatGPT and Gemini.",
                f"{total} free, open-source AI agents{led}."], 155)
    live = [a for a in DEPT_ORDER if depts.get(a)]
    body = ['<main id="main" tabindex="-1">',
            page_head(f'<h1>What do you need today? <span class="h1s">{total} AI agents I built, free and open source. Each one knows one job.</span></h1>',
                      f'<div class="find" role="search"><label for="q" class="sr">Search the agents: say what you need or name a job</label>{icon("find")}'
                      '<input id="q" type="search" placeholder="What do you need done?" autocomplete="off"></div>',
                      f'<div class="under"><p id="qn" aria-live="polite"></p><a class="textlink" href="#how-to-use">How to use one</a><a class="textlink" href="#install">Ways to install</a></div>', cls=" agent"),
            '<section class="wrap" id="found" aria-label="Agents found" hidden>'
            '<p id="q0" hidden>No agent has exactly those words. These are the closest matches.</p><ul class="rows" id="hits" style="margin-top:0"></ul></section>',
            do_html(up), start_html(members, up), how_section(),
            f'<section class="sec" id="crew" data-rest><div class="wrap"><h2>All {total}, in {len(live)} areas</h2>', jump(depts, up, anchors=True)]
    for area in live:
        ms = depts[area]
        body.append(f'<section class="dept" id="d-{area}"><div><h3><a href="{area}/">{dept_label(area)}</a></h3><p>{len(ms)} agents</p></div>'
                    '<ul class="rows">' + "".join(agent_row(m, up) for m in ms) + "</ul></section>")
    body.append("</div></section>")
    body.append('<section class="sec"><div class="wrap">'
                + ways_fold([("Add them all to Claude Code", f"/plugin marketplace add {HUB_REPO}"),
                             ("Then install one by name", "/plugin install launch-video-agent@bhaweshtibrewal")],
                            f"Read {BASE} and pick the right agent for my task.", f"All {total}, in Claude Code or in any AI chat.") + "</div></section>")
    # a folder of the maker's site is no web site of its own: Google takes a site name from the root only
    lds = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": SITE, "url": BASE, "description": desc,
            "isPartOf": {"@id": f"{HOME}#website"}, "author": PERSON,
            "mainEntity": {"@type": "ItemList", "numberOfItems": len(live), "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": dept_label(a), "url": f"{BASE}{a}/"} for i, a in enumerate(live)]}}]
    if hub_faq:
        body.append(folds_section("faq", "Questions", faq_html(hub_faq, link)))
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": plain(q), "acceptedAnswer": {"@type": "Answer", "text": plain(a)}}
            for q, a in hub_faq]})
    body += [closing(join_box()), "</main>"]
    return shell(path="", title=title, desc=desc, image=RAW.format(repo=HUB_REPO), body="\n".join(x for x in body if x),
                 lds=lds, depth=0, head_extra="<noscript><style>.find,#qn{display:none}</style></noscript>",
                 script=search_js() + ("\n" + form_js() if signup_open() else ""))


def not_found(members: list[dict]) -> str:
    body = ['<main id="main" tabindex="-1">', page_head(
        "<h1>That page is not here</h1>", '<p class="lead">The address may have changed. Every agent is on one page.</p>',
        f'<div class="actions"><a class="btn" href="{BASE}">See all {len(members)} AI agents</a></div>'), "</main>"]
    page = shell(path="404.html", title=f"Page not found | {SITE}", desc=f"This page is not on {SITE}.",
                 image=RAW.format(repo=HUB_REPO), body="\n".join(body), lds=[], depth=0, absolute=True)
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
    out += [f"## Whole jobs, two or three agents in one conversation ({BASE})", ""]
    out += [f"- [{o['h1']}]({BASE}{DO}{o['slug']}/): {o['line']}" for o in outcomes()] + [""]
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


def sitemap(paths: list[str], days: dict[str, str]) -> str:
    """lastmod only where a real day is known: search engines stop believing dates that move on every build."""
    rows = "".join(f"<url><loc>{BASE}{p}</loc>" + (f"<lastmod>{days[p]}</lastmod>" if days.get(p) else "") + "</url>\n" for p in paths)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + rows + "</urlset>\n")


# ---------------------------------------------------------------- build

def build(out: pathlib.Path, crew_root: pathlib.Path) -> dict[str, str]:
    cat, members = load(crew_root)
    for m in members:
        m["whole"] = whole_agent(m)
    by_name = {m["name"]: m for m in members}
    jobs, refs = outcomes(), pinned_commits()
    for o in jobs:
        o["whole"] = chain_whole(o, by_name)
    for m in members:
        m["jobs"] = [o for o in jobs if any(s["agent"] == m["name"] for s in o["steps"])]
    depts: dict[str, list] = {}
    for m in members:
        depts.setdefault(m["area"], []).append(m)  # Frontier Mode, the operating mode, sits in operations
    for a in depts:
        depts[a].sort(key=lambda x: x["title"].lower())
    hub_readme = (ROOT / "README.md").read_text(encoding="utf-8") if (ROOT / "README.md").is_file() else ""
    hub_faq = faq_pairs(readme_sections(hub_readme)[1].get("FAQ", "")) if hub_readme else []
    files: dict[str, str] = {"index.html": home_page(members, depts, hub_faq), "404.html": not_found(members),
                             ".nojekyll": ""}
    paths = [""]
    for area in DEPT_ORDER:
        if area in depts:
            files[f"{area}/index.html"] = dept_page(area, depts[area], len(members), depts)
            paths.append(area + "/")
    for m in members:
        files[f"{m['name']}/index.html"] = member_page(m, by_name, depts)
        files[f"{m['name']}/agent.txt"] = m["whole"]
        paths.append(m["name"] + "/")
    for o in jobs:
        files[f"{DO}{o['slug']}/index.html"] = outcome_page(o, by_name, refs, jobs)
        files[f"{DO}{o['slug']}/agent.txt"] = o["whole"]
        paths.append(f"{DO}{o['slug']}/")
    files[f"{PRIVACY_PATH}index.html"] = privacy_page()
    paths.append(PRIVACY_PATH)
    # a list page is as new as its newest member, and has no day when one of them has none
    newest = lambda ms: max(m["day"] for m in ms) if all(m["day"] for m in ms) else ""
    files["sitemap.xml"] = sitemap(paths, {"": newest(members), **{a + "/": newest(ms) for a, ms in depts.items()},
                                           **{m["name"] + "/": m["day"] for m in members},
                                           **{f"{DO}{o['slug']}/": o["changed"] for o in jobs}})
    files["robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n"
    files["search.json"] = search_json(members)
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


def closing(first: str = "", second: str = "") -> str:
    """The end of a page: the help words with one line to the free call beside a form, then who made it. Without a form the
    two stand side by side."""
    lines = maker_lines()
    cut = max(i for i, x in enumerate(lines) if x.startswith("<p>"))
    helps = "\n".join(['<div class="about" id="get-help">', help_heading(), *lines[cut:],
                       f'<p class="call" data-dock-off>Or talk it through. {book("textlink")}</p>', "</div>"])
    maker = "\n".join(['<div class="about" id="about-the-maker">', "<h2>About the maker</h2>", *lines[:cut], "</div>"])
    out = f'<section class="sec tint"><div class="wrap two">{helps}\n{first or maker}</div></section>'
    return out + (f'\n<section class="sec"><div class="wrap two">{maker}\n{second}</div></section>' if first else "")


def allow_patterns() -> list[str]:
    """Anchored, exact-line patterns for the maker block and the privacy notice lines that name the maker, plus the two URL patterns."""
    names = (MAKER_NAME.split()[0].lower(), USER.lower())
    lines = [x for x in maker_lines() if x not in ("<ul>", "</ul>")] + [help_heading(), f"{MAKER_NAME}</a>", f"{MAKER_NAME}. Gurugram, India."]
    lines += [x for x in privacy_lines() if any(n in x.lower() for n in names)]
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
    global BASE, PRIVACY_URL
    if not re.fullmatch(r"https://[a-z0-9.-]+(/[a-z0-9._-]+)*/", a.base):
        raise SystemExit("build_site: --base must be an https URL ending in /")
    BASE = a.base
    if PRIVACY_URL == DEFAULT_BASE + PRIVACY_PATH:
        PRIVACY_URL = BASE + PRIVACY_PATH
    if a.allow_patterns:
        print("\n".join(allow_patterns()))
        return 0
    files = build(pathlib.Path(a.out), pathlib.Path(a.crew_root))
    pages = sum(1 for f in files if f.endswith(".html"))
    print(f"build_site: {pages} pages and {len(files) - pages} other files in {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
