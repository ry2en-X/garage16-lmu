"""V1.0.6: the client's look — readable colours, one stylesheet, the Windows calls, the pictures."""

from __future__ import annotations

import ctypes
import re
import struct
import types
import zlib
from pathlib import Path

import pytest

pytest.importorskip("tkinter")

from client.gui import raster, theme, windows  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a, b):
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT], ids=lambda p: p.name)
def test_every_text_colour_is_readable_on_every_surface(palette):
    """WCAG AA: 4.5:1 for text, 3:1 for lamps, bars and the borders of controls."""
    surfaces = {name: getattr(palette, name) for name in ("bg", "panel", "raised", "field")}
    for text in ("text", "muted", "signal_text", "valid", "gold", "best"):
        for name, surface in surfaces.items():
            assert contrast(getattr(palette, text), surface) >= 4.5, f"{text} on {name}: {contrast(getattr(palette, text), surface):.2f}"
    for button in ("signal", "signal_hover"):
        assert contrast(palette.on_signal, getattr(palette, button)) >= 4.5, button
    for shape in ("signal", "valid_fill", "gold_fill", "best", "off", "outline"):
        for name in ("bg", "panel", "field"):
            assert contrast(getattr(palette, shape), surfaces[name]) >= 3, f"{shape} on {name}"


def test_both_palettes_are_the_websites():
    """V1.0.7: the website has the light theme too — the same colours in both programs."""
    css = (ROOT / "web/css/styles.css").read_text(encoding="utf-8")
    light = css.index(':root[data-theme="light"]')
    for palette, block in ((theme.DARK, css[:light]), (theme.LIGHT, css[light:css.index("}", light)])):
        variables = {name: value.upper() for name, value in re.findall(r"--([a-z-]+): (#[0-9A-Fa-f]{6});", block)}
        for token, variable in {"bg": "asphalt", "panel": "panel", "raised": "panel-raised", "hairline": "hairline", "text": "text",
                                "muted": "text-muted", "signal": "signal", "valid": "valid", "gold": "gold", "best": "best",
                                "signal_hover": "signal-hover"}.items():
            assert getattr(palette, token) == variables[variable], (palette.name, token)
    assert ".sector--best { color: var(--best);" in css


def test_auto_follows_windows_and_is_dark_where_windows_does_not_say(monkeypatch):
    for light, expected in ((True, theme.LIGHT), (False, theme.DARK), (None, theme.DARK)):
        monkeypatch.setattr(windows, "prefers_light", lambda light=light: light)
        assert theme.resolve("auto") is expected
    monkeypatch.setattr(windows, "prefers_light", lambda: True)
    assert theme.resolve("dark") is theme.DARK and theme.resolve("light") is theme.LIGHT


def test_the_choice_is_kept_in_the_client_configuration(tmp_path, monkeypatch):
    import client.config as config

    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")
    assert theme.mode_setting() == "auto", "nothing saved yet"
    config.CONFIG_PATH.write_text('{"api_url": "https://x", "auth_token": "t", "client_secret": "s"}', encoding="utf-8")
    theme.save_mode("light")
    assert theme.mode_setting() == "light" and config.read_setting("auth_token") == "t"
    config.write_setting("theme", "pink")
    assert theme.mode_setting() == "auto", "an unknown value is ignored"
    with pytest.raises(ValueError):
        theme.save_mode("pink")


def test_windows_code_does_not_style_widgets_by_hand():
    """Colours and fonts belong into theme.py: no colour value and no font tuple anywhere else in client/gui."""
    for path in (ROOT / "client/gui").glob("*.py"):
        if path.name != "theme.py":
            source = path.read_text(encoding="utf-8")
            assert not re.search(r"""["']#[0-9A-Fa-f]{6}["']""", source), path.name
            assert not re.search(r"font=\(", source), path.name


# ------------------------------------------------------------------ the Windows calls, with a fake Windows

class FakeDll:
    """Records calls. A name that is not in `answers` does not exist, like on an old Windows."""

    def __init__(self, calls, **answers):
        self._calls, self._answers = calls, answers

    def __getattr__(self, name):
        if name.startswith("_") or name not in self._answers:
            raise AttributeError(name)
        answer = self._answers[name]

        def function(*args):
            plain = tuple(a.value if isinstance(a, (ctypes.c_void_p, ctypes.c_wchar_p)) else a for a in args)
            self._calls.append((name, plain))
            return answer(*plain) if callable(answer) else answer

        self.__dict__[name] = function
        return function


@pytest.fixture
def fake_windows(monkeypatch):
    calls = []

    def install(**dlls):
        calls.clear()
        monkeypatch.setattr(windows.sys, "platform", "win32")
        monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(**{k: FakeDll(calls, **v) for k, v in dlls.items()}), raising=False)
        return calls

    return install


def _signed(value):
    return value - 2 ** 64 if value and value > 2 ** 63 else value


def test_dpi_awareness_prefers_per_monitor_v2_and_falls_back(fake_windows):
    calls = fake_windows(user32={"SetProcessDpiAwarenessContext": 1})
    assert windows.enable_dpi_awareness() == "per-monitor-v2"
    assert _signed(calls[0][1][0]) == -4
    fake_windows(user32={"SetProcessDpiAwarenessContext": lambda context: int(_signed(context) == -3)})
    assert windows.enable_dpi_awareness() == "per-monitor"
    fake_windows(user32={}, shcore={"SetProcessDpiAwareness": 0})          # Windows 8.1
    assert windows.enable_dpi_awareness() == "per-monitor"
    fake_windows(user32={"SetProcessDPIAware": 1})                         # Windows 7
    assert windows.enable_dpi_awareness() == "system"
    fake_windows(user32={})
    assert windows.enable_dpi_awareness() == ""


class FakeWindow:
    def wm_frame(self):
        return "0x2a"


def test_the_screen_scaling_comes_from_the_windows_own_monitor(fake_windows):
    fake_windows(user32={"GetDpiForWindow": lambda handle: 144 if handle == 42 else 0, "GetDpiForSystem": 96})
    assert windows.dpi_of(FakeWindow()) == 144
    fake_windows(user32={"GetDpiForWindow": 0, "GetDpiForSystem": 120})
    assert windows.dpi_of(FakeWindow()) == 120
    fake_windows(user32={})
    assert windows.dpi_of(FakeWindow()) is None


def test_a_window_that_is_still_dragged_is_recognised(fake_windows):
    fake_windows(user32={"GetAsyncKeyState": lambda button: 0x8000 if button == 1 else 0})
    assert windows.mouse_button_is_down() is True
    fake_windows(user32={"GetAsyncKeyState": 1})          # pressed some time ago, not now
    assert windows.mouse_button_is_down() is False
    fake_windows(user32={})
    assert windows.mouse_button_is_down() is False


def test_title_bar_is_coloured_and_old_windows_gets_the_old_attribute(fake_windows):
    def set_attribute(handle, attribute, _pointer, size):
        assert handle == 42 and size == 4
        return 0 if attribute == 19 else -2147024809

    calls = fake_windows(dwmapi={"DwmSetWindowAttribute": set_attribute}, user32={"GetForegroundWindow": 42, "SendMessageW": 0})
    assert windows.style_title_bar(FakeWindow(), True, "#1B1F23", "#ECEDEE") is True
    assert [c[1][1] for c in calls if c[0] == "DwmSetWindowAttribute"] == [20, 19, 35, 36]
    assert [c[1][2] for c in calls if c[0] == "SendMessageW"] == [0, 1], "repainted, and left as the active window"
    assert windows._colorref("#1B1F23") == 0x231F1B
    fake_windows(dwmapi={}, user32={})
    assert windows.style_title_bar(FakeWindow(), True, "#1B1F23", "#ECEDEE") is False


def test_fonts_are_loaded_privately_and_only_once(fake_windows, monkeypatch):
    monkeypatch.setattr(windows, "_loaded_fonts", set())
    calls = fake_windows(gdi32={"AddFontResourceExW": lambda path, flags, reserved: int("broken" not in path)})
    assert windows.load_private_fonts([Path("a.ttf"), Path("broken.ttf")]) == 1
    assert calls[0] == ("AddFontResourceExW", ("a.ttf", 0x10, None)), "FR_PRIVATE: nothing is installed"
    assert windows.load_private_fonts([Path("a.ttf")]) == 1 and len(calls) == 2


def test_reduced_animations_of_windows_are_respected(fake_windows):
    def parameters(action, _param, pointer, _flags):
        assert action == 0x1042
        pointer._obj.value = 0
        return 1

    fake_windows(user32={"SystemParametersInfoW": parameters})
    assert windows.animations_enabled() is False
    fake_windows(user32={})
    assert windows.animations_enabled() is True


def test_nothing_happens_away_from_windows(monkeypatch):
    monkeypatch.setattr(windows.sys, "platform", "linux")
    assert windows.enable_dpi_awareness() == "" and windows.load_private_fonts([Path("a.ttf")]) == 0
    assert windows.dpi_of(FakeWindow()) is None and windows.prefers_light() is None and windows.animations_enabled() is True
    assert windows.style_title_bar(FakeWindow(), True, "#000000", "#FFFFFF") is False


def test_only_the_tk_process_is_prepared_not_the_analysis_window():
    """The pywebview analysis window stays as it was: the DPI call comes after its early exit."""
    main = (ROOT / "client/main.py").read_text(encoding="utf-8")
    assert main.index("raise SystemExit(run_analysis_window(") < main.index("    prepare_process()") < main.index("config = load_config(force_setup")
    assert "prepare_process" not in (ROOT / "client/analysis_window.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------ pictures

def _pixels(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    size = struct.unpack(">I", data[16:20])[0]
    position, body = 8, b""
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        if kind == b"IDAT":
            body += data[position + 8:position + 8 + length]
        position += 12 + length
    raw = zlib.decompress(body)
    stride = size * 4 + 1
    return size, lambda x, y: tuple(raw[y * stride + 1 + x * 4:y * stride + 5 + x * 4])


def test_a_lamp_is_round_smooth_and_transparent_outside():
    size, at = _pixels(raster.png(20, 16, raster.led("#4CA771", 0)))
    assert size == 20 and at(10, 10) == (0x4C, 0xA7, 0x71, 255) and at(0, 0)[3] == 0
    edge = {at(x, 10)[3] for x in range(20)} - {0, 255}
    assert edge, "half covered pixels at the edge: anti-aliased"


def test_icons_and_the_logo_can_be_drawn():
    for name, draw in raster.ICONS.items():
        _, at = _pixels(raster.png(32, 16, draw("#FFFFFF")))
        covered = sum(at(x, y)[3] for x in range(32) for y in range(32)) / 255
        assert 60 < covered < 700, name
    shapes = raster.shapes_from_svg((ROOT / "client/assets/garage16.svg").read_text(encoding="utf-8"))
    assert [s.color for s in shapes] == ["#14171A", "#E0472B", "#E0472B"]
    _, at = _pixels(raster.png(64, 64, shapes))
    assert at(23, 40) == (0xE0, 0x47, 0x2B, 255), "the 1"
    assert at(43, 41) == (0x14, 0x17, 0x1A, 255), "the hole of the 6"
    assert at(1, 1)[3] == 0, "cut corner"
