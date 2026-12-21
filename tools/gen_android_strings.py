"""Turn backend/data/i18n/<lang>.json ("app" section) into Android strings.xml files.

Run from the project folder after editing any translation:
    python tools/gen_android_strings.py

English becomes res/values/strings.xml; every other language becomes res/values-<code>/strings.xml.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "backend" / "data" / "i18n"
RES = ROOT / "android" / "app" / "src" / "main" / "res"

# Android resource folder names for codes Android spells differently.
QUALIFIER = {"en": "values", "id": "values-in", "he": "values-iw", "fil": "values-b+fil", "yi": "values-ji"}


def android_escape(text: str) -> str:
    text = escape(text)  # & < >
    text = text.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"').replace("\n", "\\n")
    if text[:1] in ("@", "?"):
        text = "\\" + text
    return text


def main() -> int:
    english = json.loads((I18N / "en.json").read_text(encoding="utf-8"))["app"]
    written = 0
    for path in sorted(I18N.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        code = data["code"]
        app = data.get("app", {})
        folder = QUALIFIER.get(code, f"values-{code}")
        lines = ['<?xml version="1.0" encoding="utf-8"?>',
                 f"<!-- Generated from backend/data/i18n/{path.name} by tools/gen_android_strings.py. Do not edit. -->",
                 "<resources>"]
        for key in english:  # English decides which keys exist; missing ones fall back to English
            if key in app:
                lines.append(f'    <string name="{key}">{android_escape(app[key])}</string>')
        lines.append("</resources>")
        out = RES / folder / "strings.xml"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written += 1
    print(f"wrote {written} strings.xml files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
