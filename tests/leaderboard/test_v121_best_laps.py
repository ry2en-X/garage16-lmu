"""V1.2.1: the fastest laps per track and class, found by jumping through the index, are the ones that numbering every lap
finds; and what is counted over all laps is kept for a moment only when counting took long."""

from __future__ import annotations

import random

import pytest
from sqlalchemy import func, select

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import best_laps
from server.laps.official import official_filter
from tests.helpers.v106_wp6 import add_driver, add_lap


def _numbered(db, column):
    """As it was until V1.2.0."""
    ranked = select(Lap.id, func.row_number().over(partition_by=(Lap.track_name, column), order_by=(Lap.lap_time, Lap.id)).label("rank")).where(official_filter()).subquery()
    return sorted(db.execute(select(ranked.c.id).where(ranked.c.rank == 1)).scalars())


@pytest.mark.parametrize("seed", range(6))
def test_the_same_laps_as_numbering_all_of_them(client, seed):
    rng = random.Random(seed)
    with SessionLocal() as db:
        drivers = [add_driver(db).id for _ in range(3)]
        for _ in range(rng.choice([1, 12, 250])):
            add_lap(db, rng.choice(drivers), track_name=rng.choice(["Monza", "Le Mans", "Übung", "a", ""]),
                    car_class=rng.choice(["Hypercar", "GT3", None, "", "LMP2"]), car_model=rng.choice(["499P", "963", None]),
                    lap_time=rng.choice([90.0, 91.5, 100.0 + rng.random()]), is_valid=rng.random() < 0.7,
                    review_status=rng.choice([None, None, None, "held", "quarantined", "not_scored", "released"]))
        db.commit()
        for column in (Lap.car_class, Lap.car_model):
            assert sorted(best_laps.fastest_ids(db, column)) == _numbered(db, column)
        assert sorted(best_laps.driven_tracks(db)) == sorted(set(db.execute(select(Lap.track_name).where(official_filter())).scalars()))


def test_without_any_lap(client):
    with SessionLocal() as db:
        assert best_laps.fastest_ids(db) == [] and best_laps.driven_tracks(db) == []


def test_only_a_slow_count_is_kept_and_only_for_a_moment():
    now, calls = [0.0], []

    def count(seconds):
        def run():
            now[0] += seconds
            calls.append(1)
            return len(calls)
        return run
    ask = lambda seconds: best_laps.remember("test", count(seconds), clock=lambda: now[0])                 # noqa: E731
    best_laps.forget()
    assert [ask(0.01), ask(0.01)] == [1, 2]                      # a small server is always exact
    assert [ask(1.0), ask(1.0), ask(1.0)] == [3, 3, 3]
    now[0] += best_laps.KEEP_S
    assert ask(1.0) == 4
    best_laps.forget()                                           # laps were deleted
    assert ask(1.0) == 5
    best_laps.forget()
