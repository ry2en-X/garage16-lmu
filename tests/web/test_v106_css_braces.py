"""V1.0.6 WP-11 (A1) — the braces of web/css/styles.css are balanced and no version section sits inside an @media.

V1.0.5 forgot one `}` after `.best-table__car` and V1.0.6 WP-3 closed it only after ALL the V1.0.5 rules, so for a
release every V1.0.5 rule applied only up to 700 px (Desktop: white "?" buttons, a 24 px goal bar ...)."""
from __future__ import annotations

import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[2] / "web" / "css" / "styles.css"
SECTION = re.compile(r"/\*\s*-{2,}\s*V1\.\d+\.\d+")


def _depths():
    """(line number, depth before the line, text) with comments and strings blanked (a `{` in a comment does not count)."""
    text = CSS.read_text(encoding="utf-8")
    plain = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    plain = re.sub(r"\"[^\"\n]*\"|'[^'\n]*'", '""', plain)
    depth, out = 0, []
    original = text.splitlines()
    for number, line in enumerate(plain.splitlines(), start=1):
        out.append((number, depth, original[number - 1]))
        depth += line.count("{") - line.count("}")
        assert depth >= 0, f"styles.css line {number}: a `}}` without its `{{`"
    return out, depth


def test_braces_are_balanced():
    _, end = _depths()
    assert end == 0, f"styles.css ends {end} brace(s) deep"


def test_no_version_section_starts_inside_a_block():
    inside = [(n, text.strip()[:70]) for n, depth, text in _depths()[0] if SECTION.match(text.strip()) and depth != 0]
    assert not inside, f"version section(s) inside an @media or rule: {inside}"


def test_the_collapsible_boxes_draw_their_own_arrow():
    """A12: `display: flex` on a <summary> removes the browser's triangle; the filter box and the driver's track
    groups draw one instead (closed and open)."""
    text = CSS.read_text(encoding="utf-8")
    for box in (".board-filterbox", ".driver-records__group"):
        assert f"{box} > summary::before" in text, box
        assert f"{box}[open] > summary::before" in text, box
