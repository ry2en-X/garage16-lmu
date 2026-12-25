"""V1.1 in the real window: the queue line with "Try now", and the mark of a measured lap."""
from __future__ import annotations

import pytest

from tests.client.test_v106_window import run_window


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_queue_and_the_measured_lap(tmp_path, language):
    run_window(tmp_path, f"""
        i18n.use_language({language!r})
        german = {language!r} == "de"
        pressed = []
        app = make(on_try_now=lambda: pressed.append(1))
        assert app.try_now_button.instate(["disabled"])
        app._apply(StatusUpdate(log_only=True, server=ServerStatus("offline", None, 3)))
        assert app.queue_label["text"] == ("3 Runden warten" if german else "3 laps waiting")
        assert app.queue_reason["text"] == ("Server nicht erreichbar" if german else "server not reachable")
        settle(app)
        assert app.queue_label.winfo_viewable() and app.try_now_button.winfo_viewable()
        app.try_now_button.invoke()
        assert pressed == [1] and app.try_now_button.instate(["disabled"])
        app._apply(StatusUpdate(log_only=True, server=ServerStatus("online", 40, 0)))
        assert app.queue_label["text"] == ("Alle Runden sind hochgeladen" if german else "All laps are uploaded")

        lap = LapResult(lap_time=131.482, is_valid=False, key="m", lap_number=7, reasons=("no_lap_time",), best_time=125.0, delta=6.4, measured=True)
        app._apply(StatusUpdate(log_only=True, last_lap_time=131.482, last_lap_valid=False, lap=lap, log_kind="lap"))
        mark = "gemessen, nicht von LMU" if german else "measured, not from LMU"
        assert app.gap_text["text"] == mark and app.gap_label["text"] == ""
        assert mark in app.log_box.texts()[-1] and "2:11.482" in app.log_box.texts()[-1]
        app._apply(StatusUpdate(log_only=True, upload_key="m", upload_state="held"))
        assert "1.1" in app.upload_label["text"]
        app._apply(StatusUpdate(log_only=True, log_kind="warn", log_line="Lap {{0}} not saved: LMU was closed before the finish line.", log_args=(8,)))
        assert app.log_box.texts()[-1].startswith("Runde 8 nicht gespeichert" if german else "Lap 8 not saved")
        print("WINDOW-OK")
    """)
