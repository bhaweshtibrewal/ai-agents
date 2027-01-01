#!/usr/bin/env python3
"""Crew face v3: a character per department, a prop per agent, the wordmark header, drawn badges, the terminal that
replays a captured run, the before/after picture and the social preview.

    python3 tools/crew_face.py props     # the face of every agent; exits 1 if two agents share one
    python3 tools/crew_face.py pin       # write each prop into catalog/skills.json, so a new agent never moves an old one

repo_face.py calls the drawing functions. Standard library only; PNGs through headless Chrome.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import threading
import sys
import tempfile
from xml.sax.saxutils import escape

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from face_spec import CODE_SCALE as MONO_SCALE, wrap  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
CATALOG = pathlib.Path(os.environ.get("CREW_CATALOG", HERE.parent / "catalog/skills.json"))
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" if sys.platform == "darwin" else shutil.which("google-chrome") or "google-chrome"
FONT_FILE = HERE / "fonts/Geist-Variable.woff2"

INK, CREAM = "#17141F", "#FFF6E5"
GOLD, STEEL, RED, SKY, MINT, NAVY, ORG = "#FFD23F", "#C9D3E0", "#EE5253", "#8FD3FF", "#7BE0B0", "#2A3042", "#FF9A2E"
SW = 5
CROP = 232  # the character is a bust: everything under this line is cut by the header edge
AREA = {"marketing": "#E8B25B", "engineering": "#6EA8FE", "design": "#F08BB4", "product": "#B39CFF", "sales": "#5EDB8F",
        "security": "#FF7D7D", "operations": "#4FD8C6", "finance": "#F6C744", "legal": "#A9B8CC",
        "customer-success": "#5CC8FA", "people": "#FFA066"}
AREA_TEXT_LIGHT = {"marketing": "#9A6A14", "engineering": "#1F5FC4", "design": "#B03A6B", "product": "#5B3FD1",
                   "sales": "#17803F", "security": "#B42323", "operations": "#0E8273", "finance": "#8F6A00",
                   "legal": "#475569", "customer-success": "#0B6E9E", "people": "#B4510F"}
SPECIES = {"marketing": "rooster", "engineering": "beaver", "design": "axolotl", "product": "owl", "sales": "hound",
           "security": "pufferfish", "operations": "camel", "finance": "squirrel", "legal": "ram",
           "customer-success": "koala", "people": "elephant"}
THEME = {"dark": {"fg": "#F3F1EC", "soft": "#9BA3AF", "page": "#0D1117", "chip": "#1C222B", "chipfg": "#C5CCD6"},
         "light": {"fg": "#15131C", "soft": "#59636E", "page": "#FFFFFF", "chip": "#ECEFF3", "chipfg": "#3A424D"}}


def mix(a: str, b: str, t: float) -> str:
    pa, pb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(pa, pb))


class Pal:
    def __init__(self, base: str):
        self.b, self.s, self.l = base, mix(base, INK, .30), mix(base, "#FFFFFF", .58)


def n(v) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def _st(stroke, sw):
    return f' stroke="{stroke}" stroke-width="{n(sw)}"' if stroke else ""


def P(d, fill, stroke=INK, sw=SW, extra=""):
    return f'<path d="{d}" fill="{fill}"{_st(stroke, sw)}{extra}/>'


def C(cx, cy, r, fill, stroke=INK, sw=SW):
    return f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}" fill="{fill}"{_st(stroke, sw)}/>'


def E(cx, cy, rx, ry, fill, stroke=INK, sw=SW, rot=0):
    tr = f' transform="rotate({n(rot)} {n(cx)} {n(cy)})"' if rot else ""
    return f'<ellipse cx="{n(cx)}" cy="{n(cy)}" rx="{n(rx)}" ry="{n(ry)}" fill="{fill}"{_st(stroke, sw)}{tr}/>'


def R(x, y, w, h, fill, rx=0, stroke=INK, sw=SW):
    return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{n(rx)}" fill="{fill}"{_st(stroke, sw)}/>'


def LN(d, col=INK, sw=4.5):
    return f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{n(sw)}"/>'


def LIMB(d, col, w=16):
    return LN(d, INK, w + 2 * SW) + LN(d, col, w)


def MIR(items) -> str:
    return '<g transform="translate(240,0) scale(-1,1)">' + "".join(items) + "</g>"


def eye(x, y, r, tilt, look=2.0):
    return (f'<g transform="translate({n(x)},{n(y)}) rotate({n(tilt)})">'
            f'<path d="M {n(-r)},0 A {n(r)},{n(r * 1.2)} 0 0 0 {n(r)},0 Z" fill="{CREAM}" stroke="{INK}" stroke-width="4"/>'
            f'<path d="M {n(-r * .6 + look)},0 A {n(r * .6)},{n(r * .84)} 0 0 0 {n(r * .6 + look)},0 Z" fill="{INK}"/>'
            f'<rect x="{n(look - r * .42)}" y="{n(r * .16)}" width="{n(r * .32)}" height="{n(r * .32)}" rx="1" fill="{CREAM}"/>'
            f'<path d="M {n(-r - 3)},0 H {n(r + 3)}" stroke="{INK}" stroke-width="6.5" fill="none"/></g>')


def eyes(xl, y, r, mood):
    return [eye(xl, y, r, mood), eye(240 - xl, y, r, -mood)]


def torso(c, w=44, top=166, bot=340, fill=None):
    cx = 120
    d = (f"M {cx - w + 4},{top} C {cx - w - 12},{top + 30} {cx - w - 8},{bot} {cx - w + 16},{bot} L {cx + w - 16},{bot} "
         f"C {cx + w + 8},{bot} {cx + w + 12},{top + 30} {cx + w - 4},{top} Z")
    return [P(d, fill or c.b)]


def scarf(c, y=170):
    """The crew neckerchief: the one thing every member wears."""
    return [P(f"M 85,{y} Q 120,{y + 14} 155,{y} L 125,{y + 38} Q 120,{y + 43} 115,{y + 38} Z", CREAM),
            LN(f"M 101,{y + 14} L 120,{y + 33} L 139,{y + 14}", c.s, 3), C(120, y + 9, 5.5, GOLD, sw=3.5)]


HOLD = "M 156,188 Q 180,200 192,181"
REST = "M 84,188 Q 60,198 62,216"
HAND = (193, 179)


def arms(c, col=None):
    col = col or c.b
    return [LIMB(REST, col), C(62, 218, 9.5, col), LIMB(HOLD, col)]


# ---------- the eleven characters. Each returns (back, front): the prop is drawn between them ----------

def rooster(c):
    back = [P("M 74,216 C 30,190 16,128 48,78 C 36,128 52,176 90,198 Z", c.s),
            P("M 66,226 C 16,216 -6,160 12,114 C 14,160 36,196 82,208 Z", c.b)]
    back += torso(c) + arms(c) + scarf(c)
    back.append(P("M 78,64 A 17,17 0 0 1 105,40 A 21,21 0 0 1 140,40 A 16,16 0 0 1 164,62 Z", RED))
    back.append(E(120, 112, 58, 57, c.b))
    back.append(E(120, 136, 32, 24, c.l, stroke=None))
    back += [E(109, 156, 9, 15, RED), E(131, 156, 9, 15, RED)]
    back.append(P("M 97,119 Q 120,104 143,119 L 120,153 Z", ORG))
    back.append(LN("M 105,123 Q 120,130 135,123", INK, 3.5))
    back += eyes(93, 98, 14, 12)
    return back, [C(*HAND, 10.5, c.b)]


def beaver(c):
    back = ['<g transform="rotate(-20 44 188)">' + E(44, 188, 25, 46, c.s)
            + LN("M 30,164 L 58,184 M 26,184 L 60,208 M 30,206 L 54,222 M 58,164 L 30,184 M 62,186 L 28,208", INK, 3) + "</g>"]
    ear = [C(62, 72, 14, c.b), C(62, 72, 6, c.s, stroke=None)]
    back += ear + [MIR(ear)] + torso(c) + arms(c) + scarf(c)
    back.append(P("M 52,110 C 52,66 84,56 120,56 C 156,56 188,66 188,110 C 188,150 158,168 120,168 C 82,168 52,150 52,110 Z", c.b))
    back.append(E(120, 134, 35, 24, c.l))
    back.append(P("M 106,148 H 134 V 168 Q 134,175 127,175 H 113 Q 106,175 106,168 Z", ORG, sw=4))
    back.append(LN("M 120,150 V 174", INK, 3))
    back.append(P("M 104,119 Q 120,110 136,119 Q 134,137 120,139 Q 106,137 104,119 Z", INK, stroke=None))
    dots = [C(95, 132, 2, INK, stroke=None), C(99, 141, 2, INK, stroke=None), C(91, 141, 2, INK, stroke=None)]
    back += dots + [MIR(dots)]
    back += eyes(87, 97, 13, 3)
    return back, [C(*HAND, 10.5, c.b)]


def axolotl(c):
    gills = []
    for a in (38, 0, -38):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        cx, cy = 56 - 26 * ca, 102 - 26 * sa
        gills += [E(cx, cy, 28, 9.5, c.s, rot=a), E(cx - 3 * ca, cy - 3 * sa, 15, 3, c.l, stroke=None, rot=a)]
    back = gills + [MIR(gills)] + torso(c, w=40) + arms(c) + scarf(c)
    back.append(E(120, 110, 75, 50, c.b))
    back += [E(74, 126, 11, 6, c.s, stroke=None), E(166, 126, 11, 6, c.s, stroke=None)]
    back.append(LN("M 97,124 Q 120,146 143,124", INK, 5))
    back += eyes(82, 100, 10.5, -8)
    back += [C(110, 84, 2.2, c.s, stroke=None), C(120, 80, 2.2, c.s, stroke=None), C(130, 84, 2.2, c.s, stroke=None)]
    return back, [C(*HAND, 10.5, c.b)]


def owl(c):
    back = torso(c, w=52) + arms(c) + scarf(c)
    back.append(E(120, 112, 66, 57, c.b))
    back += [C(92, 114, 28, c.l, stroke=None), C(148, 114, 28, c.l, stroke=None)]
    back.append(P("M 109,124 H 131 L 120,146 Z", "#FFB020"))
    back += eyes(92, 108, 17, 6)
    brow = [P("M 122,92 C 98,66 70,58 42,28 C 46,64 60,88 96,98 Z", c.s)]
    back += brow + [MIR(brow)]
    back += [C(112, 70, 2.4, c.l, stroke=None), C(128, 70, 2.4, c.l, stroke=None), C(120, 62, 2.4, c.l, stroke=None)]
    return back, [C(*HAND, 10.5, c.b)]


def hound(c):
    back = torso(c) + arms(c) + scarf(c)
    back.append(E(120, 106, 56, 56, c.b))
    back.append(E(120, 136, 31, 27, c.l))
    ear = [P("M 76,60 C 36,56 20,126 38,166 C 50,184 74,170 73,130 C 72,104 80,84 86,68 Z", c.s)]
    back += ear + [MIR(ear)]
    back.append(E(120, 124, 15, 10.5, INK, stroke=None))
    back.append(LN("M 120,134 V 145 M 106,144 Q 113,153 120,145 Q 127,153 134,144", INK, 4))
    back.append(P("M 86,78 q 10,-9 22,-4", "none", sw=4.5))
    back += eyes(98, 96, 12, -10)
    return back, [C(*HAND, 10.5, c.b)]


def pufferfish(c):
    cx, cy, back = 120, 128, []
    for i in range(18):
        a = math.radians(i * 20 + 10)
        tip = (cx + 98 * math.cos(a), cy + 98 * math.sin(a))
        b1 = (cx + 68 * math.cos(a - .17), cy + 68 * math.sin(a - .17))
        b2 = (cx + 68 * math.cos(a + .17), cy + 68 * math.sin(a + .17))
        back.append(P(f"M {n(b1[0])},{n(b1[1])} L {n(tip[0])},{n(tip[1])} L {n(b2[0])},{n(b2[1])} Z", c.s))
    back.append(C(cx, cy, 74, c.b))
    back.append(P("M 58,142 Q 120,180 182,142 Q 176,196 120,199 Q 64,196 58,142 Z", c.l, stroke=None))
    fin = [P("M 52,140 C 24,124 12,148 18,170 C 32,166 46,160 56,156 Z", c.l)]
    back += fin
    back += [E(120, 150, 12, 8.5, CREAM, sw=4), E(120, 150, 5, 3, INK, stroke=None)]
    back += eyes(90, 110, 16, 13)
    return back, [MIR(fin)]


def camel(c, outfit=None):
    police = outfit == "police"
    back = [P("M 34,340 C 30,182 58,160 82,178 C 94,188 94,214 94,340 Z", c.s)]
    if police:
        back += torso(c, top=176, fill=UNIFORM) + [LIMB(REST, UNIFORM), C(62, 218, 9.5, c.b), LIMB(HOLD, UNIFORM)]
    else:
        back += torso(c, top=176) + arms(c)
    back.append(P("M 99,116 C 98,144 95,166 90,184 L 150,184 C 145,166 142,144 141,116 Z", c.b))
    back += police_shirt() if police else scarf(c, 176)
    ear = [E(72, 42, 17, 9, c.b, rot=-28), E(73, 42, 8, 3.5, c.s, stroke=None, rot=-28)]
    back += ear + [MIR(ear)]
    back.append(P("M 84,50 C 84,22 156,22 156,50 C 156,76 166,92 166,112 C 166,138 146,150 120,150 C 94,150 74,138 74,112 C 74,92 84,76 84,50 Z", c.b))
    back += police_cap() if police else [P("M 103,30 Q 98,8 111,16 Q 115,2 124,13 Q 135,4 135,20 Q 144,20 138,32 Z", c.s)]
    back.append(E(120, 122, 37, 25, c.l))
    back.append(LN("M 120,118 V 132 M 103,136 Q 112,143 120,132 Q 128,143 137,136", INK, 4))
    back.append(LN("M 105,106 l 7,5 M 135,106 l -7,5", INK, 4))
    lash = [LN("M 84,64 l -8,-4 M 87,59 l -5,-7", INK, 3.5)]
    back += lash + [MIR(lash)]
    back += eyes(99, 66, 11.5, -5)
    return back, [C(*HAND, 10.5, c.b)]


# ---------- outfits: an optional layer for one agent, pinned in the catalogue as "outfit" (default none) ----------

UNIFORM = "#3558A0"  # a mid navy: dark enough to read as a uniform, light enough to keep its edge on the dark header


def police_cap():
    """A peaked police cap over the camel's head: navy crown, dark band, gold cord, black visor, a small gold star. No emblem, no text."""
    band = mix(UNIFORM, INK, .5)
    return [P("M 80,41 C 58,36 62,9 120,7 C 178,9 182,36 160,41 Z", UNIFORM),
            LN("M 86,24 Q 120,13 154,24", mix(UNIFORM, "#FFFFFF", .3), 4),
            R(84, 35, 72, 15, band, 3, sw=4.5),
            LN("M 91,42 H 149", GOLD, 3.5), C(90, 42, 3, GOLD, sw=2.5), C(150, 42, 3, GOLD, sw=2.5),
            P("M 83,49 Q 120,44 157,49 Q 152,62 120,61 Q 88,62 83,49 Z", INK, sw=4.5),
            LN("M 96,53 Q 120,50 144,53", "#6B7A99", 2.5),
            P(_star(), GOLD, sw=9, extra=' transform="translate(120,25) scale(.4)"')]


def police_shirt():
    """The uniform shirt's front: epaulettes, a collar, a dark tie with a gold pin, two buttoned chest pockets and a small gold star on the left chest."""
    dark, tie = mix(UNIFORM, INK, .35), mix(UNIFORM, INK, .62)
    epaulette = ['<g transform="rotate(-24 86 183)">' + R(72, 178, 28, 10, dark, 3, sw=4) + "</g>", C(96, 180, 2.8, GOLD, sw=2.5)]
    pocket = [R(84, 203, 24, 22, UNIFORM, 2, sw=4), P("M 83,201 H 109 V 208 L 96,213 L 83,208 Z", dark, sw=4), C(96, 209, 2.6, GOLD, sw=2.2)]
    collar = [P("M 93,175 L 120,194 L 106,207 L 88,186 Z", UNIFORM, sw=4.5)]
    return (epaulette + [MIR(epaulette)] + pocket + [MIR(pocket)]
            + [P("M 114,197 H 126 L 130,224 L 120,234 L 110,224 Z", tie, sw=4), R(112, 213, 16, 4, GOLD, 1, sw=2.5)]
            + collar + [MIR(collar)] + [P("M 113,190 H 127 L 124,200 H 116 Z", tie, sw=4)]
            + [P(_star(), GOLD, sw=9, extra=' transform="translate(146,193) scale(.3)"')])


OUTFITS = {"police": {"camel"}}


def squirrel(c):
    lobes = [(52, 228, 20), (32, 204, 22), (18, 170, 22), (16, 134, 22), (28, 100, 22), (54, 80, 22), (82, 90, 18)]
    back = [C(x, y, r, c.b) for x, y, r in lobes]
    back.append(P("M 52,228 L 32,204 L 18,170 L 16,134 L 28,100 L 54,80 L 82,90 L 90,120 L 80,160 L 84,200 L 90,246 Z", c.b, stroke=None))
    back.append(LN("M 44,206 C 26,176 28,132 52,106", c.l, 10))
    ear = [P("M 82,76 C 70,58 74,42 88,38 C 102,42 110,54 110,66 Z", c.b), P("M 88,64 C 83,55 85,49 91,47 C 97,50 100,56 100,62 Z", c.s, stroke=None)]
    back += ear + [MIR(ear)] + torso(c, w=40) + arms(c) + scarf(c)
    back += [E(72, 132, 21, 17, c.b), E(168, 132, 21, 17, c.b)]
    back.append(P("M 62,116 C 60,78 88,62 120,62 C 152,62 180,78 178,116 C 178,150 152,166 120,166 C 88,166 62,150 62,116 Z", c.b))
    back.append(E(120, 134, 22, 15, c.l, stroke=None))
    back.append(P("M 114,141 H 126 V 152 H 114 Z", CREAM, sw=3.5))
    back.append(P("M 111,124 H 129 L 120,135 Z", INK, stroke=None))
    back += eyes(96, 104, 12, 3)
    return back, [C(*HAND, 10.5, c.b)]


def ram(c):
    bone = "#EFE6D2"
    back = torso(c, w=46, fill=c.l)
    back.append(LN("M 84,214 q 9,9 18,0 q 9,9 18,0 q 9,9 18,0 q 9,9 18,0", c.b, 4))
    back += arms(c, c.l) + scarf(c)
    back.append(P("M 76,98 C 76,60 164,60 164,98 C 164,144 146,178 120,178 C 94,178 76,144 76,98 Z", c.b))
    back.append(P("M 74,88 A 14,14 0 0 1 86,64 A 16,16 0 0 1 110,52 A 17,17 0 0 1 132,52 A 16,16 0 0 1 154,64 A 14,14 0 0 1 166,88 "
                  "A 10,10 0 0 1 148,94 A 10,10 0 0 1 130,96 A 10,10 0 0 1 110,96 A 10,10 0 0 1 92,94 A 10,10 0 0 1 74,88 Z", c.l))
    horn = [C(54, 110, 35, bone), LN("M 78,110 A 24,24 0 1 0 54,134 A 13,13 0 1 0 45,106", INK, 4.5)]
    back += horn + [MIR(horn)]
    back.append(E(120, 154, 22, 18, c.l))
    back.append(LN("M 111,146 L 120,154 L 129,146 M 120,154 V 164", INK, 4.5))
    back += eyes(101, 118, 11, 0)
    return back, [C(*HAND, 10.5, c.l)]


def koala(c):
    ear = [C(56, 78, 31, c.b), C(56, 78, 17, c.l, stroke=None)]
    back = ear + [MIR(ear)] + torso(c, w=46)
    back += [LIMB("M 84,188 Q 54,182 48,154", c.b), C(48, 152, 9.5, c.b), LIMB(HOLD, c.b)] + scarf(c)
    back.append(E(120, 114, 64, 54, c.b))
    back.append(E(120, 124, 14.5, 21, INK, stroke=None))
    back.append(R(113, 109, 5.5, 5.5, CREAM, 1, stroke=None))
    back.append(LN("M 109,152 Q 120,160 131,152", INK, 4))
    back += eyes(88, 106, 11, -8)
    return back, [C(*HAND, 10.5, c.b)]


def elephant(c):
    ear = [P("M 78,68 C 20,36 -2,104 16,152 C 30,182 70,168 78,134 Z", c.b),
           P("M 68,86 C 34,72 20,112 30,142 C 40,158 62,150 68,128 Z", c.l, stroke=None)]
    back = ear + [MIR(ear)] + torso(c, w=48)
    back += [LIMB(REST, c.b), C(62, 218, 9.5, c.b), MIR([LIMB(REST, c.b), C(62, 218, 9.5, c.b)])] + scarf(c)
    back.append(E(120, 104, 55, 54, c.b))
    tusk = [P("M 99,136 q -7,19 9,23 q -3,-11 0,-23 Z", CREAM, sw=4)]
    back += tusk + [MIR(tusk)]
    back += eyes(96, 94, 12, -6)
    trunk = "M 120,118 C 120,160 122,202 150,202 C 174,202 190,192 192,174"
    front = [LIMB(trunk, c.b, 20), LN("M 110,146 H 130 M 111,162 H 131 M 116,180 L 134,176", c.s, 3)]
    return back, front


CHAR = {"rooster": rooster, "beaver": beaver, "axolotl": axolotl, "owl": owl, "hound": hound, "pufferfish": pufferfish,
        "camel": camel, "squirrel": squirrel, "ram": ram, "koala": koala, "elephant": elephant}


# ---------- props: drawn in a 64 box around 0,0, held at the bottom ----------

def _poly(pts):
    return "M " + " L ".join(f"{n(x)},{n(y)}" for x, y in pts) + " Z"


def _gear():
    pts = []
    for k in range(8):
        for r, da in ((19, -15), (27, -8), (27, 8), (19, 15)):
            t = math.radians(k * 45 + da)
            pts.append((r * math.cos(t), r * math.sin(t)))
    return _poly(pts)


def _badge_star(k=7, ro=26.0, ri=15.0):
    """A law-enforcement style star badge: k points, no agency's emblem, no letters."""
    return _poly([((ro if i % 2 == 0 else ri) * math.sin(math.pi * i / k), -(ro if i % 2 == 0 else ri) * math.cos(math.pi * i / k)) for i in range(2 * k)])


def _star():
    return _poly([((27 if i % 2 == 0 else 12) * math.sin(math.radians(i * 36)), -(27 if i % 2 == 0 else 12) * math.cos(math.radians(i * 36))) for i in range(10)])


PROPS = {
    "pen": lambda: [R(-8, -22, 16, 34, GOLD), P("M -8,12 H 8 L 0,30 Z", CREAM), P("M -3,23 H 3 L 0,30 Z", INK, stroke=None), R(-8, -30, 16, 9, RED, 3)],
    "megaphone": lambda: [P("M -24,-8 L 12,-26 Q 22,-4 12,18 L -24,4 Z", CREAM), R(-30, -9, 8, 14, RED, 2), P("M -14,6 l 5,20 h 9 l -4,-17 Z", GOLD), LN("M 22,-14 q 8,10 0,20", INK, 4)],
    "magnifier": lambda: [LIMB("M 10,8 L 20,26", GOLD, 6), C(-2, -8, 19, SKY), LN("M -12,-12 q 4,-8 12,-8", CREAM, 4)],
    "shield": lambda: [P("M 0,-29 L 25,-20 V 2 C 25,18 10,26 0,31 C -10,26 -25,18 -25,2 V -20 Z", CREAM), LN("M -11,0 l 8,9 l 14,-17", INK, 5.5)],
    "wrench": lambda: [P("M -15,-28 V -12 A 15,15 0 0 0 -6,2 V 26 Q -6,30 -2,30 H 2 Q 6,30 6,26 V 2 A 15,15 0 0 0 15,-12 V -28 H 7 V -14 A 7,7 0 0 1 -7,-14 V -28 Z", STEEL)],
    "chart": lambda: [R(-27, -24, 54, 48, CREAM, 6), R(-17, 2, 9, 14, MINT, 1, sw=3.5), R(-4.5, -7, 9, 23, GOLD, 1, sw=3.5), R(8, -15, 9, 31, RED, 1, sw=3.5)],
    "coin": lambda: [C(0, 0, 25, GOLD), C(0, 0, 16, "none", sw=3.5), P("M 0,-9 L 7,0 L 0,9 L -7,0 Z", CREAM, sw=3.5)],
    "scales": lambda: [LN("M -24,-16 H 24 M 0,-28 V 26 M -13,28 H 13", INK, 5.5), LN("M -24,-16 L -33,4 M -24,-16 L -15,4 M 24,-16 L 15,4 M 24,-16 L 33,4", INK, 3),
                       P("M -35,4 A 11,11 0 0 0 -13,4 Z", GOLD, sw=4), P("M 13,4 A 11,11 0 0 0 35,4 Z", GOLD, sw=4)],
    "key": lambda: [R(-4.5, -6, 9, 36, GOLD, 2), R(4, 14, 11, 6, GOLD, 1, sw=4), R(4, 23, 8, 6, GOLD, 1, sw=4), C(0, -16, 13, GOLD), C(0, -17, 4.5, INK, stroke=None)],
    "padlock": lambda: [LN("M -12,-6 V -15 A 12,12 0 0 1 12,-15 V -6", INK, 13), LN("M -12,-6 V -15 A 12,12 0 0 1 12,-15 V -6", STEEL, 4),
                        R(-21, -6, 42, 34, GOLD, 6), C(0, 8, 4.5, INK, stroke=None), R(-2, 9, 4, 10, INK, 1, stroke=None)],
    "compass": lambda: [C(0, 0, 27, CREAM), '<g transform="rotate(32)">' + P("M 0,-19 L 7,0 H -7 Z", RED, sw=3.5) + P("M -7,0 H 7 L 0,19 Z", STEEL, sw=3.5) + "</g>", C(0, 0, 2.5, INK, stroke=None)],
    "flag": lambda: [P("M -12,-27 H 26 L 15,-14 L 26,-1 H -12 Z", RED), R(-17, -31, 6, 62, STEEL, 3, sw=4)],
    "envelope": lambda: [R(-29, -19, 58, 38, CREAM, 4), LN("M -27,-16 L 0,5 L 27,-16", INK, 4.5), C(0, 6, 5.5, RED, sw=3.5)],
    "bubble": lambda: [P("M -26,-23 H 26 Q 31,-23 31,-18 V 6 Q 31,11 26,11 H -2 L -15,25 V 11 H -26 Q -31,11 -31,6 V -18 Q -31,-23 -26,-23 Z", CREAM),
                       C(-13, -6, 3.5, INK, stroke=None), C(0, -6, 3.5, INK, stroke=None), C(13, -6, 3.5, INK, stroke=None)],
    "cursor": lambda: [P("M -15,-29 L 21,5 L 5,8 L 15,27 L 5,32 L -5,12 L -16,22 Z", CREAM)],
    "code": lambda: [R(-29, -22, 58, 44, NAVY, 7), LN("M -9,-9 L -18,0 L -9,9 M 9,-9 L 18,0 L 9,9 M 4,-12 L -4,12", CREAM, 4.5)],
    "database": lambda: [P("M -22,-17 V 17 A 22,8 0 0 0 22,17 V -17 Z", STEEL), LN("M -22,-5 A 22,8 0 0 0 22,-5 M -22,6 A 22,8 0 0 0 22,6", INK, 3.5), E(0, -17, 22, 8, CREAM)],
    "cloud": lambda: [P("M -20,16 A 13,13 0 0 1 -19,-9 A 17,17 0 0 1 12,-13 A 14,14 0 0 1 21,16 Z", CREAM)],
    "gear": lambda: [P(_gear(), STEEL), C(0, 0, 8.5, INK, stroke=None)],
    "book": lambda: [R(-24, -27, 48, 54, RED, 5), R(-24, 15, 48, 12, CREAM, 3), LN("M -13,-27 V 15", INK, 4), R(-2, -15, 16, 9, CREAM, 2, sw=3.5)],
    "clipboard": lambda: [R(-23, -24, 46, 54, STEEL, 6), R(-16, -15, 32, 39, CREAM, 2, sw=3.5), R(-9, -31, 18, 11, GOLD, 3, sw=4),
                          LN("M -10,-3 l 4,4 l 7,-8 M -10,12 l 4,4 l 7,-8", INK, 3.5)],
    "target": lambda: [C(0, 0, 27, CREAM), C(0, 0, 17.5, RED, sw=4), C(0, 0, 8, CREAM, sw=4)],
    "calendar": lambda: [R(-25, -21, 50, 48, CREAM, 6), P("M -25,-8 V -15 Q -25,-21 -19,-21 H 19 Q 25,-21 25,-15 V -8 Z", RED),
                         LN("M -12,-27 V -17 M 12,-27 V -17", INK, 5), R(-14, 2, 9, 8, INK, 1, stroke=None), R(-2, 2, 9, 8, GOLD, 1, sw=3), R(-14, 14, 9, 8, GOLD, 1, sw=3)],
    "ruler": lambda: ['<g transform="rotate(18)">' + R(-9, -31, 18, 62, GOLD, 3) + LN("M -9,-20 H -1 M -9,-10 H 2 M -9,0 H -1 M -9,10 H 2 M -9,20 H -1", INK, 3.5) + "</g>"],
    "palette": lambda: [P("M 0,-25 C 22,-25 31,-8 29,6 C 27,18 13,16 9,10 C 5,4 -4,10 0,18 C 4,27 -10,29 -20,19 C -35,4 -23,-25 0,-25 Z", CREAM),
                        C(-12, -8, 5, RED, sw=3), C(2, -14, 5, SKY, sw=3), C(15, -6, 5, GOLD, sw=3), C(-14, 8, 5, MINT, sw=3)],
    "eye": lambda: [P("M -31,0 Q 0,-27 31,0 Q 0,27 -31,0 Z", CREAM), C(0, 0, 11, SKY, sw=4), C(0, 0, 4.5, INK, stroke=None)],
    "nodes": lambda: [LN("M 0,-16 L -18,14 L 17,16 Z", INK, 4), C(0, -16, 10.5, CREAM), C(-18, 14, 8.5, GOLD), C(17, 16, 8.5, MINT)],
    "funnel": lambda: [P("M -27,-23 H 27 L 6,4 V 27 L -6,21 V 4 Z", GOLD)],
    "phone": lambda: [R(-15, -29, 30, 58, CREAM, 7), R(-9.5, -21, 19, 34, SKY, 2, sw=3.5), C(0, 21, 2.5, INK, stroke=None)],
    "document": lambda: [P("M -21,-29 H 8 L 22,-15 V 29 H -21 Z", CREAM), LN("M 8,-29 V -15 H 22", INK, 4), LN("M -12,-4 H 13 M -12,6 H 13 M -12,16 H 4", INK, 4)],
    "stamp": lambda: [R(-5.5, -12, 11, 18, RED, 2), C(0, -19, 10.5, RED), R(-21, 4, 42, 13, STEEL, 3), LN("M -19,26 H 19", INK, 4.5)],
    "bolt": lambda: [P("M 6,-31 L -19,4 H -2 L -8,31 L 19,-6 H 2 Z", GOLD)],
    "clock": lambda: [C(0, 0, 27, CREAM), LN("M 0,-15 V 0 L 11,8", INK, 5)],
    "pin": lambda: [P("M 0,31 C -23,2 -23,-29 0,-29 C 23,-29 23,2 0,31 Z", RED), C(0, -9, 8.5, CREAM, sw=4)],
    "puzzle": lambda: [P("M -23,-12 H -8 A 8.5,8.5 0 1 1 8,-12 H 23 V 2 A 8.5,8.5 0 1 1 23,18 V 29 H -23 Z", MINT)],
    "play": lambda: [R(-29, -20, 58, 40, RED, 9), P("M -8,-11 L 13,0 L -8,11 Z", CREAM, sw=3.5)],
    "image": lambda: [R(-27, -22, 54, 44, CREAM, 5), P("M -21,16 L -7,-3 L 3,8 L 9,2 L 21,16 Z", MINT, sw=3.5), C(11, -10, 5, GOLD, sw=3)],
    "grid": lambda: [R(-27, -22, 54, 44, CREAM, 5), P("M -27,-8 V -17 Q -27,-22 -22,-22 H 22 Q 27,-22 27,-17 V -8 Z", MINT), LN("M -27,6 H 27 M -9,-22 V 22 M 9,-22 V 22", INK, 3.5)],
    "globe": lambda: [C(0, 0, 27, SKY), E(0, 0, 11.5, 27, "none", sw=3.5), LN("M -27,0 H 27 M -23,-13 H 23 M -23,13 H 23", INK, 3.5)],
    "heart": lambda: [P("M 0,27 C -36,2 -24,-30 0,-11 C 24,-30 36,2 0,27 Z", RED)],
    "star": lambda: [P(_star(), GOLD)],
    "trophy": lambda: [LN("M -16,-20 H -25 Q -25,-4 -12,-2 M 16,-20 H 25 Q 25,-4 12,-2", INK, 4.5), P("M -16,-27 H 16 V -8 C 16,6 6,10 0,10 C -6,10 -16,6 -16,-8 Z", GOLD),
                       R(-4, 10, 8, 10, GOLD, 0, sw=4), R(-14, 20, 28, 9, STEEL, 2)],
    "ticket": lambda: [P("M -29,-16 H 29 V -6 A 6,6 0 0 0 29,6 V 16 H -29 V 6 A 6,6 0 0 0 -29,-6 Z", GOLD), LN("M 9,-12 V -6 M 9,-2 V 4 M 9,8 V 13", INK, 3.5), P(_star(), CREAM, sw=3, extra=' transform="translate(-10,0) scale(.36)"')],
    "mic": lambda: [LN("M -18,-6 A 18,18 0 0 0 18,-6 M 0,13 V 26 M -11,28 H 11", INK, 5), R(-10, -30, 20, 36, STEEL, 10), LN("M -4,-20 H 4 M -4,-12 H 4", INK, 3)],
    "camera": lambda: [R(-11, -23, 22, 12, STEEL, 3), R(-29, -15, 58, 38, STEEL, 7), C(0, 4, 12, SKY), C(19, -6, 2.5, RED, stroke=None)],
    "link": lambda: ['<g transform="rotate(-38)">' + LN("M -22,-10 H -6 A 10,10 0 0 1 -6,10 H -22 A 10,10 0 0 1 -22,-10 Z", INK, 13)
                     + LN("M -22,-10 H -6 A 10,10 0 0 1 -6,10 H -22 A 10,10 0 0 1 -22,-10 Z", GOLD, 4.5)
                     + LN("M 6,-10 H 22 A 10,10 0 0 1 22,10 H 6 A 10,10 0 0 1 6,-10 Z", INK, 13) + LN("M 6,-10 H 22 A 10,10 0 0 1 22,10 H 6 A 10,10 0 0 1 6,-10 Z", STEEL, 4.5) + "</g>"],
    "tag": lambda: ['<g transform="rotate(-20)">' + P("M -28,0 L -10,-20 H 26 V 20 H -10 Z", GOLD) + C(-10, 0, 4.5, INK, stroke=None) + LN("M 4,-8 H 16 M 4,2 H 16", INK, 3.5) + "</g>"],
    "receipt": lambda: [P("M -19,-29 H 19 V 23 L 12.7,30 L 6.3,23 L 0,30 L -6.3,23 L -12.7,30 L -19,23 Z", CREAM), LN("M -10,-17 H 10 M -10,-7 H 10 M -10,3 H 2", INK, 3.5), R(4, 8, 8, 7, MINT, 1, sw=3)],
    "lifebuoy": lambda: [C(0, 0, 27, CREAM), LN("M -27,0 H -11 M 11,0 H 27 M 0,-27 V -11 M 0,11 V 27", RED, 11), C(0, 0, 27, "none"), C(0, 0, 10.5, NAVY)],
    "cap": lambda: [P("M -17,-2 V 13 Q 0,24 17,13 V -2 Z", STEEL), P("M -32,-9 L 0,-24 L 32,-9 L 0,6 Z", STEEL), LN("M 22,-5 V 12", GOLD, 4), C(22, 15, 4, GOLD, sw=3)],
    "badge": lambda: [R(-19, -22, 38, 50, CREAM, 6), R(-7, -30, 14, 11, STEEL, 3, sw=4), C(0, -6, 7.5, SKY, sw=3.5), LN("M -10,10 H 10 M -7,19 H 7", INK, 3.5)],
    "seedling": lambda: [LN("M 0,30 V -2", INK, 12), LN("M 0,30 V -2", MINT, 4), P("M -1,-2 C -25,-4 -29,-27 -6,-27 C 3,-21 4,-10 -1,-2 Z", MINT), P("M 1,4 C 22,6 30,-12 12,-18 C 3,-14 0,-4 1,4 Z", MINT)],
    "hourglass": lambda: [P("M -16,-25 H 16 L 3,0 L 16,25 H -16 L -3,0 Z", CREAM), P("M -8,21 H 8 L 0,9 Z", GOLD, stroke=None), P("M -9,-17 H 9 L 0,-3 Z", GOLD, stroke=None), LN("M -21,-27 H 21 M -21,27 H 21", INK, 6)],
    "gauge": lambda: [P("M -29,14 A 29,29 0 0 1 29,14 Z", CREAM), LN("M -19,2 L -15,5 M 0,-12 V -7 M 19,2 L 15,5", INK, 3.5), LN("M 0,12 L 13,-6", RED, 5), C(0, 12, 4.5, INK, stroke=None)],
    "coins": lambda: [E(0, 16, 23, 9, GOLD), E(0, 4, 23, 9, GOLD), E(0, -8, 23, 9, GOLD), LN("M -8,-8 H 8", INK, 3)],
    "bell": lambda: [C(0, 24, 5.5, GOLD, sw=4), P("M -22,18 C -14,10 -17,-4 -13,-14 C -9,-26 9,-26 13,-14 C 17,-4 14,10 22,18 Z", GOLD), LN("M 0,-23 V -29", INK, 5)],
    "terminal": lambda: [R(-29, -22, 58, 44, NAVY, 7), LN("M -17,-8 L -8,0 L -17,8 M -1,9 H 14", CREAM, 4.5)],
    "plug": lambda: [LN("M -8,-30 V -18 M 8,-30 V -18", INK, 6), P("M -17,-18 H 17 V -4 C 17,8 8,12 4,13 V 30 H -4 V 13 C -8,12 -17,8 -17,-4 Z", STEEL)],
    "layers": lambda: [P("M 0,2 L 29,14 L 0,27 L -29,14 Z", MINT), P("M 0,-10 L 29,2 L 0,15 L -29,2 Z", GOLD), P("M 0,-25 L 29,-12 L 0,1 L -29,-12 Z", CREAM)],
    "box": lambda: [P("M -25,-13 L 0,-25 L 25,-13 V 15 L 0,28 L -25,15 Z", GOLD), LN("M -25,-13 L 0,-1 L 25,-13 M 0,-1 V 28", INK, 4), LN("M -12,-19 L 13,-7", CREAM, 5)],
    "police-badge": lambda: [P(_badge_star(), GOLD)] + [C(26 * math.sin(2 * math.pi * i / 7), -26 * math.cos(2 * math.pi * i / 7), 4, GOLD, sw=3.5) for i in range(7)]
                            + [C(0, 0, 10, CREAM, sw=4), C(0, 0, 4, GOLD, sw=3)],
    "bulb": lambda: [P("M -9,12 C -9,4 -21,0 -21,-12 A 21,21 0 0 1 21,-12 C 21,0 9,4 9,12 Z", GOLD), R(-9, 12, 18, 13, STEEL, 3), LN("M -5,-2 L 0,-10 L 5,-2", INK, 3.5)],
}

RULES = [
    ("frontier", "flag compass"), ("ux-writer", "pen"), ("copy-editor", "pen clipboard"), ("fact-checker", "magnifier target"),
    ("writer", "document pen book"), ("editor", "play clipboard"), ("video", "play camera"), ("image", "image camera palette"),
    ("presentation", "chart image"), ("brand-entity", "badge link"), ("brand", "star palette tag"),
    ("designer|design", "palette ruler image layers"), ("seo|search", "magnifier globe link"), ("visibility", "eye magnifier"),
    ("secrets", "key padlock"), ("attack", "target eye"), ("security|hardening", "shield padlock key eye"),
    ("compliance", "clipboard stamp"), ("contracts", "document stamp"), ("legal", "scales stamp"), ("database", "database"),
    ("pricing", "tag coin"), ("spreadsheet", "grid"), ("token|usage|metering", "gauge coins hourglass"),
    ("investor", "chart trophy"), ("finance|financial|cost|revenue", "coin coins receipt chart"),
    ("data|analyst|research|measurement", "chart magnifier grid gauge"), ("reliability", "gauge bell clock"),
    ("integrations|partnerships", "puzzle plug link"), ("localization", "globe"), ("migration", "box pin"),
    ("knowledge|librarian", "book layers"), ("context", "layers nodes book"), ("cloud", "cloud"),
    ("runtime|platform|machine", "gear terminal wrench"), ("backend", "terminal database gear"),
    ("frontend|ui-|website|homepage|embeddable|app-", "cursor code layers image"),
    ("code-reviewer", "code magnifier"), ("qa|reviewer|checker", "clipboard target magnifier"), ("engineer", "wrench code gear terminal plug"),
    ("launch", "flag calendar bolt box"), ("event", "ticket calendar mic"), ("social", "heart bubble camera"), ("community", "bubble heart"),
    ("communications|messaging|lifecycle", "envelope bubble megaphone"), ("developer-relations", "mic code"),
    ("open-source", "seedling heart"), ("marketing|demand|paid|growth", "megaphone target funnel bolt"),
    ("sales-development|outbound", "phone envelope"), ("sales|account", "target phone funnel trophy"),
    ("support", "lifebuoy bubble"), ("success", "heart lifebuoy star"), ("talent", "badge seedling"), ("people", "heart badge"),
    ("training|onboarding|coach|enablement", "cap book bulb"), ("strategist|positioning|planner|go-to-market", "compass pin target nodes bulb"),
    ("dispatcher|fleet", "nodes bell"), ("operations|coordinator|program|assistant|staff|steward", "calendar clipboard clock nodes"),
    ("chief|head|lead|vp", "trophy star flag compass bulb"),
]


def maker() -> str:
    return json.loads(CATALOG.read_text(encoding="utf-8"))["maker"]["name"]


def catalogue() -> list[dict]:
    return json.loads(CATALOG.read_text())["skills"]


def crew_n(skills: list[dict] | None = None) -> int:
    """How many agents the crew has: the live ones. The one source of the number, it is never typed."""
    return sum(s.get("status", "live") == "live" for s in (catalogue() if skills is None else skills))


def assign_props(skills: list[dict]) -> dict[str, str]:
    """One prop per agent, never repeated inside a department, so department character + prop is unique."""
    out, used = {}, {}
    for s in skills:  # a prop written in the catalogue never moves
        if s.get("prop"):
            out[s["name"]] = s["prop"]
            used.setdefault(s["area"], set()).add(s["prop"])
    for s in sorted(skills, key=lambda s: (s["area"], s["name"])):
        if s["name"] in out:
            continue
        taken = used.setdefault(s["area"], set())
        wants = [p for pat, props in RULES if re.search(pat, s["name"]) for p in props.split()]
        rest = sorted(PROPS, key=lambda p: hashlib.sha256((s["name"] + p).encode()).hexdigest())
        pick = next(p for p in wants + rest if p not in taken)
        taken.add(pick)
        out[s["name"]] = pick
    return out


def character(area: str, prop: str | None, x=0.0, y=0.0, scale=1.0, crop=CROP, outfit: str | None = None) -> str:
    """The character as a nested <svg>: 260 x crop units, scaled. The bottom edge cuts the body (a bust)."""
    species = SPECIES[area]
    if outfit:
        if species not in OUTFITS.get(outfit, ()):
            raise SystemExit(f"crew_face: no outfit {outfit!r} drawn for the {species}")
        back, front = CHAR[species](Pal(AREA[area]), outfit)
    else:
        back, front = CHAR[species](Pal(AREA[area]))
    mid = ""
    if prop:
        px, py = (200, 150) if species != "pufferfish" else (212, 142)
        mid = f'<g transform="translate({px},{py}) rotate(13) scale(.92)">' + "".join(PROPS[prop]()) + "</g>"
    return (f'<svg x="{n(x)}" y="{n(y)}" width="{n(260 * scale)}" height="{n(crop * scale)}" viewBox="-10 0 260 {crop}" overflow="hidden">'
            f'<g stroke-linejoin="round" stroke-linecap="round">' + "".join(back) + mid + "".join(front) + "</g></svg>")


# ---------- wordmark ----------

ADV = {}  # Geist 900 capital advances in em, filled by measure(); a safe fallback otherwise
TEXT_W = 796


def adv(ch: str) -> float:
    return ADV.get(ch, .34 if ch in " I.,:'" else .96 if ch in "MW" else .74)


def text_w(s: str) -> float:
    return sum(adv(ch) for ch in s) - .02 * max(len(s) - 1, 0)


def _cuts(nw: int, k: int):
    if k == 1:
        yield ()
    elif k == 2:
        for i in range(1, nw):
            yield (i,)
    else:
        for i in range(1, nw - 1):
            for j in range(i + 1, nw):
                yield (i, j)


def fit(lines: list[str], w=TEXT_W, h=296, top=176) -> float:
    return min(top, w / max(text_w(l) for l in lines), h / (len(lines) * .93))


def split_title(title: str, w=TEXT_W, h=296, top=176) -> list[str]:
    words = title.upper().split()
    best = None
    for k in (1, 2, 3):
        if k > len(words):
            break
        for cut in _cuts(len(words), k):
            lines = [" ".join(words[a:b]) for a, b in zip((0,) + cut, cut + (len(words),))]
            if best is None or fit(lines, w, h, top) > best[0] + 1:
                best = (fit(lines, w, h, top), lines)
    return best[1]


FONT_CSS = f"@font-face{{font-family:'GeistV';src:url('file://{FONT_FILE}') format('woff2');font-weight:100 900;}}"
FAMILY = "GeistV, Geist, Inter, 'Helvetica Neue', Arial, sans-serif"
STYLE = f"<style>{FONT_CSS} .w{{font-family:{FAMILY};font-weight:900;letter-spacing:-.02em}} .s{{font-family:{FAMILY};font-weight:600;letter-spacing:.14em}}</style>"


def header_svg(skill: dict, prop: str, theme: str) -> str:
    c, area = THEME[theme], skill["area"]
    accent = AREA[area] if theme == "dark" else AREA_TEXT_LIGHT[area]
    w, h = 1280, 400
    lines = split_title(skill["title"])
    size = fit(lines)
    lh = size * .93
    is_mode = skill.get("type") == "operating-mode"
    sub = ("OPERATING MODE" if is_mode else f"{area.replace('-', ' ').upper()}  ·  AI AGENT") + f"  ·  BY {maker().upper()}"
    block = lh * len(lines) + 46
    y0 = (h - block) / 2 + size * .76
    x0 = 470
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(skill["title"])}">',
         STYLE, character(area, prop, 0, h - CROP * 1.72, 1.72, outfit=skill.get("outfit"))]
    off = max(4, size * .045)
    for i, line in enumerate(lines):
        y = y0 + i * lh
        e.append(f'<text class="w" x="{n(x0 + off)}" y="{n(y + off)}" font-size="{n(size)}" fill="{accent}">{escape(line)}</text>')
        e.append(f'<text class="w" x="{x0}" y="{n(y)}" font-size="{n(size)}" fill="{c["fg"]}">{escape(line)}</text>')
    e.append(f'<text class="s" x="{x0 + 4}" y="{n(y0 + (len(lines) - 1) * lh + 48)}" font-size="21" fill="{c["soft"]}">{escape(sub)}</text>')
    e.append("</svg>")
    return "\n".join(e)


HUB_PROPS = {"marketing": "megaphone", "engineering": "wrench", "design": "palette", "product": "compass", "sales": "target",
             "security": "shield", "operations": "flag", "finance": "coin", "legal": "scales", "customer-success": "lifebuoy", "people": "heart"}
HUB_ORDER = ["legal", "finance", "sales", "design", "operations", "engineering", "marketing", "product", "security", "customer-success", "people"]


def hub_header_svg(skills: list[dict], theme: str, title="THE AI CREW") -> str:
    c = THEME[theme]
    w, h = 1280, 500
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="The AI Crew: {crew_n(skills)} AI agents by {maker()}">', STYLE]
    size = 172
    x = (w - text_w(title) * size) / 2
    gold = "#E8B25B" if theme == "dark" else "#9A6A14"
    e.append(f'<text class="w" x="{n(x + 7)}" y="155" font-size="{size}" fill="{gold}">{escape(title)}</text>')
    e.append(f'<text class="w" x="{n(x)}" y="148" font-size="{size}" fill="{c["fg"]}">{escape(title)}</text>')
    sub = f"{crew_n(skills)} AI AGENTS  ·  EACH ONE THE LEAD FOR ITS OWN JOB  ·  BY {maker().upper()}"
    e.append(f'<text class="s" x="{w / 2}" y="196" font-size="21" text-anchor="middle" fill="{c["soft"]}">{escape(sub)}</text>')
    step, s = 106, .78
    x0 = (w - (step * 10 + 260 * s)) / 2
    for i in (0, 2, 4, 6, 8, 10, 1, 3, 5, 7, 9):  # back row first, then the front row
        area = HUB_ORDER[i]
        crop = CROP + (86 if i % 2 == 0 else 0)
        e.append(character(area, HUB_PROPS[area], x0 + i * step, h - crop * s, s, crop))
    e.append("</svg>")
    return "\n".join(e)


# ---------- drawn badges ----------

def badge_svg(label: str, value: str, area: str, theme: str) -> str:
    """Our own badge: label on a quiet chip, value on the department colour. Text widths are fixed with textLength."""
    c = THEME[theme]
    accent, vfg = (AREA.get(area, "#E8B25B"), INK) if theme == "dark" else (AREA_TEXT_LIGHT.get(area, "#9A6A14"), "#FFFFFF")
    lw, vw = len(label) * 8.3, len(value) * 8.5
    w1, w2, h = lw + 24, vw + 24, 30
    font = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(w1 + w2)}" height="{h}" viewBox="0 0 {n(w1 + w2)} {h}" role="img" aria-label="{escape(label)}: {escape(value)}">'
            f'<clipPath id="r"><rect width="{n(w1 + w2)}" height="{h}" rx="7"/></clipPath><g clip-path="url(#r)">'
            f'<rect width="{n(w1)}" height="{h}" fill="{c["chip"]}"/><rect x="{n(w1)}" width="{n(w2)}" height="{h}" fill="{accent}"/></g>'
            f'<text x="12" y="19.5" font-family="{font}" font-size="11" font-weight="600" fill="{c["chipfg"]}" textLength="{n(lw)}" lengthAdjust="spacing">{escape(label)}</text>'
            f'<text x="{n(w1 + 12)}" y="19.5" font-family="{font}" font-size="11.5" font-weight="800" fill="{vfg}" textLength="{n(vw)}" lengthAdjust="spacing">{escape(value)}</text></svg>\n')


# ---------- animated terminal: replays a captured run ----------

def window_title(title: str, w: float) -> str:
    """The title that fits beside "CAPTURED RUN": the agent and the file, or only the file (cut when even that is too long)."""
    room = int((w - 42 - 20 - 12 * 8.2 - 14) / 7.83)
    if len(title) > room:
        title = title.split(" · ")[-1]
    return title if len(title) <= room else title[:room - 1] + "\u2026"


def term_svg(steps: list[dict], title: str, accent: str, cols=84, font=15.0, animated=True, foot=0) -> str:
    """steps: [{"note": str?, "cmd": str, "out": [lines], "exit": int?}]. Output lines are printed as captured, wrapped only."""
    cw, lh, pad, bar = font * .602, round(font * 1.55), 20, 40
    bg, fg, muted = "#0F1319", "#D4DAE2", "#7D8793"
    title = window_title(title, pad * 2 + cols * cw)
    rows, t = [], .6  # (kind, text, start, type seconds)
    for si, st in enumerate(steps):
        if st.get("note"):
            rows += [("note", "# " + l.strip(), t, 0) for l in wrap(st["note"], cols - 2)]
            t += .5
        for i, l in enumerate(wrap("$ " + st["cmd"], cols)):
            d = min(1.5, len(l) * .028)
            rows.append(("cmd" if i == 0 else "cmd2", l, t, d))
            t += d
        t += .35
        outs = [w for line in st.get("out", []) for w in wrap(line, cols)]
        dt = min(.08, 1.4 / max(len(outs), 1))
        for l in outs:
            rows.append(("out", l, t, 0))
            t += dt
        if st.get("exit") is not None:
            rows.append(("ok" if st["exit"] == 0 else "bad", f"exit {st['exit']}", t + .1, 0))
            t += .2
        if si < len(steps) - 1:
            rows.append(("gap", "", t, 0))
            t += .9
    total = t + 11.0  # the finished run stays on screen for 11 seconds before it plays again
    w = pad * 2 + cols * cw
    h = bar + pad * .7 + len(rows) * lh + pad * .6
    mono = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"
    css, body = [], []
    for i, (kind, text, start, dur) in enumerate(rows):
        if kind == "gap" or not text:
            continue
        y = bar + pad * .7 + i * lh + font
        p = start / total * 100
        col = {"note": muted, "out": fg, "ok": "#5EDB8F", "bad": "#FF7D7D"}.get(kind, "#FFFFFF")
        inner = escape(text)
        if kind == "cmd":
            inner = f'<tspan fill="{accent}">$</tspan>' + escape(text[1:])
        cls = f' class="r{i}"' if animated else ""
        body.append(f'<text{cls} x="{pad}" y="{n(y)}" fill="{col}" textLength="{n(len(text) * cw)}" lengthAdjust="spacing" xml:space="preserve">{inner}</text>')
        if animated:
            css.append(f".r{i}{{opacity:0;animation:k{i} {total:.2f}s linear infinite}}@keyframes k{i}{{0%,{p:.3f}%{{opacity:0}}{p + .01:.3f}%,98.5%{{opacity:1}}100%{{opacity:0}}}}")
            if dur:
                p2, tw = (start + dur) / total * 100, len(text) * cw + 2
                body.append(f'<g class="c{i}"><rect x="{pad}" y="{n(y - font)}" width="{n(tw + 4)}" height="{n(lh)}" fill="{bg}"/><rect x="{pad}" y="{n(y - font + 1)}" width="{n(cw)}" height="{n(font + 3)}" fill="{accent}"/></g>')
                wait = "" if not any(c.startswith(".c") for c in css) else f"0%,{p:.3f}%{{transform:translateX(0);opacity:0}}"  # only the first cursor is there before its line is typed
                css.append(f".c{i}{{animation:c{i} {total:.2f}s linear infinite}}@keyframes c{i}{{{wait or '0%,'}{p + (.01 if wait else 0):.3f}%{{transform:translateX(0);opacity:1;animation-timing-function:steps({len(text)},end)}}"
                           f"{p2:.3f}%{{transform:translateX({n(tw)}px);opacity:1}}{p2 + .01:.3f}%,100%{{transform:translateX({n(tw)}px);opacity:0}}}}")
    if animated:
        # start on the finished run: a reader who scrolls past must never meet an empty box
        css.append(f"[class^=r],[class^=c]{{animation-delay:-{t + .3:.2f}s}}")
        css.append("@media (prefers-reduced-motion:reduce){[class^=r]{animation:none;opacity:1}[class^=c]{display:none}}")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(w)}" height="{n(h + foot)}" viewBox="0 0 {n(w)} {n(h + foot)}" role="img" aria-label="{escape(title)}: a captured terminal run">'
            f'<style>text{{font-family:{mono};font-size:{n(font)}px}}{"".join(css)}</style>'
            f'<rect x=".75" y=".75" width="{n(w - 1.5)}" height="{n(h - 1.5)}" rx="12" fill="{bg}" stroke="#2B323C" stroke-width="1.5"/>'
            f'<path d="M 1,{bar} H {n(w - 1)}" stroke="#222831" stroke-width="1.5"/>'
            f'<rect x="{pad}" y="14" width="12" height="12" rx="3" fill="{accent}"/>'
            f'<text x="{pad + 22}" y="25" fill="{muted}" style="font-size:13px">{escape(title)}</text>'
            f'<text x="{n(w - pad)}" y="25" fill="{muted}" text-anchor="end" style="font-size:12px;letter-spacing:.08em">CAPTURED RUN</text>'
            + "".join(body) + "</svg>\n")


# ---------- before/after: a still picture for agents without a script ----------

SANS = "Arial, 'Liberation Sans', Helvetica, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"


def before_after_svg(panes: list[dict], title: str, accent: str, pane_w: float, size: float, stacked: bool, foot=0, tag="") -> str:
    """panes: [{"side": "before"|"after", "label": str, "entries": [{"mono": bool, "lines": [str]}]}]. Quoted text, wrapped only.
    foot: clear space under the picture, because GitHub drops every margin a README asks for."""
    bg, fg, muted, bar, pad, gap = "#0F1319", "#E3E8EE", "#97A1AD", 40, 16, 12
    lh, ins = round(size * 1.42), 20
    # a red panel reads as a failure, so the red department (security) shows its good result in green
    tone = "#5FD68B" if accent == AREA["security"] else accent

    def height(p):
        return 54 + sum(len(e["lines"]) * lh for e in p["entries"]) + (len(p["entries"]) - 1) * 10 + 14
    hs = [height(p) for p in panes]
    if not stacked:
        hs = [max(hs)] * len(hs)
    w = pad * 2 + (pane_w if stacked or len(panes) == 1 else pane_w * len(panes) + gap * (len(panes) - 1))
    if tag and len(title) * 7.83 + len(tag) * 8.2 + 70 > w:  # no room for both: drop the folder, then cut the name
        title = title.split("/")[-1][:int((w - 70 - len(tag) * 8.2) / 7.83)]
    h = bar + pad * 2 + (sum(hs) + gap * (len(hs) - 1) if stacked else hs[0])
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(w)}" height="{n(h + foot)}" viewBox="0 0 {n(w)} {n(h + foot)}" role="img" aria-label="{escape(title)}">',
         f'<rect x=".75" y=".75" width="{n(w - 1.5)}" height="{n(h - 1.5)}" rx="12" fill="{bg}" stroke="#2B323C" stroke-width="1.5"/>',
         f'<path d="M 1,{bar} H {n(w - 1)}" stroke="#222831" stroke-width="1.5"/><rect x="{pad + 4}" y="14" width="12" height="12" rx="3" fill="{accent}"/>',
         f'<text x="{pad + 26}" y="25" font-family="{MONO}" font-size="13" fill="{muted}">{escape(title)}</text>']
    if tag:
        e.append(f'<text x="{n(w - pad - 4)}" y="25" text-anchor="end" font-family="{MONO}" font-size="12" letter-spacing=".96" fill="{muted}">{escape(tag)}</text>')
    x, y = pad, bar + pad
    for p, ph in zip(panes, hs):
        good = p["side"] == "after"
        e.append(f'<rect x="{n(x)}" y="{n(y)}" width="{n(pane_w)}" height="{n(ph)}" rx="9" fill="{mix(bg, tone, .13) if good else "#171C24"}" stroke="{mix(bg, tone, .5) if good else "#2B323C"}"/>')
        cx, cy = x + ins + 8, y + 26
        mark = f'M {n(cx - 4)},{n(cy)} l 3,3.5 l 5.5,-7' if good else f'M {n(cx - 3.2)},{n(cy - 3.2)} l 6.4,6.4 m 0,-6.4 l -6.4,6.4'
        e.append(f'<circle cx="{n(cx)}" cy="{n(cy)}" r="9" fill="{tone if good else "#4A5360"}"/><path d="{mark}" fill="none" stroke="{INK if good else "#FFFFFF"}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>')
        e.append(f'<text x="{n(cx + 18)}" y="{n(cy + 5.5)}" font-family="{SANS}" font-size="16" font-weight="700" fill="{tone if good else "#C3CAD3"}">{escape(p["label"])}</text>')
        ty = y + 54 + size * .82
        for ent in p["entries"]:
            for l in ent["lines"]:
                if ent["mono"]:
                    ms = size * MONO_SCALE
                    e.append(f'<text x="{n(x + ins)}" y="{n(ty)}" font-family="{MONO}" font-size="{n(ms)}" fill="{fg}" textLength="{n(len(l) * ms * .602)}" lengthAdjust="spacing" xml:space="preserve">{escape(l)}</text>')
                else:
                    e.append(f'<text x="{n(x + ins)}" y="{n(ty)}" font-family="{SANS}" font-size="{n(size)}" fill="{fg}">{escape(l)}</text>')
                ty += lh
            ty += 10
        if stacked:
            y += ph + gap
        else:
            x += pane_w + gap
    return "".join(e) + "</svg>\n"


# ---------- social preview ----------

def social_svg(skill: dict, prop: str, promise: str, cmd: str) -> str:
    """1280 x 640, always on the dark ground: character, name, promise, install line."""
    c, area, w, h = THEME["dark"], skill["area"], 1280, 640
    accent, x0, box = AREA[area], 560, 660
    lines = split_title(skill["title"], box, 270, 132)
    size = fit(lines, box, 270, 132)
    lh, off = size * .93, max(4, size * .045)
    words, tag, line = promise.split(), [], ""
    for word in words:
        if len(line) + len(word) + 1 > 42 and line:
            tag.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    tag.append(line)
    block = lh * len(lines) + 34 + len(tag) * 40 + 74
    y0 = (h - block) / 2 + size * .76
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(skill["title"])}">', STYLE,
         f'<rect width="{w}" height="{h}" fill="{c["page"]}"/><circle cx="270" cy="400" r="330" fill="{accent}" opacity=".13"/>',
         character(area, prop, -20, h - CROP * 2.35, 2.35, outfit=skill.get("outfit"))]
    for i, l in enumerate(lines):
        y = y0 + i * lh
        e.append(f'<text class="w" x="{n(x0 + off)}" y="{n(y + off)}" font-size="{n(size)}" fill="{accent}">{escape(l)}</text><text class="w" x="{x0}" y="{n(y)}" font-size="{n(size)}" fill="{c["fg"]}">{escape(l)}</text>')
    y = y0 + (len(lines) - 1) * lh + 34 + 36
    for l in tag:
        e.append(f'<text x="{x0 + 2}" y="{n(y)}" font-family="{FAMILY}" font-size="30" font-weight="500" fill="#D4DAE2">{escape(l)}</text>')
        y += 40
    e.append(f'<text x="{x0 + 2}" y="{n(y + 26)}" font-family="{MONO}" font-size="{n(min(21, box / (len(cmd) + 2) / .602))}" fill="{c["soft"]}"><tspan fill="{accent}">$ </tspan>{escape(cmd)}</text>')
    e.append(f'<text class="s" x="{x0 + 2}" y="{h - 34}" font-size="17" fill="{c["soft"]}">{maker().upper()}  ·  FREE AND OPEN SOURCE</text></svg>')
    return "\n".join(e)


def hub_social_svg(skills: list[dict], promise: str, cmd: str) -> str:
    """The line-up header on the dark ground, with the promise and the install line under the name."""
    head = hub_header_svg(skills, "dark")
    c, w, h = THEME["dark"], 1280, 640
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="{c["page"]}"/>',
                      f'<g transform="translate(0,140)">{head}</g>',
                      f'<text x="640" y="62" text-anchor="middle" font-family="{FAMILY}" font-size="32" font-weight="600" fill="#D4DAE2">{escape(promise)}</text>',
                      f'<text x="640" y="108" text-anchor="middle" font-family="{MONO}" font-size="21" fill="{c["soft"]}">{escape(cmd)}</text></svg>'])


# ---------- rendering ----------

def chrome(url: str, out: pathlib.Path | None, w: int, h: int, scale=1.0, transparent=False, dump=False, budget=4000) -> str:
    prof = pathlib.Path(tempfile.gettempdir()) / f"crew-face-chrome-{os.getpid()}-{threading.get_ident()}"  # one Chrome per profile, so builds can run side by side
    if not prof.exists():
        atexit.register(shutil.rmtree, prof, ignore_errors=True)
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--allow-file-access-from-files",
           f"--user-data-dir={prof}", f"--window-size={w},{h}", f"--force-device-scale-factor={scale}", f"--virtual-time-budget={budget}"]
    if transparent:
        cmd.append("--default-background-color=00000000")
    cmd.append("--dump-dom" if dump else f"--screenshot={out}")
    cmd.append(url)
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    except subprocess.TimeoutExpired:  # a stuck Chrome: the caller tries again
        return ""


def svg_to_png(svg: str, out: pathlib.Path, w: int, h: int, scale=2.0, bg: str | None = None):
    html = out.with_suffix(".render.html")
    html.write_text(f'<!doctype html><meta charset="utf-8"><style>html,body{{margin:0;background:{bg or "transparent"}}}svg{{display:block}}</style>{svg}', encoding="utf-8")
    out.unlink(missing_ok=True)
    last = b""
    for _ in range(6):  # a busy Chrome can save a picture with a part not painted yet: keep it when two in a row are the same
        chrome(html.as_uri(), out, w, h, scale, transparent=bg is None)
        now = out.read_bytes() if out.is_file() else b""
        if now and now == last:
            break
        last = now
    else:
        out.unlink(missing_ok=True)
    html.unlink()
    if not out.is_file() or out.stat().st_size < 8000:  # rsvg and sips cannot load the web font, so there is no fallback
        raise SystemExit(f"crew_face: headless Chrome did not draw {out.name}")


def measure():
    """Geist 900 capital advances, measured once in Chrome and cached."""
    cache = HERE / "fonts/geist-900-advances.json"
    if not cache.is_file():
        page = HERE / "fonts/measure.html"
        page.write_text(f"""<!doctype html><meta charset="utf-8"><style>{FONT_CSS}</style><body><pre id="o">wait</pre><script>
document.fonts.load("900 100px GeistV").then(()=>{{const c=document.createElement('canvas').getContext('2d');c.font="900 100px GeistV";
const o={{}};for(const ch of "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -&.")o[ch]=c.measureText(ch).width/100;document.getElementById('o').textContent=JSON.stringify(o);}});
</script>""", encoding="utf-8")
        m = re.search(r'<pre id="o">(\{.*?\})</pre>', chrome(page.as_uri(), None, 400, 300, dump=True), re.S)
        if m:
            cache.write_text(m.group(1).replace("&amp;", "&"))
        page.unlink()
    if cache.is_file():
        ADV.update(json.loads(cache.read_text()))


def png_jobs(name: str, promise="", cmd="") -> dict[str, tuple]:
    """Every PNG of one agent (or of the hub): file name -> what svg_to_png draws it from. Same jobs, same pictures."""
    skills = catalogue()
    if name == "hub":
        jobs = {f"header-{th}.png": (hub_header_svg(skills, th), 1280, 500, 1.2, None) for th in ("dark", "light")}
        return jobs | {"social-preview.png": (hub_social_svg(skills, promise, cmd), 1280, 640, 1.0, THEME["dark"]["page"])}
    s, prop = next(s for s in skills if s["name"] == name), assign_props(skills)[name]
    jobs = {f"header-{th}.png": (header_svg(s, prop, th), 1280, 400, 1.5, None) for th in ("dark", "light")}
    return jobs | {"social-preview.png": (social_svg(s, prop, promise, cmd), 1280, 640, 1.0, THEME["dark"]["page"])}


def write_pngs(jobs: dict[str, tuple], out: pathlib.Path):
    """header-dark|light.png and social-preview.png. The SVGs are not kept: they point at the local font file."""
    out.mkdir(parents=True, exist_ok=True)
    for f, (svg, w, h, scale, bg) in jobs.items():
        svg_to_png(svg, out / f, w, h, scale, bg)


def main() -> int:
    """props: list every agent's face and exit 1 if two are the same. pin: write each prop into the catalogue."""
    cmd = sys.argv[1] if len(sys.argv) > 1 else "props"
    skills = catalogue()
    props = assign_props(skills)
    faces = {(s["area"], props[s["name"]]) for s in skills}
    if cmd == "pin":
        cat = json.loads(CATALOG.read_text(encoding="utf-8"))
        for s in cat["skills"]:
            s["prop"] = props[s["name"]]
        CATALOG.write_text(json.dumps(cat, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        for s in sorted(skills, key=lambda s: (s["area"], s["name"])):
            print(f'{s["area"]:17} {SPECIES[s["area"]]:11} {props[s["name"]]:10} {s["name"]}')
    print(f"agents {len(skills)}, distinct faces {len(faces)}, props drawn {len(PROPS)}")
    return 0 if len(faces) == len(skills) else 1


if __name__ == "__main__":
    sys.exit(main())
