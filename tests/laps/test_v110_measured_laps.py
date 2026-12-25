"""V1.1 A1/A4 on the server: a lap with a measured time is stored, marked and never counts, whatever the client
claims; LMU's version is stored and part of the answers."""
from __future__ import annotations

import pytest

from tests.helpers.v093 import clean_lap, headers, lap_row, register, upload_df


def _codes(lap):
    return [f["code"] for f in (lap.validation or {}).get("findings") or []]


def test_a_measured_lap_is_stored_marked_and_never_valid(client):
    me = register(client, "Measured Mia")
    answer = upload_df(client, me, clean_lap(), is_valid=False, lap_time_source="measured", sector_times=[0.0, 0.0, 0.0],
                       lap_report={"reasons": ["no_lap_time"]}, game_version=1410)
    assert answer["is_valid"] is False and answer["garage16_best"] is False and answer["personal_best"] is False
    lap = lap_row(answer["lap_id"])
    assert (lap.lap_time_source, lap.game_version, lap.lap_time) == ("measured", 1410, 90.0)
    assert _codes(lap).count("no_lap_time") == 1 and lap.review_status is None


@pytest.mark.parametrize("claims", [{}, {"lap_report": {"reasons": []}}, {"game_lap_state": {"count_lap_flag": 2, "invalidated": False}}])
def test_a_changed_client_cannot_make_a_measured_lap_count(client, claims):
    """lap_time_source=measured together with is_valid=true: the file itself is clean, only the mark speaks against it."""
    me = register(client, "Cheating Charly")
    plain = upload_df(client, me, clean_lap(), lap_number=2, recorded_at=1_700_000_500)
    assert plain["is_valid"] is True, "the same file without the mark counts"
    answer = upload_df(client, me, clean_lap(), lap_time=80.0, is_valid=True, lap_time_source="measured", **claims)
    assert answer["is_valid"] is False and not answer["garage16_best"] and not answer["personal_best"]
    lap = lap_row(answer["lap_id"])
    assert lap.is_valid is False and "no_lap_time" in _codes(lap)
    board = client.get("/leaderboard", params={"track_name": "Le Mans", "car_class": "Hypercar"}).json()
    assert answer["lap_id"] not in str(board) if isinstance(board, str) else all(e.get("lap_id") != answer["lap_id"] for e in (board if isinstance(board, list) else board.get("entries", [])))


def test_it_is_no_reference_and_stays_invalid_when_judged_again(client):
    from server.core.database import SessionLocal
    from server.core.models import Lap
    from server.laps.lap_check import check_lap, inputs_for_lap
    from server.laps.official import is_official, is_visible, official_filter
    from scripts.ops.revalidate_laps import _metadata_for

    me = register(client, "Again Anna")
    lap_id = upload_df(client, me, clean_lap(), is_valid=True, lap_time_source="measured")["lap_id"]
    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        assert not is_official(lap) and not is_visible(lap)
        assert db.query(Lap).filter(official_filter(), Lap.id == lap_id).count() == 0
        for stored in (lap.check_inputs, None):              # also when the stored inputs are gone: the column says it
            lap.check_inputs = stored
            inputs = inputs_for_lap(lap)
            check = check_lap(db, lap.telemetry_path, _metadata_for(lap), client_valid=True, inputs=inputs, exclude_lap_id=lap.id,
                              client_version=lap.client_version, driver_id=lap.driver_id, car_model=lap.car_model)
            assert check.is_valid is False and any(f.code == "no_lap_time" for f in check.verdict.findings)
        db.rollback()


def test_older_clients_say_nothing_and_get_lmu_and_unknown(client):
    me = register(client, "Old Otto")
    lap_id = upload_df(client, me, clean_lap())["lap_id"]
    lap = lap_row(lap_id)
    assert (lap.lap_time_source, lap.game_version, lap.is_valid) == ("lmu", None, True)
    assert "lap_time_source" not in (lap.check_inputs or {})
    listed = client.get("/api/v1/laps", headers=headers(me)).json()[0]
    assert (listed["lap_time_source"], listed["game_version"]) == ("lmu", None)


@pytest.mark.parametrize("extra", [{"lap_time_source": "guessed"}, {"game_version": -1}, {"game_version": "1.5"}, {"lap_time_source": "measured", "lap_time": 0.0}])
def test_nonsense_is_refused(client, extra):
    from pydantic import ValidationError

    from server.laps.schemas import LapMetadata

    good = dict(track_name="T", car_name="C", session_type=10, lap_number=1, lap_time=90.0, sector_times=[30.0, 30.0, 30.0], is_valid=False,
                started_at=0.0, recorded_at=1, telemetry_file="a.parquet")
    LapMetadata.model_validate(good)
    with pytest.raises(ValidationError):
        LapMetadata.model_validate({**good, **extra})


def test_the_same_measured_lap_from_two_recordings_is_one_lap(client):
    me = register(client, "Twice Tina")
    kw = dict(is_valid=False, lap_time_source="measured", sector_times=[0.0, 0.0, 0.0])
    first = upload_df(client, me, clean_lap(), lap_time=90.0, **kw)
    second = upload_df(client, me, clean_lap(), lap_time=90.012, **kw)
    assert second["duplicate_of"] == "same_lap" and second["lap_id"] == first["lap_id"]


def test_version_and_source_are_in_the_answers(client):
    me = register(client, "Version Vera")
    a = upload_df(client, me, clean_lap(), lap_number=3, game_version=1410)["lap_id"]
    b = upload_df(client, me, clean_lap(), lap_number=9, lap_time=91.0, recorded_at=1_700_009_000, game_version=1500)["lap_id"]
    c = upload_df(client, me, clean_lap(), lap_number=12, lap_time=92.0, recorded_at=1_700_019_000)["lap_id"]
    head = client.get(f"/api/v1/laps/{a}/analysis", headers=headers(me)).json()["lap"]
    assert head["game_version"] == 1410 and head["lap_time_source"] == "lmu"
    row = client.get(f"/api/v1/drivers/{me['driver_id']}/laps", headers=headers(me)).json()["laps"][0]
    assert row["game_version"] == 1410 and row["lap_time_source"] == "lmu"

    from server.core.database import SessionLocal
    from server.core.models import Driver
    from server.llm import digest

    with SessionLocal() as db:
        viewer = db.get(Driver, me["driver_id"])
        listed = digest.list_laps(db, viewer)
        assert listed["columns"][-2:] == ["lap_time_source", "lmu_version"]
        assert {r[0]: r[-1] for r in listed["rows"]} == {a: 1410, b: 1500, c: None}
        assert digest.lap_summary(db, viewer, c)["lap"]["lmu_version"] == "unknown"
        assert "different LMU versions" in digest.compare_laps(db, viewer, a, lap_b=b)["lmu_version_note"]
        assert "lmu_version_note" not in digest.compare_laps(db, viewer, a, lap_b=c), "unknown is not different"
