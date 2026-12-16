"""V1.0.6: the client's own fonts (client/assets/fonts, made by scripts/dev/build_client_fonts.py)."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / "client/assets/fonts"
EXPECTED = {
    "Garage16Display-Regular.ttf": ("Garage16 Display", "Regular", 400),
    "Garage16Display-Bold.ttf": ("Garage16 Display", "Bold", 700),
    "Garage16Mono-Regular.ttf": ("Garage16 Mono", "Regular", 400),
    "Garage16Mono-Bold.ttf": ("Garage16 Mono", "Bold", 700),
}


def _tables(data):
    count = struct.unpack(">H", data[4:6])[0]
    entries = (struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i]) for i in range(count))
    return {tag.decode(): data[offset:offset + length] for tag, _, offset, length in entries}


def _names(table):
    _, count, strings = struct.unpack(">HHH", table[:6])
    out = {}
    for i in range(count):
        platform, _, _, name_id, length, offset = struct.unpack(">6H", table[6 + 12 * i:18 + 12 * i])
        assert platform == 3
        out[name_id] = table[strings + offset:strings + offset + length].decode("utf-16-be")
    return out


def _characters(table):
    """The code points of the cmap (format 4: segments)."""
    found = set()
    for i in range(struct.unpack(">H", table[2:4])[0]):
        offset = struct.unpack(">I", table[8 + 8 * i:12 + 8 * i])[0]
        sub = table[offset:]
        if struct.unpack(">H", sub[:2])[0] != 4:
            continue
        segments = struct.unpack(">H", sub[6:8])[0] // 2
        ends = struct.unpack(f">{segments}H", sub[14:14 + 2 * segments])
        starts = struct.unpack(f">{segments}H", sub[16 + 2 * segments:16 + 4 * segments])
        for start, end in zip(starts, ends):
            found.update(range(start, end + 1))
    return found - {0xFFFF}


@pytest.mark.parametrize("filename", EXPECTED)
def test_each_file_is_a_font_windows_can_use(filename):
    data = (FONTS / filename).read_bytes()
    assert data[:4] == b"\x00\x01\x00\x00", "TrueType, not WOFF"
    tables = _tables(data)
    assert "glyf" in tables and "fvar" not in tables, "a fixed cut: GDI knows no variable fonts"
    family, style, weight = EXPECTED[filename]
    names = _names(tables["name"])
    assert (names[1], names[2]) == (family, style)
    assert struct.unpack(">H", tables["OS/2"][4:6])[0] == weight, "regular/bold are linked, nothing is emboldened artificially"


def test_every_character_the_window_draws_with_them_is_there():
    """Headings, buttons and values in the display font, times in the mono font. Symbols that are missing
    (✓, arrows) are drawn as pictures (client/gui/raster.py)."""
    from client.i18n_de import DE
    from client.tracks import VENUES

    texts = "".join(DE) + "".join(DE.values()) + "".join(name for name, _ in VENUES)
    needed = set(texts) | set("ÄÖÜäöüß·–—−…×éãç")
    display = _characters(_tables((FONTS / "Garage16Display-Bold.ttf").read_bytes())["cmap"])
    assert {c for c in needed if ord(c) not in display} == set()
    for filename in ("Garage16Mono-Regular.ttf", "Garage16Mono-Bold.ttf"):
        mono = _characters(_tables((FONTS / filename).read_bytes())["cmap"])
        assert {c for c in "0123456789:.+−–— ·" if ord(c) not in mono} == set()


def test_the_licence_is_respected():
    """SIL OFL 1.1: the texts travel along, and a modified version does not carry the reserved name "Plex"."""
    for filename in EXPECTED:
        names = _names(_tables((FONTS / filename).read_bytes())["name"])
        assert "plex" not in " ".join(names[i] for i in (1, 2, 3, 4, 6)).lower()
        assert names[0].startswith("Copyright") and "SIL Open Font License" in names[13]
    for licence in ("OFL-Garage16-Display.txt", "OFL-Garage16-Mono.txt"):
        text = (FONTS / licence).read_text(encoding="utf-8")
        assert "Copyright" in text and "SIL OPEN FONT LICENSE Version 1.1" in text and "Modified Version" in text
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Garage16 Display" in notices and "Garage16 Mono" in notices


def test_theme_spec_and_files_belong_together():
    pytest.importorskip("tkinter")
    from client.gui import theme
    from client.icon import asset

    assert set(theme.FONT_FILES) == set(EXPECTED) == {p.name for p in FONTS.glob("*.ttf")}
    assert all(asset(f"fonts/{name}") is not None for name in theme.FONT_FILES) and asset("garage16.svg") is not None
    assert theme.DISPLAY_FAMILIES[:2] == ("Garage16 Display", "Segoe UI") and theme.MONO_FAMILIES[:2] == ("Garage16 Mono", "Consolas")
