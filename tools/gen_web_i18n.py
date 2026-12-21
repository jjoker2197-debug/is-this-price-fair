"""Copy the app's translations (backend/data/i18n/<lang>.json, "app" section) into web/i18n for the web app.

Run from the project folder after editing any translation:
    python tools/gen_web_i18n.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "backend" / "data" / "i18n"
OUT = ROOT / "web" / "i18n"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    langs = []
    for path in sorted(I18N.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        langs.append({"code": data["code"], "name": data["name"], "rtl": bool(data.get("rtl"))})
        (OUT / f"{data['code']}.json").write_text(json.dumps(data.get("app", {}), ensure_ascii=False), encoding="utf-8")
    english_first = sorted(langs, key=lambda l: (l["code"] != "en", l["name"]))
    (OUT / "languages.json").write_text(json.dumps(english_first, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(langs)} languages to web/i18n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
