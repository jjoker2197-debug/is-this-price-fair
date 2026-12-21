"""Translations for everything the server says to users.

One file per language in data/i18n/<code>.json, holding both the server's texts ("server") and the
Android app's screen texts ("app"). tools/gen_android_strings.py turns the "app" part into Android
resource files, so translators edit one file per language.

Any language without a file, or any text missing from a file, falls back to English, so a new
language can be added a few texts at a time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# Old or alternative codes that Android and browsers still send.
ALIASES = {"in": "id", "iw": "he", "ji": "yi", "tl": "fil", "zh-cn": "zh", "zh-sg": "zh", "zh-hans": "zh"}


@dataclass
class Language:
    code: str
    name: str          # in its own script, e.g. "हिन्दी"
    name_en: str
    rtl: bool
    reviewed: bool     # checked by a native speaker
    server: dict[str, str]
    app: dict[str, str]


def normalise_tag(tag: str | None) -> str:
    t = (tag or "en").strip().replace("_", "-").lower()
    return ALIASES.get(t, t)


class Translations:
    def __init__(self, directory: Path):
        self.languages: dict[str, Language] = {}
        for path in sorted(directory.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            lang = Language(
                code=data["code"], name=data["name"], name_en=data["name_en"], rtl=bool(data.get("rtl")),
                reviewed=bool(data.get("reviewed")), server=data.get("server", {}), app=data.get("app", {}),
            )
            self.languages[lang.code.lower()] = lang
        if "en" not in self.languages:
            raise RuntimeError("data/i18n/en.json is required")

    def resolve(self, tag: str | None) -> str:
        """Best available language for a tag: 'pt-BR' -> 'pt', 'hi-IN' -> 'hi', unknown -> 'en'."""
        t = normalise_tag(tag)
        if t in self.languages:
            return t
        base = ALIASES.get(t.split("-")[0], t.split("-")[0])
        return base if base in self.languages else "en"

    def t(self, lang: str, key: str, **values) -> str:
        code = self.resolve(lang)
        text = self.languages[code].server.get(key) or self.languages["en"].server.get(key)
        if text is None:
            raise KeyError(f"missing English text for '{key}'")
        return text.format(**values) if values else text

    def available(self) -> list[dict]:
        return [
            {"code": l.code, "name": l.name, "name_en": l.name_en, "rtl": l.rtl, "reviewed": l.reviewed}
            for l in self.languages.values()
        ]
