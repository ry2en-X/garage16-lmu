"""scripts/dev/build_client_fonts.py — makes the desktop client's .ttf files from web/fonts/*.woff2.

Windows (GDI, which Tk draws with) cannot read .woff2, so the client carries plain .ttf files in
client/assets/fonts/. They are committed; this script only documents how they were made and is needed
again only if the web fonts change. fontTools and brotli are NOT dependencies of this project — run it
from a throw-away environment:

    python -m venv /tmp/fonts && /tmp/fonts/bin/pip install fonttools brotli
    /tmp/fonts/bin/python scripts/dev/build_client_fonts.py

What it changes, and why the families get their own names:
  * Oswald is a variable font; GDI only knows fixed cuts. Two are cut out of it (weight 500 and 600) and
    linked as the Regular and Bold of ONE family, which is how GDI (and Tk's weight="bold") finds them.
  * IBM Plex Mono 400 and 600 become the Regular and Bold of one family the same way.
  * Both are modified versions under the SIL Open Font License. "Plex" is a Reserved Font Name of IBM, so
    a modified version must not carry it. Own names also keep GDI from picking another Oswald or Plex that
    happens to be installed on the PC.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "web" / "fonts"
TARGET = ROOT / "client" / "assets" / "fonts"

DISPLAY = "Garage16 Display"
MONO = "Garage16 Mono"

# (source file, variable weight or None, family, style, file written)
CUTS = (
    ("oswald-latin-wght.woff2", 500, DISPLAY, "Regular", "Garage16Display-Regular.ttf"),
    ("oswald-latin-wght.woff2", 600, DISPLAY, "Bold", "Garage16Display-Bold.ttf"),
    ("ibm-plex-mono-latin-400.woff2", None, MONO, "Regular", "Garage16Mono-Regular.ttf"),
    ("ibm-plex-mono-latin-600.woff2", None, MONO, "Bold", "Garage16Mono-Bold.ttf"),
)
ORIGIN = {
    DISPLAY: "Modified version of Oswald 4.103 (The Oswald Project Authors): Latin subset, fixed weight, renamed.",
    MONO: "Modified version of a monospaced typeface by IBM Corp. (2.3): Latin subset, converted, renamed.",
}


def build() -> None:
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    TARGET.mkdir(parents=True, exist_ok=True)
    for source, weight, family, style, filename in CUTS:
        font = TTFont(SOURCE / source, recalcTimestamp=False)
        if weight is not None:
            font = instantiateVariableFont(font, {"wght": weight}, inplace=False)
            font.recalcTimestamp = False
        if "STAT" in font:
            del font["STAT"]            # describes the variable family it no longer is
        bold = style == "Bold"
        names = font["name"]
        copyright_line, licence_url = names.getDebugName(0), names.getDebugName(14)
        names.names = []
        postscript = filename.rsplit(".", 1)[0]
        for name_id, text in {
            0: copyright_line,
            1: family,
            2: style,
            3: f"V1.0.6;G16;{postscript}",
            4: family if not bold else f"{family} Bold",
            5: "Version 1.006",
            6: postscript,
            10: ORIGIN[family],
            13: "This Font Software is licensed under the SIL Open Font License, Version 1.1.",
            14: licence_url,
        }.items():
            names.setName(text, name_id, 3, 1, 0x409)
        # Style linking: GDI asks for 400 or 700 and would embolden a "600" artificially
        os2 = font["OS/2"]
        os2.usWeightClass = 700 if bold else 400
        os2.fsSelection = (os2.fsSelection & ~0b1100001) | (0b0100000 if bold else 0b1000000)
        font["head"].macStyle = 1 if bold else 0
        font.flavor = None
        font.save(TARGET / filename)
        print(f"{filename}: {(TARGET / filename).stat().st_size} bytes")


if __name__ == "__main__":
    try:
        build()
    except ModuleNotFoundError as exc:
        sys.exit(f"{exc} — see the instructions at the top of this file.")
