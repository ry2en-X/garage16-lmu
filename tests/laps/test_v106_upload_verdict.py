"""V1.0.6 (WP-11d, Prüfung B4): the upload answer says what the server made of the lap — `is_valid` and
`personal_best` — taken from the result the upload already has (the "PR" record event), nothing computed twice."""

from __future__ import annotations

from server.core.config import settings
from server.core.database import SessionLocal
from server.core.models import RecordEvent
from tests.analysis.test_analysis_end_to_end import _register, _upload


def _pr_lap_ids():
    with SessionLocal() as db:
        return {e.lap_id for e in db.query(RecordEvent).filter(RecordEvent.record_type == "PR")}


def test_a_new_personal_best_is_named_and_matches_the_record_event(client):
    me = _register(client, "Me")
    first = _upload(client, me, lap_time=95.0, seed=1)
    slower = _upload(client, me, lap_time=96.0, seed=2, lap_number=2)
    faster = _upload(client, me, lap_time=94.0, seed=3, lap_number=3)
    assert [a["personal_best"] for a in (first, slower, faster)] == [True, False, True]
    assert all(a["is_valid"] is True for a in (first, slower, faster))
    assert _pr_lap_ids() == {first["lap_id"], faster["lap_id"]}


def test_a_personal_best_is_not_a_garage16_best(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    _upload(client, other, lap_time=90.0, seed=1)
    mine = _upload(client, me, lap_time=95.0, seed=2)
    assert mine["personal_best"] is True and mine["garage16_best"] is False


def test_a_lap_the_server_does_not_count_is_invalid_and_no_best(client):
    me = _register(client, "Me")
    answer = _upload(client, me, lap_time=90.0, claim_lap_time=5.0, seed=1)        # the claim contradicts the samples
    assert answer["duplicate"] is False
    assert answer["is_valid"] is False and answer["personal_best"] is False and answer["garage16_best"] is False


def test_a_lap_held_for_review_is_no_best(client, monkeypatch):
    monkeypatch.setattr(settings, "new_driver_review_laps", 3)
    veteran, newcomer = _register(client, "Veteran"), _register(client, "Newcomer")
    _upload(client, veteran, lap_time=100.0, seed=1)
    held = _upload(client, newcomer, lap_time=95.0, seed=2)
    assert held["personal_best"] is False and held["garage16_best"] is False and held["lap_id"] not in _pr_lap_ids()


def test_duplicates_repeat_the_verdict_but_name_no_best(client):
    me = _register(client, "Me")
    assert _upload(client, me, lap_time=92.0, seed=31)["personal_best"] is True
    again = _upload(client, me, lap_time=92.0, seed=31)            # the identical file (a retry)
    twin = _upload(client, me, lap_time=92.0, seed=99)             # the same lap as another file
    for answer in (again, twin):
        assert answer["duplicate"] is True and answer["is_valid"] is True and answer["personal_best"] is False


def test_the_fields_are_optional_in_the_contract():
    from server.laps.schemas import UploadResponse

    answer = UploadResponse(status="ok", lap_id=1)
    assert answer.is_valid is None and answer.personal_best is None          # an answer that does not say
    required = UploadResponse.model_json_schema().get("required", [])
    assert "is_valid" not in required and "personal_best" not in required
