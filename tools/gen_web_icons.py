"""Draw the web app's home-screen icons (PNG) with only the Python standard library.

A lime square with a dark receipt and lime lines, like the app's top-bar logo. Run from the project folder:
    python tools/gen_web_icons.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "web"
LIME, DARK = (182, 255, 0), (8, 8, 14)


def inside_round_rect(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def colour(u, v):
    """Colour at (u, v) in 0..1 coordinates."""
    if inside_round_rect(u, v, 0.30, 0.20, 0.70, 0.80, 0.06):
        for top in (0.33, 0.45, 0.57):
            width = 0.28 if top < 0.5 else 0.18
            if inside_round_rect(u, v, 0.36, top, 0.36 + width, top + 0.055, 0.0275):
                return LIME
        if inside_round_rect(u, v, 0.56, 0.66, 0.64, 0.715, 0.0275):
            return LIME
        return DARK
    return LIME


def png(size: int, path: Path, ss: int = 4) -> None:
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            acc = [0, 0, 0]
            for sy in range(ss):
                for sx in range(ss):
                    c = colour((x + (sx + 0.5) / ss) / size, (y + (sy + 0.5) / ss) / size)
                    for i in range(3):
                        acc[i] += c[i]
            rows += bytes(round(a / (ss * ss)) for a in acc)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")
    path.write_bytes(data)


if __name__ == "__main__":
    for s in (180, 192, 512):
        png(s, OUT / f"icon-{s}.png", ss=3 if s > 200 else 4)
    print("icons written")
