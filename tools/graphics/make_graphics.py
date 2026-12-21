"""Draws the app's illustrations, icons, badges and store posters as SVG files.

Every shape is placed by hand on a grid, in the app palette, so a designer can open any file in
Figma or Illustrator and keep working on it. Nothing here is AI-generated.

    python tools/graphics/make_graphics.py

Writes:
    design/graphics/svg/*.svg      in-app graphics (converted to Android drawables by svg_to_vector.py)
    design/graphics/posters/*.svg  Play Store and social posters (contain text, not converted)
"""
from __future__ import annotations

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SVG_DIR = ROOT / "design" / "graphics" / "svg"
POSTER_DIR = ROOT / "design" / "graphics" / "posters"

# Palette (from the reference image) plus the few supporting tones the drawings need.
BG = "#08080E"       # near-black background
LIME = "#B6FF00"     # primary
ORANGE = "#FFBE5D"   # secondary
CORAL = "#FD5D5D"    # alerts
WHITE = "#FFFFFF"
CARD = "#2A2A2E"     # cards
CARD2 = "#1C1C22"    # sunken cards
BLOB = "#14141A"     # soft backdrop circle behind illustrations
LINE = "#3A3A42"     # dividers
MUTED = "#8A8A93"    # secondary text
PAPER = "#F4F1EA"    # receipts
INK = "#BDB8AD"      # printed lines on receipts
INK2 = "#8E897F"
HIGH = "#FF8A5B"     # between orange and coral, for "high"
SKY = "#7FD4FF"      # "unusually cheap"

FONT = "'Poppins','Inter','Segoe UI',Arial,sans-serif"


# ---------------------------------------------------------------- shape helpers

def _attrs(fill=None, stroke=None, sw=None, op=None, cap="round", join="round", extra=""):
    a = [f'fill="{fill or "none"}"']
    if stroke:
        a += [f'stroke="{stroke}"', f'stroke-width="{sw or 2}"', f'stroke-linecap="{cap}"', f'stroke-linejoin="{join}"']
    if op is not None:
        a.append(f'opacity="{op}"')
    if extra:
        a.append(extra)
    return " ".join(a)


def rect(x, y, w, h, fill=None, rx=0, stroke=None, sw=None, op=None):
    r = f' rx="{rx}"' if rx else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}"{r} {_attrs(fill, stroke, sw, op)}/>'


def circle(cx, cy, r, fill=None, stroke=None, sw=None, op=None):
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" {_attrs(fill, stroke, sw, op)}/>'


def ellipse(cx, cy, rx, ry, fill=None, stroke=None, sw=None, op=None):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" {_attrs(fill, stroke, sw, op)}/>'


def line(x1, y1, x2, y2, stroke, sw, op=None):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" {_attrs(None, stroke, sw, op)}/>'


def path(d, fill=None, stroke=None, sw=None, op=None):
    return f'<path d="{d}" {_attrs(fill, stroke, sw, op)}/>'


def group(body, transform):
    return f'<g transform="{transform}">{body}</g>'


def text(x, y, s, size, fill=WHITE, weight=700, anchor="start", op=None):
    o = f' opacity="{op}"' if op is not None else ""
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{o}>{s}</text>')


def star(cx, cy, s, fill):
    """Four-point sparkle."""
    return path(f"M{cx} {cy - s} Q{cx} {cy} {cx + s} {cy} Q{cx} {cy} {cx} {cy + s} "
                f"Q{cx} {cy} {cx - s} {cy} Q{cx} {cy} {cx} {cy - s} Z", fill)


def receipt(x, y, w, h, teeth, fill):
    """Paper receipt with a torn zigzag bottom edge."""
    step = w / (teeth * 2)
    d = [f"M{x} {y}", f"H{x + w}", f"V{y + h}"]
    px = x + w
    for i in range(teeth * 2):
        px -= step
        d.append(f"L{px:.2f} {y + h - 7 if i % 2 == 0 else y + h}")
    d.append("Z")
    return path(" ".join(d), fill)


def dashes(x1, y1, x2, y2, stroke, sw, dash=6, gap=5):
    """A dashed line drawn as separate segments (Android vector drawables have no dash support)."""
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    out, t = [], 0.0
    while t < length:
        e = min(t + dash, length)
        out.append(line(round(x1 + ux * t, 2), round(y1 + uy * t, 2), round(x1 + ux * e, 2), round(y1 + uy * e, 2), stroke, sw))
        t += dash + gap
    return "".join(out)


def dashed_rect(x, y, w, h, stroke, sw):
    return (dashes(x, y, x + w, y, stroke, sw) + dashes(x + w, y, x + w, y + h, stroke, sw)
            + dashes(x + w, y + h, x, y + h, stroke, sw) + dashes(x, y + h, x, y, stroke, sw))


def arc(cx, cy, r, start_deg, sweep_deg):
    a0, a1 = math.radians(start_deg), math.radians(start_deg + sweep_deg)
    x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
    x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
    large = 1 if abs(sweep_deg) > 180 else 0
    return f"M{x0:.2f} {y0:.2f} A{r} {r} 0 {large} 1 {x1:.2f} {y1:.2f}"


def corners(x, y, w, h, length, stroke, sw):
    """Camera-style scan brackets."""
    L = length
    return "".join(path(d, None, stroke, sw) for d in (
        f"M{x} {y + L} V{y} H{x + L}", f"M{x + w - L} {y} H{x + w} V{y + L}",
        f"M{x + w} {y + h - L} V{y + h} H{x + w - L}", f"M{x + L} {y + h} H{x} V{y + h - L}"))


def check(x, y, size, stroke, sw):
    s = size
    return path(f"M{x} {y} l{s * 0.38:.2f} {s * 0.38:.2f} l{s * 0.72:.2f} {-s * 0.76:.2f}", None, stroke, sw)


def svg(w, h, body, bg=None):
    back = rect(0, 0, w, h, bg) if bg else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">{back}{body}</svg>\n'


def magnifier(cx, cy, r, ring, lens_op, grip):
    hx, hy = cx + r * 0.72, cy + r * 0.72
    return (circle(cx, cy, r, BG, op=lens_op) + circle(cx, cy, r, None, ring, 9)
            + line(hx + 4, hy + 4, hx + 24, hy + 24, CARD, 14) + line(hx + 12, hy + 12, hx + 24, hy + 24, grip, 14))


# ---------------------------------------------------------------- illustrations (240 x 240)

def ill_onboarding_snap():
    b = circle(120, 128, 96, BLOB)
    b += rect(70, 36, 100, 172, CARD, rx=22) + rect(78, 50, 84, 146, "#0F0F14", rx=13) + rect(108, 42, 24, 3, LINE, rx=1.5)
    b += receipt(92, 68, 56, 96, 7, PAPER)
    b += rect(100, 78, 26, 5, BG, rx=2.5)
    for y, w in ((92, 22), (104, 18), (116, 24)):
        b += rect(100, y, w, 4, INK, rx=2) + rect(130, y, 10, 4, INK2, rx=2)
    b += dashes(100, 130, 140, 130, INK, 1.5, 4, 3)
    b += rect(100, 138, 18, 6, BG, rx=3) + rect(124, 138, 16, 6, BG, rx=3)
    b += rect(86, 106, 68, 16, LIME, op=0.14) + rect(86, 121, 68, 3, LIME, rx=1.5)
    b += corners(84, 60, 72, 112, 12, LIME, 4)
    b += rect(108, 200, 24, 3, LINE, rx=1.5)
    b += star(192, 70, 11, ORANGE) + star(50, 96, 6, WHITE) + circle(48, 172, 6, CORAL)
    b += circle(194, 166, 9, None, LIME, 3) + circle(204, 112, 3, WHITE, op=0.5)
    return svg(240, 240, b)


def ill_onboarding_explain():
    b = circle(120, 124, 96, BLOB)
    b += rect(38, 48, 164, 144, CARD, rx=22)
    pills = ((72, LIME, "check"), (106, ORANGE, "up1"), (140, CORAL, "up2"))
    for i, (y, col, glyph) in enumerate(pills):
        b += rect(56, y, 64, 8, WHITE, rx=4, op=0.92) + rect(56, y + 14, 40, 5, MUTED, rx=2.5)
        b += rect(146, y - 1, 40, 20, col, rx=10)
        cx, cy = 166, y + 9
        if glyph == "check":
            b += path(f"M{cx - 7} {cy} l4.5 4.5 l9 -9", None, BG, 3.5)
        elif glyph == "up1":
            b += path(f"M{cx - 6} {cy + 3} l6 -6 l6 6", None, BG, 3.5)
        else:
            b += path(f"M{cx - 6} {cy + 1} l6 -6 l6 6 M{cx - 6} {cy + 7} l6 -6 l6 6", None, BG, 3.2)
        if i < 2:
            b += rect(56, y + 28, 130, 1.5, LINE)
    b += rect(64, 170, 112, 38, LIME, rx=19)
    b += rect(80, 187, 80, 4, BG, rx=2, op=0.28) + rect(96, 187, 44, 4, BG, rx=2)
    b += circle(128, 189, 8, BG) + circle(128, 189, 3, LIME)
    b += circle(184, 50, 18, BG) + circle(184, 50, 18, None, WHITE, 5) + line(197, 63, 210, 76, WHITE, 7)
    b += path(arc(184, 50, 11, 200, 70), None, WHITE, 2.5, op=0.6)
    b += star(30, 46, 8, ORANGE) + circle(28, 152, 5, CORAL) + star(216, 142, 6, WHITE)
    return svg(240, 240, b)


def ill_onboarding_fair():
    b = circle(120, 124, 96, BLOB)
    for top in (176, 162, 148):  # coin stack, bottom to top
        b += rect(58, top, 64, 12, "#D99A45") + ellipse(90, top + 12, 32, 10, "#D99A45")
        b += ellipse(90, top, 32, 10, ORANGE) + ellipse(90, top, 21, 6, None, "#D99A45", 2)
    tag = ("M124 48 H178 Q188 48 188 58 V112 L134 166 Q127 173 120 166 L78 124 Q71 117 78 110 Z")
    b += path(tag, LIME) + circle(168, 68, 8, BG)
    b += path("M168 68 C182 40 202 46 210 26", None, WHITE, 3)
    b += path("M108 112 L124 128 L154 96", None, BG, 11)
    b += star(200, 140, 10, ORANGE) + star(44, 70, 7, WHITE) + circle(196, 186, 6, CORAL) + circle(42, 120, 8, None, LIME, 3)
    return svg(240, 240, b)


def ill_home_hero():
    b = circle(120, 122, 98, BLOB)
    b += receipt(58, 28, 104, 164, 8, PAPER)
    b += rect(72, 44, 46, 8, BG, rx=4) + rect(72, 58, 28, 4, INK, rx=2)
    for y, w in ((78, 40), (92, 32), (106, 46), (120, 28)):
        b += rect(72, y, w, 5, INK, rx=2.5) + rect(130, y, 18, 5, INK2, rx=2.5)
    b += dashes(72, 136, 148, 136, INK, 1.5, 4, 3)
    b += rect(72, 146, 24, 7, BG, rx=3.5) + rect(124, 146, 24, 7, BG, rx=3.5)
    b += magnifier(160, 146, 34, LIME, 0.6, ORANGE)
    b += path("M145 146 l10 10 l19 -21", None, LIME, 8)
    b += star(202, 50, 12, ORANGE) + star(38, 70, 7, WHITE) + circle(40, 182, 6, CORAL) + circle(208, 106, 7, None, LIME, 3)
    return svg(240, 240, b)


def ill_reading():
    b = circle(120, 122, 98, BLOB)
    b += receipt(44, 40, 92, 152, 7, PAPER)
    b += rect(56, 54, 40, 7, BG, rx=3.5)
    for y, w in ((72, 34), (86, 26), (100, 40), (114, 22), (128, 30)):
        b += rect(56, y, w, 5, INK, rx=2.5) + rect(108, y, 16, 5, INK2, rx=2.5)
    b += rect(38, 92, 104, 18, LIME, op=0.14) + rect(38, 109, 104, 4, LIME, rx=2)
    b += corners(36, 32, 108, 168, 14, LIME, 4)
    for i, y in enumerate((70, 98, 126)):  # rows lifted off the bill as text
        b += rect(156, y, 64, 20, CARD, rx=10) + rect(166, y + 8, 30, 4, WHITE, rx=2, op=0.9)
        b += circle(208, y + 10, 4, (LIME, ORANGE, LIME)[i])
    b += path("M146 112 C152 112 150 108 156 108", None, LIME, 2.5)
    b += star(206, 50, 9, ORANGE) + circle(206, 178, 6, CORAL) + star(28, 196, 6, WHITE)
    return svg(240, 240, b)


def ill_downloading():
    b = circle(120, 120, 98, BLOB)
    b += circle(120, 120, 62, None, CARD, 14)
    b += path(arc(120, 120, 62, -90, 250), None, LIME, 14)
    b += path("M120 90 V134 M102 118 L120 136 L138 118", None, WHITE, 10)
    b += path("M100 152 H140", None, WHITE, 8)
    b += star(196, 54, 10, ORANGE) + circle(44, 70, 6, CORAL) + star(46, 186, 7, WHITE) + circle(198, 184, 8, None, LIME, 3)
    return svg(240, 240, b)


def ill_checking():
    b = circle(120, 126, 98, BLOB)
    b += path("M40 84 L90 68 L90 188 L40 204 Z", CARD)
    b += path("M90 68 L150 84 L150 204 L90 188 Z", "#232328")
    b += path("M150 84 L200 68 L200 188 L150 204 Z", CARD)
    b += path("M48 176 C78 156 106 186 136 158 S182 124 194 116", None, "#4A4A52", 6)
    b += path("M48 176 C78 156 106 186 136 158 S182 124 194 116", None, ORANGE, 2, op=0.8)
    b += ellipse(120, 176, 18, 5, BG, op=0.55)
    b += path("M120 172 C120 172 84 136 84 110 A36 36 0 0 1 156 110 C156 136 120 172 120 172 Z", LIME)
    b += circle(120, 110, 14, BG)
    b += rect(156, 26, 66, 44, CARD2, rx=12, stroke=LINE, sw=2)
    for x, h, c in ((166, 10, MUTED), (178, 18, LIME), (190, 24, LIME), (202, 14, MUTED)):
        b += rect(x, 60 - h, 8, h, c, rx=2)
    b += star(36, 56, 8, ORANGE) + circle(214, 196, 6, CORAL)
    return svg(240, 240, b)


def ill_error_photo():
    b = circle(120, 124, 98, BLOB)
    b += rect(42, 56, 156, 128, CARD, rx=20) + rect(54, 68, 132, 104, "#1A1A20", rx=11)
    b += circle(150, 98, 13, ORANGE, op=0.7)
    b += path("M54 160 L94 118 L122 146 L142 126 L186 162 A11 11 0 0 1 175 172 H65 A11 11 0 0 1 54 161 Z", "#4A4A52")
    b += path("M94 118 L122 146 L108 160 L80 133 Z", "#5A5A63", op=0.6)
    for x, y, w in ((66, 94, 64), (80, 108, 76), (62, 140, 54)):
        b += rect(x, y, w, 4, WHITE, rx=2, op=0.12)
    b += circle(188, 62, 24, CORAL, BG, 6) + rect(185, 49, 6, 16, WHITE, rx=3) + circle(188, 73, 3.5, WHITE)
    b += star(38, 198, 7, WHITE) + circle(212, 150, 5, ORANGE)
    return svg(240, 240, b)


def ill_no_text():
    b = circle(120, 122, 98, BLOB)
    b += receipt(62, 30, 96, 156, 7, PAPER)
    for y in (52, 70, 88, 106):
        b += rect(76, y, 66, 4, INK, rx=2, op=0.35)
    b += magnifier(152, 140, 34, ORANGE, 0.62, WHITE)
    b += path("M142 132 a10 10 0 1 1 14 9 c-3 1.5 -4 3.5 -4 7", None, WHITE, 6)
    b += circle(152, 159, 3.6, WHITE)
    b += star(40, 64, 9, ORANGE) + circle(36, 168, 6, CORAL) + star(206, 66, 6, WHITE)
    return svg(240, 240, b)


def ill_offline():
    b = circle(120, 124, 98, BLOB)
    b += path("M72 162 A28 28 0 0 1 70 106 A40 40 0 0 1 146 90 A40 40 0 0 1 172 162 Z", CARD)
    for r, o in ((14, 1), (26, 0.8), (38, 0.6)):  # wifi waves inside the cloud
        b += path(arc(122, 152, r, 225, 90), None, MUTED, 6, op=o)
    b += circle(122, 152, 5, MUTED)
    b += line(66, 62, 182, 184, BG, 22) + line(66, 62, 182, 184, CORAL, 10)
    b += star(200, 64, 9, ORANGE) + star(40, 180, 6, WHITE) + circle(40, 82, 6, None, LIME, 3)
    return svg(240, 240, b)


def ill_server_error():
    b = circle(120, 124, 98, BLOB)
    for y, light in ((60, LIME), (116, CORAL)):
        b += rect(62, y, 116, 46, CARD, rx=12)
        b += circle(84, y + 23, 5.5, light) + circle(102, y + 23, 5.5, MUTED, op=0.6)
        b += rect(124, y + 15, 38, 5, LINE, rx=2.5) + rect(124, y + 26, 30, 5, LINE, rx=2.5)
    b += rect(116, 162, 8, 20, LINE) + rect(86, 182, 68, 9, CARD, rx=4.5)
    b += path("M190 36 L214 78 H166 Z", ORANGE, ORANGE, 8)
    b += rect(187, 50, 6, 15, BG, rx=3) + circle(190, 71, 3.2, BG)
    b += star(38, 60, 8, WHITE) + circle(208, 168, 6, CORAL) + circle(36, 176, 7, None, LIME, 3)
    return svg(240, 240, b)


def ill_no_data():
    b = circle(120, 124, 98, BLOB)
    b += rect(42, 52, 156, 136, CARD, rx=20)
    b += line(62, 164, 178, 164, LINE, 3)
    for x, h in ((72, 44), (104, 70), (136, 30)):
        b += dashed_rect(x, 164 - h, 22, h, MUTED, 2.5)
    b += circle(176, 62, 24, ORANGE, BG, 6)
    b += path("M168 56 a8 8 0 1 1 11 7 c-2.4 1.2 -3 2.8 -3 5.5", None, BG, 5) + circle(176, 75, 3, BG)
    b += star(40, 200, 7, WHITE) + circle(214, 140, 5, CORAL)
    return svg(240, 240, b)


def ill_thanks():
    b = circle(120, 124, 98, BLOB)
    b += path("M120 182 C56 138 60 76 100 74 C113 73 119 81 120 88 C121 81 127 73 140 74 C180 76 184 138 120 182 Z", CORAL)
    b += path("M92 92 C84 96 80 106 82 116", None, WHITE, 5, op=0.55)
    b += circle(168, 92, 22, LIME, BG, 6) + path("M158 92 l7 7 l12 -13", None, BG, 5)
    b += star(56, 60, 10, ORANGE) + star(196, 160, 7, WHITE) + star(46, 160, 6, LIME) + circle(196, 48, 5, ORANGE)
    return svg(240, 240, b)


def ill_privacy():
    b = path("M48 6 L82 19 V44 C82 67 67 81 48 90 C29 81 14 67 14 44 V19 Z", LIME)
    b += rect(35, 44, 26, 22, BG, rx=5) + path("M40 44 V37 A8 8 0 0 1 56 37 V44", None, BG, 5)
    b += circle(48, 54, 3, LIME) + rect(46.5, 54, 3, 6, LIME, rx=1.5)
    return svg(96, 96, b)


# ---------------------------------------------------------------- icons (48 x 48, single colour, tintable)

def icon(body):
    return svg(48, 48, body)


S = 3.2  # icon stroke width

ICONS = {
    "ic_cat_any": icon(rect(8, 8, 13, 13, None, 3.5, WHITE, S) + rect(27, 8, 13, 13, None, 3.5, WHITE, S)
                       + rect(8, 27, 13, 13, None, 3.5, WHITE, S) + rect(27, 27, 13, 13, WHITE, 3.5, WHITE, S)),
    "ic_cat_vehicle": icon(circle(12, 34, 6, None, WHITE, S) + circle(37, 34, 6, None, WHITE, S)
                           + path("M5 25 H19 L24 34 H31", None, WHITE, S) + path("M37 34 L31.5 12 M27 12 H35", None, WHITE, S)),
    "ic_cat_electronics": icon(rect(5, 8, 15, 27, None, 3.5, WHITE, S) + circle(12.5, 29.5, 1.6, WHITE)
                               + rect(24, 15, 18, 13, None, 2.5, WHITE, S) + path("M21 35 H45", None, WHITE, S)),
    "ic_cat_appliance": icon(rect(5, 10, 38, 16, None, 4.5, WHITE, S) + path("M12 20 H36", None, WHITE, S)
                             + path("M14 32 q3 4 0 8 M24 32 q3 4 0 8 M34 32 q3 4 0 8", None, WHITE, S)),
    "ic_cat_home": icon(path("M7 22 L24 8 L41 22 V40 H7 Z", None, WHITE, S) + path("M20 40 V29 H28 V40", None, WHITE, S)),
    "ic_cat_farm": icon(path("M24 41 V22", None, WHITE, S) + path("M24 27 C24 17 16 12 8 12 C8 21 14 27 24 27 Z", None, WHITE, S)
                        + path("M24 22 C24 12 32 7 40 7 C40 16 34 22 24 22 Z", None, WHITE, S) + path("M10 41 H38", None, WHITE, S)),
    "ic_language": icon(circle(24, 24, 17, None, WHITE, S) + ellipse(24, 24, 7.5, 17, None, WHITE, S)
                        + path("M7 24 H41 M10 15 H38 M10 33 H38", None, WHITE, S * 0.8)),
    "ic_camera": icon(rect(5, 14, 38, 26, None, 6, WHITE, S) + path("M16 14 L19.5 8.5 H28.5 L32 14", None, WHITE, S)
                      + circle(24, 27, 7, None, WHITE, S) + circle(36, 20, 1.6, WHITE)),
    "ic_gallery": icon(rect(5, 8, 38, 32, None, 6, WHITE, S) + path("M7 36 L19 24 L28 33 L33 28 L41 35", None, WHITE, S)
                       + circle(32, 18, 3.5, None, WHITE, S)),
    "ic_share": icon(path("M6 22 L42 7 L31 41 L22 28 Z M22 28 L42 7", None, WHITE, S)),
    "ic_shield": icon(path("M24 5 L40 11 V23 C40 33 33 40 24 44 C15 40 8 33 8 23 V11 Z", None, WHITE, S)
                      + path("M17 24 l5 5 l10 -11", None, WHITE, S)),
    "ic_edit": icon(path("M8 40 L10 31 L31 10 Q34 7 37 10 L38 11 Q41 14 38 17 L17 38 Z M27 14 L34 21", None, WHITE, S)),
}


def badge(fill, glyph):
    return svg(48, 48, circle(24, 24, 22, fill) + glyph)


def chevrons(n):
    gap = 7
    top = 24 - (n - 1) * gap / 2
    return "".join(path(f"M15 {top + i * gap + 4:.1f} L24 {top + i * gap - 5:.1f} L33 {top + i * gap + 4:.1f}", None, BG, 4.6)
                   for i in range(n))


BADGES = {
    "ic_verdict_fair": badge(LIME, path("M14 24.5 l6.5 6.5 l13.5 -14", None, BG, 5)),
    "ic_verdict_slightly_high": badge(ORANGE, chevrons(1)),
    "ic_verdict_high": badge(HIGH, chevrons(2)),
    "ic_verdict_very_high": badge(CORAL, chevrons(3)),
    "ic_verdict_too_cheap": badge(SKY, path("M15 20 L24 29 L33 20", None, BG, 4.6)),
    "ic_verdict_unknown": badge(MUTED, path("M18.5 18.5 a5.5 5.5 0 1 1 8 5 c-1.8 0.9 -2.5 2.1 -2.5 4.5", None, BG, 4.2)
                               + circle(24, 34, 2.6, BG)),
}


def launcher_foreground():
    # Adaptive icon: 108 x 108 canvas, keep the mark inside the central 66 x 66 safe zone.
    tag = path("M0 0 L16 -19 H48 Q53 -19 53 -14 V14 Q53 19 48 19 H16 Z", LIME) + circle(13, 0, 4, BG)
    mark = group(group(tag, "translate(-27 0)"), "translate(54 54) rotate(-40) scale(1.15)")
    tick = path("M52 51 l6 6 l12 -13", None, BG, 6)  # drawn upright, not turned with the tag
    return svg(108, 108, mark + tick + star(78, 30, 5, ORANGE))


ILLUSTRATIONS = {
    "ill_onboarding_snap": ill_onboarding_snap, "ill_onboarding_explain": ill_onboarding_explain,
    "ill_onboarding_fair": ill_onboarding_fair, "ill_home_hero": ill_home_hero, "ill_reading": ill_reading,
    "ill_downloading": ill_downloading, "ill_checking": ill_checking, "ill_error_photo": ill_error_photo,
    "ill_no_text": ill_no_text, "ill_offline": ill_offline, "ill_server_error": ill_server_error,
    "ill_no_data": ill_no_data, "ill_thanks": ill_thanks, "ill_privacy": ill_privacy,
}


# ---------------------------------------------------------------- posters

def inner(svg_text):
    """The drawing inside an <svg> element, for placing one graphic inside a poster."""
    return svg_text[svg_text.index(">") + 1: svg_text.rindex("</svg>")]


def phone(x, y, w, h, screen):
    """A phone frame; `screen` is drawn in a 360-wide coordinate system and scaled to fit."""
    pad = w * 0.035
    s = (w - 2 * pad) / 360
    return (rect(x, y, w, h, "#1E1E24", rx=w * 0.13, stroke="#33333B", sw=w * 0.012)
            + rect(x + pad, y + pad, w - 2 * pad, h - 2 * pad, BG, rx=w * 0.1)
            + group(screen, f"translate({x + pad} {y + pad}) scale({s:.4f})")
            + rect(x + w / 2 - w * 0.12, y + pad + 10 * s, w * 0.24, 22 * s, "#000000", rx=11 * s))


def pill(x, y, w, h, fill, label, color=BG, size=15):
    return rect(x, y, w, h, fill, rx=h / 2) + text(x + w / 2, y + h / 2 + size * 0.36, label, size, color, 700, "middle")


def screen_home():
    b = text(24, 92, "Got a quote or a bill?", 24) + text(24, 118, "We explain every line and show the", 13, MUTED, 500)
    b += text(24, 136, "usual price in your area.", 13, MUTED, 500)
    b += group(inner(ill_home_hero()), "translate(60 150)")
    b += pill(24, 410, 312, 54, LIME, "Take a photo of the bill", BG, 17)
    b += rect(24, 476, 312, 50, None, 25, LINE, 2) + text(180, 507, "Choose from the gallery", 15, WHITE, 600, "middle")
    b += text(24, 562, "What is the bill for?", 15)
    x = 24
    for label, on in (("Vehicle", True), ("Phone", False), ("AC", False), ("Home", False)):
        w = 16 + len(label) * 9.5
        b += rect(x, 576, w, 34, LIME if on else CARD, rx=17) + text(x + w / 2, 598, label, 13, BG if on else WHITE, 600, "middle")
        x += w + 8
    b += rect(24, 630, 312, 64, CARD, rx=18) + group(inner(ICONS["ic_shield"]), "translate(40 646) scale(0.66)")
    b += text(80, 658, "Your photo stays on your phone.", 13, WHITE, 600) + text(80, 678, "Only the text is checked.", 13, MUTED, 500)
    return b


def line_card(y, name, sub, charged, pill_label, pill_fill, extra=None):
    h = 96 if not extra else 120 + len(extra) * 20 + 12
    b = rect(16, y, 328, h, CARD, rx=20)
    b += text(32, y + 32, name, 16) + text(32, y + 52, sub, 12, MUTED, 500) + text(32, y + 78, charged, 13, WHITE, 500, op=0.85)
    w = 18 + len(pill_label) * 8.6
    b += pill(328 - w, y + 16, w, 28, pill_fill, pill_label, BG, 13)
    if extra:
        b += rect(32, y + 94, 296, 1.5, LINE)
        for i, t in enumerate(extra):
            b += text(32, y + 120 + i * 20, t, 12, WHITE if i == 0 else MUTED, 500)
    return b


def screen_lines():
    b = text(24, 92, "Line by line", 24) + pill(244, 70, 92, 26, ORANGE, "Example", BG, 12)
    b += line_card(112, "Front brake shoes", "On the bill: Brake shoe frnt", "You were charged 650", "Fair", LIME)
    b += line_card(220, "Engine oil change", "On the bill: Eng oil 1L", "You were charged 450", "A bit high", ORANGE,
                   ["What it is: fresh oil for the engine.", "Why: old oil wears the engine out.", "Tip: ask which grade they used."])
    b += line_card(424, "Labour", "On the bill: Labour chg", "You were charged 600", "High", HIGH)
    b += line_card(532, "Misc. consumables", "On the bill: Misc", "You were charged 250", "Very high", CORAL)
    b += rect(16, 644, 328, 80, CARD2, rx=20, stroke=LINE, sw=1.5)
    b += text(32, 674, "Questions to ask", 15, LIME) + text(32, 700, "• Can you show me the old part?", 12, WHITE, 500)
    return b


def screen_range():
    b = text(24, 92, "Your bill", 24) + pill(244, 70, 92, 26, ORANGE, "Example", BG, 12)
    b += rect(16, 112, 328, 236, CARD, rx=24)
    b += group(inner(BADGES["ic_verdict_slightly_high"]), "translate(32 132) scale(1.1)")
    b += text(96, 162, "A bit high", 26, ORANGE)
    b += text(32, 216, "Higher than usual. You could ask", 15, WHITE, 500) + text(32, 238, "a few questions.", 15, WHITE, 500)
    b += text(32, 290, "Usual price near you", 12, MUTED, 600)
    b += rect(32, 304, 296, 12, CARD2, rx=6) + rect(92, 304, 140, 12, LIME, rx=6)
    b += circle(268, 310, 11, ORANGE, BG, 4)
    b += text(92, 336, "usual", 11, LIME, 600) + text(268, 336, "your bill", 11, ORANGE, 600, "middle")
    b += group(inner(ill_checking()), "translate(60 368)")
    b += rect(16, 616, 328, 84, CARD2, rx=20, stroke=LINE, sw=1.5)
    b += text(32, 648, "A polite message you can send", 14, LIME) + text(32, 674, "\u201cHi, thanks for the quote. I checked…\u201d", 12, MUTED, 500)
    return b


def screen_languages():
    langs = ("English", "हिन्दी", "বাংলা", "தமிழ்", "తెలుగు", "اردو", "العربية", "Kiswahili", "Español", "Français")
    b = text(24, 92, "App language", 24) + group(inner(ICONS["ic_language"]), "translate(296 66) scale(0.75)")
    for i, name in enumerate(langs):
        y = 116 + i * 58
        on = i == 1
        b += rect(16, y, 328, 50, LIME if on else CARD, rx=16)
        b += text(36, y + 32, name, 17, BG if on else WHITE, 600)
        if on:
            b += circle(316, y + 25, 13, BG) + path(f"M309 {y + 25} l4.5 4.5 l9 -9", None, LIME, 3.2)
    return b


def headline(x, y, lines, size, accent_last=True):
    out = ""
    for i, t in enumerate(lines):
        out += text(x, y + i * size * 1.12, t, size, LIME if (accent_last and i == len(lines) - 1) else WHITE, 800)
    return out


def store_screen(title_lines, sub, screen, accent):
    b = circle(980, 260, 260, "#111117") + circle(80, 1700, 300, "#101016")
    b += star(930, 140, 26, accent) + star(140, 520, 12, WHITE) + circle(960, 560, 14, None, LIME, 5)
    b += headline(90, 210, title_lines, 92) + text(90, 210 + len(title_lines) * 103 + 20, sub, 38, "#B8B8C0", 500)
    b += phone(170, 640, 740, 1540, screen)
    return svg(1080, 1920, b, BG)


def feature_graphic():
    b = circle(800, 250, 250, "#111117") + circle(800, 250, 205, None, "#1A1A21", 2)
    b += star(560, 80, 16, ORANGE) + star(980, 420, 10, WHITE) + circle(590, 430, 9, CORAL) + circle(960, 70, 10, None, LIME, 4)
    b += rect(72, 86, 300, 40, None, 20, LIME, 2) + text(222, 112, "Free · Private · Many languages", 16, LIME, 600, "middle")
    b += text(72, 210, "Is this price", 62, WHITE, 800) + text(72, 292, "fair?", 84, LIME, 800)
    b += text(72, 350, "Snap any bill. See the usual price near you.", 24, "#B8B8C0", 500)
    b += text(72, 386, "Ask the right questions, in your language.", 24, "#B8B8C0", 500)
    b += phone(670, 40, 250, 520, screen_range())
    return svg(1024, 500, b, BG)


def social_poster():
    b = circle(860, 220, 260, "#111117") + star(150, 120, 18, ORANGE) + circle(930, 900, 12, CORAL)
    b += text(90, 200, "Got a repair bill?", 76, WHITE, 800) + text(90, 290, "Check it before you pay.", 64, LIME, 800)
    b += group(inner(ill_home_hero()), "translate(300 360) scale(2)")
    b += pill(90, 900, 520, 84, LIME, "Is This Price Fair?  ·  Free app", BG, 30)
    b += text(90, 1030, "Photos stay on your phone. Prices from people near you.", 26, MUTED, 500)
    return svg(1080, 1080, b, BG)


def app_icon_512():
    fg = inner(launcher_foreground())
    # Google Play wants a full square; it rounds the corners itself.
    return svg(512, 512, rect(0, 0, 512, 512, BG) + group(fg, "scale(4.74)"))


POSTERS = {
    "play_feature_graphic_1024x500": feature_graphic,
    "play_screen_1_snap": lambda: store_screen(["Snap any", "bill."], "Car, phone, AC, plumber: any quote.", screen_home(), ORANGE),
    "play_screen_2_lines": lambda: store_screen(["Every line in", "plain words."], "See what each charge is, and if it's fair.", screen_lines(), LIME),
    "play_screen_3_range": lambda: store_screen(["Know the usual", "price near you."], "Based on what people around you paid.", screen_range(), CORAL),
    "play_screen_4_language": lambda: store_screen(["In your", "language."], "English first. Switch any time.", screen_languages(), ORANGE),
    "social_poster_1080": social_poster,
    "play_icon_512": app_icon_512,
}


def main():
    SVG_DIR.mkdir(parents=True, exist_ok=True)
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    for name, fn in ILLUSTRATIONS.items():
        (SVG_DIR / f"{name}.svg").write_text(fn(), encoding="utf-8"); count += 1
    for name, s in {**ICONS, **BADGES}.items():
        (SVG_DIR / f"{name}.svg").write_text(s, encoding="utf-8"); count += 1
    (SVG_DIR / "ic_launcher_foreground.svg").write_text(launcher_foreground(), encoding="utf-8"); count += 1
    for name, fn in POSTERS.items():
        (POSTER_DIR / f"{name}.svg").write_text(fn(), encoding="utf-8"); count += 1
    print(f"wrote {count} graphics")


if __name__ == "__main__":
    main()
