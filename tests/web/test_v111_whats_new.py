"""V1.1.1: the window after an update and the page of all updates (web/js/core/whats_new_*.js, web/js/pages/whats_new.js).

The behaviour is tested in tests/js/v111_whats_new.test.mjs. Here: no version is forgotten, and the start stays light."""
from __future__ import annotations

import re
from pathlib import Path

from scripts.release import preload_map
from server.main import VERSION
from tests.web.test_js_suites import _run, needs_jsdom

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "web" / "js" / "core"


def _versions(name: str) -> list:
    return re.findall(r'^    version: "([\d.]+)"', (CORE / name).read_text(encoding="utf-8"), flags=re.M)


@needs_jsdom
def test_the_window_and_the_page_in_english():      # in German: test_js_suites.py, test_auto_suites
    result = _run("v111_whats_new.test.mjs", "en")
    assert "V111_WHATS_NEW-OK en" in result.stdout, result.stdout + result.stderr


def test_the_version_of_the_server_has_an_entry():
    assert _versions("whats_new_data.js")[0] == VERSION, \
        f"add an entry for {VERSION} at the top of web/js/core/whats_new_data.js (docs/QUALITY.md, 'Before a release')"
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert f'<meta name="garage16-version" content="{VERSION}" />' in page       # what the window compares with


def test_every_version_of_the_changelog_since_0_9_has_an_entry():
    changelog = re.findall(r"^## V([\d.]+) ", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), flags=re.M)
    assert changelog[-1] == "0.9.0"
    assert _versions("whats_new_data.js") + _versions("whats_new_older.js") == changelog


def test_the_texts_are_not_loaded_at_the_start():
    start = {p.name for entry in preload_map.BASE for p in preload_map.closure(preload_map.JS / entry)}
    assert "whats_new_gate.js" in start
    assert not start & {"whats_new_data.js", "whats_new_older.js", "whats_new_dialog.js", "whats_new.js"}
    dialog = {p.name for p in preload_map.closure(CORE / "whats_new_dialog.js")}
    assert "whats_new_older.js" not in dialog
    assert preload_map.compute()["whats-new"] == ["pages/whats_new.js", "core/whats_new_data.js", "core/whats_new_older.js"]


def test_the_browser_check_is_not_covered_by_the_window():
    source = (ROOT / "scripts" / "dev" / "browser_check.py").read_text(encoding="utf-8")
    assert "garage16_seen_version" in source and '"/whats-new"' in source
