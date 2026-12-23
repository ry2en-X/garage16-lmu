"""V1.0.6: the client speaks German and English (client/i18n.py, client/i18n_de.py)."""

from __future__ import annotations

import ast
import re
import types
from pathlib import Path

import pytest

from client import i18n
from client.i18n_de import DE

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER = re.compile(r"\{(\w+)\}")


@pytest.fixture(autouse=True)
def english_afterwards():
    yield
    i18n.use_language("en")


def _texts_in_code():
    """{text: where} of every t("…"), tp("…", "…") and N_("…") in the client; problems separately."""
    found, problems = {}, []
    for path in sorted((ROOT / "client").rglob("*.py")):
        if path.name in ("i18n.py", "i18n_de.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("t", "tp", "N_")):
                continue
            where = f"{path.relative_to(ROOT)}:{node.lineno}"
            for argument in node.args[:2 if node.func.id == "tp" else 1]:
                if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    found.setdefault(argument.value, where)
                elif isinstance(argument, (ast.JoinedStr, ast.BinOp)):
                    problems.append(f"{where}: a put-together text cannot be translated")
    return found, problems


def test_every_text_has_a_german_entry_and_no_entry_is_left_over():
    found, problems = _texts_in_code()
    assert problems == []
    assert {text: where for text, where in found.items() if text not in DE} == {}, "missing in client/i18n_de.py"
    assert [text for text in DE if text not in found] == [], "no longer used"


def test_both_languages_have_the_same_placeholders_and_no_entry_is_double():
    for english, german in DE.items():
        assert sorted(PLACEHOLDER.findall(english)) == sorted(PLACEHOLDER.findall(german)), english
        assert german.strip(), english
    tree = ast.parse((ROOT / "client/i18n_de.py").read_text(encoding="utf-8"))
    keys = [k.value for node in ast.walk(tree) if isinstance(node, ast.Dict) for k in node.keys]
    assert len(keys) == len(set(keys)), [k for k in set(keys) if keys.count(k) > 1]


def test_shared_words_are_the_websites():
    web = (ROOT / "web/js/core/i18n/de.js").read_text(encoding="utf-8")
    website = dict(re.findall(r'^  "([^"]+)": "([^"]*)",', web, re.M))
    for english in ("Race", "Qualifying", "Practice", "Warm-up", "LapTime Analyzer", "Stint Analyzer", "LMU invalidated the lap",
                    "Pit lane during the lap", "LMU does not count the lap", "LMU does not count the lap time", "Lap {0}"):
        assert DE[english] == website[english], english


def test_lookup_placeholders_and_plurals():
    assert i18n.t("Lap {0}", 12) == "Lap 12" and i18n.tp("{0} lap waiting", "{0} laps waiting", 1) == "1 lap waiting"
    i18n.use_language("de")
    assert i18n.t("Lap {0}", 12) == "Runde 12" and i18n.tp("{0} lap waiting", "{0} laps waiting", 0) == "0 Runden warten"
    assert i18n.t("A text nobody translated {0} {x}", 1) == "A text nobody translated 1 {x}", "English, never blank, never an exception"
    assert i18n._fill("{name}: {0} {1}", ("a",), {"name": "n"}) == "n: a {1}"


def test_standard_is_the_language_of_windows(monkeypatch):
    import ctypes

    monkeypatch.setattr(i18n.sys, "platform", "win32")
    for language_id, expected in ((0x0407, "de"), (0x0C07, "de"), (0x0409, "en"), (0x040C, "en")):
        kernel = types.SimpleNamespace(GetUserDefaultUILanguage=lambda language_id=language_id: language_id)
        monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=kernel), raising=False)
        assert i18n.use_language("auto") == expected
        assert i18n.use_language("de") == "de" and i18n.use_language("en") == "en", "a choice wins over Windows"
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(), raising=False)
    assert i18n.system_language() == "en"
    monkeypatch.setattr(i18n.sys, "platform", "linux")
    for name in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "de_AT.UTF-8")
    assert i18n.system_language() == "de"


def test_the_choice_is_saved_and_the_environment_wins(tmp_path, monkeypatch):
    import client.config as config

    monkeypatch.delenv("GARAGE16_LANGUAGE", raising=False)
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")
    assert i18n.language_setting() == "auto"
    config.CONFIG_PATH.write_text("{}", encoding="utf-8")
    i18n.save_language("de")
    assert i18n.load_language() == "de" and i18n.language() == "de"
    monkeypatch.setenv("GARAGE16_LANGUAGE", "en")
    assert i18n.load_language() == "en"
    with pytest.raises(ValueError):
        i18n.save_language("fr")


# Keyword arguments and attributes that show a text to the driver (a button, label, tooltip, title, box, banner).
VISIBLE_KEYWORDS = {"text", "title", "label", "tooltip", "message", "detail", "prompt", "placeholder", "caption", "heading"}
WORDS = re.compile(r"[A-Za-zÄÖÜäöüß]{2,}\s+[A-Za-zÄÖÜäöüß]{2,}")
ONE_WORD = re.compile(r"[A-Z][a-zäöüß]{2,}")


def _untranslated_parts(value):
    """The literal parts of a shown value that are NOT inside t()/tp()/N_(): what a German driver would still see in English."""
    parts = []
    skip = set()
    for node in ast.walk(value):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("t", "tp", "N_"):
            skip.update(id(child) for child in ast.walk(node))
    for node in ast.walk(value):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            parts.append(node.value)
    return parts


def _looks_like_text(part: str) -> bool:
    return bool(WORDS.search(part)) or bool(ONE_WORD.fullmatch(part.strip()))


def test_no_text_the_driver_sees_is_left_in_english():
    """A visible text (text=, title=, a message box, a label or tooltip attribute) must go through t()/tp()/N_()."""
    problems = []
    for path in sorted((ROOT / "client").rglob("*.py")):
        if path.name in ("i18n.py", "i18n_de.py"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        shown = []
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg in VISIBLE_KEYWORDS:
                shown.append(node.value)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith("show") \
                    or isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith("showinfo"):
                shown.extend(node.args[:2])
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute) and target.attr in VISIBLE_KEYWORDS:
                        shown.append(node.value)
        for value in shown:
            for part in _untranslated_parts(value):
                if _looks_like_text(part):
                    problems.append(f"{path.relative_to(ROOT)}:{value.lineno}: {part!r}")
    assert problems == []


def test_banners_are_translated_as_one_text_and_the_log_stays_english():
    from client import update_notice

    i18n.use_language("de")
    banner = update_notice.update_required_notice("1.0.6", None)
    assert i18n.t(banner.text, *banner.args) == (
        "Eine neue Version von Garage16 (v1.0.6 oder neuer) ist nötig. Bitte aktualisiere Garage16, um den Server weiter zu nutzen. "
        "Deine aufgezeichneten Runden bleiben erhalten und werden nach dem Update hochgeladen. "
        "Frage bei dem nach, der deinen Garage16-Server betreibt, um die neue Version zu bekommen."
    )
    available = update_notice.update_available_notice("1.0.9", "https://example.org/garage16")
    assert i18n.t(available.text, *available.args).startswith("Garage16 v1.0.9 ist verfügbar.")
    assert available.action == "download", "the link stays a button, not part of the text"
    # The log file and the server check's plain notice text stay English, whatever the window language is
    assert update_notice.format_update_required_message("1.0.6", None).startswith("A new version of Garage16 (v1.0.6 or newer)")
    assert "Ask whoever runs your Garage16 server for the new version." in update_notice.format_update_required_message(None, None)


def test_migration_banner_is_keyed_and_the_log_text_is_english():
    from client.config import ClientConfig
    from client.migration import _outcome

    config = ClientConfig(api_url="https://old.example.org", auth_token="a", client_secret="b")
    result = _outcome(config, "This server reported moving to {0}, but that address isn't responding — staying on the current connection.",
                      "https://new.example.org")
    assert result.message.startswith("This server reported moving to https://new.example.org")
    i18n.use_language("de")
    assert i18n.t(result.key, *result.key_args).startswith("Dieser Server meldet einen Umzug nach https://new.example.org")
    assert result.message.startswith("This server"), "the log keeps the English text"
