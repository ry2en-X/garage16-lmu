"""V1.1, overlays: the three compilations (all their overlays exist), their places, and the tab with them."""
from __future__ import annotations

import pytest

from client.overlays import presets, registry
from client.overlays.settings import OverlaySettings


def test_all_three_compilations_are_offered():
    assert registry.KEYS == ("delta", "inputs", "next_corner", "biggest_loss", "track_limits", "target", "stint", "strategy", "racing_line")
    assert [p.key for p in presets.offered(registry.KEYS)] == ["qualifying", "race", "training"]
    auto = OverlaySettings(by_session=True)
    assert presets.shown_keys(auto, 6, registry.KEYS) == ("delta", "next_corner", "track_limits")
    assert presets.shown_keys(auto, 11, registry.KEYS) == ("track_limits", "target", "stint", "strategy")
    assert presets.shown_keys(auto, 1, registry.KEYS) == ("delta", "inputs", "biggest_loss")
    assert presets.shown_keys(auto, None, registry.KEYS, editing=True) == registry.KEYS[:-1], "all of them can be arranged"
    assert presets.shown_keys(OverlaySettings(shown=("stint",)), 6, registry.KEYS, editing=True) == ("stint",)


@pytest.mark.parametrize("width, height", [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440)])
def test_at_their_first_places_no_overlay_covers_another_and_the_middle_stays_free(width, height):
    boxes = {}
    for kind in registry.OVERLAYS:
        w, h = kind.size
        x, y = width * kind.spot[0] - w / 2, height * kind.spot[1] - h / 2
        assert 0 <= x and x + w <= width and 0 <= y and y + h <= height, kind.key
        assert not (x < width * 0.6 and x + w > width * 0.4 and y < height * 0.6 and y + h > height * 0.4), f"{kind.key} is in the middle"
        boxes[kind.key] = (x, y, x + w, y + h)
    for a, one in boxes.items():
        for b, two in boxes.items():
            assert a >= b or one[2] <= two[0] or two[2] <= one[0] or one[3] <= two[1] or two[3] <= one[1], (a, b)


def test_the_windows_follow_the_session(tmp_path):
    from tests.client.test_v106_window import run_window
    from tests.client.test_v110_overlay_process import PROCESS

    run_window(tmp_path, PROCESS + """
        step(); save(OverlaySettings(by_session=True, source="my_best")); tell(settings_serial=1); step()
        assert list(overlays.windows) == ["track_limits", "target", "stint", "strategy"], "the made-up moment is a race"
        step(session=0, context_serial=4); assert list(overlays.windows) == ["delta", "inputs", "biggest_loss"]
        step(session=6, context_serial=2); assert list(overlays.windows) == ["delta", "next_corner", "track_limits"]
        step(session=11, context_serial=3); assert list(overlays.windows) == ["track_limits", "target", "stint", "strategy"]
        tell(edit=1, edit_serial=1); step(drive=False)
        assert len(overlays.windows) == 8 and all(w.editing for w in overlays.windows.values())
        assert all(float(w.window.attributes("-alpha")) == 1.0 for w in overlays.windows.values())
        tell(edit=0, edit_serial=2); step()
        assert list(overlays.windows) == ["track_limits", "target", "stint", "strategy"]
        print("WINDOW-OK")
    """)


@pytest.mark.parametrize("language, theme", [("de", "dark"), ("en", "light")])
def test_the_tab_with_compilations(tmp_path, language, theme):
    from tests.client.test_v106_window import run_window

    run_window(tmp_path, f"""
        i18n.use_language({language!r})
        from client.overlays.manager import OverlayManager
        class Never:
            def poll(self): return None
            def wait(self, timeout=None): return 0
        overlays = OverlayManager(popen=lambda *a, **k: Never())
        app = make(overlays=overlays)
        def look():
            window = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()][-1]
            tabs = [w for w in walk(window) if isinstance(w, ttk.Notebook)][0]
            page = tabs.nametowidget(tabs.select())
            boxes = [w for w in walk(page) if isinstance(w, ttk.Checkbutton)]
            assert len(boxes) == 9 + 2
            buttons = {{w["text"]: w for w in walk(page) if isinstance(w, ttk.Button)}}
            race = "Rennen" if {language!r} == "de" else "Race"
            buttons[race].invoke(); assert overlays.settings.shown == ("strategy", "stint", "target", "track_limits")
            assert [bool(b.instate(["selected"])) for b in boxes[:9]] == [False] * 4 + [True] * 4 + [False]
            boxes[9].invoke(); assert overlays.settings.by_session and all(b.instate(["disabled"]) for b in boxes[:9])
            boxes[9].invoke(); assert not overlays.settings.by_session and not boxes[0].instate(["disabled"])
            assert any(str(w["text"]).startswith(race + ": ") for w in walk(page) if isinstance(w, ttk.Label))
            app.root.update()
            for w in walk(page):
                if isinstance(w, (ttk.Label, ttk.Button, ttk.Checkbutton)) and w.winfo_viewable():
                    assert w.winfo_width() >= w.winfo_reqwidth(), w["text"]
            window.destroy(); app.root.after(50, app.root.quit)
        app.root.after(500, look)
        app.open_settings("overlays")
        app.root.mainloop()
        overlays.close()
        print("WINDOW-OK")
    """, GARAGE16_THEME=theme)
