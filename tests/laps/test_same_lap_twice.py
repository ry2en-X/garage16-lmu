"""V1.0.4: the same lap recorded twice (Garage16 running twice on one PC) is stored once.

The two recordings are different files (each copy polls the shared memory at its own moment), so
the file-hash idempotency cannot catch them. Same track, car, lap number, LMU's lap time and the
lap's start in session time, saved within minutes: the second one is answered with the first
lap's id and duplicate_of="same_lap"."""

from __future__ import annotations

from server.core.database import SessionLocal
from server.core.models import Lap
from tests.analysis.test_analysis_end_to_end import _register, _upload


def _count(driver_id):
    with SessionLocal() as db:
        return db.query(Lap).filter(Lap.driver_id == driver_id).count()


def test_a_second_recording_of_the_same_lap_is_not_stored(client):
    me = _register(client, "Me")
    first = _upload(client, me, lap_time=92.0, seed=31)
    assert first["duplicate"] is False and first.get("duplicate_of") is None
    twin = _upload(client, me, lap_time=92.0, seed=99)      # other samples, same lap
    assert twin["duplicate"] is True and twin["duplicate_of"] == "same_lap" and twin["lap_id"] == first["lap_id"]
    assert _count(me["driver_id"]) == 1


def test_other_laps_are_kept(client):
    me = _register(client, "Me")
    base = _upload(client, me, lap_time=92.0, seed=31)
    assert _upload(client, me, lap_time=92.0, seed=32, lap_number=2)["duplicate"] is False     # next lap
    assert _upload(client, me, lap_time=92.5, seed=33)["duplicate"] is False                   # other time
    assert _upload(client, me, lap_time=92.0, seed=34, track="Monza")["duplicate"] is False    # other track
    assert _upload(client, me, lap_time=92.0, seed=35, car_model="Porsche 963")["duplicate"] is False
    other = _register(client, "Other")
    assert _upload(client, other, lap_time=92.0, seed=31)["duplicate"] is False                # other driver
    assert _count(me["driver_id"]) == 5 and base["lap_id"]


def test_a_retried_file_says_file(client):
    me = _register(client, "Me")
    first = _upload(client, me, lap_time=92.0, seed=31)
    again = _upload(client, me, lap_time=92.0, seed=31)    # the identical file: a retry
    assert again["duplicate"] is True and again["duplicate_of"] == "file" and again["lap_id"] == first["lap_id"]
