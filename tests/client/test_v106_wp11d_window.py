"""V1.0.6 WP-11d (Prüfung B4, B5, B6, B12): the best-lap hint follows what the server says, names its lap, is one at most,
and "Analyse last lap" opens exactly the lap the card shows. The real window under Xvfb."""

from __future__ import annotations

from tests.client.test_v106_wp8_window import run_window


def test_a_server_that_says_it_is_followed_alone(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        def up(key, number, seconds, delta, **said):
            saved(app, key, lap(key, seconds, number=number, delta=delta))
            app._apply(StatusUpdate(log_only=True, upload_key=key, upload_state="uploaded", server_lap_id=number, **said)); settle(app, 60)
        up("a.json", 1, 208.412, -0.488, server_valid=True, personal_best=True)
        (hint_id, text), = shown(app); assert hint_id == "best" and text == "Lap 1: new personal best 3:28.412 — 0.488 s faster than your best before.", text
        app._clear_best()
        up("b.json", 2, 210.0, None, server_valid=True, personal_best=True)
        assert shown(app)[0][1] == "Lap 2: new personal best 3:30.000!", "a best that is none on this PC (another PC): no gap invented"
        app._clear_best()
        up("c.json", 3, 200.0, -8.0, server_valid=False, personal_best=False)
        assert shown(app) == [], "the server does not count the lap: no celebration, whatever this PC compared"
        up("d.json", 4, 199.0, -9.0, server_valid=True, personal_best=False)
        assert shown(app) == [], "the server says it is no best: none"
        up("e.json", 5, 198.0, -1.0, server_valid=True, personal_best=True, garage16_best=True)
        assert shown(app)[0][1] == "Lap 5: new Garage16 best 3:18.000!"
        print("WINDOW-OK")
    """)


def test_of_several_laps_waiting_only_the_best_one_is_told_with_its_number(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        for key, number, seconds in (("l1.json", 1, 200.0), ("l2.json", 2, 205.0), ("l3.json", 3, 207.0)):
            saved(app, key, lap(key, seconds, number=number, delta=-1.0))          # three laps recorded, the card shows lap 3
        assert shown(app) == []
        # the uploads arrive for all three; lap 2 first (not the shown one)
        for key, number, best in (("l2.json", 2, False), ("l1.json", 1, True), ("l3.json", 3, False)):
            app._apply(StatusUpdate(log_only=True, upload_key=key, upload_state="uploaded", server_lap_id=number, server_valid=True,
                                    personal_best=True, garage16_best=best)); settle(app, 40)
        (hint_id, text), = shown(app)
        assert text == "Lap 1: new Garage16 best 3:20.000!", text
        assert sum(1 for e in app.log_box.entries if e.kind == "best") == 3, "each lap has its line"
        print("WINDOW-OK")
    """)


def test_a_faster_personal_best_replaces_a_slower_hint_but_not_the_other_way(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        for key, number, seconds in (("p1.json", 1, 210.0), ("p2.json", 2, 205.0), ("p3.json", 3, 212.0)):
            saved(app, key, lap(key, seconds, number=number, delta=-1.0))
        for key, number in (("p1.json", 1), ("p2.json", 2), ("p3.json", 3)):
            app._apply(StatusUpdate(log_only=True, upload_key=key, upload_state="uploaded", server_lap_id=number, server_valid=True, personal_best=True))
        settle(app, 60)
        (_, text), = shown(app); assert text.startswith("Lap 2:"), text
        print("WINDOW-OK")
    """)


def test_the_news_of_an_upload_before_the_lap_still_gives_a_done_lap_and_its_hint(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        app._apply(StatusUpdate(log_only=True, upload_key="early.json", upload_state="uploaded", server_lap_id=77, server_valid=True, personal_best=True)); settle(app, 40)
        assert shown(app) == [], "the lap is not known yet"
        saved(app, "early.json", lap("early.json", 180.0, number=6, delta=-2.0), "waiting"); settle(app, 60)
        assert app._state.upload == "uploaded"
        assert app.log_box.entries[0].state == "uploaded", "the line in the list is not left on 'waiting'"
        (_, text), = shown(app); assert text.startswith("Lap 6: new personal best"), text
        print("WINDOW-OK")
    """)


def test_analyse_last_lap_opens_exactly_the_lap_shown(tmp_path):
    run_window(tmp_path, """
        opened = []
        app = GarageApp(on_reconnect=lambda: None, on_open_analysis=lambda *a, **k: opened.append(a), analysis_choice=None); settle(app)
        assert str(app.last_lap_button["state"]) == "disabled"
        for key, number in (("l0.json", 10), ("l1.json", 11), ("l2.json", 12)):
            saved(app, key, lap(key, 200.0 + number, number=number))
        assert str(app.last_lap_button["state"]) == "disabled", "the lap shown (12) is not uploaded yet"
        # the uploads come late and in a different order; the newest-by-arrival id belongs to lap 10
        for key, server_id in (("l2.json", 502), ("l1.json", 501), ("l0.json", 500)):
            app._apply(StatusUpdate(log_only=True, upload_key=key, upload_state="uploaded", server_lap_id=server_id, last_lap_id=server_id)); settle(app, 30)
        assert str(app.last_lap_button["state"]) == "normal"
        app.last_lap_button.invoke(); assert opened == [(502,)], opened
        print("WINDOW-OK")
    """)


def test_analyse_last_lap_waits_for_the_shown_lap_even_when_an_older_one_is_uploaded(tmp_path):
    run_window(tmp_path, """
        opened = []
        app = GarageApp(on_reconnect=lambda: None, on_open_analysis=lambda *a, **k: opened.append(a), analysis_choice=None); settle(app)
        saved(app, "o.json", lap("o.json", 200.0, number=1)); app._apply(StatusUpdate(log_only=True, upload_key="o.json", upload_state="uploaded", server_lap_id=1, last_lap_id=1))
        saved(app, "n.json", lap("n.json", 201.0, number=2)); settle(app, 30)
        assert str(app.last_lap_button["state"]) == "disabled"
        app._open_last_lap(); assert opened == [], "nothing opens for a lap that is not the shown one"
        print("WINDOW-OK")
    """)
