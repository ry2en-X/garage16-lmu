"""V1.1: laps with a measured time wait for a server from 1.1.0 on without holding up the others (A1), and the queue is
visible with its reason and "Try now" (D1)."""
from __future__ import annotations

import json
import queue
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from client.gui.status import ServerStatus, UPLOAD_HELD, UPLOAD_STATES, queue_line
from client.i18n import use_language
from client.telemetry.recorder import LapRecorder
from client.uploader import uploader as up


def _lap(folder, name, **extra):
    (folder / f"{name}.parquet").write_bytes(b"x")
    meta = {"track_name": "T", "car_name": "C", "session_type": 10, "lap_number": int(name.split("_")[2]), "lap_time": 90.0, "sector_times": [30.0, 30.0, 30.0],
            "is_valid": True, "started_at": 0.0, "recorded_at": 1, "telemetry_file": f"{name}.parquet", "uploaded": False, **extra}
    path = folder / f"{name}.json"
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


MEASURED = {"lap_time_source": "measured", "is_valid": False, "game_version": 1410}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    first = _lap(tmp_path, "lap_100_1_aaaa", **MEASURED)
    second = _lap(tmp_path, "lap_200_2_bbbb", game_version=1410)
    uploader = up.Uploader(LapRecorder(str(tmp_path)), "https://g.example", "s", "t")
    sent = []

    class Body:
        def __init__(self, fields, *_a, **_k):
            self.fields, self.content_type = fields, "multipart/form-data"

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    def post(url, data=None, **_kw):
        meta = json.loads(data.fields["envelope"])["metadata"]
        sent.append(meta)
        if uploader.server_knows is False and set(meta) & up._V110_FIELDS:
            return MagicMock(status_code=400, text="envelope.metadata is invalid: Extra inputs are not permitted")
        return MagicMock(status_code=200, json=lambda: {"lap_id": len(sent)})
    uploader.server_knows = True
    monkeypatch.setattr(up, "StreamingMultipart", Body)
    monkeypatch.setattr(up.requests, "post", post)
    monkeypatch.setattr(up.time, "sleep", lambda s: None)
    return SimpleNamespace(uploader=uploader, sent=sent, first=first, second=second)


def _meta(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("version", [None, "1.0.9", "1.0.10", "garbage"])
def test_an_old_server_never_gets_the_lap_and_the_others_go_on(setup, version):
    u = setup.uploader
    u.server_knows, steps = False, []
    u.on_lap = lambda name, step: steps.append((name, step))
    u.set_server_version(version)
    assert u.run_once() == 1 and u.run_once() == 0
    assert all("lap_time_source" not in m and m["lap_number"] == 2 for m in setup.sent)
    first = _meta(setup.first)
    assert first["uploaded"] is False and "rejected" not in first, "kept, not refused"
    assert _meta(setup.second)["uploaded"] is True
    assert (u.waiting, u.held_back) == (1, 1) and not u.refused
    assert steps.count((setup.first.name, "held")) == 1 and u._lap_pauses == {} and u._paused_until == 0.0


@pytest.mark.parametrize("version", ["1.1.0", "1.1.0-rc1", "1.2", "2.0.0"])
def test_a_new_server_gets_it_with_the_mark(setup, version):
    u = setup.uploader
    u.set_server_version(version)
    assert u.run_once() == 2 and u.held_back == 0
    assert setup.sent[0]["lap_time_source"] == "measured" and setup.sent[0]["game_version"] == 1410 and setup.sent[0]["is_valid"] is False


def test_it_goes_up_once_the_server_was_updated_while_the_client_runs(setup):
    u = setup.uploader
    u.server_knows = False
    u.set_server_version("1.0.9")
    u.run_once()
    assert u.metadata_level == 1, "the old server refused the version field"
    u.set_server_version("1.0.9")
    assert u.metadata_level == 1, "asked again every ten minutes: nothing changed"
    u.server_knows = True
    u.set_server_version("1.1.0")
    assert u.run_once() == 1 and _meta(setup.first)["uploaded"] is True


def test_a_server_that_names_1_1_but_refuses_the_mark_does_not_get_it_unmarked(setup):
    u = setup.uploader
    u.server_knows = False
    u.set_server_version("1.1.0")
    assert u.run_once() == 1
    assert [m["lap_number"] for m in setup.sent if "lap_time_source" not in m] == [2]
    assert "rejected" not in _meta(setup.first)


def test_health_names_the_version(monkeypatch):
    from client import server_check
    from client.config import ClientConfig

    for body, expected in (({"status": "ok", "version": "1.1.0"}, "1.1.0"), ({"status": "ok"}, None), ({"version": 7}, None)):
        monkeypatch.setattr(server_check, "check_for_migration", lambda *_a, _b=body, **_k: _b)
        assert server_check.run_server_check(ClientConfig("https://x", "t", "s"), "1.0.9").server_version == expected


@pytest.mark.parametrize("server,expected", [
    (ServerStatus("online", waiting=None), ("Looking for laps to upload", "", False)),
    (ServerStatus("online", waiting=0), ("All laps are uploaded", "", False)),
    (ServerStatus("offline", waiting=3), ("3 laps waiting", "server not reachable", True)),
    (ServerStatus("connecting", waiting=3), ("3 laps waiting", "asking the server", False)),
    (ServerStatus("uploading", waiting=1), ("1 lap waiting", "uploading", False)),
    (ServerStatus("login", waiting=2), ("2 laps waiting", "sign-in rejected", True)),
    (ServerStatus("online", waiting=2, busy=True), ("2 laps waiting", "server busy, next try soon", True)),
    (ServerStatus("online", waiting=2, held_back=2), ("2 laps waiting", "server needs version 1.1", True)),
    (ServerStatus("online", waiting=3, held_back=1), ("3 laps waiting", "next upload in a moment", True)),
])
def test_the_queue_in_words(server, expected):
    use_language("en")
    assert queue_line(server) == expected


def test_every_text_is_german_too():
    use_language("de")
    try:
        assert queue_line(ServerStatus("offline", waiting=3)) == ("3 Runden warten", "Server nicht erreichbar", True)
        assert queue_line(ServerStatus("connecting", waiting=3))[1] == "Prüfung läuft"
        assert UPLOAD_STATES[UPLOAD_HELD][0] == "clock"
    finally:
        use_language("en")


def test_try_now_asks_the_server_at_once_and_ends_every_pause(monkeypatch):
    import client.main as main

    class Stop(BaseException):
        pass

    wake, checks, tried, updates = threading.Event(), [], [], []

    def check(config, version):
        checks.append(1)
        if len(checks) == 2:
            raise Stop
        wake.set()                       # the driver presses the button while the loop rests
        return SimpleNamespace(reachable=False, log_lines=[], notices=[], migrated=False, update_required=False, latency_ms=None, config=config)
    monkeypatch.setattr(main, "run_server_check", check)
    monkeypatch.setattr(main.Uploader, "try_now", lambda self: tried.append(1))
    recorder = SimpleNamespace(pending_uploads=lambda: [], cleanup_uploaded=lambda d: [], free_bytes=lambda: None)
    with pytest.raises(Stop):
        main.uploader_loop(SimpleNamespace(push=updates.append), recorder, SimpleNamespace(api_url="https://g.example", auth_token="t", client_secret="s"),
                           queue.Queue(), None, wake)
    assert tried == [1] and not wake.is_set()
    assert [u.server.state for u in updates if u.server][-1] == "connecting"


def test_laps_saved_during_a_pause_are_counted(setup):
    u = setup.uploader
    u.set_server_version("1.1.0")
    with patch.object(up.requests, "post", side_effect=up.requests.ConnectionError("gone")):
        u.run_once()
    _lap(setup.first.parent, "lap_300_3_cccc")
    assert u.run_once() == 0 and u.waiting == 3


def test_an_uploaded_lap_is_opened_once_and_again_only_when_it_changed(tmp_path, monkeypatch):
    """V1.2: 1,826 files were opened every 15 seconds."""
    import json
    import os
    from pathlib import Path

    from client.telemetry.recorder import LapRecorder

    recorder = LapRecorder(data_dir=str(tmp_path))
    folder = tmp_path / "monza" / "car"
    folder.mkdir(parents=True)
    done, waiting = folder / "lap_100_1_a.json", folder / "lap_200_2_b.json"
    done.write_text(json.dumps({"uploaded": True}), encoding="utf-8")
    waiting.write_text(json.dumps({"uploaded": False}), encoding="utf-8")
    opened, real = [], Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: opened.append(self.name) or real(self, *a, **k))
    assert [list(recorder.pending_uploads()) for _ in range(3)] == [[waiting]] * 3
    assert opened.count(done.name) == 1 and opened.count(waiting.name) == 3
    done.write_text(json.dumps({"uploaded": False, "again": 1}), encoding="utf-8")
    os.utime(done, ns=(1, 1))
    assert list(recorder.pending_uploads()) == [done, waiting]
