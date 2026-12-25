"""V1.1, final review: "your best lap" counts only what the server counts (M1), and a time LMU left standing from an earlier
lap is marked (M2)."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

from client.telemetry import lap_clock
from client.telemetry.own_best import OwnBests
from client.uploader.uploader import counts_for_server
from tests.client.test_v106_wp11d_queue import _lap, _uploader
from tests.helpers.lmu_session import LENGTH, Drive


# ------------------------------------------------------------------ M1

def _finished(seconds, **more):
    return SimpleNamespace(track_name="Le Mans", car_name="GT3", car_model="", car_class="", vehicle_model="", lap_time=seconds,
                           sector_times=[30.0, 30.0, seconds - 60.0], is_valid=True, lap_report={"reasons": []}, **more)


def _upload(uploader, meta, **answer):
    with patch.object(requests, "post", return_value=MagicMock(status_code=200, json=lambda: {"status": "ok", "lap_id": 5, **answer})):
        assert uploader.upload_one(meta) is True


@pytest.mark.parametrize("answer, best", [
    ({"is_valid": True, "in_review": True, "not_scored": False, "counts": False}, None),
    ({"is_valid": True, "in_review": False, "not_scored": True, "counts": False}, None),
    ({"is_valid": True, "in_review": True, "not_scored": False, "counts": True}, 91.0),       # "pending" counts meanwhile
    ({"is_valid": True, "in_review": True}, None),                                            # 1.0.8 and 1.0.9
    ({"is_valid": True, "in_review": False, "not_scored": True}, None),
    ({"is_valid": True}, 91.0), ({}, 91.0), ({"is_valid": False}, None),
])
def test_the_best_lap_is_one_the_server_counts(tmp_path, answer, best):
    uploader, meta = _uploader(tmp_path), _lap(tmp_path / "le_mans" / "gt3", 1000, 1)         # 91.0 s
    assert OwnBests(tmp_path).compare(_finished(92.0)).best_time == 91.0, "not uploaded yet: it counts for now"
    _upload(uploader, meta, **answer)
    assert OwnBests(tmp_path).compare(_finished(92.0)).best_time == best
    assert uploader.server_laps[meta.name].counts is counts_for_server(answer)


def test_an_answer_and_a_later_decision_reach_the_running_client(tmp_path, monkeypatch):
    """The whole upload loop: the lap waits for an admin, is approved, and in the end refused."""
    import client.main as main
    from client import review_news

    class Stop(BaseException):
        pass

    bests, uploader = OwnBests(tmp_path), _uploader(tmp_path)
    meta = _lap(tmp_path / "le_mans" / "gt3", 1000, 1)
    assert bests.compare(_finished(92.0)).best_time == 91.0                                    # read from the disk, not driven in this run
    news = [review_news.ReviewNews(0, f"U{n}", (review_news.Decision(5, n == 1, 1, "Le Mans", 91.0),) if n else ()) for n in range(3)]
    seen = []
    monkeypatch.setattr(main.review_news, "fetch", lambda *a: news[len(seen)])
    monkeypatch.setattr(main, "read_setting", lambda key, default=None: default)
    monkeypatch.setattr(main, "write_setting", lambda *a: None)
    monkeypatch.setattr(main, "SERVER_CHECK_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(main, "run_server_check", lambda config, version: SimpleNamespace(
        reachable=True, log_lines=[], notices=[], migrated=False, update_required=False, latency_ms=5, config=config))

    def sleep(_s):
        seen.append(bests.compare(_finished(92.0)).best_time)
        if len(seen) == 3:
            raise Stop
    monkeypatch.setattr(main.time, "sleep", sleep)
    import queue
    answer = {"status": "ok", "lap_id": 5, "is_valid": True, "personal_best": False, "in_review": True, "not_scored": False, "counts": False}
    with patch.object(requests, "post", return_value=MagicMock(status_code=200, json=lambda: answer)), pytest.raises(Stop):
        main.uploader_loop(SimpleNamespace(push=lambda u: None), uploader.recorder,
                           SimpleNamespace(api_url="https://g.example", auth_token="t", client_secret="s"), queue.Queue(), bests)
    assert seen == [None, 91.0, None], "waiting: not the best; approved: the best; refused: no longer"
    assert json.loads(meta.read_text(encoding="utf-8"))["server_counts"] is False


# ------------------------------------------------------------------ M2

def _marked(lap):
    report = lap.lap_report
    return lap.lap_time_source != lap_clock.MEASURED and "lap_time_unconfirmed" in report and report["late"]["complete"]


def _by_number(drive):
    return {lap.lap_number: lap for lap in drive.drive(500).laps}


@pytest.mark.parametrize("before", ["valid", "invalid", "discarded"])
def test_a_time_left_standing_is_marked(before, tmp_path):
    d = Drive()
    d.drive(LENGTH)
    if before == "invalid":
        d.flag = 1
    d.drive(LENGTH, 50.1, frames=before != "discarded")
    d.flag = 2
    if before == "discarded":
        d.drive(1000)                              # the client came back in the middle of this one: not saved either
        d.drive(LENGTH - 1000)
    d.drive(LENGTH, 50.3, written=False)           # 0.5 s faster, LMU goes on showing the time before
    laps = _by_number(d)
    last = laps[max(laps)]
    assert last.lap_time == pytest.approx(d.true_time(last.lap_number - 1), abs=0.01) and last.lap_time_source != lap_clock.MEASURED
    assert _marked(last) and not any(_marked(lap) for number, lap in laps.items() if number != last.lap_number)
    # not even on this PC, before the server has said so
    bests = OwnBests(tmp_path)
    bests.compare(last)
    assert bests.compare(last).best_time is None


def test_the_same_time_written_again_is_this_laps_time():
    d = Drive()
    d.drive(LENGTH).drive(LENGTH)
    d.last_time = 0.0                              # LMU takes the old time away during the lap ...
    d.drive(LENGTH)                                # ... and writes the same one after the line
    laps = _by_number(d)
    assert laps[2].lap_time == pytest.approx(laps[3].lap_time, abs=1e-6) and laps[3].is_valid
    assert not _marked(laps[3])


def test_taken_away_after_the_line_and_written_again():
    d = Drive()
    d.drive(LENGTH).drive(LENGTH).drive(100)
    old = d.last_time
    d.drive(LENGTH - 100, written=False).drive(50)
    d.last_time = 0.0
    d.drive(50)
    d.last_time = old
    laps = _by_number(d)
    assert laps[3].lap_time == old and laps[3].is_valid and not _marked(laps[3])
