"""raster.py — small, smooth pictures (LEDs, the logo, check marks) without an image library.

Tk's canvas draws without anti-aliasing: a 12 px circle has stairs. Here polygons are filled with exact
horizontal and 5-fold vertical coverage and written as a PNG with transparency, which Tk 8.6 reads. The
shapes live in a design grid and are drawn at the size the screen needs, so they stay sharp at any
Windows scaling. The pictures are tiny and cached (client/gui/theme.py image()), so plain Python is enough.
"""

from __future__ import annotations

import math
import re
import struct
import zlib
from dataclasses import dataclass
from typing import List, Sequence, Tuple

Point = Tuple[float, float]
_SUBROWS = 5


@dataclass(frozen=True)
class Shape:
    """Closed polygons filled together (even-odd: an inner polygon is a hole)."""
    polygons: Tuple[Tuple[Point, ...], ...]
    color: str
    opacity: float = 1.0


def circle(cx: float, cy: float, r: float, steps: int = 48) -> Tuple[Point, ...]:
    return tuple((cx + r * math.cos(2 * math.pi * i / steps), cy + r * math.sin(2 * math.pi * i / steps)) for i in range(steps))


def stroke(a: Point, b: Point, width: float) -> Tuple[Point, ...]:
    """A straight line with a thickness, as a polygon (square ends)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length * width / 2, dy / length * width / 2
    return ((a[0] - ux - uy, a[1] - uy + ux), (b[0] + ux - uy, b[1] + uy + ux),
            (b[0] + ux + uy, b[1] + uy - ux), (a[0] - ux + uy, a[1] - uy - ux))


def _rgb(color: str) -> Tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _coverage(shape: Shape, size: int, scale: float, width: int = 0) -> List[List[float]]:
    width = width or size
    rows = [[0.0] * width for _ in range(size)]
    edges = []
    for polygon in shape.polygons:
        points = [(x * scale, y * scale) for x, y in polygon]
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            if y0 != y1:
                edges.append((y0, x0, y1, x1) if y0 < y1 else (y1, x1, y0, x0))
    for sub in range(size * _SUBROWS):
        y = (sub + 0.5) / _SUBROWS
        crossings = sorted(x0 + (y - y0) * (x1 - x0) / (y1 - y0) for y0, x0, y1, x1 in edges if y0 <= y < y1)
        row = rows[sub // _SUBROWS]
        for left, right in zip(crossings[::2], crossings[1::2]):
            left, right = max(left, 0.0), min(right, float(width))
            for px in range(int(left), min(int(math.ceil(right)), width)):
                part = min(right, px + 1) - max(left, px)
                if part > 0:
                    row[px] += part / _SUBROWS
    return rows


def png(size: int, grid: float, shapes: Sequence[Shape], width: int = 0) -> bytes:
    """A PNG of `shapes`, whose coordinates run from 0 to `grid` over the height `size`; `width` (default: as
    wide as high) adds transparent room to the right — a picture with its own margin."""
    width = width or size
    pixels = [[(0.0, 0.0, 0.0, 0.0)] * width for _ in range(size)]      # premultiplied r, g, b, a
    for shape in shapes:
        r, g, b = _rgb(shape.color)
        for y, row in enumerate(_coverage(shape, size, size / grid, width)):
            for x, covered in enumerate(row):
                if covered <= 0:
                    continue
                a = min(covered, 1.0) * shape.opacity
                r0, g0, b0, a0 = pixels[y][x]
                keep = 1 - a
                pixels[y][x] = (r * a + r0 * keep, g * a + g0 * keep, b * a + b0 * keep, a + a0 * keep)
    raw = bytearray()
    for line in pixels:
        raw.append(0)
        for r, g, b, a in line:
            raw += bytes((round(r / a), round(g / a), round(b / a), round(a * 255))) if a > 0 else b"\0\0\0\0"

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")


# ------------------------------------------------------------------ the pictures (grid 16 unless said)

def rounded_rect(x0: float, y0: float, x1: float, y1: float, r: float, steps: int = 6) -> Tuple[Point, ...]:
    """A rectangle with round corners, as a polygon."""
    points: List[Point] = []
    for cx, cy, start in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(steps + 1):
            angle = math.radians(start + 90 * i / steps)
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return tuple(points)


def check_box(checked: bool, fill: str, edge: str, mark: str, ring: str = "") -> List[Shape]:
    """A check box of 16 × 16: an empty one, or one filled with a tick (grid 16). `ring` = the box in focus (a thicker edge)."""
    thick = 1.6 if ring else 1.1
    shapes = [Shape((rounded_rect(0.6, 0.6, 15.4, 15.4, 3.2),), fill),
              Shape((rounded_rect(0.4, 0.4, 15.6, 15.6, 3.4), rounded_rect(0.4 + thick, 0.4 + thick, 15.6 - thick, 15.6 - thick, 2.4)), ring or edge)]
    if checked:
        shapes.append(Shape((((3.4, 8.4), (4.9, 6.9), (7.0, 9.0), (11.4, 4.4), (12.9, 5.9), (7.0, 12.0)),), mark))
    return shapes


def chevron(color: str) -> List[Shape]:
    """A drop-down arrow: a thick V (grid 16)."""
    return [Shape((stroke((3.0, 5.6), (8.0, 10.6), 2.2),), color), Shape((stroke((13.0, 5.6), (8.0, 10.6), 2.2),), color)]


def led(color: str, glow: float) -> List[Shape]:
    """A lamp: the disc and, while it is lit, a halo around it (`glow` 0 … 1)."""
    shapes = [Shape((circle(8, 8, 8),), color, 0.16 * glow), Shape((circle(8, 8, 6.4),), color, 0.22 * glow)] if glow > 0 else []
    return shapes + [Shape((circle(8, 8, 4.6),), color)]


def check(color: str) -> List[Shape]:
    return [Shape((((2.0, 8.6), (3.8, 6.8), (6.5, 9.5), (12.2, 3.4), (14.0, 5.1), (6.6, 13.0)),), color)]


def cross(color: str) -> List[Shape]:
    return [Shape((stroke((4.2, 4.2), (11.8, 11.8), 2.4),), color), Shape((stroke((11.8, 4.2), (4.2, 11.8), 2.4),), color)]


def clock(color: str) -> List[Shape]:
    return [Shape((circle(8, 8, 6.6), circle(8, 8, 5.0)), color),
            Shape((stroke((8, 4.9), (8, 8), 1.5),), color), Shape((stroke((8, 8), (10.4, 9.4), 1.5),), color)]


def up(color: str) -> List[Shape]:
    return [Shape((((8, 1.8), (13.4, 7.6), (9.2, 7.6), (9.2, 14.2), (6.8, 14.2), (6.8, 7.6), (2.6, 7.6)),), color)]


def alert(color: str) -> List[Shape]:
    """A filled triangle with the exclamation mark cut out."""
    return [Shape((((8, 1.4), (15.2, 14.2), (0.8, 14.2)), ((7.1, 5.6), (8.9, 5.6), (8.6, 10.2), (7.4, 10.2)),
                   ((7.2, 11.3), (8.8, 11.3), (8.8, 12.8), (7.2, 12.8))), color)]


def _rect(x0: float, y0: float, x1: float, y1: float) -> Tuple[Point, ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _almond(half_width: float, half_height: float) -> Tuple[Point, ...]:
    """The outline of an eye (two arcs meeting in the corners), centred at (8, 8)."""
    top = [(8 + half_width * u, 8 - half_height * (1 - u * u) ** 0.9) for u in (i / 8 - 1 for i in range(17))]
    bottom = [(x, 16 - y) for x, y in reversed(top[1:-1])]
    return tuple(top + bottom)


def gear(color: str) -> List[Shape]:
    teeth: List[Point] = []
    for k in range(8):
        centre = k * math.pi / 4
        for offset, radius in ((-0.34, 5.6), (-0.2, 7.7), (0.2, 7.7), (0.34, 5.6)):
            teeth.append((8 + radius * math.cos(centre + offset), 8 + radius * math.sin(centre + offset)))
    return [Shape((tuple(teeth), circle(8, 8, 2.7)), color)]


def eye(color: str) -> List[Shape]:
    return [Shape((_almond(7.2, 4.6), _almond(5.4, 3.0)), color), Shape((circle(8, 8, 2.3),), color)]


def eye_off(color: str) -> List[Shape]:
    return eye(color) + [Shape((stroke((2.6, 13.4), (13.4, 2.6), 1.8),), color)]


def stopwatch(color: str) -> List[Shape]:
    return [Shape((circle(8, 9, 6.0), circle(8, 9, 4.3)), color), Shape((_rect(6.4, 1.2, 9.6, 2.8),), color),
            Shape((_rect(7.2, 2.6, 8.8, 3.6),), color), Shape((stroke((8, 9), (8, 5.9), 1.5),), color),
            Shape((stroke((8, 9), (10.2, 10.4), 1.5),), color)]


def bars(color: str) -> List[Shape]:
    return [Shape((_rect(1.8, 9.0, 5.0, 14.0),), color), Shape((_rect(6.4, 5.0, 9.6, 14.0),), color),
            Shape((_rect(11.0, 2.0, 14.2, 14.0),), color)]


def flag(color: str) -> List[Shape]:
    return [Shape((_rect(2.6, 1.6, 4.2, 14.6),), color),
            Shape((((4.2, 2.2), (13.4, 2.2), (10.8, 5.6), (13.4, 9.0), (4.2, 9.0)),), color)]


def folder(color: str) -> List[Shape]:
    return [Shape((((1.4, 3.2), (6.2, 3.2), (7.8, 5.0), (14.6, 5.0), (14.6, 13.4), (1.4, 13.4)),
                   _rect(2.9, 6.5, 13.1, 11.9)), color)]


def page(color: str) -> List[Shape]:
    return [Shape((((3.2, 1.4), (9.6, 1.4), (12.8, 4.6), (12.8, 14.6), (3.2, 14.6)), _rect(5.2, 7.0, 10.8, 8.2),
                   _rect(5.2, 9.6, 10.8, 10.8), _rect(5.2, 12.0, 8.6, 13.0)), color)]


def window(color: str) -> List[Shape]:
    """A window with a thick title bar: the way back from the compact view."""
    return [Shape((_rect(1.4, 2.4, 14.6, 13.6), _rect(2.9, 6.0, 13.1, 12.1)), color)]


def compact(color: str) -> List[Shape]:
    """A window with a small one inside its corner: switch to the compact view."""
    return [Shape((_rect(1.4, 2.4, 14.6, 13.6), _rect(2.9, 3.9, 13.1, 12.1)), color), Shape((_rect(7.2, 7.4, 11.6, 10.6),), color)]


def dot(color: str) -> List[Shape]:
    return [Shape((circle(8, 8, 2.6),), color)]


def reconnect(color: str) -> List[Shape]:
    """Two arrows chasing each other."""
    return [Shape((((8, 1.6), (12.2, 5.0), (9.0, 5.0), (9.0, 6.6), (7.0, 6.6), (7.0, 3.0)),), color),
            Shape((((8, 14.4), (3.8, 11.0), (7.0, 11.0), (7.0, 9.4), (9.0, 9.4), (9.0, 13.0)),), color)]


ICONS = {"check": check, "cross": cross, "clock": clock, "up": up, "alert": alert, "gear": gear, "eye": eye, "eye_off": eye_off,
         "stopwatch": stopwatch, "bars": bars, "flag": flag, "folder": folder, "page": page, "window": window,
         "compact": compact, "reconnect": reconnect, "dot": dot}

_PATH = re.compile(r'<path d="([^"]+)" fill="(#[0-9A-Fa-f]{6})"')
_POINT = re.compile(r"(-?\d+\.?\d*),(-?\d+\.?\d*)")


def shapes_from_svg(svg: str) -> List[Shape]:
    """The Garage16 icon (client/assets/garage16.svg: straight lines only, grid 64)."""
    return [Shape(tuple(tuple((float(x), float(y)) for x, y in _POINT.findall(part)) for part in d.split("Z") if _POINT.search(part)), fill)
            for d, fill in _PATH.findall(svg)]
