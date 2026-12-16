"""V1.0.6 (WP-11c): the upload answer says `garage16_best: true` only when exactly this lap became the new
Garage16 Best of its track and car model — the "WR" record event, nothing computed a second time."""

from __future__ import annotations


from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import RecordEvent
from tests.analysis.test_analysis_end_to_end import _register, _upload


def _wr_lap_ids():
    with SessionLocal() as db:
        return {e.lap_id for e in db.query(RecordEvent).filter(RecordEvent.record_type == "WR")}


def test_the_first_lap_of_a_combination_is_a_garage16_best_like_the_record_event(client):
    me = _register(client, "Me")
    answer = _upload(client, me, lap_time=95.0, seed=1)
    assert answer["garage16_best"] is True and answer["lap_id"] in _wr_lap_ids()


def test_a_faster_lap_is_a_best_a_slower_one_and_an_equal_one_are_not(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    first = _upload(client, me, lap_time=95.0, seed=1)
    slower = _upload(client, other, lap_time=96.0, seed=2)
    faster = _upload(client, other, lap_time=94.0, seed=3, lap_number=2)
    equal = _upload(client, me, lap_time=94.0, seed=4, lap_number=3)
    assert [first["garage16_best"], slower["garage16_best"], faster["garage16_best"], equal["garage16_best"]] == [True, False, True, False]
    assert _wr_lap_ids() == {first["lap_id"], faster["lap_id"]}        # exactly the laps the answer named


def test_a_personal_best_that_is_no_garage16_best_is_false(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    _upload(client, other, lap_time=90.0, seed=1)
    pb = _upload(client, me, lap_time=95.0, seed=2)
    assert pb["garage16_best"] is False


def test_it_is_per_track_and_car_model(client):
    me = _register(client, "Me")
    _upload(client, me, lap_time=90.0, seed=1)
    assert _upload(client, me, lap_time=99.0, seed=2, track="Monza")["garage16_best"] is True
    assert _upload(client, me, lap_time=99.0, seed=3, car_model="Porsche 963")["garage16_best"] is True
    assert _upload(client, me, lap_time=99.0, seed=4, lap_number=2, track="Monza")["garage16_best"] is False


def test_an_invalid_lap_is_never_a_garage16_best(client):
    me = _register(client, "Me")
    answer = _upload(client, me, lap_time=90.0, claim_lap_time=5.0, seed=1)    # the claim contradicts the samples
    assert answer["duplicate"] is False and answer["garage16_best"] is False and _wr_lap_ids() == set()


def test_a_lap_held_for_review_is_false(client, monkeypatch):
    monkeypatch.setattr(settings, "new_driver_review_laps", 3)
    veteran, newcomer = _register(client, "Veteran"), _register(client, "Newcomer")
    assert _upload(client, veteran, lap_time=100.0, seed=1)["garage16_best"] is True
    held = _upload(client, newcomer, lap_time=95.0, seed=2)
    assert held["garage16_best"] is False and held["lap_id"] not in _wr_lap_ids()


def test_duplicates_are_false(client):
    me = _register(client, "Me")
    assert _upload(client, me, lap_time=92.0, seed=31)["garage16_best"] is True
    again = _upload(client, me, lap_time=92.0, seed=31)       # the identical file (a retry)
    twin = _upload(client, me, lap_time=92.0, seed=99)        # the same lap as another file
    assert again["duplicate_of"] == "file" and again["garage16_best"] is False
    assert twin["duplicate_of"] == "same_lap" and twin["garage16_best"] is False


def test_the_real_answer_reaches_the_client(client, tmp_path, monkeypatch):
    """Client <-> server: the real answers go through Uploader.upload_one; the client keeps the flag per file."""
    from unittest.mock import MagicMock

    import requests

    from tests.client.test_uploader_retry import _make_fake_lap, _make_uploader

    me = _register(client, "Me")
    answers = [_upload(client, me, lap_time=95.0, seed=1), _upload(client, me, lap_time=96.0, seed=2, lap_number=2)]
    legacy = {k: v for k, v in answers[0].items() if k != "garage16_best"}      # a 1.0.5 server
    uploader, meta = _make_uploader(tmp_path), _make_fake_lap(tmp_path)
    for answer, expected in ((answers[0], True), (answers[1], False), (legacy, None)):
        meta.write_text(meta.read_text(encoding="utf-8").replace('"uploaded": true', '"uploaded": false'), encoding="utf-8")
        response = MagicMock(status_code=200)
        response.json.return_value = answer
        monkeypatch.setattr(requests, "post", lambda *a, **k: response)
        assert uploader.upload_one(meta) is True
        assert tuple(uploader.server_laps.pop(meta.name))[:2] == (answer["lap_id"], expected)


def test_the_field_is_in_the_contract_as_optional():
    from server.laps.schemas import UploadResponse

    assert UploadResponse(status="ok", lap_id=1).garage16_best is False       # optional, false by default
    assert "garage16_best" not in UploadResponse.model_json_schema().get("required", [])
