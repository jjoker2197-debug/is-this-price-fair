"""Exports the posters in design/graphics/posters as PNG files for the Play Store.

    pip install resvg-py
    python tools/graphics/export_png.py
"""
from pathlib import Path

import resvg_py

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "design" / "graphics" / "posters"
OUT = ROOT / "design" / "graphics" / "png"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for svg in sorted(SRC.glob("*.svg")):
        png = resvg_py.svg_to_bytes(svg_path=str(svg))
        (OUT / f"{svg.stem}.png").write_bytes(bytes(png))
        print(f"{svg.stem}.png")


if __name__ == "__main__":
    main()
