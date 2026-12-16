"""V1.0.6 WP-11 (A3) — warming the outlines at the start only READS.

With the storage folder missing (a volume that is not mounted yet) the warm-up used to put the five fastest laps
of every layout into quarantine (they left the leaderboards, only an admin could bring them back). Now it never
quarantines, and it stops at the first file that is missing or unreadable (the storage is not there)."""
from __future__ import annotations

import pytest

from server.api.v1 import circuits
from server.core.database import SessionLocal
from server.core.models import Lap
from tests.analysis.test_analysis_end_to_end import _register, _upload


@pytest.fixture(autouse=True)
def _fresh_outline_cache():
    circuits._OUTLINE_CACHE.clear()
    circuits._OUTLINE_FLIGHTS.clear()
    yield
    circuits._OUTLINE_CACHE.clear()
    circuits._OUTLINE_FLIGHTS.clear()


def _statuses():
    with SessionLocal() as db:
        return sorted((lap.id, lap.review_status) for lap in db.query(Lap).all())


def test_a_missing_storage_quarantines_nothing_and_stops_the_warm_up(client):
    from server.laps import integrity

    me = _register(client, "Prewarm Gone")
    for seed in (1, 2, 3):
        _upload(client, me, lap_time=90.0 + seed, seed=seed)
    before = _statuses()
    with SessionLocal() as db:
        for lap in db.query(Lap).all():
            path, _ = integrity.resolve_inside_storage(lap.telemetry_path)
            path.unlink()
    out = circuits.prewarm_outlines()
    assert _statuses() == before, "no lap was set aside"
    assert out.get("aborted") is True and out["warmed"] == 0


def test_a_changed_file_is_not_quarantined_by_the_warm_up_but_still_is_by_a_visit(client):
    from server.laps import integrity

    me = _register(client, "Prewarm Changed")
    _upload(client, me, lap_time=91.0, seed=4)
    with SessionLocal() as db:
        lap = db.query(Lap).first()
        path, _ = integrity.resolve_inside_storage(lap.telemetry_path)
        path.chmod(0o640)
        path.write_bytes(path.read_bytes() + b"x")
        lap_id = lap.id
    before = _statuses()
    out = circuits.prewarm_outlines()
    assert _statuses() == before and out["warmed"] == 0
    with SessionLocal() as db:   # an ordinary request still quarantines (the integrity check is unchanged)
        lap = db.get(Lap, lap_id)
        from server.analysis.lap_access import _telemetry_file
        from fastapi import HTTPException
        with pytest.raises(HTTPException):
            _telemetry_file(lap)
    assert dict(_statuses())[lap_id] == "quarantined"
