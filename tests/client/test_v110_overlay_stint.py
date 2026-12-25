"""V1.1, overlay "Stint": level, consistency and fuel as the rest of Garage16 counts them, from clean laps only."""
from __future__ import annotations

from statistics import median

import pytest

from client.overlays import stint
from client.overlays.shared import PITS
from client.overlays.view import View
from tests.client.overlay_laps import Car, pair

PACE = [107.3, 108.4, 109.5, 110.5, 111.6, 112.7, 113.7, 114.8]
TIMES = [101.2, 100.9, 101.05, 100.8, 101.3, 100.7, 101.0]


def test_levels_and_constants_are_the_servers():
    from server.references import ohne_speed

    assert stint.SOURCE_NAME == ohne_speed.SOURCE_NAME
    assert stint.LEVELS == tuple(ohne_speed.LEVELS[p] for p in ohne_speed.PERCENTS)
    for tenth in range(1060, 1170):
        ours, theirs = stint.pace_level(tenth / 10, PACE), ohne_speed.race_pace_level(tenth / 10, PACE)
        assert (ours["level"], ours["next_level"]) == (theirs["level"], theirs["next_level"])
        assert ours["seconds_to_next"] == (None if theirs["seconds_to_next"] is None else pytest.approx(theirs["seconds_to_next"], abs=1e-3))


def test_the_consistency_is_the_stint_analyzers():
    from server.analysis.stints import theil_sen

    fit = theil_sen(list(range(len(TIMES))), TIMES)
    rest = [value - (fit["intercept"] + fit["slope"] * i) for i, value in enumerate(TIMES)]
    expected = 1.4826 * median(abs(v - median(rest)) for v in rest)
    assert stint.consistency(TIMES) == pytest.approx(expected, abs=0.002)
    assert stint.consistency(TIMES[:3]) is None


def test_only_clean_laps_count_and_the_pits_begin_a_new_stint():
    fast, slow = pair("close")[1], pair("late")[0]
    car, view = Car(), View()
    seen = []

    def drive(states):
        for state in states:
            view.take(state, state.et)
            seen.append(state)
    drive(car.run_up(fast))
    for lap in (fast, slow, fast):
        drive(car.lap(lap, burn=3.0, drain=0.025))
    drive(car.lap(fast, burn=3.0, drain=0.025, invalidated=1))              # LMU does not count it
    drive(car.lap(fast, burn=3.0, drain=0.025, count_lap_flag=1))           # nor this one
    drive(car.lap(slow, burn=3.0, drain=0.025, count_lap_flag=2))
    drive(car.lap(fast))                                                    # (over the line)
    laps = view.stint.laps
    assert [round(lap.time, 1) for lap in laps] == [round(x.lap_time, 1) for x in (fast, slow, fast, slow)]
    for lap, truth in zip(laps, (fast, slow, fast, slow)):
        assert lap.time == pytest.approx(truth.lap_time, abs=0.05)
        assert lap.fuel == pytest.approx(3.0, abs=0.01) and lap.energy == pytest.approx(2.5, abs=0.01)
    summary = view.stint.summary()
    assert summary.laps == 4 and summary.fuel == pytest.approx(3.0, abs=0.01)
    assert summary.median == pytest.approx((fast.lap_time + slow.lap_time) / 2, abs=0.05)

    view.take(seen[-1]._replace(et=seen[-1].et + 0.02, hidden=PITS), 0.0)
    assert view.stint.summary() is None
    drive(car.lap(fast, in_pits=True))
    drive(car.lap(fast, in_pits=False))                                     # still the out lap
    assert view.stint.laps == []


def test_lmus_own_time_replaces_the_measured_one_and_a_stale_one_does_not():
    lap = pair("close")[1]
    car, view = Car(), View()
    for state in car.run_up(lap):
        view.take(state, state.et)
    for state in car.lap(lap, last_lap_time=0.0):
        view.take(state, state.et)
    for index, state in enumerate(car.lap(lap, last_lap_time=250.0)):       # the time of some other lap
        view.take(state, state.et)
    assert view.stint.laps[0].time == pytest.approx(lap.lap_time, abs=0.05)
    for index, state in enumerate(car.lap(lap, last_lap_time=round(lap.lap_time + 0.013, 3))):
        view.take(state, state.et)
    assert view.stint.laps[-1].time == round(lap.lap_time + 0.013, 3)


def test_a_slow_lap_is_left_out_as_the_analyzer_does():
    view = View()
    view.stint.laps = [stint.Lap(t, 3.0, None) for t in (100.0, 100.4, 140.0, 100.2)]
    summary = view.stint.summary()
    assert summary.laps == 3 and summary.median == 100.2 and summary.energy is None


def test_the_server_sends_the_race_pace_of_this_track_and_class(client):
    from datetime import date, datetime

    from server.core.database import SessionLocal
    from server.core.models import ReferenceTime
    from server.references import ohne_speed
    from tests.helpers.v093 import headers, register

    me = register(client, "Me")
    track = "Autodromo Nazionale Monza"
    with SessionLocal() as db:
        db.add(ReferenceTime(source=ohne_speed.SOURCE, car_class="Hypercar", track_key=ohne_speed.track_key(track), track_label="Monza",
                             patch="1.4+", hotlap=94.2, pace=PACE, calculated=False, sheet_date=date(2026, 12, 22), fetched_at=datetime(2026, 12, 24)))
        db.commit()

    def ask(**params):
        return client.get("/api/v1/overlays/references", params={"track_name": track, **params}, headers=headers(me)).json()["race_pace"]
    assert ask(vehicle_class="Hyper") == {"steps": PACE, "patch": "1.4+", "as_of": "2026-12-22", "calculated": False,
                                         "url": ohne_speed.SOURCE_URL}
    assert stint.source_address({"url": ohne_speed.SOURCE_URL}) == ohne_speed.SOURCE_URL
    assert ask(vehicle_class="GT3") is None and ask() is None


def test_the_window(tmp_path):
    from tests.client.test_v106_window import run_window
    from tests.client.test_v110_overlay_process import PROCESS

    run_window(tmp_path, PROCESS + """
        from client.overlays.shared import PITS, SPUN
        from client.overlays.stint import Lap
        step(); save(OverlaySettings(shown=("stint",))); tell(settings_serial=1); step()
        step(); step()
        assert alpha("stint") == 0.0, "no clean lap yet"
        item = overlays.windows["stint"].overlay
        text = lambda which: item.canvas.itemcget(which, "text")
        pace = {"steps": [107.3, 108.4, 109.5, 110.5, 111.6, 112.7, 113.7, 114.8], "patch": "1.4+", "as_of": "2026-12-22"}
        overlays.loader.loaded = Loaded(None, {}, "ready", {"race_pace": pace})
        overlays.view.stint.laps = [Lap(109.0, 3.1, 2.4)] * 2
        for _ in range(4): step()
        assert alpha("stint") == 0.9 and text(item.level) == "Level from 3 clean laps"
        overlays.view.stint.laps = [Lap(t, 3.1, 2.4) for t in (109.4, 108.9, 109.2, 108.8, 109.1)]
        for _ in range(4): step()
        assert text(item.head) == "Stint · 5 clean laps" and text(item.level) == "Good   0.70 s to Competitive", text(item.level)
        assert text(item.pace).startswith("Median 1:49.10   ±0.") and text(item.fuel) == "3.10 l · 2.4 % VE per lap"
        assert text(item.from_) == "Ohne Speed · patch 1.4+ · as of 2026-12-22"
        step(hidden=SPUN); assert alpha("stint") == 0.9, "the stint's figures stay true"
        step(hidden=PITS); assert alpha("stint") == 0.9, "the example"
        overlays.loader.loaded = Loaded(None, {}, "ready")
        overlays.view.stint.laps = [Lap(109.0, None, None)]
        for _ in range(4): step()
        assert text(item.level) == "" and text(item.fuel) == "" and text(item.from_) == "No reference times for this track and class"
        print("WINDOW-OK")
    """)


def test_only_https_on_docs_google_com_is_opened():
    good = "https://docs.google.com/spreadsheets/d/x/pubhtml"
    assert stint.source_address({"url": good}) == good
    for bad in (None, 5, "", good.replace("https", "http"), "https://docs.google.com.example.org/x", "https://example.org@docs.google.com/x",
                "file:///etc/passwd"):
        assert stint.source_address({"url": bad}) is None, bad


def test_the_tab_names_the_source_and_links_it_once_the_server_sent_the_address(tmp_path):
    from tests.client.test_v106_wp8_window import run_window

    run_window(tmp_path, """
        from types import SimpleNamespace
        from client.overlays import reference
        from client.gui import overlays_tab
        config = SimpleNamespace(api_url="https://example.com", auth_token="t")
        reference.read_config = lambda: config
        opened = []
        overlays_tab.webbrowser.open = opened.append
        Dialog.run = lambda self: setattr(Dialog, "last", self)      # not modal here
        from client.overlays.manager import OverlayManager
        class Never:                                   # no overlay process: only the settings tab is looked at
            def poll(self): return None
            def wait(self, timeout=None): return 0
        overlays = OverlayManager(popen=lambda *a, **k: Never())
        app = make(overlays=overlays); settle(app)

        def source():
            app.open_settings("overlays"); settle(app, 100)
            todo = [Dialog.last.window]
            while todo:
                widget = todo.pop(); todo.extend(widget.winfo_children())
                if "text" in widget.keys() and str(widget.cget("text")) == "Reference times: Ohne Speed":
                    return widget
        found = source()
        assert found is not None and found.winfo_class() == "TLabel", found
        Dialog.last.window.destroy()
        key = reference.Key("Track", "Car", "", "")
        address = "https://docs.google.com/spreadsheets/d/x/pubhtml"
        reference.Store.for_config(config).write_index(key, {}, {"race_pace": {"url": address}})
        found = source()
        assert found.winfo_class() != "TLabel", found.winfo_class()
        found.invoke()
        assert opened == [address], opened
        overlays.close()
        print("WINDOW-OK")
        app.root.destroy()
    """)
