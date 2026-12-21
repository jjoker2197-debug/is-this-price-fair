"""Converts the SVGs in design/graphics/svg into Android vector drawables (res/drawable/*.xml).

Handles the SVG subset our graphics use (and what Figma/Illustrator export for flat art):
path, rect, circle, ellipse, line, polyline, polygon and g; fill, stroke, stroke-width,
stroke-linecap, stroke-linejoin, opacity, fill-opacity, stroke-opacity, fill-rule; and
translate/rotate/scale transforms. No gradients, masks, text or dashes: those are reported.

It also writes design/graphics/preview/<name>.svg, rebuilt FROM the Android XML, so what you see in
the gallery is exactly what Android will draw.

    python tools/graphics/svg_to_vector.py
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "design" / "graphics" / "svg"
OUT = ROOT / "android" / "app" / "src" / "main" / "res" / "drawable"
PREVIEW = ROOT / "design" / "graphics" / "preview"
A = "http://schemas.android.com/apk/res/android"
SVGNS = "{http://www.w3.org/2000/svg}"

INHERITED = ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "fill-rule", "fill-opacity", "stroke-opacity")
UNSUPPORTED = {"text", "linearGradient", "radialGradient", "mask", "clipPath", "image", "use", "filter", "pattern"}


def num(v, default=0.0):
    return float(v) if v not in (None, "") else default


def fmt(v):
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def color(value, alpha):
    value = value.strip()
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        a = max(0, min(255, round(alpha * 255)))
        return f"#{a:02X}{h.upper()}"
    named = {"white": "FFFFFF", "black": "000000"}
    if value.lower() in named:
        return color("#" + named[value.lower()], alpha)
    raise ValueError(f"unsupported colour {value!r}")


def shape_to_path(el) -> str | None:
    tag = el.tag.replace(SVGNS, "")
    g = el.get
    if tag == "path":
        return g("d")
    if tag == "rect":
        x, y, w, h = num(g("x")), num(g("y")), num(g("width")), num(g("height"))
        rx = num(g("rx"), num(g("ry")))
        ry = num(g("ry"), rx)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if rx <= 0:
            return f"M{fmt(x)},{fmt(y)}h{fmt(w)}v{fmt(h)}h{fmt(-w)}z"
        return (f"M{fmt(x + rx)},{fmt(y)}H{fmt(x + w - rx)}A{fmt(rx)},{fmt(ry)} 0 0 1 {fmt(x + w)},{fmt(y + ry)}"
                f"V{fmt(y + h - ry)}A{fmt(rx)},{fmt(ry)} 0 0 1 {fmt(x + w - rx)},{fmt(y + h)}"
                f"H{fmt(x + rx)}A{fmt(rx)},{fmt(ry)} 0 0 1 {fmt(x)},{fmt(y + h - ry)}"
                f"V{fmt(y + ry)}A{fmt(rx)},{fmt(ry)} 0 0 1 {fmt(x + rx)},{fmt(y)}z")
    if tag in ("circle", "ellipse"):
        cx, cy = num(g("cx")), num(g("cy"))
        rx = num(g("r")) if tag == "circle" else num(g("rx"))
        ry = num(g("r")) if tag == "circle" else num(g("ry"))
        return (f"M{fmt(cx - rx)},{fmt(cy)}A{fmt(rx)},{fmt(ry)} 0 1 0 {fmt(cx + rx)},{fmt(cy)}"
                f"A{fmt(rx)},{fmt(ry)} 0 1 0 {fmt(cx - rx)},{fmt(cy)}z")
    if tag == "line":
        return f"M{fmt(num(g('x1')))},{fmt(num(g('y1')))}L{fmt(num(g('x2')))},{fmt(num(g('y2')))}"
    if tag in ("polyline", "polygon"):
        pts = [float(p) for p in re.split(r"[\s,]+", g("points").strip())]
        d = "M" + " L".join(f"{fmt(pts[i])},{fmt(pts[i + 1])}" for i in range(0, len(pts), 2))
        return d + ("z" if tag == "polygon" else "")
    return None


def parse_transform(t: str):
    """Returns a list of group-attribute dicts, outermost first."""
    groups = []
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", t or ""):
        v = [float(a) for a in re.split(r"[\s,]+", args.strip()) if a]
        if name == "translate":
            groups.append({"translateX": v[0], "translateY": v[1] if len(v) > 1 else 0})
        elif name == "rotate":
            d = {"rotation": v[0]}
            if len(v) == 3:
                d.update(pivotX=v[1], pivotY=v[2])
            groups.append(d)
        elif name == "scale":
            groups.append({"scaleX": v[0], "scaleY": v[1] if len(v) > 1 else v[0]})
        else:
            raise ValueError(f"unsupported transform {name}")
    return groups


class Converter:
    def __init__(self, name):
        self.name = name
        self.problems = []

    def walk(self, el, parent_xml, style, opacity):
        tag = el.tag.replace(SVGNS, "")
        if tag in UNSUPPORTED:
            self.problems.append(f"{tag} is not supported in Android vectors")
            return
        style = dict(style)
        for k in INHERITED:
            if el.get(k) is not None:
                style[k] = el.get(k)
        if el.get("stroke-dasharray"):
            self.problems.append("dashed strokes are not supported; draw dashes as separate lines")
        opacity *= num(el.get("opacity"), 1.0)

        target = parent_xml
        for g in parse_transform(el.get("transform")):
            target = ET.SubElement(target, "group", {f"{{{A}}}{k}": fmt(v) for k, v in g.items()})

        if tag in ("svg", "g"):
            for child in el:
                self.walk(child, target, style, opacity)
            return
        d = shape_to_path(el)
        if d is None:
            return
        attrs = {f"{{{A}}}pathData": " ".join(d.split())}
        fill = style.get("fill", "#000000")
        if fill != "none":
            attrs[f"{{{A}}}fillColor"] = color(fill, opacity * num(style.get("fill-opacity"), 1.0))
            if style.get("fill-rule") == "evenodd":
                attrs[f"{{{A}}}fillType"] = "evenOdd"
        stroke = style.get("stroke")
        if stroke and stroke != "none":
            attrs[f"{{{A}}}strokeColor"] = color(stroke, opacity * num(style.get("stroke-opacity"), 1.0))
            attrs[f"{{{A}}}strokeWidth"] = fmt(num(style.get("stroke-width"), 1.0))
            if style.get("stroke-linecap") in ("round", "square"):
                attrs[f"{{{A}}}strokeLineCap"] = style["stroke-linecap"]
            if style.get("stroke-linejoin") in ("round", "bevel"):
                attrs[f"{{{A}}}strokeLineJoin"] = style["stroke-linejoin"]
        if len(attrs) > 1:
            ET.SubElement(target, "path", attrs)


def dp_size(name, vw):
    if name.startswith("ic_launcher"):
        return 108
    if name.startswith("ic_"):
        return 24
    return min(round(vw), 200)  # lint: keep vector drawables at most 200 dp; screens set their own size


def convert(svg_file: Path):
    root = ET.parse(svg_file).getroot()
    vb = [float(v) for v in root.get("viewBox").split()]
    vw, vh = vb[2], vb[3]
    name = svg_file.stem
    size = dp_size(name, vw)
    ET.register_namespace("android", A)
    vec = ET.Element("vector", {
        f"{{{A}}}width": f"{size}dp", f"{{{A}}}height": f"{fmt(size * vh / vw)}dp",
        f"{{{A}}}viewportWidth": fmt(vw), f"{{{A}}}viewportHeight": fmt(vh),
    })
    conv = Converter(name)
    for child in root:
        conv.walk(child, vec, {}, 1.0)
    ET.indent(vec, "    ")
    body = ET.tostring(vec, encoding="unicode")
    header = f'<?xml version="1.0" encoding="utf-8"?>\n<!-- Generated from design/graphics/svg/{name}.svg by tools/graphics/svg_to_vector.py. Edit the SVG, not this file. -->\n'
    return name, header + body + "\n", conv.problems, (vw, vh)


def preview_from_vector(xml_text, vw, vh):
    """Rebuilds an SVG from the Android XML, to check the conversion by eye."""
    root = ET.fromstring(xml_text.split("-->", 1)[1])

    def argb(c):
        a = int(c[1:3], 16) / 255
        return f"#{c[3:]}", a

    def walk(el):
        out = []
        for ch in el:
            if ch.tag == "group":
                g = lambda k, d=0.0: float(ch.get(f"{{{A}}}{k}", d))
                t = (f"translate({g('translateX')} {g('translateY')}) "
                     f"rotate({g('rotation')} {g('pivotX')} {g('pivotY')}) "
                     f"translate({g('pivotX')} {g('pivotY')}) scale({g('scaleX', 1)} {g('scaleY', 1)}) "
                     f"translate({-g('pivotX')} {-g('pivotY')})")
                out.append(f'<g transform="{t}">{walk(ch)}</g>')
            elif ch.tag == "path":
                a = []
                fc = ch.get(f"{{{A}}}fillColor")
                if fc:
                    c, al = argb(fc); a.append(f'fill="{c}" fill-opacity="{al:.3f}"')
                else:
                    a.append('fill="none"')
                sc = ch.get(f"{{{A}}}strokeColor")
                if sc:
                    c, al = argb(sc)
                    a.append(f'stroke="{c}" stroke-opacity="{al:.3f}" stroke-width="{ch.get(f"{{{A}}}strokeWidth")}" '
                             f'stroke-linecap="{ch.get(f"{{{A}}}strokeLineCap", "butt")}" stroke-linejoin="{ch.get(f"{{{A}}}strokeLineJoin", "miter")}"')
                out.append(f'<path d="{ch.get(f"{{{A}}}pathData")}" {" ".join(a)}/>')
        return "".join(out)

    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {fmt(vw)} {fmt(vh)}">{walk(root)}</svg>\n'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    failed = False
    files = sorted(SRC.glob("*.svg"))
    for f in files:
        name, xml_text, problems, (vw, vh) = convert(f)
        if problems:
            failed = True
            print(f"{f.name}: " + "; ".join(sorted(set(problems))), file=sys.stderr)
            continue
        (OUT / f"{name}.xml").write_text(xml_text, encoding="utf-8")
        (PREVIEW / f"{name}.svg").write_text(preview_from_vector(xml_text, vw, vh), encoding="utf-8")
    print(f"converted {len(files)} graphics")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
