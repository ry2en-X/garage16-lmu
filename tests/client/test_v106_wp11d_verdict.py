"""V1.0.6 WP-11d (Prüfung B4): what the client does with the server's verdict — pure parts, no window."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from client.gui.status import LapResult, ServerVerdict, best_hint
from client.telemetry.own_best import OwnBests

from tests.client.test_v106_wp11d_queue import _lap, _uploader


def lap(seconds=100.0, valid=True, number=3, delta=-0.5):
    return LapResult(lap_time=seconds, is_valid=valid, key="k.json", lap_number=number, delta=delta)


def test_best_hint_for_each_kind_of_server():
    text = lambda hint: (hint[0].text, hint[0].args)
    assert text(best_hint(lap(), ServerVerdict(True, True, None))) == ("Lap {0}: new personal best {1} — {2} faster than your best before.", (3, "1:40.000", "0.500 s"))
    assert text(best_hint(lap(delta=None), ServerVerdict(True, True, False))) == ("Lap {0}: new personal best {1}!", (3, "1:40.000"))
    assert text(best_hint(lap(), ServerVerdict(True, False, True))) == ("Lap {0}: new Garage16 best {1}!", (3, "1:40.000"))
    assert best_hint(lap(), ServerVerdict(True, False, False)) is None
    assert best_hint(lap(), ServerVerdict(False, True, True)) is None, "the server does not count it"
    assert best_hint(lap(valid=False), ServerVerdict(True, True, True)) is None, "the client found it invalid"
    assert best_hint(None, ServerVerdict(True, True, True)) is None


def test_an_older_server_gets_the_wording_that_says_where_the_comparison_is_from():
    older = ServerVerdict()                      # says nothing
    assert best_hint(lap(), older)[0].text == "Lap {0}: fastest lap on this PC: {1} — {2} faster than before."
    assert best_hint(lap(delta=0.2), older) is None and best_hint(lap(delta=None), older) is None
    assert best_hint(lap(number=None), older)[0].text == "Fastest lap on this PC: {0} — {1} faster than before."
    assert best_hint(lap(number=None), ServerVerdict(True, True, True))[0].text == "New Garage16 best: {0}!"
    assert best_hint(lap(number=None, delta=None), ServerVerdict(True, True, None))[0].text == "New personal best: {0}!"
    assert best_hint(lap(number=None), ServerVerdict(True, True, None))[0].text == "New personal best: {0} — {1} faster than your best before."


def test_ranks_put_a_garage16_best_first_then_the_faster_lap():
    g16 = best_hint(lap(200.0), ServerVerdict(True, True, True))[1]
    fast, slow = best_hint(lap(100.0), ServerVerdict(True, True, None))[1], best_hint(lap(150.0), ServerVerdict(True, True, None))[1]
    assert g16 > fast > slow


def test_the_answer_is_kept_per_lap_and_a_refused_lap_is_remembered_in_its_file(tmp_path):
    uploader, meta = _uploader(tmp_path), _lap(tmp_path / "t" / "c", 1000, 1)
    answer = {"status": "ok", "lap_id": 5, "garage16_best": False, "is_valid": False, "personal_best": False}
    import requests
    from unittest.mock import patch
    with patch.object(requests, "post", return_value=MagicMock(status_code=200, json=lambda: answer)):
        assert uploader.upload_one(meta) is True
    assert tuple(uploader.server_laps[meta.name]) == (5, False, False, False, None, None, False)
    assert json.loads(meta.read_text(encoding="utf-8"))["server_is_valid"] is False


def test_an_answer_that_says_nothing_leaves_the_file_alone(tmp_path):
    uploader, meta = _uploader(tmp_path), _lap(tmp_path / "t" / "c", 1000, 1)
    import requests
    from unittest.mock import patch
    with patch.object(requests, "post", return_value=MagicMock(status_code=200, json=lambda: {"status": "ok", "lap_id": 6})):
        assert uploader.upload_one(meta) is True
    assert tuple(uploader.server_laps[meta.name]) == (6, None, None, None, None, None, None)
    assert "server_is_valid" not in json.loads(meta.read_text(encoding="utf-8"))
    with patch.object(requests, "post", return_value=MagicMock(status_code=200, json=lambda: ["not", "an", "object"])):
        meta2 = _lap(tmp_path / "t" / "c", 1001, 2)
        assert uploader.upload_one(meta2) is True, "an odd answer never undoes an upload"
    assert json.loads(meta2.read_text(encoding="utf-8"))["uploaded"] is True and meta2.name not in uploader.server_laps


def _saved(recorder_dir, folder, name, seconds, **extra):
    meta = {"track_name": "Le Mans", "car_name": "x", "car_model": "499P", "car_class": "Hyper", "is_valid": True, "lap_time": seconds,
            "sector_times": [1, 2, 3], **extra}
    path = folder / name
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


def test_a_lap_the_server_refuses_is_no_best_lap_on_this_pc(tmp_path):
    folder = tmp_path / "le_mans" / "x"
    folder.mkdir(parents=True)
    recorder_dir = tmp_path
    own = OwnBests(recorder_dir)
    mine = SimpleNamespace(track_name="Le Mans", car_name="x", car_model="499P", car_class="Hyper", vehicle_model="", lap_time=190.0,
                           sector_times=[1, 2, 3], is_valid=True)
    path = _saved(recorder_dir, folder, "lap_1_1_a.json", 190.0)
    assert own.compare(mine, path).best_time is None
    nxt = SimpleNamespace(**{**mine.__dict__, "lap_time": 195.0})
    assert own.compare(nxt, _saved(recorder_dir, folder, "lap_2_2_b.json", 195.0)).best_time == 190.0
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "server_is_valid": False}), encoding="utf-8")
    own.forget("lap_1_1_a.json"); own.forget("unknown.json")
    third = SimpleNamespace(**{**mine.__dict__, "lap_time": 196.0})
    assert own.compare(third, _saved(recorder_dir, folder, "lap_3_3_c.json", 196.0)).best_time == 195.0, "the refused 190.0 does not count any more"
