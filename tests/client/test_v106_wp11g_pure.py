"""V1.0.6 WP-11g: what needs no window — a damaged settings file, the arithmetic of window places, the pictures,
the lines of the activity list and the words."""

from __future__ import annotations

import struct

import pytest

import client.config as client_config
from client import secret_store
from client.config import ClientConfig, load_config
from client.gui import feed, placement, raster
from client.i18n_de import DE


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    config_dir = tmp_path / ".lmu_garage"
    config_dir.mkdir()
    monkeypatch.setattr(client_config, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(client_config, "CONFIG_PATH", config_dir / "client_config.json")
    for name in ("GARAGE16_AUTH_TOKEN", "GARAGE16_CLIENT_SECRET", "GARAGE16_API_URL"):
        monkeypatch.delenv(name, raising=False)
    return config_dir / "client_config.json"


# ---------------------------------------------------------------- B25: a damaged client_config.json

@pytest.mark.parametrize("content", [b'{"auth_token": "caf\xe9"', b"\xff\xfe\x00garbage", b"[]", b"null", b'{"auth_token": "x", ', b""],
                         ids=["not-utf8-json", "binary", "json-list", "json-null", "cut-off", "empty"])
def test_a_damaged_settings_file_is_kept_aside_and_the_sign_in_opens(config_file, content):
    config_file.write_bytes(content)
    asked = []

    def sign_in(default_url):
        asked.append(default_url)
        return ClientConfig(api_url="https://g.example", auth_token="t", client_secret="s")

    config = load_config(setup_ui=sign_in)                  # before: UnicodeDecodeError, the client did not start
    assert asked and config.auth_token == "t"
    kept = config_file.with_name(config_file.name + ".broken")
    assert kept.read_bytes() == content, "the damaged file is kept for the driver"
    assert client_config._from_file().auth_token == "t", "and the new sign-in is saved in a fresh file"


def test_a_file_that_is_only_foreign_or_incomplete_is_not_called_damaged(config_file, monkeypatch):
    config_file.write_text('{"api_url": "https://g.example"}', encoding="utf-8")        # valid JSON, no credentials
    assert client_config._from_file() is None
    assert config_file.exists() and not config_file.with_name(config_file.name + ".broken").exists()

    def foreign(_value):
        raise secret_store.SecretUnavailable()

    config_file.write_text('{"auth_token": "a", "client_secret": "b"}', encoding="utf-8")
    monkeypatch.setattr(secret_store, "unprotect", foreign)
    assert client_config._from_file() is None
    assert config_file.exists(), "credentials of another PC: connect again, the file (with its settings) stays"


def test_the_broken_file_is_not_the_end_if_it_cannot_be_moved(config_file, monkeypatch):
    config_file.write_bytes(b"\xff\xff")
    monkeypatch.setattr(client_config.os, "replace", lambda *a, **k: (_ for _ in ()).throw(PermissionError("locked")))
    assert client_config._from_file() is None               # still no crash


def test_an_unreadable_file_is_not_moved(config_file, monkeypatch):
    config_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(type(config_file), "read_text", lambda self, *a, **k: (_ for _ in ()).throw(OSError("denied")))
    assert client_config._from_file() is None
    assert config_file.exists()


# ---------------------------------------------------------------- B2: a window is placed completely on a screen

MAIN = (0, 0, 1366, 728)               # the work area (the taskbar is below)
SECOND = (-1920, 0, 0, 1040)


def test_a_dialog_is_pushed_up_and_left_until_it_lies_on_the_screen():
    assert placement.fit(600, 500, 100, 400, [MAIN]) == (100, 228)          # its bottom edge was at 900
    assert placement.fit(600, 500, 1000, 100, [MAIN]) == (766, 100)
    assert placement.fit(600, 500, -50, -20, [MAIN]) == (0, 0)
    assert placement.fit(600, 500, 100, 100, [MAIN]) == (100, 100), "what lies on the screen stays"


def test_a_dialog_taller_than_the_screen_starts_at_its_top_corner():
    assert placement.fit(600, 900, 100, 300, [MAIN]) == (100, 0), "its top bar and buttons first — the content scrolls"


def test_the_screen_is_the_one_the_dialog_is_mostly_on():
    assert placement.fit(600, 500, -300, 700, [MAIN, SECOND]) == (-600, 540)
    assert placement.fit(600, 500, 1300, 100, [MAIN, SECOND]) == (766, 100)
    assert placement.screen_for((-1900, 0, -1300, 500), [MAIN, SECOND]) == SECOND


# ---------------------------------------------------------------- B14/B16/B17: pictures

def _png_size(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def test_a_picture_can_be_wider_than_high_with_room_on_the_right():
    data = raster.png(18, 16, raster.check_box(True, "#C2341B", "#C2341B", "#FFFFFF"), width=26)
    assert _png_size(data) == (26, 18)
    assert _png_size(raster.png(18, 16, raster.check("#000000"))) == (18, 18), "square as before"


def test_the_check_box_and_the_arrow_have_pixels_where_they_should():
    import zlib

    def pixels(data, width, height):
        position, chunks = 8, b""
        while position < len(data):
            length, kind = struct.unpack(">I4s", data[position:position + 8])
            if kind == b"IDAT":
                chunks += data[position + 8:position + 8 + length]
            position += 12 + length
        raw = zlib.decompress(chunks)
        stride = 1 + width * 4
        return [[tuple(raw[y * stride + 1 + x * 4:y * stride + 5 + x * 4]) for x in range(width)] for y in range(height)]

    on = pixels(raster.png(32, 16, raster.check_box(True, "#C2341B", "#C2341B", "#FFFFFF")), 32, 32)
    off = pixels(raster.png(32, 16, raster.check_box(False, "#FFFFFF", "#78808A", "#FFFFFF")), 32, 32)
    assert on[19][14][:3] == (255, 255, 255), "a white tick …"
    assert on[8][16][:3] == (194, 52, 27), "… in the red box"
    assert off[19][14][:3] == (255, 255, 255) and off[16][1][:3] == (120, 128, 138), "an empty box: white inside, a grey edge"
    arrow = pixels(raster.png(32, 16, raster.chevron("#14171A")), 32, 32)
    assert arrow[20][16][3] > 200 and arrow[2][2][3] == 0, "a V that points down: solid at the bottom middle, empty in the corner"


# ---------------------------------------------------------------- B13/B15: the lines of the activity list

def _entry(kind, state):
    return feed.FeedEntry("12:00", "Lap 3 · 2:05.386", kind, "a.json", state)


@pytest.mark.parametrize("state", ["waiting", "uploading", "uploaded", "rejected"])
def test_a_lap_that_does_not_count_keeps_its_red_cross_whatever_the_upload_says(state):
    assert _entry("lap_invalid", state).look()[:2] == ("cross", "signal_text")       # before: a green tick once uploaded


def test_the_words_of_an_uploaded_valid_lap_are_left_to_the_green_tick():
    assert _entry("lap", "uploaded").shown() == "Lap 3 · 2:05.386" and _entry("lap", "uploaded").look()[:2] == ("check", "valid")
    assert _entry("lap_best", "uploaded").shown() == "Lap 3 · 2:05.386"
    assert _entry("lap", "waiting").shown().endswith("Waiting to upload"), "what is not obvious from the picture stays in words"
    assert _entry("lap_invalid", "uploaded").shown().endswith("Uploaded"), "an invalid lap has no tick: the words say it is uploaded"
    assert _entry("lap", None).shown() == "Lap 3 · 2:05.386"


# ---------------------------------------------------------------- B24: words

def test_the_german_client_says_session_and_garage16_best():
    text = " ".join(DE.values())
    assert "Sitzung" not in text and "Garage16-Bestzeit" not in text
    assert DE["Session"] == "Session" and "Garage16 Best" in DE["New Garage16 best: {0}!"]


def test_the_shared_memory_is_explained_where_it_is_first_named():
    explained = [de for en, de in DE.items() if "shared memory" in en and "appears once a session is loaded" in en]
    assert explained and all("Schnittstelle" in de for de in explained)


def test_the_old_product_name_is_gone_from_the_console_assistant():
    from pathlib import Path

    assert "LMU Garage" not in (Path(client_config.__file__).read_text(encoding="utf-8"))
    assert "=== Garage16 — first-time setup ===" in DE
