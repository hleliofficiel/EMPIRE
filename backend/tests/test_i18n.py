"""Tests for owner language support (Telegram commands and frontend locales)."""
from __future__ import annotations

import re
import string
from pathlib import Path

from app.services import commands, i18n


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_every_language_catalog_matches_english():
    english = i18n.MESSAGES["en"]
    assert set(i18n.LANGUAGES) == set(i18n.MESSAGES)
    for code in i18n.LANGUAGES:
        catalog = i18n.MESSAGES[code]
        assert set(catalog) == set(english), f"catalog {code} has a key mismatch"
        for key, text in catalog.items():
            assert text.strip(), f"catalog {code}.{key} is empty"
            assert _fields(text) == _fields(english[key]), f"catalog {code}.{key} placeholders differ"


def test_owner_can_switch_language_and_commands_follow(db, settings):
    assert commands.handle(db, "/status", settings=settings).startswith("STATUS")

    reply = commands.handle(db, "/language ar", settings=settings)
    assert "العربية" in reply
    assert i18n.get_language(db) == "ar"
    assert commands.handle(db, "/status", settings=settings).startswith("الحالة")

    commands.handle(db, "/language fr", settings=settings)
    assert commands.handle(db, "/status", settings=settings).startswith("STATUT")
    assert commands.handle(db, "/help", settings=settings).startswith("COMMANDES")

    bad = commands.handle(db, "/language xx", settings=settings)
    assert "/language" in bad
    assert i18n.get_language(db) == "fr"
    assert "fr" in commands.handle(db, "/languages", settings=settings)

    commands.handle(db, "/language en", settings=settings)
    assert commands.handle(db, "/status", settings=settings).startswith("STATUS")


def test_frontend_locales_match_english():
    root = Path(__file__).resolve().parents[2] / "frontend" / "lib"
    locale_dir = root / "locales"

    def keys(path: Path) -> set[str]:
        return set(re.findall(r'^\s*"([^"]+)":', path.read_text(encoding="utf-8"), flags=re.MULTILINE))

    english = keys(locale_dir / "en.js")
    assert len(english) >= 100
    for code in i18n.LANGUAGES:
        path = locale_dir / f"{code}.js"
        assert path.exists(), f"missing frontend locale file for {code}"
        assert keys(path) == english, f"frontend locale {code} has a key mismatch"

    registration = (root / "i18n.js").read_text(encoding="utf-8")
    for code in i18n.LANGUAGES:
        assert f'"{code}"' in registration
    assert 'dir: "rtl"' in registration
