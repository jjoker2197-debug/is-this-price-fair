"""Builds design/graphics/index.html: every in-app graphic (as Android will draw it) and every poster.

    python tools/graphics/make_gallery.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
G = ROOT / "design" / "graphics"

SECTIONS = [
    ("Welcome screens", "ill_onboarding_", 220),
    ("Home and status screens", ("ill_home", "ill_reading", "ill_downloading", "ill_checking", "ill_thanks", "ill_privacy"), 180),
    ("Problem screens", ("ill_error", "ill_no_text", "ill_offline", "ill_server", "ill_no_data"), 180),
    ("Verdict badges", "ic_verdict_", 72),
    ("Category icons", "ic_cat_", 56),
    ("Interface icons", ("ic_language", "ic_camera", "ic_gallery", "ic_share", "ic_shield", "ic_edit"), 56),
    ("App icon (adaptive foreground)", "ic_launcher", 120),
]

ORDER = ["ill_onboarding_snap", "ill_onboarding_explain", "ill_onboarding_fair", "ic_verdict_fair", "ic_verdict_slightly_high",
         "ic_verdict_high", "ic_verdict_very_high", "ic_verdict_too_cheap", "ic_verdict_unknown"]

LABELS = {
    "ill_onboarding_snap": "Welcome 1: snap a bill", "ill_onboarding_explain": "Welcome 2: every line explained",
    "ill_onboarding_fair": "Welcome 3: pay a fair price", "ill_home_hero": "Home hero", "ill_reading": "Reading the bill",
    "ill_downloading": "Getting a language pack", "ill_checking": "Checking local prices", "ill_thanks": "Thanks for sharing",
    "ill_privacy": "Photo stays on your phone", "ill_error_photo": "Photo unreadable", "ill_no_text": "No text found",
    "ill_offline": "No internet", "ill_server_error": "Server problem", "ill_no_data": "Not enough prices yet",
}


def strip(svg: str, size: int) -> str:
    svg = re.sub(r'\s(width|height)="[^"]*"', "", svg, count=2)
    return svg.replace("<svg ", f'<svg width="{size}" height="{size}" ', 1)


def main():
    previews = {p.stem: p.read_text(encoding="utf-8") for p in sorted((G / "preview").glob("*.svg"))}
    used, html = set(), []
    count = 0
    for title, prefix, size in SECTIONS:
        names = sorted((n for n in previews if n.startswith(prefix)), key=lambda n: (ORDER.index(n) if n in ORDER else 99, n))
        if not names:
            continue
        tiles = []
        for n in names:
            used.add(n)
            count += 1
            art = strip(previews[n], size)
            if n.startswith("ic_launcher"):
                art = f'<div class="adaptive">{art}</div>'
            elif n.startswith(("ic_cat", "ic_language", "ic_camera", "ic_gallery", "ic_share", "ic_shield", "ic_edit")):
                art = f'<div class="pair"><span class="chip">{art}</span><span class="chip on">{art}</span></div>'
            tiles.append(f'<figure>{art}<figcaption>{LABELS.get(n, n.replace("_", " "))}<code>{n}</code></figcaption></figure>')
        html.append(f'<section><h2>{title} <small>{len(names)}</small></h2><div class="grid">{"".join(tiles)}</div></section>')
    leftovers = [n for n in previews if n not in used]
    if leftovers:
        raise SystemExit(f"not placed in a section: {leftovers}")

    posters = []
    for p in sorted((G / "posters").glob("*.svg")):
        count += 1
        posters.append(f'<figure class="poster">{strip(p.read_text(encoding="utf-8"), 0).replace(" width=\"0\" height=\"0\"", "")}'
                       f'<figcaption>{p.stem.replace("_", " ")}<code>posters/{p.name}</code></figcaption></figure>')
    html.append(f'<section><h2>Play Store and social posters <small>{len(posters)}</small></h2><div class="posters">{"".join(posters)}</div></section>')

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Is This Price Fair? Graphics</title>
<meta name="claude:search" content="A gallery of the graphics for a bill-checking phone app: welcome-screen illustrations, status and error illustrations, verdict badges, category and interface icons, the app icon, and Play Store posters. Dark near-black page with lime, orange and coral accents on rounded dark cards. Also called an asset sheet, icon set or brand graphics board.">
<style>
:root {{ --bg:#08080E; --card:#2A2A2E; --card2:#1C1C22; --lime:#B6FF00; --orange:#FFBE5D; --coral:#FD5D5D; --muted:#8A8A93; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:#fff; font:15px/1.5 'Poppins','Inter','Segoe UI',Arial,sans-serif; }}
header {{ padding:48px 6vw 24px; }}
h1 {{ font-size:clamp(28px,4vw,44px); margin:0 0 8px; letter-spacing:-0.02em; }}
h1 span {{ color:var(--lime); }}
header p {{ color:var(--muted); max-width:70ch; margin:0; }}
.swatches {{ display:flex; gap:10px; margin-top:20px; flex-wrap:wrap; }}
.swatches div {{ display:flex; align-items:center; gap:8px; background:var(--card2); border-radius:999px; padding:6px 14px 6px 6px; font-size:13px; }}
.swatches i {{ width:22px; height:22px; border-radius:50%; display:block; border:1px solid #ffffff22; }}
section {{ padding:16px 6vw 32px; }}
h2 {{ font-size:18px; font-weight:600; margin:0 0 16px; }}
h2 small {{ color:var(--bg); background:var(--lime); border-radius:999px; padding:1px 9px; font-size:12px; margin-left:6px; vertical-align:2px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(200px,1fr)); gap:14px; }}
figure {{ margin:0; background:var(--card2); border-radius:22px; padding:20px 16px 14px; display:flex; flex-direction:column; align-items:center; gap:12px; }}
figcaption {{ font-size:13px; text-align:center; color:#e8e8ec; }}
code {{ display:block; color:var(--muted); font-size:11px; margin-top:2px; }}
.pair {{ display:flex; gap:10px; }}
.chip {{ width:76px; height:76px; border-radius:20px; background:var(--card); display:grid; place-items:center; }}
.chip svg {{ width:40px; height:40px; }}
.chip.on {{ background:var(--lime); }}
.chip.on svg * {{ stroke:#08080E; }}
.chip.on svg [fill="#FFFFFF"] {{ fill:#08080E; }}
.adaptive {{ width:140px; height:140px; border-radius:50%; background:var(--bg); border:1px solid #ffffff22; display:grid; place-items:center; overflow:hidden; }}
.adaptive svg {{ width:140px; height:140px; }}
.posters {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:16px; align-items:start; }}
.poster svg {{ width:100%; height:auto; border-radius:14px; border:1px solid #ffffff14; }}
.poster:first-child {{ grid-column:1/-1; }}
footer {{ padding:24px 6vw 56px; color:var(--muted); font-size:13px; }}
</style></head><body>
<header>
<h1>Is This Price Fair? <span>graphics</span></h1>
<p>{count} graphics drawn shape by shape in the app palette. No AI image tools were used. Every in-app graphic below is drawn
from the Android vector file the app uses, so this is what the phone will show. The SVG sources are in design/graphics.
A designer should review and polish these before launch.</p>
<div class="swatches">
<div><i style="background:#08080E"></i>#08080E background</div><div><i style="background:#B6FF00"></i>#B6FF00 lime</div>
<div><i style="background:#FFBE5D"></i>#FFBE5D orange</div><div><i style="background:#FD5D5D"></i>#FD5D5D coral</div>
<div><i style="background:#2A2A2E"></i>#2A2A2E cards</div><div><i style="background:#FF8A5B"></i>#FF8A5B high</div>
<div><i style="background:#7FD4FF"></i>#7FD4FF too cheap</div>
</div>
</header>
{"".join(html)}
<footer>Prices shown on the posters are examples, marked as such, not real data.</footer>
</body></html>
"""
    (G / "index.html").write_text(page, encoding="utf-8")
    print(f"gallery with {count} graphics")


if __name__ == "__main__":
    main()
