"""V1.0.9 E1: the legal texts say what the software does — both languages the same facts, everything the browser stores is
listed, and no service that is no longer used."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXTS = {lang: re.sub(r"^//.*$", "", (ROOT / "web/js/legal" / f"{lang}.js").read_text(encoding="utf-8"), flags=re.M)
         for lang in ("de", "en")}


def _storage_keys() -> set:
    keys = set()
    for path in (ROOT / "web/js").rglob("*.js"):
        source = path.read_text(encoding="utf-8")
        if "storage" not in source.lower():
            continue
        for name, value in re.findall(r'const ((?:[A-Z]+_)?KEY) = "([a-z0-9_]+)"', source):
            if name != "LEGACY_CHANNEL_KEY":     # V0.9.0's key, only ever deleted
                keys.add(value)
    return keys


def test_every_key_the_website_stores_in_the_browser_is_listed():
    keys = _storage_keys()
    assert {"garage16_theme", "garage16_language", "garage16_analysis_view"} <= keys
    for lang, text in TEXTS.items():
        assert not {k for k in keys if k not in text}, lang


def test_the_services_named_are_the_ones_in_use():
    for lang, text in TEXTS.items():
        for service in ("Cloudflare Pages", "Cloudflare Tunnel", "GitHub", "Gmail", "Discord", "top.gg"):
            assert service in text, (lang, service)
        assert "ALL-INKL" not in text, lang      # the web space serves nothing since the website is on Cloudflare Pages


def test_the_new_functions_are_covered_in_both_languages():
    facts = {
        "de": ("Zeitpunkt des letzten Uploads", "Fahrersuche", "in Prüfung", "Manipulation", "Störungsmeldungen", "Diagnose-Datei",
               "KI-Schnittstelle", "Setup-Notizen", "Konto → Meine PCs", "Konto → Sicherheit"),
        "en": ("time of the last upload", "driver search", "in review", "tampering", "fault messages", "diagnostics file",
               "AI interface", "Set-up notes", "Account → My PCs", "Account → Security"),
    }
    for lang, words in facts.items():
        for word in words:
            assert word in TEXTS[lang], (lang, word)


def test_both_languages_have_the_same_structure():
    shape = {lang: [len(re.findall(p, text)) for p in (r"\bh: \"", r"\bul: \[", r"\btable: \{", r"operator: true", r"links: \[")]
             for lang, text in TEXTS.items()}
    assert shape["de"] == shape["en"]
