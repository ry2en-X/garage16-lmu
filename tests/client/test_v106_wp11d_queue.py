"""V1.0.6 WP-11d (Prüfung B1, B5, B23): the upload queue.

B1  a damaged lap file never holds up the others — three kinds of damage, one log line each, cleanup goes on.
B5  laps go out in the order they were recorded; the "last uploaded" id is the newest one.
B23 a lap whose telemetry file is gone is marked unusable once, reported once, and not tried every 15 seconds.
"""

import json
import logging
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from client.telemetry.recorder import LapRecorder
from client.uploader.uploader import Uploader

BAD_FILES = {
    "utf8": b"\xff\xfe\x00broken",
    "list": b"[]",
    "null": b"null",
    "cut": b'{"track_name":',
}


def _lap(folder: Path, stamp: int, number: int, **extra) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    base = f"lap_{stamp}_{number}_{number:08x}"
    (folder / f"{base}.parquet").write_bytes(b"PAR1-stand-in")
    meta = {"track_name": "Le Mans", "car_name": "GT3", "session_type": 10, "lap_number": number, "lap_time": 90.0 + number,
            "sector_times": [30.0, 30.0, 30.0], "is_valid": True, "started_at": 0.0, "recorded_at": stamp,
            "telemetry_file": f"{base}.parquet", "uploaded": False, **extra}
    path = folder / f"{base}.json"
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


def _uploader(root: Path) -> Uploader:
    return Uploader(recorder=LapRecorder(data_dir=str(root)), auth_token="tok", client_secret="secret")


@pytest.mark.parametrize("kind", sorted(BAD_FILES))
def test_a_damaged_lap_file_holds_up_no_other_lap(tmp_path, kind, caplog):
    good = [_lap(tmp_path / "le_mans" / "gt3", 1000 + i, i) for i in range(3)]
    (tmp_path / "le_mans" / "gt3" / "lap_1001_9_deadbeef.json").write_bytes(BAD_FILES[kind])
    uploader = _uploader(tmp_path)
    seen = []
    with patch.object(uploader, "upload_one", side_effect=lambda p: seen.append(p.name) or True):
        with caplog.at_level(logging.WARNING, logger="garage16.recorder"):
            assert uploader.run_once() == 3
            assert uploader.run_once() == 3          # next cycle: the same file again ...
    assert seen[:3] == [p.name for p in good]
    damaged = [r for r in caplog.records if "lap_1001_9_deadbeef.json" in r.getMessage()]
    assert len(damaged) == 1, "... but it is told only once"


def test_cleanup_goes_on_beside_a_damaged_file(tmp_path):
    folder = tmp_path / "t" / "c"
    old = _lap(folder, 1000, 1, uploaded=True, uploaded_at=1)
    (folder / "lap_1001_2_deadbeef.json").write_bytes(BAD_FILES["utf8"])
    recorder = LapRecorder(data_dir=str(tmp_path))
    removed = recorder.cleanup_uploaded(14, now=time.time())
    assert [p.name for p in removed] == [old.with_suffix(".parquet").name]


def test_laps_go_out_in_the_order_they_were_recorded_and_the_last_one_is_the_newest(tmp_path):
    # file and folder names would sort differently from the recording time
    paths = [_lap(tmp_path / "zz" / "a", 3000, 3), _lap(tmp_path / "aa" / "b", 2000, 2), _lap(tmp_path / "mm" / "c", 1000, 1),
             _lap(tmp_path / "mm" / "c", 1000, 2)]
    uploader = _uploader(tmp_path)
    assert [p.name for p in uploader.recorder.pending_uploads()] == [paths[2].name, paths[3].name, paths[1].name, paths[0].name]
    answers = iter({"status": "ok", "lap_id": n, "duplicate": False} for n in (11, 12, 13, 14))
    order = []

    def post(*args, **kwargs):
        order.append(1)
        return MagicMock(status_code=200, text="ok", json=lambda a=next(answers): a)

    with patch("client.uploader.uploader.requests.post", side_effect=post):
        assert uploader.run_once() == 4
    assert uploader.last_uploaded_lap_id == 14, "the id of the lap recorded last, not of whichever came last in the folder walk"


def test_an_odd_file_name_is_ordered_by_its_modification_time(tmp_path):
    folder = tmp_path / "t" / "c"
    first, second = _lap(folder, 5000, 1), _lap(folder, 5000, 2)
    odd = folder / "hand_copied.json"
    odd.write_text(first.read_text(encoding="utf-8").replace(first.stem, "hand_copied"), encoding="utf-8")
    import os
    os.utime(odd, (4000, 4000))
    assert [p.name for p in LapRecorder(data_dir=str(tmp_path)).pending_uploads()] == ["hand_copied.json", first.name, second.name]


def test_a_lap_without_its_telemetry_file_is_marked_unusable_once(tmp_path, caplog):
    folder = tmp_path / "t" / "c"
    lost = _lap(folder, 1000, 1)
    lost.with_suffix(".parquet").unlink()
    nameless = _lap(folder, 1001, 2)
    meta = json.loads(nameless.read_text(encoding="utf-8")); del meta["telemetry_file"]
    nameless.write_text(json.dumps(meta), encoding="utf-8")
    fine = _lap(folder, 1002, 3)
    uploader = _uploader(tmp_path)
    steps = []
    uploader.on_lap = lambda name, step: steps.append((name, step))
    with patch("client.uploader.uploader.requests.post", return_value=MagicMock(status_code=200, text="ok", json=lambda: {"lap_id": 5})) as post:
        with caplog.at_level(logging.ERROR):
            assert uploader.run_once() == 1
            assert uploader.run_once() == 0
    assert post.call_count == 1, "only the lap that has its file was sent, and only once"
    assert uploader.waiting == 0, "nothing is waiting for ever"
    assert {lost.name, nameless.name} <= uploader.unusable
    assert (lost.name, "rejected") in steps and (nameless.name, "rejected") in steps
    assert json.loads(lost.read_text(encoding="utf-8"))["rejected"] is True
    assert "telemetry" in json.loads(lost.read_text(encoding="utf-8"))["rejected_reason"].lower()
    assert [r for r in caplog.records if "Unexpected error" in r.getMessage()] == []
    assert json.loads(fine.read_text(encoding="utf-8"))["uploaded"] is True
