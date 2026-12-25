"""V1.1 (A3): the window says "not scored" about a lap that left the track and is no best, not "under review"."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from tests.client.test_v106_wp11d_queue import _lap, _uploader
from tests.client.test_v108_review_status import run_window


def test_the_card_and_the_list_say_not_scored(tmp_path):
    run_window(tmp_path, """
        from client.gui.status import LapResult
        def lap(n, t):
            app._apply(StatusUpdate(connected=True, lap=LapResult(t, True, key=f"l{n}.json", lap_number=n), last_lap_time=t,
                                    last_lap_valid=True, log_line="x", log_kind="lap"))
        def uploaded(n, **more):
            app._apply(StatusUpdate(log_only=True, upload_key=f"l{n}.json", upload_state="uploaded", server_lap_id=100 + n, server_valid=True,
                                    personal_best=False, garage16_best=False, **more))
        app = make(); settle(app)
        lap(1, 95.0); uploaded(1, in_review=False); assert app._state.upload == "uploaded", "an older server says nothing"
        lap(2, 99.0); uploaded(2, in_review=False, not_scored=True); assert app._state.upload == "not_scored"
        settle(app, 100)
        assert app.upload_label["text"].endswith("Uploaded, not scored: left the track"), app.upload_label["text"]
        assert [e.state for e in app.log_box.entries if e.kind == "lap"] == ["uploaded", "not_scored"]
        print("WINDOW-OK")
    """)


@pytest.mark.parametrize("more,expected", [({"in_review": False, "not_scored": True}, (False, True)), ({}, (None, None))])
def test_the_uploader_passes_the_answer_on(tmp_path, more, expected):
    uploader, meta = _uploader(tmp_path), _lap(tmp_path / "t" / "c", 1000, 1)
    answer = {"status": "ok", "lap_id": 5, "garage16_best": False, "is_valid": True, "personal_best": False, **more}
    with patch.object(requests, "post", return_value=MagicMock(status_code=200, json=lambda: answer)):
        assert uploader.upload_one(meta) is True
    lap = uploader.server_laps[meta.name]
    assert (lap.in_review, lap.not_scored) == expected, "an older server does not say"
