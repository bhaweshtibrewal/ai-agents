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
import hashlib
import html
import json
import math
import pathlib
import random
import re
import sys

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


# The look follows the maker's own site (near-black ground, warm white ink, one plain sans, white pill buttons) and the
# repo banners (mono chip, the particle "swarm" in the department accent). Light and dark both, by prefers-color-scheme.
# The two font files are the site's own (/fonts/); anywhere else the system sans takes over.
_ACCENT_L = "".join(f".d-{a}{{--a:{c[1]}}}" for a, c in sorted(ACCENT.items()))
_ACCENT_D = "".join(f".d-{a}{{--a:{c[0]}}}" for a, c in sorted(ACCENT.items()))
CSS = _min(r"""
@font-face{font-family:Geist;src:url(/fonts/geist-latin-wght.woff2) format("woff2");font-weight:100 900;font-display:swap}
@font-face{font-family:"Geist Mono";src:url(/fonts/geist-mono-latin-wght.woff2) format("woff2");font-weight:100 900;font-display:swap}
:root{--bg:#FBFAF7;--panel:#FFFFFF;--panel2:#F2F0EA;--fg:#0E0E11;--soft:#45433F;--muted:#6B675F;--line:rgba(14,14,17,.1);
  --line2:rgba(14,14,17,.2);--a:#9A6A14;--so:.24;--glow:13%;--shadow:0 18px 40px -22px rgba(14,14,17,.3);
  --sans:Geist,system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;--mono:"Geist Mono",ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  color-scheme:light dark}
ACCENT_L
@media (prefers-color-scheme:dark){
  :root{--bg:#07090D;--panel:#0E1117;--panel2:#151A23;--fg:#F3EFE7;--soft:#BDB9B1;--muted:#8F8B84;--line:rgba(243,239,231,.1);
    --line2:rgba(243,239,231,.2);--a:#E8B25B;--so:.14;--glow:17%;--shadow:0 24px 50px -24px rgba(0,0,0,.85)}
  ACCENT_D
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;scroll-behavior:smooth;scroll-padding-top:84px}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 var(--sans);-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration-color:var(--line2);text-underline-offset:3px}
a:hover{text-decoration-color:var(--a)}
:focus-visible{outline:2px solid var(--a);outline-offset:2px;border-radius:6px}
b{font-weight:600}
code,pre{font-family:var(--mono)}
code{font-size:.86em;background:var(--panel2);border:1px solid var(--line);border-radius:6px;padding:.08em .38em;overflow-wrap:anywhere}
pre{margin:0;font-size:13px;line-height:1.6;overflow-x:auto}
pre code{background:none;border:0;padding:0;font-size:inherit;overflow-wrap:normal}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.wrap{max-width:1232px;margin:0 auto;padding:0 16px}
@media (min-width:720px){.wrap{padding:0 24px}}

/* top bar */
.top{border-bottom:1px solid var(--line)}
.top .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;height:64px}
.brand{font-weight:600;letter-spacing:-.01em;text-decoration:none;white-space:nowrap}
.top nav{display:flex;align-items:center;gap:2px}
.top nav a{color:var(--soft);text-decoration:none;font-size:15px;padding:8px 12px;border-radius:999px;white-space:nowrap}
.top nav a:hover{color:var(--fg);background:var(--panel2)}
.top nav .pill,.top nav .pill:hover{color:var(--bg);background:var(--fg);font-weight:500;padding:9px 16px;margin-left:8px}
@media (max-width:719px){.top nav .opt{display:none}}
.crumbs{font-size:13.5px;color:var(--muted);margin:18px 0 0}
.crumbs a{color:var(--muted)}

/* shared pieces */
.dot{width:9px;height:9px;border-radius:50%;background:var(--a);display:inline-block;flex:none}
.eyebrow{display:inline-flex;align-items:center;gap:10px;margin:0;font:500 12px/1.2 var(--mono);letter-spacing:.12em;text-transform:uppercase;
  color:var(--soft);text-decoration:none;border:1px solid var(--line2);background:var(--panel);border-radius:999px;padding:8px 14px 8px 12px}
a.eyebrow:hover{color:var(--fg);border-color:var(--a)}
.label{font:500 11.5px/1.4 var(--mono);letter-spacing:.09em;text-transform:uppercase;color:var(--muted);margin:0 0 7px}
.hint{font-size:13.5px;line-height:1.5;color:var(--muted);margin:0 0 10px}
.hint a{color:var(--soft)}
h2{font-size:clamp(1.45rem,2.6vw,1.85rem);line-height:1.2;letter-spacing:-.025em;font-weight:600;margin:0 0 14px}
.btns{display:flex;flex-wrap:wrap;gap:10px;margin:24px 0 0}
.btn{display:inline-flex;align-items:center;gap:8px;min-height:46px;padding:0 20px;border-radius:999px;text-decoration:none;font-weight:500;
  font-size:15.5px;border:1px solid var(--line2);color:var(--fg);transition:transform .15s,background .15s,border-color .15s}
.btn:hover{background:var(--panel2);border-color:var(--muted)}
.btn.main,.btn.main:hover{background:var(--fg);color:var(--bg);border-color:var(--fg)}
.btn.main:after{content:"\2192";transition:transform .15s}
.btn.main:hover:after{transform:translateX(3px)}
.cmd{display:flex;align-items:center;background:var(--panel);border:1px solid var(--line2);border-radius:12px;min-width:0}
.box .cmd{background:var(--bg)}
.cmd pre{flex:1;min-width:0;padding:13px 14px}
.cmd.w code{white-space:pre-wrap;overflow-wrap:anywhere}
.cp{flex:none;margin:0 7px 0 0;font:500 12.5px/1 var(--sans);color:var(--soft);background:var(--panel2);border:1px solid var(--line);
  border-radius:8px;padding:8px 11px;min-width:62px;cursor:pointer}
.cp:hover{color:var(--fg);border-color:var(--muted)}
.cp.ok{color:var(--a);border-color:var(--a)}
.cp[hidden]{display:none}
.box{border:1px solid var(--line);border-radius:20px;background:var(--panel);padding:20px 16px;min-width:0}
@media (min-width:720px){.box{padding:24px}}
.box h2,.box h3{font-size:1.1rem;letter-spacing:-.01em;line-height:1.3;font-weight:600;margin:0 0 12px}

/* the swarm */
.art{position:relative;height:150px;margin:0 -16px;pointer-events:none;-webkit-mask-image:linear-gradient(180deg,#000 45%,transparent);
  mask-image:linear-gradient(180deg,#000 45%,transparent)}
.art:before{content:"";position:absolute;inset:0;background:radial-gradient(58% 62% at 62% 45%,color-mix(in srgb,var(--a) var(--glow),transparent),transparent 72%)}
.sw{position:absolute;inset:0;width:100%;height:100%;fill:var(--a);color:var(--a)}
.sw .ln{fill:none;stroke:var(--a);stroke-opacity:var(--so)}
.sw .lk{fill:none;stroke:var(--a);stroke-opacity:.4;stroke-width:1.2}
.sw .dt{fill:none;stroke:var(--a);stroke-linecap:round;stroke-opacity:.85}
.sw .st{fill:none;stroke:var(--muted);stroke-linecap:round;stroke-width:1.6;stroke-opacity:.55}
.sw use{fill:var(--a);color:var(--a)}
.sw .sg{fill:var(--fg);opacity:0}
@keyframes pulse{50%{opacity:.5}}
@keyframes go{0%{opacity:0;transform:translate(0,0)}14%,86%{opacity:.9}100%{opacity:0;transform:translate(var(--dx),var(--dy))}}
@keyframes drift{to{transform:translateX(-22px)}}
@media (prefers-reduced-motion:no-preference){
  .sw use{animation:pulse 6s ease-in-out infinite}
  .sw .sg{animation:go 7s linear infinite}
  .sw .fl{animation:drift 24s ease-in-out infinite alternate}
}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}*{transition:none!important}}

/* hero */
.hero{position:relative}
.hero-in{position:relative;padding:4px 0 8px}
.hero h1{font-size:clamp(2.2rem,5.4vw,3.7rem);line-height:1.05;letter-spacing:-.035em;font-weight:600;margin:20px 0 16px;text-wrap:balance}
.h1b{color:var(--soft)}
.h1s{display:block;font-size:clamp(1rem,1.5vw,1.15rem);line-height:1.4;letter-spacing:0;font-weight:400;color:var(--muted);margin-top:14px}
.h1s:first-letter{text-transform:uppercase}
.lead{font-size:clamp(1.08rem,1.6vw,1.25rem);line-height:1.5;color:var(--soft);margin:0;max-width:58ch}
.works{font-size:13.5px;color:var(--muted);margin:18px 0 0}
.hero.panel{border:1px solid var(--line);border-radius:20px;background:var(--panel);overflow:hidden;margin-top:14px}
.hero.panel .art{margin:0}
.hero.panel .hero-in{padding:0 20px 28px;margin-top:-34px}
.hero.panel .lead{color:var(--fg)}
.start{margin:26px 0 0;border:1px solid var(--line2);border-radius:20px;background:var(--panel);padding:18px 16px 8px}
.start h2{font-size:1.25rem;letter-spacing:-.02em;line-height:1.25;margin:0 0 6px;padding:0}
.start ul{list-style:none;margin:0;padding:0}
.start li{display:flex;align-items:center;gap:12px;margin:0;padding:11px 0;border-top:1px solid var(--line)}
.start .cp{margin:0}
.sj{flex:1;min-width:0;margin:0;font-size:14px;line-height:1.45;color:var(--soft)}
.sj a{display:block;font-size:15.5px;font-weight:600;color:var(--fg);text-decoration:none}
.sj a:hover{text-decoration:underline}
@media (min-width:720px){.start{padding:20px 22px 10px}}
.ways{display:grid;gap:14px;margin:0;max-width:600px}
.ways .hint{margin:-3px 0 8px}
.ways>div{min-width:0}
@media (min-width:860px){
  .art{position:absolute;height:auto;margin:0;inset:0 -24px 0 44%;-webkit-mask-image:linear-gradient(90deg,transparent,#000 36%,#000 88%,transparent);
    mask-image:linear-gradient(90deg,transparent,#000 36%,#000 88%,transparent)}
  .hero.home .hero-in{max-width:660px;padding:56px 0 44px}
  .hero.panel .art{inset:0 0 0 46%;-webkit-mask-image:linear-gradient(90deg,transparent,#000 46%);mask-image:linear-gradient(90deg,transparent,#000 46%)}
  .hero.panel .hero-in{max-width:64%;padding:48px 48px 50px;margin:0}
  .hero.panel .lead{max-width:50ch}
}

/* proof strip */
.proof{list-style:none;margin:20px 0 0;padding:0;display:grid;grid-template-columns:1fr 1fr 1fr;gap:1px;background:var(--line);border:1px solid var(--line);
  border-radius:16px;overflow:hidden}
.proof li{margin:0;padding:15px 16px;background:var(--panel)}
.proof b{display:block;font-size:1.55rem;line-height:1.15;letter-spacing:-.03em}
.proof span{font-size:13px;color:var(--muted)}
.proof .wk{grid-column:1/-1}
.proof .wk p{display:flex;flex-wrap:wrap;gap:6px;margin:7px 0 0}
.proof .wk p span{font-size:13.5px;color:var(--fg);border:1px solid var(--line);border-radius:999px;padding:4px 11px;background:var(--bg)}
@media (min-width:940px){.proof{grid-template-columns:auto auto auto 1fr}.proof li{padding:18px 26px}.proof .wk{grid-column:auto}}

/* the crew: search, department pills, groups and cards */
#crew{margin-top:64px}
.find{position:sticky;top:0;z-index:5;background:var(--bg);padding:10px 0}
.search{position:relative}
.search svg{position:absolute;left:16px;top:17px;width:18px;height:18px;fill:none;stroke:var(--muted);stroke-width:2;stroke-linecap:round}
.search input{width:100%;height:52px;font:16px var(--sans);padding:0 16px 0 46px;border-radius:14px;border:1px solid var(--line2);background:var(--panel);
  color:var(--fg);-webkit-appearance:none;appearance:none}
.search input::placeholder{color:var(--muted)}
.search input:focus{outline:none;border-color:var(--a);box-shadow:0 0 0 3px color-mix(in srgb,var(--a) 24%,transparent)}
#qn{position:absolute;right:16px;top:16px;margin:0;font-size:13px;color:var(--muted);background:var(--panel);padding-left:10px}
@media (max-width:719px){#qn{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);padding:0}}
#q0{color:var(--soft);padding:16px 0 0}
#hits{margin-top:16px}
#hits[hidden]{display:none}
.pills{display:flex;gap:8px;list-style:none;margin:4px -16px 0;padding:0 16px 4px;overflow-x:auto;scrollbar-width:none}
.pills::-webkit-scrollbar{display:none}
.pills li{margin:0;flex:none}
.pills a{display:inline-flex;align-items:center;gap:8px;white-space:nowrap;font-size:14px;color:var(--soft);text-decoration:none;border:1px solid var(--line);
  background:var(--panel);border-radius:999px;padding:7px 13px 7px 11px}
.pills a:hover,.pills a[aria-current]{color:var(--fg);border-color:var(--a)}
.pills small{font:500 11.5px var(--mono);color:var(--muted)}
@media (min-width:720px){.pills{flex-wrap:wrap;margin:4px 0 0;padding:0;overflow:visible}}
.dept{margin:16px 0 0;padding:18px 12px 12px;border:1px solid var(--line);border-radius:20px;
  background:linear-gradient(180deg,color-mix(in srgb,var(--a) 9%,var(--bg)),var(--bg) 170px);scroll-margin-top:84px}
@media (min-width:720px){.dept{padding:24px}}
.dh{display:flex;align-items:center;gap:10px;margin:0 4px 14px}
.dh h3{font-size:1.25rem;letter-spacing:-.02em;font-weight:600;margin:0;line-height:1.2}
.dh h3 a{text-decoration:none}
.dh .dot{width:11px;height:11px}
.count{font:500 12px/1 var(--mono);color:var(--a);border:1px solid color-mix(in srgb,var(--a) 42%,transparent);border-radius:999px;padding:4px 8px}
.all{margin-left:auto;font-size:14px;color:var(--soft);text-decoration:none;white-space:nowrap}
.all:after{content:" \2192"}
.all:hover{color:var(--fg)}
.grid{display:grid;grid-template-columns:1fr;gap:10px;list-style:none;padding:0;margin:0}
@media (min-width:640px){.grid{grid-template-columns:1fr 1fr}}
@media (min-width:1000px){.grid{grid-template-columns:1fr 1fr 1fr}}
.card{margin:0;min-width:0}
.card a{position:relative;display:block;height:100%;padding:15px 40px 16px 16px;border:1px solid var(--line);border-radius:14px;background:var(--panel);
  text-decoration:none;transition:transform .18s ease,border-color .18s,background .18s,box-shadow .18s}
.card a:after{content:"\2192";position:absolute;right:15px;top:13px;color:var(--muted);transition:transform .18s,color .18s}
.card b{display:flex;align-items:baseline;gap:9px;font-size:15.5px;letter-spacing:-.01em;line-height:1.3}
.card b:before{content:"";width:9px;height:9px;border-radius:50%;background:var(--a);flex:none}
.card .t{display:block;color:var(--soft);font-size:14px;line-height:1.45;margin-top:6px}
@media (hover:hover){
  .card a:hover{transform:translateY(-3px);border-color:color-mix(in srgb,var(--a) 62%,transparent);background:var(--panel2);box-shadow:var(--shadow)}
  .card a:hover:after{transform:translateX(3px);color:var(--a)}
}
.how{display:grid;gap:12px;margin:0;padding:0;list-style:none;counter-reset:n}
@media (min-width:860px){.how{grid-template-columns:1fr 1fr 1fr}}
.how li{counter-increment:n;margin:0}
.how li:before,#what-it-does ol li:before{content:counter(n,decimal-leading-zero);display:block;font:500 11.5px var(--mono);letter-spacing:.09em;color:var(--a);margin-bottom:8px}
.how p{margin:0;color:var(--soft);font-size:15px}
.sec{margin-top:72px}

/* agent page */
.get{display:grid;gap:12px;margin-top:12px}
@media (min-width:860px){.get{grid-template-columns:1.25fr 1fr}}
.tabs{display:flex;flex-wrap:wrap;gap:6px;align-content:flex-start}
.tabs h2{flex-basis:100%;margin-bottom:8px}
.tabs input{position:absolute;opacity:0;pointer-events:none}
.tabs label{font-size:14px;color:var(--soft);border:1px solid var(--line);border-radius:999px;padding:7px 13px;cursor:pointer}
.tabs label:hover{color:var(--fg);border-color:var(--muted)}
.tabs input:checked+label{color:var(--bg);background:var(--fg);border-color:var(--fg)}
.tabs input:focus-visible+label{outline:2px solid var(--a);outline-offset:2px}
.pane{display:none;flex-basis:100%;min-width:0;margin-top:12px}
#t1:checked~#p1,#t2:checked~#p2,#t3:checked~#p3{display:block}
.tabs>.hint{flex-basis:100%;margin:10px 0 0}
.cols{margin-top:4px}
.toc{display:none}
@media (min-width:1080px){
  .cols{display:grid;grid-template-columns:minmax(0,760px) 220px;justify-content:space-between;gap:48px}
  .toc{display:block;position:sticky;top:28px;align-self:start;margin-top:64px}
  .toc a{display:block;font-size:14px;color:var(--muted);text-decoration:none;padding:5px 0}
  .toc a:hover{color:var(--fg)}
}
.read{max-width:760px}
.read section,.read .fold{margin-top:60px}
.read h3{font-size:1.05rem;line-height:1.35;font-weight:600;margin:24px 0 6px}
.read p,.read li{color:var(--soft)}
.read b,.read td:first-child{color:var(--fg)}
.read li{margin:6px 0}
.read a{color:var(--fg);text-decoration-color:var(--a)}
.read>section>pre,.read details pre{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:10px 0}
#what-it-does ol{list-style:none;counter-reset:n;padding:0;margin:18px 0 0;display:grid;gap:10px}
@media (min-width:640px){#what-it-does ol{grid-template-columns:1fr 1fr}}
#what-it-does ol li{counter-increment:n;margin:0;padding:15px 16px 16px;border:1px solid var(--line);border-radius:14px;background:var(--panel);font-size:14.5px;line-height:1.55}
#how-it-works ol{list-style:none;counter-reset:n;padding:0;margin:0}
#how-it-works ol li{counter-increment:n;position:relative;margin:0;padding:3px 0 16px 44px}
#how-it-works ol li:before{content:counter(n);position:absolute;left:0;top:0;width:30px;height:30px;border-radius:50%;border:1px solid var(--line2);
  display:grid;place-items:center;font:500 12.5px var(--mono);color:var(--a)}
#when-to-use-it ul{list-style:none;padding:0;margin:14px 0 0;display:flex;flex-wrap:wrap;gap:8px}
#when-to-use-it li{margin:0;padding:9px 14px;border:1px solid var(--line);border-radius:14px;background:var(--panel);font-size:14.5px;line-height:1.45;color:var(--fg)}
.prompts{list-style:none;padding:0;margin:14px 0 0;display:grid;gap:10px}
.prompts li{display:flex;gap:12px;align-items:flex-start;margin:0;padding:14px 14px 14px 16px;border:1px solid var(--line);border-radius:14px;background:var(--panel)}
.prompts p{flex:1;min-width:0;margin:0;font-size:14.5px;line-height:1.55;color:var(--fg)}
.prompts .cp{margin:0}
.tw{border:1px solid var(--line);border-radius:14px;overflow-x:auto;background:var(--panel);margin:14px 0}
table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.5}
th,td{text-align:left;vertical-align:top;padding:11px 14px;border-bottom:1px solid var(--line)}
th{font:500 11.5px var(--mono);letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
tr:last-child td{border-bottom:0}
@media (max-width:639px){
  .tw table,.tw tbody,.tw tr,.tw td{display:block}
  .tw thead{display:none}
  .tw tr{padding:12px 14px;border-bottom:1px solid var(--line)}
  .tw tr:last-child{border-bottom:0}
  .tw td{padding:2px 0;border:0}
}
summary{list-style:none;cursor:pointer}
summary::-webkit-details-marker{display:none}
.qa{border-bottom:1px solid var(--line)}
.qa summary,.fold summary{display:flex;align-items:center;gap:14px;min-height:52px;padding:12px 0}
.qa summary h3,.fold summary h2{flex:1;margin:0;font-size:1.02rem;line-height:1.4;letter-spacing:0;font-weight:500;color:var(--fg)}
.qa summary:after,.fold summary:after{content:"+";font:400 20px/1 var(--mono);color:var(--muted);transition:transform .2s}
.qa[open] summary:after,.fold[open] summary:after{transform:rotate(45deg)}
.qa[open]{padding-bottom:10px}
.qa p{margin:0 0 10px}
.fold{border:1px solid var(--line);border-radius:14px;background:var(--panel);padding:0 16px}
.fold[open]{padding-bottom:12px}
.fold pre{background:var(--bg)!important}
.note{color:var(--soft);font-size:15px;margin:18px 0 0}

/* maker and footer */
.maker{margin-top:72px;border:1px solid var(--line);border-radius:20px;background:var(--panel);padding:22px 16px;display:grid;gap:20px;scroll-margin-top:24px}
@media (min-width:860px){.maker{grid-template-columns:1.2fr 1fr;gap:40px;padding:36px;align-items:start}}
.maker h2{font-size:1.15rem;letter-spacing:-.01em;margin:0 0 10px}
.maker p,.maker li{color:var(--soft);font-size:15px;margin:0 0 8px}
.maker ul{padding-left:18px;margin:0}
.maker b,.maker a{color:var(--fg)}
.help{border:1px solid var(--line);border-radius:14px;background:var(--bg);padding:18px 18px 12px}
.help a{font-weight:500;text-decoration-color:var(--a)}
.foot{border-top:1px solid var(--line);margin-top:72px;padding:26px 0 48px;color:var(--muted);font-size:14px}
.foot a{color:var(--soft)}

/* the privacy notice */
.doc{max-width:72ch;margin:48px auto 0}
.doc h1{font-size:clamp(1.8rem,4vw,2.5rem);line-height:1.15;letter-spacing:-.03em;margin:0 0 8px}
.doc h2{font-size:1.2rem;margin:36px 0 10px}
.doc p,.doc li{color:var(--soft)}
.doc p{margin:0 0 12px}
.doc ol,.doc ul{padding-left:22px;margin:0 0 12px}
.doc li{margin:0 0 6px}
.doc li p{color:var(--fg);margin:0 0 6px}
""".replace("ACCENT_L", _ACCENT_L).replace("ACCENT_D", _ACCENT_D))

# Copy buttons (shown only when the script runs) and folds that open when their anchor is the target.
COPY_JS = r"""<script>
(function(){[].forEach.call(document.querySelectorAll('.cp'),function(x){x.hidden=false;x.addEventListener('click',function(){
var t=x.parentNode.querySelector('code,p').textContent;
var l=x.textContent;if(l==='Copied')return;
function ok(){x.textContent='Copied';x.classList.add('ok');setTimeout(function(){x.textContent=l;x.classList.remove('ok')},1600)}
function fb(){var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();try{document.execCommand('copy');ok()}catch(e){}document.body.removeChild(a)}
if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t).then(ok,fb);else fb()})});
function o(){var h=location.hash.slice(1),e=h&&document.getElementById(h);while(e){if(e.tagName==='DETAILS')e.open=true;e=e.parentElement}}
window.addEventListener('hashchange',o);o()})();
</script>"""

def _js(name: str) -> str:
    """A script from tools/ without its comments and indents: the page carries it inline."""
    lines = (re.sub(r"(^|\s)// .*$", "", x).strip() for x in (ROOT / "tools" / name).read_text(encoding="utf-8").split("\n"))
    return "\n".join(x for x in lines if x)


def search_words() -> dict:
    """The everyday words of the search (catalog/search-words.json), without the note at its top."""
    d = json.loads((ROOT / "catalog" / "search-words.json").read_text(encoding="utf-8"))
    return {k: d[k] for k in ("skip", "weak", "say")}


def search_js() -> str:
    data = json.dumps(search_words(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"<script>\nvar CREW_WORDS={data};\n{_js('search.js')}\n{_js('search-page.js')}\n</script>"


def card_words(m: dict) -> str:
    """The words a card is found by beyond its title and job line: the department, the keywords and the "Use when" text.
    What an agent is not for stays out, and so do words that say nothing."""
    text = " ".join([m["area"].replace("-", " "), *(k for k in m.get("keywords") or [] if not GENERIC_KEY.search(k)),
                     re.split(r"\bNot for\b", m["description"])[0]])
    drop = set(re.findall(r"[a-z0-9]+", (search_words()["skip"] + " " + search_words()["weak"] + " " + m["title"] + " " + m["tagline"]).lower()))
    out: list[str] = []
    for w in re.findall(r"[a-z0-9]+", re.sub(r"['\u2019]", "", text.lower())):
        if len(w) > 1 and w not in drop:
            drop.add(w)
            out.append(w)
    return " ".join(out)


GENERIC_KEY = re.compile(r"claude|skill|crew member|open-source", re.I)


# The form rules join the one inline style sheet (a page carries at most two <style> blocks: the sheet and its accent).
FORM_CSS = """.crew-form{border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:16px 18px;margin:40px 0 0}
.crew-form h2{margin:0 0 6px;padding:0}.crew-form form{display:grid;gap:10px;margin-top:10px}.crew-form label{display:grid;gap:4px;font-size:.92em;color:var(--soft)}
.crew-form input,.crew-form textarea{font:inherit;padding:10px 12px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--fg)}
.crew-form .consent{display:block}.crew-form .consent input{margin-right:6px}.crew-form .hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.crew-form button{justify-self:start;font:inherit;font-weight:600;padding:10px 18px;border-radius:10px;border:1px solid var(--fg);background:var(--fg);color:var(--bg);cursor:pointer}
.crew-form .msg{margin:0;font-size:.92em;color:var(--soft)}"""
CSS += _min(FORM_CSS)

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
            '<p class="msg">One email when a new crew member joins. Nothing else.</p>'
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
    body = "\n".join(['<main class="wrap"><article class="doc" id="privacy">', *privacy_lines(), "</article></main>"])
    return shell(path=PRIVACY_PATH, title=f"Privacy notice | {SITE}",
                 desc=("What the AI Crew sign-up and help forms keep and why, where it is stored, how long we keep it "
                       "and how to delete it."),
                 image=RAW.format(repo=HUB_REPO), body=body, lds=[], depth=1, accent=None, absolute=True)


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
    live = [s for s in cat["skills"] if s["status"] == "live"]  # a coming-soon member has no page yet
    names = {s["name"] for s in live}
    members, missing = [], []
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
        '<meta name="theme-color" content="#07090D" media="(prefers-color-scheme: dark)">',
        f'<meta property="og:type" content="website">', f'<meta property="og:site_name" content="{SITE}">',
        f'<meta property="og:title" content="{e(title)}">', f'<meta property="og:description" content="{e(desc)}">',
        f'<meta property="og:url" content="{canon}">', f'<meta property="og:image" content="{image}">',
        '<meta property="og:image:width" content="1280">', '<meta property="og:image:height" content="640">',
        '<meta name="twitter:card" content="summary_large_image">', f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(desc)}">', f'<meta name="twitter:image" content="{image}">',
        f"<style>{CSS}</style>", acc, *[ld(x) for x in lds], "</head>", "<body>",
        f'<header class="top"><div class="wrap"><a class="brand" href="{up}">{SITE}</a>'
        f'<nav aria-label="Site"><a class="opt" href="{up}#crew">All agents</a><a class="opt" href="{GH}{HUB_REPO}">GitHub</a>'
        f'<a class="pill" href="{up if absolute else ""}#get-help">Get help</a></nav></div></header>',
    ]
    foot = (f'<footer class="foot"><div class="wrap">Free and open source under Apache-2.0.\n'
            f'{SITE}, Copyright 2026 {MAKER_NAME}.\n<a href="{GH}{HUB_REPO}">Source on GitHub</a> · '
            f'<a href="{up}llms.txt">llms.txt</a> · <a href="{up}sitemap.xml">Sitemap</a> · '
            f'<a href="{up}{PRIVACY_PATH}">Privacy</a></div></footer>')
    tail = "\n".join(x for x in (COPY_JS, script) if x)
    return "\n".join(x for x in head if x) + "\n" + body + "\n" + foot + "\n" + tail + "\n</body>\n</html>\n"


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


def card(m: dict, up: str, dot: bool = True, words: bool = False) -> str:
    k = card_words(m) if words else ""
    cls = f' d-{m["area"]}' if dot else ""  # inside a department group the colour is inherited
    key = f' data-k="{html.escape(k)}"' if k else ""  # only the home page has a search
    return (f'<li class="card{cls}"{key}><a href="{up}{m["name"]}/">'
            f'<b>{html.escape(m["title"])}</b><span class="t">{html.escape(m["tagline"])}</span></a></li>')


def cmd(code: str, wrap: bool = False) -> str:
    """A command or prompt with its Copy button. The button stays hidden until the page script runs."""
    return (f'<div class="cmd{" w" if wrap else ""}"><pre><code>{html.escape(code, quote=False)}</code></pre>'
            '<button class="cp" type="button" hidden>Copy</button></div>')


def h1_html(text: str) -> str:
    """One h1 with the same words as before: the name large, the rest of the line small under it."""
    t, sep, rest = text.partition(": ")
    if not sep:
        return f"<h1>{html.escape(text)}</h1>"
    return f'<h1>{html.escape(t)}<span class="vh">: </span><span class="h1s">{html.escape(rest)}</span></h1>'


def swarm_svg(seed: str, areas: list[str] | None = None, w: int = 800, h: int = 520) -> str:
    """The particle field of the repo banners as one small inline SVG: flowing lines with nodes, a few haloed hubs that
    pass work along. Colours come from the page (--a, or one department class per hub), so it follows the accent and
    the colour scheme. Same seed, same picture."""
    r = random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:12], 16))
    lines, dots = [], {}
    rows = round(h / 52)
    for i in range(rows):
        y0 = h * (0.06 + 0.88 * i / (rows - 1)) + r.uniform(-12, 12)
        amp, ph, fr = r.uniform(16, 54), r.uniform(0, 6.28), r.uniform(0.8, 1.8)
        pts = [(-30 + (w + 60) * t / 16, y0 + amp * math.sin(ph + fr * 3.14 * t / 16)) for t in range(17)]
        d = f"M{pts[0][0]:.0f} {pts[0][1]:.0f}"
        step = r.choice((2, 3))
        for k in range(1, 16):
            mx, my = (pts[k][0] + pts[k + 1][0]) / 2, (pts[k][1] + pts[k + 1][1]) / 2
            d += f"Q{pts[k][0]:.0f} {pts[k][1]:.0f} {mx:.0f} {my:.0f}"
            if k % step == 0 and r.random() < 0.62:
                key = (r.choice(areas) if areas else "", r.choice((3, 4.4, 5.6)))
                dots.setdefault(key, []).append(f"M{mx:.0f} {my:.0f}h0")
        lines.append(d)
    hubs: list[tuple[float, float]] = []
    for _ in range(11 if areas else 7):
        for _try in range(40):
            p = (r.uniform(w * 0.26, w - 56), r.uniform(52, h - 52))
            if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > 78 ** 2 for q in hubs):
                break
        hubs.append(p)
    links: list[tuple[int, int]] = []
    for i, (x, y) in enumerate(hubs):
        near = sorted((j for j in range(len(hubs)) if j != i), key=lambda j: (hubs[j][0] - x) ** 2 + (hubs[j][1] - y) ** 2)[:2]
        links += [(i, j) for j in near if (j, i) not in links and (i, j) not in links]
    e = [f'<svg class="sw" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">',
         '<defs><g id="hb"><circle r="22" opacity=".14"/><circle r="9.5" fill="none" stroke="currentColor" stroke-opacity=".55"/>'
         '<circle r="4.4"/></g></defs>',
         '<path class="st" d="' + "".join(f"M{r.uniform(0, w):.0f} {r.uniform(0, h):.0f}h0" for _ in range(46)) + '"/>',
         '<g class="fl">', f'<path class="ln" d="{"".join(lines)}"/>']
    for (area, size), ds in sorted(dots.items()):
        e.append(f'<path class="dt{" d-" + area if area else ""}" stroke-width="{size}" d="{"".join(ds)}"/>')
    e.append("</g>")
    e.append('<path class="lk" d="' + "".join(
        f"M{hubs[i][0]:.0f} {hubs[i][1]:.0f}L{hubs[j][0]:.0f} {hubs[j][1]:.0f}" for i, j in links) + '"/>')
    for n, (i, j) in enumerate(links[:7]):
        (x, y), (x2, y2) = hubs[i], hubs[j]
        e.append(f'<circle class="sg" r="2.6" cx="{x:.0f}" cy="{y:.0f}" style="--dx:{x2 - x:.0f}px;--dy:{y2 - y:.0f}px;'
                 f'animation-delay:-{n * 1.9:.1f}s"/>')
    for i, (x, y) in enumerate(hubs):
        cls = f' class="d-{areas[i % len(areas)]}"' if areas else ""
        e.append(f'<use href="#hb" x="{x:.0f}" y="{y:.0f}"{cls} style="animation-delay:-{i * 0.8:.1f}s"/>')
    return "".join(e) + "</svg>"


def dept_pills(depts: dict, up: str, here: str = "", anchors: bool = False) -> str:
    """One pill per department, in its own colour. On the home page they jump to the group, elsewhere to its page."""
    out = ['<ul class="pills" aria-label="Departments">']
    for area in DEPT_ORDER:
        ms = depts.get(area, [])
        if ms:
            href = f"#d-{area}" if anchors else f"{up}{area}/"
            cur = ' aria-current="page"' if area == here else ""
            out.append(f'<li class="d-{area}"><a href="{href}"{cur}><span class="dot" aria-hidden="true"></span>'
                       f"{dept_label(area)} <small>{len(ms)}</small></a></li>")
    return "".join(out) + "</ul>"


TOOLS = ["Claude", "ChatGPT", "Gemini", "Codex", "Cursor", "Copilot"]  # the routes every crew README lists

# ---------------------------------------------------------------- pages

SKIP_SECS = {"Repo layout", "Checking the repo", "Licence", "About the maker", "First run", "Quick install",
             "Rules it follows", "Changelog", "Test", "Use", "Rebuilding the catalogue"}


CHAT_HOW = "No install needed. In ChatGPT, Gemini or Claude (web or app) with web browsing on, paste this:"


def chat_box(m: dict) -> str:
    """The copy-ready prompt of one agent for any AI chat with web browsing: its SKILL.md at the pinned commit."""
    return ('<div class="box chat" id="any-chat"><h2>Use it in any AI chat</h2>'
            f'<p class="hint">{CHAT_HOW}</p>{cmd(agent_prompt(m, pinned_commits()), wrap=True)}</div>')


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
    out = ['<div class="box tabs" id="quick-install">', "<h2>Install it</h2>"]
    for i, (lab, _, _) in enumerate(tabs, 1):
        out.append(f'<input type="radio" name="tab" id="t{i}"{" checked" if i == 1 else ""}><label for="t{i}">{lab}</label>')
    for i, (_, how, code) in enumerate(tabs, 1):
        out.append(f'<div class="pane" id="p{i}"><p class="label">{how}</p>{cmd(code)}</div>')
    if "Use it with" in secs:
        out.append(f'<p class="hint">Every route, tool by tool, is under <a href="#{slug("Use it with")}">Works with</a>.</p>')
    return "\n".join(out) + "</div>"


def prompt_chips(body: str, link) -> str:
    """Example prompts as chips with a Copy button each (the README keeps them in one fenced block, a blank line apart)."""
    code = first_code(body)
    items = [re.sub(r"\s*\n\s*", " ", x).strip() for x in re.split(r"\n\s*\n", code) if x.strip()] if code else []
    if len(items) < 2:
        return md_blocks(body, link)
    rest = re.sub(r"```[a-z]*\n.*?\n```", "", body, count=1, flags=re.S).strip()
    chips = "".join(f'<li><p>{html.escape(x, quote=False)}</p><button class="cp" type="button" hidden>Copy</button></li>'
                    for x in items)
    return (md_blocks(rest, link) + "\n" if rest else "") + f'<ul class="prompts">{chips}</ul>'


def faq_html(pairs: list[tuple[str, str]], link) -> str:
    return "\n".join(f'<details class="qa"><summary><h3>{inline(q, link)}</h3></summary>\n{md_blocks(a, link)}</details>'
                     for q, a in pairs)


def member_page(m: dict, by_name: dict, depts: dict) -> str:
    depth = 1
    up = "../"
    repo = m["repo"]
    secs = m["secs"]
    order = ["What it does", "When to use it", "Example prompts", "How it works", "What this plugin changes",
             "Use it with", "FAQ", "Install"]
    order += [h for h in secs if h.endswith("does not do")]
    order = [h for h in order if h in secs]
    names = {"What it does": "What it does for you", "Use it with": "Works with", "Install": "All install routes"}
    anchors = {slug(h) for h in order} | {"quick-install", "any-chat", "about-the-maker", "get-help", "related"}
    link = Linker(repo, anchors)
    label = dept_label(m["area"])
    crumb_items = [(SITE, "")] + [(label, m["area"] + "/"), (m["title"], m["name"] + "/")]
    nav, bc = crumbs(crumb_items, depth)
    chip_txt = f"{label} · AI agent" if m["crew"] else f"{label} · operating mode"
    parts = [f'<main class="wrap">{nav}', '<section class="hero panel">', f'<div class="art">{swarm_svg(m["name"])}</div>',
             '<div class="hero-in">',
             f'<a class="eyebrow" href="{up}{m["area"]}/"><span class="dot" aria-hidden="true"></span>{chip_txt}</a>',
             h1_html(m["h1"]), f'<p class="lead">{inline(m["tagline"], link)}.</p>',
             f'<div class="btns"><a class="btn main" href="#quick-install">Install it</a>'
             f'<a class="btn" href="{GH}{repo}">View the repo on GitHub</a></div>']
    if m["crew"]:
        parts.append(f'<p class="works">Free and open source. Works in {", ".join(TOOLS[:-1])} and {TOOLS[-1]}.</p>')
    parts += ["</div></section>", '<section class="get" aria-label="Get this agent">', install_box(m),
              chat_box(m), "</section>", '<div class="cols"><div class="read">']
    toc = [("quick-install", "Install")]
    if "What it does" not in order and m["intro"]:
        parts.append(f'<section id="what-it-does"><h2>{names["What it does"]}</h2>\n{md_blocks(m["intro"], link)}</section>')
        toc.append(("what-it-does", names["What it does"]))
    for h in order:
        head = html.escape(names.get(h, h))
        toc.append((slug(h), head))
        if h == "Install":  # the tabs above carry the main routes: the full list folds
            parts.append(f'<details class="fold" id="{slug(h)}"><summary><h2>{head}</h2></summary>')
            parts.append(md_blocks(secs[h], link))
            parts.append("</details>")
            continue
        parts.append(f'<section id="{slug(h)}"><h2>{head}</h2>')
        if h == "What it does" and m["intro"]:
            parts.append(md_blocks(m["intro"], link))
        if h == "Example prompts":
            parts.append(prompt_chips(secs[h], link))
        elif h == "FAQ" and faq_pairs(secs[h]):
            before = secs[h].split("### ", 1)[0].strip()
            parts.append((md_blocks(before, link) + "\n" if before else "") + faq_html(faq_pairs(secs[h]), link))
        else:
            parts.append(md_blocks(secs[h], link))
        parts.append("</section>")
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
    toc += ([("related", "Related agents")] if rel else []) + [("about-the-maker", "About the maker")]
    parts.append('</div><aside class="toc" aria-label="On this page"><p class="label">On this page</p>'
                 + "".join(f'<a href="#{a}">{t}</a>' for a, t in toc) + "</aside></div>")
    if rel:
        parts.append('<section class="sec" id="related"><h2>Related agents</h2><ul class="grid">')
        parts.extend(card(by_name[n], up) for n in rel)
        parts.append("</ul></section>")
    parts.append(f'<p class="note">All {len(by_name)} AI agents are listed on the <a href="{up}">{SITE} home page</a> and in the '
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
                 body="\n".join(parts), lds=lds, depth=depth, accent=acc, script=form_js())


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
    body = [f'<main class="wrap">{nav}', '<section class="hero panel">', f'<div class="art">{swarm_svg(area)}</div>',
            '<div class="hero-in">',
            f'<p class="eyebrow"><span class="dot" aria-hidden="true"></span>{lab} · {len(ms)} AI agents</p>',
            h1_html(h1),
            f'<p class="lead">Each one is a free crew member with a {lab.lower()} job title, in the open Agent Skills '
            f'format. It works as a Claude skill in Claude Code and the Claude apps. It also works in ChatGPT and Gemini '
            f'on the plans that have skills, and in Codex, Cursor and GitHub Copilot.</p>',
            f'<div class="btns"><a class="btn main" href="#agents">See the {len(ms)} agents</a></div>',
            "</div></section>",
            '<section class="get" aria-label="Get the crew"><div class="box" id="install"><h2>Add the whole crew to Claude Code</h2>'
            f'{cmd(f"/plugin marketplace add {HUB_REPO}")}'
            '<p class="label" style="margin-top:14px">Then install any member by name</p>'
            f'{cmd("/plugin install <name>@bhaweshtibrewal")}</div>',
            '<div class="box chat" id="any-chat"><h2>Use it in any AI chat</h2>'
            f'<p class="hint">{CHAT_HOW}</p>{cmd(f"Read {BASE}{area}/ and pick the right agent for my task.", wrap=True)}</div>',
            "</section>",
            f'<section class="sec" id="agents"><h2>{lab} agents</h2>', '<ul class="grid">', *[card(m, up) for m in ms], "</ul>",
            "</section>",
            '<section class="sec"><h2>Other departments</h2>', dept_pills(depts, up, area),
            f'<p class="note">See all {total} AI agents on the <a href="{up}">{SITE} home page</a>.</p></section>',
            MAKER_HTML, "</main>"]
    items = {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1, "description": desc,
             "url": BASE + area + "/", "isPartOf": {"@type": "WebSite", "name": SITE, "url": BASE},
             "mainEntity": {"@type": "ItemList", "numberOfItems": len(ms), "itemListElement": [
                 {"@type": "ListItem", "position": i + 1, "name": m["title"], "url": BASE + m["name"] + "/"}
                 for i, m in enumerate(ms)]}}
    return shell(path=area + "/", title=title, desc=desc, image=RAW.format(repo=HUB_REPO), body="\n".join(body),
                 lds=[items, bc], depth=depth, accent=ACCENT[area])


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
    return f"Read {GH}{m['repo']}/blob/{ref}/skills/{m['name']}/SKILL.md and work as that agent."


def start_prompt(m: dict, job: dict, refs: dict[str, str]) -> str:
    return f"{agent_prompt(m, refs)} {job['prompt']}"


def start_html(members: list[dict], up: str) -> str:
    rows = "".join(
        f'<li><p class="sj"><a href="{up}{j["name"]}/">{html.escape(j["job"])}</a><span>{html.escape(j["line"])}</span></p>'
        f'<code hidden>{html.escape(j["text"], quote=False)}</code>'
        f'<button class="cp" type="button" aria-label="Copy the prompt: {html.escape(j["job"])}" hidden>Copy prompt</button></li>'
        for j in start_jobs(members))
    return ('<div class="start" id="start"><h2>Five jobs to start with</h2><p class="hint">No installation. Copy a prompt and '
            "paste it into ChatGPT, Claude or Gemini with web browsing on.</p>"
            f'<ul>{rows}</ul></div>')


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
    mode = next((m for m in members if not m["crew"]), None)
    body = ['<main class="wrap">', '<section class="hero home">', f'<div class="art">{swarm_svg("crew", live, 760, 800)}</div>',
            '<div class="hero-in">',
            f'<p class="eyebrow"><span class="dot" aria-hidden="true"></span>{SITE}</p>',
            f'<h1>{total} free AI agents,<span class="h1b"> each one the lead for its own job</span></h1>',
            f'<p class="lead">Copy editor, QA lead, head of SEO and {total - 3} more, each with a job title. Pick one and '
            f'give it a task in the AI tool you already use.</p>',
            start_html(members, up),
            f'<div class="btns"><a class="btn main" href="#crew">Find an agent</a><a class="btn" href="{GH}{HUB_REPO}">'
            f"View the hub on GitHub</a></div>",
            "</div></section>",
            '<ul class="proof" aria-label="The crew in numbers">'
            f"<li><b>{total}</b><span>AI agents</span></li><li><b>{len(live)}</b><span>departments</span></li>"
            "<li><b>Free</b><span>open source, Apache-2.0</span></li>"
            '<li class="wk"><span>Works in</span><p>' + "".join(f"<span>{t}</span>" for t in TOOLS) + "</p></li></ul>",
            '<section id="crew" aria-labelledby="crew-h"><h2 id="crew-h">Find the agent for the job</h2>',
            '<div class="find"><div class="search" role="search"><label for="q" class="vh">Search by job, task or word</label>'
            '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/></svg>'
            f'<input id="q" type="search" placeholder="Search {total} agents by job or task" autocomplete="off">'
            f'<p id="qn" aria-live="polite">{total} agents shown</p></div></div>',
            dept_pills(depts, up, anchors=True),
            '<p id="q0" hidden>No agent has exactly those words. These are the closest matches.</p>',
            '<ul class="grid" id="hits" aria-label="Agents found" hidden></ul>']
    for area in live:
        ms = depts[area]
        body.append(f'<section class="dept d-{area}" id="d-{area}"><div class="dh"><span class="dot" aria-hidden="true"></span>'
                    f'<h3><a href="{area}/">{dept_label(area)}</a></h3><span class="count">{len(ms)}</span>'
                    f'<a class="all" href="{area}/" aria-label="All {dept_label(area).lower()} agents">See all</a></div>'
                    '<ul class="grid">' + "".join(card(m, up, False, True) for m in ms) + "</ul></section>")
    body.append("</section>")
    body.append('<section class="sec" aria-labelledby="ways-h"><h2 id="ways-h">Add the crew to your AI tool</h2>'
            '<div class="ways" id="install">'
            f'<div><p class="label">Add the whole crew to Claude Code</p>{cmd(f"/plugin marketplace add {HUB_REPO}")}</div>'
            f'<div><p class="label">Then install any agent by name</p>{cmd("/plugin install launch-video-agent@bhaweshtibrewal")}</div>'
            f'<div id="any-chat"><p class="label">Use it in any AI chat</p><p class="hint">{CHAT_HOW}</p>'
            f'{cmd(f"Read {BASE} and pick the right agent for my task.", wrap=True)}</div></div>' "</section>")
    how = ['<section class="sec" id="how"><h2>How the crew works</h2><ol class="how">',
           '<li class="box"><h3>Every agent has a job title</h3><p>Copy editor, QA lead, head of SEO and '
           f"{total - 3} more: each one is named after its job. Each one is the lead for its own job.</p></li>",
           '<li class="box"><h3>It works where you work</h3><p>Each crew member is one folder in the open Agent Skills '
           "format, so it works as a Claude skill in Claude Code and the Claude apps. It also works in ChatGPT and Gemini "
           "on the plans that have skills, and in Codex, Cursor, GitHub Copilot and local agents.</p></li>"]
    if mode:
        how.append(f'<li class="box"><h3>Any agent can run in {html.escape(mode["title"])}</h3><p>'
                   f'<a href="{mode["name"]}/">{html.escape(mode["title"])}</a> is the operating mode any agent can run in: '
                   "it plans, delegates, saves context and keeps going.</p></li>")
    body.append("".join(how) + "</ol><p class=\"note\">Free and open source under Apache-2.0.</p></section>")
    lds = [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "url": BASE, "description": desc,
            "publisher": PERSON}]
    if hub_faq:
        body.append('<section class="sec read" id="faq"><h2>FAQ</h2>')
        body.append(faq_html(hub_faq, link))
        body.append("</section>")
        lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": plain(q), "acceptedAnswer": {"@type": "Answer", "text": plain(a)}}
            for q, a in hub_faq]})
    body += [join_box(), MAKER_HTML, "</main>"]
    return shell(path="", title=title, desc=desc, image=RAW.format(repo=HUB_REPO), body="\n".join(x for x in body if x),
                 lds=lds, depth=0, accent=None, script=search_js() + ("\n" + form_js() if signup_open() else ""))


def not_found(members: list[dict]) -> str:
    body = ['<main class="wrap"><section class="hero panel">', f'<div class="art">{swarm_svg("404")}</div>',
            '<div class="hero-in"><p class="eyebrow"><span class="dot" aria-hidden="true"></span>Page not found</p>',
            "<h1>That page is not here</h1>",
            f'<p class="lead">The address may have changed. Every agent is listed on the <a href="{BASE}">{SITE} home page</a>.</p>',
            f'<div class="btns"><a class="btn main" href="{BASE}#crew">See all {len(members)} AI agents</a></div></div></section></main>']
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
        paths.append(m["name"] + "/")
    files[f"{PRIVACY_PATH}index.html"] = privacy_page()
    paths.append(PRIVACY_PATH)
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
    """The calm closing block: who made it on one side, the help links on the other (links only, no form)."""
    lines = maker_lines()
    cut = max(i for i, x in enumerate(lines) if x.startswith("<p>"))
    about, ask = (lines[:cut], lines[cut:]) if cut else (lines, [])
    return "\n".join(['<section class="maker" id="about-the-maker" aria-labelledby="maker-h">', "<div>",
                      '<h2 id="maker-h">About the maker</h2>', *about, "</div>", '<div class="help" id="get-help">',
                      help_heading(), *ask, "</div>", "</section>"])


def allow_patterns() -> list[str]:
    """Anchored, exact-line patterns for the maker block and the privacy notice lines that name the maker, plus the two URL patterns."""
    names = (MAKER_NAME.split()[0].lower(), USER.lower())
    lines = [x for x in maker_lines() if x not in ("<ul>", "</ul>")] + [help_heading()]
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
