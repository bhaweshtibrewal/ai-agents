#!/usr/bin/env python3
"""Repo face: the banner, social preview and README header every crew repo opens with.

    python3 -I tools/repo_face.py --root ../workers --root .. [--only NAME] [--no-png] [--dry-run]

For each repo it writes assets/banner-dark|light.svg+png and assets/social-preview.svg+png, then replaces the README
header (everything above the first "## " heading) with one centred block: banner, H1, tagline, badges, "works with"
badges and a jump line. The prose under the header is kept as it is. Standard library only; PNGs via apply_seo's
renderer (headless Chrome, rsvg-convert or sips).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import random
import re
import sys
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import apply_seo  # noqa: E402

HUB_REPO = apply_seo.HUB_REPO
OWNER = HUB_REPO.split("/")[0]
_CAT = json.loads((pathlib.Path(__file__).resolve().parents[1] / "catalog/skills.json").read_text())
MAKER = _CAT["maker"]["name"]  # the maker's name lives in the catalogue, like apply_seo
MAKER_FIRST = MAKER.split()[0]
CREW_N = len(_CAT["skills"])  # the whole crew: every job-titled agent plus Frontier Mode, the crew lead
HUB = f"https://github.com/{HUB_REPO}"
FONT = apply_seo.FONT
MONO = apply_seo.MONO

AREA = {  # one accent per department, picked to read on near-black and on off-white
    "marketing": ("#E8B25B", "#9A6A14"), "engineering": ("#6EA8FE", "#1F5FC4"), "design": ("#F08BB4", "#B03A6B"),
    "product": ("#B39CFF", "#5B3FD1"), "sales": ("#5EDB8F", "#17803F"), "security": ("#FF7D7D", "#B42323"),
    "operations": ("#4FD8C6", "#0E8273"), "finance": ("#F6C744", "#8F6A00"), "legal": ("#A9B8CC", "#475569"),
    "customer-success": ("#5CC8FA", "#0B6E9E"), "people": ("#FFA066", "#B4510F"),
}
LABEL = {"customer-success": "Customer success"}
THEME = {
    "dark": {"bg": "#09090B", "fg": "#F6F3EC", "soft": "#B9B4AA", "muted": "#7C776E", "panel": "#15151A", "line": "#2A2A31"},
    "light": {"bg": "#FBFAF7", "fg": "#0E0E11", "soft": "#45433F", "muted": "#7A766E", "panel": "#F1EFEA", "line": "#E2DED6"},
}
WORKS = [  # label, simple-icons logo, colour; true for every crew member (see the hub SPEC on verified platforms)
    ("Claude Code", "claude", "D97757"), ("ChatGPT", "openai", "10A37F"), ("Gemini", "googlegemini", "8E75B2"),
    ("Codex", "openai", "111111"), ("Cursor", "cursor", "000000"), ("GitHub Copilot", "githubcopilot", "24292F"),
]
JUMP = [("Quick install", "Install"), ("What it does", "What it does"), ("First run", "First run"),
        ("Use it with", "Use it with"), ("Example prompts", "Examples"), ("When to use it", "When to use it"),
        ("About the maker", f"Connect with {MAKER_FIRST}")]


def wrap(text: str, width: int, lines: int) -> list[str]:
    return apply_seo.wrap(text, width, lines)


def swarm(w: int, h: int, x0: int, seed: str, accent: str, theme: str, palette: list[str] | None = None) -> list[str]:
    """Flowing particle field on the right: thin curves with nodes, a few haloed hubs. Same seed, same picture."""
    r = random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:12], 16))
    pick = (lambda: r.choice(palette)) if palette else (lambda: accent)
    dark = theme == "dark"
    e = []
    span = w - x0
    for i in range(14):
        y0 = h * (0.08 + 0.84 * i / 13) + r.uniform(-12, 12)
        amp, ph, fr = r.uniform(18, 60), r.uniform(0, 6.28), r.uniform(0.8, 1.8)
        pts = [(x0 + span * t / 40, y0 + amp * math.sin(ph + fr * 3.14 * t / 40)) for t in range(41)]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        e.append(f'<path d="{d}" fill="none" stroke="{accent}" stroke-opacity="{0.10 if dark else 0.16}" stroke-width="1"/>')
        for x, y in pts[::r.choice((3, 4, 5))]:
            if r.random() < 0.55:
                rad = r.choice((1.2, 1.6, 2.2, 2.8))
                e.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rad}" fill="{pick()}" fill-opacity="{r.uniform(.45, .95):.2f}"/>')
    hubs = [(r.uniform(x0 + span * .25, w - 50), r.uniform(50, h - 50)) for _ in range(11 if palette else 7)]
    for i, (x, y) in enumerate(hubs):
        near = sorted(hubs[:i] + hubs[i + 1:], key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)[:2]
        for nx, ny in near:
            e.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="{accent}" stroke-opacity="{0.35 if dark else 0.4}" stroke-width="1.2"/>')
    for i, (x, y) in enumerate(hubs):
        col = palette[i % len(palette)] if palette else accent
        e.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="20" fill="{col}" fill-opacity=".14"/>')
        e.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="{col}"/>')
        e.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" fill="none" stroke="{col}" stroke-opacity=".5"/>')
    for _ in range(60):
        x, y = r.uniform(x0 - 80, w), r.uniform(0, h)
        e.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r.uniform(.5, 1.1):.1f}" fill="{THEME[theme]["muted"]}" fill-opacity=".5"/>')
    return e


def banner(kind: str, theme: str, title: str, tagline: str, cmd: str, area: str, seed: str, scale: int = 1) -> str:
    c = THEME[theme]
    ti = 0 if theme == "dark" else 1
    palette = [v[ti] for v in AREA.values()] if area == "crew" else None
    accent = "#E8B25B" if area == "crew" and ti == 0 else "#9A6A14" if area == "crew" else AREA.get(area, AREA["operations"])[ti]
    w, h = (1280, 640) if kind == "social" else (1280, 400)
    pad = 72 if kind == "social" else 56
    big = 78 if kind == "social" else 60
    avail = int(w * 0.62) - pad
    size = int(min(big, avail / (max(len(title), 1) * 0.56)))
    tl = [title]
    if size < big * 0.7:
        tl = wrap(title, max(len(title) // 2 + 2, 12), 2)
        size = int(min(big, avail / (max(len(x) for x in tl) * 0.56)))
    tag = 28 if kind == "social" else 22
    tag_lines = wrap(tagline, int(avail / (tag * 0.5)), 2)
    mono = 20 if kind == "social" else 16
    prompt = "" if cmd.startswith("/") else "$ "
    pill_h = int(mono * 2.6)
    pill_w = int((len(prompt) + len(cmd)) * mono * 0.61 + mono * 2.4)
    dept = ("" if area == "crew" else (LABEL.get(area) or area.replace("-", " ").capitalize()) if area else "Operating mode")
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * scale}" height="{h * scale}" viewBox="0 0 {w} {h}" role="img" aria-label={quoteattr(f"{title}: {tagline}")}>',
         "<defs>",
         f'<radialGradient id="glow" cx="78%" cy="45%" r="55%"><stop offset="0" stop-color="{accent}" stop-opacity="{0.22 if theme == "dark" else 0.14}"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></radialGradient>',
         f'<radialGradient id="halo"><stop offset="0" stop-color="{accent}" stop-opacity=".55"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></radialGradient>',
         f'<linearGradient id="fade" x1="0" x2="1"><stop offset="0" stop-color="{c["bg"]}"/><stop offset=".42" stop-color="{c["bg"]}" stop-opacity=".92"/><stop offset=".62" stop-color="{c["bg"]}" stop-opacity="0"/></linearGradient>',
         f'<clipPath id="card"><rect width="{w}" height="{h}" rx="{0 if kind == "social" else 18}"/></clipPath>',
         "</defs>", '<g clip-path="url(#card)">',
         f'<rect width="{w}" height="{h}" rx="{0 if kind == "social" else 18}" fill="{c["bg"]}"/>',
         f'<rect width="{w}" height="{h}" fill="url(#glow)"/>']
    e += swarm(w, h, int(w * 0.38), seed, accent, theme, palette)
    e.append(f'<rect width="{w}" height="{h}" fill="url(#fade)"/>')
    e.append("</g>")
    if kind == "banner":
        e.append(f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="18" fill="none" stroke="{c["line"]}"/>')
    # chip: dot + brand + department
    who = MAKER.upper()
    chip = (f"{who}  ·  {CREW_N} AI AGENTS" if area == "crew"
            else f"{who}  ·  AI AGENT  ·  CREW LEAD" if title == "Frontier Mode"
            else f"{who}  ·  AI AGENT  ·  {dept.upper()}")
    cw = int(len(chip) * 9.0 + 44)
    cy = pad - 4
    e.append(f'<rect x="{pad}" y="{cy}" width="{cw}" height="30" rx="15" fill="{c["panel"]}" stroke="{c["line"]}"/>')
    e.append(f'<circle cx="{pad + 17}" cy="{cy + 15}" r="4.5" fill="{accent}"/>')
    e.append(f'<text x="{pad + 31}" y="{cy + 20}" font-family={quoteattr(MONO)} font-size="12.5" letter-spacing="1.4" fill="{c["soft"]}">{escape(chip)}</text>')
    pill_y = h - pad - pill_h
    block = len(tl) * size * 1.04 + 14 + len(tag_lines) * tag * 1.35
    top = cy + 30 + max(0, (pill_y - (cy + 30) - block) / 2)
    y = top + size * 0.82
    for i, line in enumerate(tl):
        e.append(f'<text x="{pad - 3}" y="{y + i * size * 1.04:.0f}" font-family={quoteattr(FONT)} font-size="{size}" font-weight="700" letter-spacing="{-size * 0.03:.1f}" fill="{c["fg"]}">{escape(line)}</text>')
    y = top + len(tl) * size * 1.04 + 14 + tag * 0.9
    for i, line in enumerate(tag_lines):
        e.append(f'<text x="{pad}" y="{y + i * tag * 1.35:.0f}" font-family={quoteattr(FONT)} font-size="{tag}" fill="{c["soft"]}">{escape(line)}</text>')
    e.append(f'<rect x="{pad}.5" y="{pill_y}.5" width="{pill_w}" height="{pill_h}" rx="{pill_h // 2}" fill="{c["panel"]}" stroke="{c["line"]}"/>')
    e.append(f'<text x="{pad + mono * 1.2:.0f}" y="{pill_y + pill_h / 2 + mono * 0.36:.0f}" font-family={quoteattr(MONO)} font-size="{mono}" fill="{c["fg"]}"><tspan fill="{accent}">{prompt}</tspan>{escape(cmd)}</text>')
    e.append(f'<text x="{pad + pill_w + 22}" y="{pill_y + pill_h / 2 + 5:.0f}" font-family={quoteattr(FONT)} font-size="{14 if kind == "banner" else 17}" fill="{c["muted"]}">Free and open source · Apache-2.0</text>')
    e.append("</svg>")
    return "\n".join(e) + "\n"


def write_assets(repo: pathlib.Path, title: str, tagline: str, cmd: str, area: str, png: bool) -> bool:
    a = repo / "assets"
    a.mkdir(exist_ok=True)
    ok = True
    for stem, kind, theme, scale, size in (("banner-dark", "banner", "dark", 2, (2560, 800)),
                                         ("banner-light", "banner", "light", 2, (2560, 800)),
                                         ("social-preview", "social", "dark", 1, (1280, 640))):
        args = (kind, theme, title, tagline, cmd, area, repo.name)
        (a / f"{stem}.svg").write_text(banner(*args), encoding="utf-8")
        if png:
            ok &= bool(apply_seo.render_png(banner(*args, scale=scale), a / f"{stem}.png", *size))
    return ok


def badge(label: str, msg: str, color: str, logo: str = "", link: str = "") -> str:
    q = lambda s: quote(s.replace("-", "--").replace("_", "__"), safe="")
    url = (f"https://img.shields.io/badge/{q(label)}-{q(msg)}-{color}?style=flat-square" if msg
           else f"https://img.shields.io/badge/{q(label)}-{color}?style=flat-square")
    if logo:
        url += f"&logo={logo}&logoColor=white"
    img = f"![{label}: {msg}]({url})" if msg else f"![{label}]({url})"
    return f"[{img}]({link})" if link else img


def header(repo: pathlib.Path, readme: str, meta: dict) -> str:
    name, title, h1 = repo.name, meta["title"], meta["h1"]
    slug = f"{OWNER}/{name}"
    alt = f"{title}: {meta['tagline']}. A free, open-source AI agent by {MAKER}."
    row1 = [
        badge("license", "Apache-2.0", "3B82F6", link="LICENSE"),
        badge("version", meta["version"], "8B5CF6", link="CHANGELOG.md"),
        f"[![Checks](https://img.shields.io/github/actions/workflow/status/{slug}/check.yml?style=flat-square&label=checks)](https://github.com/{slug}/actions/workflows/check.yml)"
        if (repo / ".github/workflows/check.yml").is_file() else "",
        f"[![GitHub stars](https://img.shields.io/github/stars/{slug}?style=flat-square&logo=github&color=E8B25B)](https://github.com/{slug}/stargazers)",
        f"[![Last commit](https://img.shields.io/github/last-commit/{slug}?style=flat-square&color=10B981)](https://github.com/{slug}/commits/main)",
        badge("format", "Agent Skills", "F97316", link=meta["skill_link"]) if meta["skill_link"] else "",
    ]
    works = [badge(l, "", c, logo) for l, logo, c in meta["works"]]
    jump = []
    for heading, label in JUMP:
        if re.search(rf"^## {re.escape(heading)}\s*$", readme, re.M):
            anchor = re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")
            jump.append(f"[{label}](#{anchor})")
    if meta["is_member"]:
        jump.insert(len(jump) - 1 if jump and jump[-1].startswith("[Connect") else len(jump), f"[All crew members]({HUB})")
    out = ['<div align="center">', "", "<picture>",
           '  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.png">',
           f'  <img src="assets/banner-light.png" alt={quoteattr(alt)} width="100%">', "</picture>", "",
           f"# {h1}", "",
           " ".join(b for b in row1 if b), "", "**Works with**", "", " ".join(works), ""]
    if jump:
        out += [" · ".join(jump), ""]
    out += ["</div>", ""]
    return "\n".join(out)


def split_readme(text: str) -> tuple[str, str, str]:
    """Returns (old header, lead prose, rest from the first ## heading)."""
    m = re.search(r"^## ", text, re.M)
    head, rest = (text[:m.start()], text[m.start():]) if m else (text, "")
    h1 = re.search(r"^# (.+)$", head, re.M)
    lead = head[h1.end():] if h1 else head
    lead = re.sub(r"^\s*(\[!\[[^\n]*\n)", "", lead, flags=re.M)        # old badge line
    lead = re.sub(r"\n{3,}", "\n\n", lead).strip("\n")
    return (h1.group(1).strip() if h1 else ""), lead, rest


def repo_meta(repo: pathlib.Path, catalog: dict) -> dict | None:
    pj = repo / ".claude-plugin/plugin.json"
    if not pj.is_file():
        return None
    plugin = json.loads(pj.read_text())
    c = catalog.get(repo.name) or catalog.get(plugin.get("name", "")) or {}
    skills = sorted((repo / "skills").glob("*/SKILL.md")) if (repo / "skills").is_dir() else []
    return {
        "title": c.get("title") or plugin.get("name", repo.name).replace("-", " ").title(),
        "tagline": (c.get("tagline") or plugin.get("description", "")).rstrip("."),
        "version": plugin.get("version", "0.1.0"),
        "cmd": c.get("install_cmd") or f"npx skills add {OWNER}/{repo.name}",
        "area": c.get("area", ""),
        "skill_link": str(skills[0].relative_to(repo)) if skills else "",
        "is_member": c.get("type") != "operating-mode",
        "works": WORKS if c.get("type") != "operating-mode" else [("Claude Code", "claude", "D97757")],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", required=True)
    ap.add_argument("--only")
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    hub = pathlib.Path(__file__).resolve().parents[1]
    cat = json.loads((hub / "catalog/skills.json").read_text())
    cat = {s["name"]: s for s in (cat.get("skills", cat) if isinstance(cat, dict) else cat)}
    repos = []
    for root in a.root:
        for d in sorted(pathlib.Path(root).resolve().iterdir()):
            if d.is_dir() and (d / ".claude-plugin/plugin.json").is_file() and d.name in cat and (not a.only or d.name == a.only):
                repos.append(d)
    done = 0
    for repo in repos:
        meta = repo_meta(repo, cat)
        if meta is None:
            continue
        rd = repo / "README.md"
        text = rd.read_text(encoding="utf-8")
        if text.startswith('<div align="center">'):
            text = re.sub(r'\A<div align="center">.*?</div>\n', "", text, flags=re.S)
            h1, lead, rest = "", text.split("\n## ", 1)[0].strip("\n"), "## " + text.split("\n## ", 1)[1]
            h1 = re.search(r"^# (.+)$", rd.read_text(), re.M).group(1)
        else:
            h1, lead, rest = split_readme(text)
        meta["h1"] = h1 or meta["title"]
        new = header(repo, text, meta) + "\n" + lead + "\n\n" + rest
        if a.dry_run:
            print(new[:2500])
            continue
        ok = write_assets(repo, meta["title"], meta["tagline"], meta["cmd"], meta["area"], not a.no_png)
        rd.write_text(new, encoding="utf-8")
        done += 1
        print(f"{repo.name}: header + assets {'ok' if ok else 'PNG MISSING'}")
    print(f"repos: {done}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
