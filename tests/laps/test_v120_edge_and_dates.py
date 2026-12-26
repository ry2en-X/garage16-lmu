"""V1.2: the approximate track edge alone no longer puts a lap aside; the leaderboard shows the day a lap was driven; channels
LMU leaves at 0; a record message links to its lap."""
from __future__ import annotations

import time

import numpy as np
import pytest

from server.core.database import SessionLocal
from server.core.models import Lap
from server.laps import scoring
from server.laps.lap_marks import reasons_of
from tests.helpers.v093 import clean_lap, register
from tests.laps.test_v110_not_scored import OFF, _audit, _row, _status

EDGE = {"code": "edge_exceeded", "severity": "review", "at": 3080, "tier": "heuristic"}
WATCHED = ["track_limits_steps", "count_lap_flag", "track_edge"]


def _settle(lap_id):
    with SessionLocal() as db:
        scoring.settle(db, db.get(Lap, lap_id), actor="system")
        db.commit()
    return _status(lap_id)


def test_a_slower_lap_beyond_the_edge_counts_when_lmu_found_nothing(client):
    me = register(client, "Edge")
    _row(me, 90.0)
    lap = _row(me, 94.0, "held", (EDGE,), signals=WATCHED)
    assert _settle(lap) is None and [entry[0] for entry in _audit("lap.edge_counted")] == [lap]
    with SessionLocal() as db:
        row = db.get(Lap, lap)
        assert reasons_of(row) == [] and row.validation["findings"][0]["code"] == "edge_exceeded", "the analysis still shows it"


@pytest.mark.parametrize("findings, signals, status", [
    ((EDGE, OFF), WATCHED, "not_scored"), ((OFF,), WATCHED, "not_scored"), ((EDGE,), ["track_edge"], "not_scored"),
    ((EDGE, {"code": "track_limits_points", "severity": "review"}), WATCHED, "not_scored"),
    ((EDGE, {"code": "lap_time_mismatch", "severity": "review"}), WATCHED, "held")])
def test_everything_else_stays_strict(client, findings, signals, status):
    me = register(client, "Strict")
    _row(me, 90.0)
    assert _settle(_row(me, 94.0, "held", findings, signals=signals)) == status


def test_a_best_waits_and_a_slower_one_waits_when_it_becomes_the_best(client):
    me = register(client, "Best")
    best = _row(me, 90.0)
    assert _settle(_row(me, 89.0, "held", (EDGE,), signals=WATCHED)) == "held", "a best: an admin looks"
    first, second = (_settle_id(me, seconds) for seconds in (92.0, 91.0))
    with SessionLocal() as db:
        lap = db.get(Lap, best)
        lap.is_valid = False
        db.add(lap)
        assert set(scoring.best_lost(db, lap, "invalidated")) == {first, second}
        db.commit()
    assert _status(first, second) == ["held", "held"], "none of them becomes a best unseen"


def _settle_id(me, seconds):
    lap = _row(me, seconds, "held", (EDGE,), signals=WATCHED)
    assert _settle(lap) is None
    return lap


def test_the_laps_of_before_count_once_the_server_has_looked(client):
    me = register(client, "Before")
    _row(me, 90.0)
    edge, grass = _row(me, 94.0, "not_scored", (EDGE,), signals=WATCHED), _row(me, 95.0, "not_scored", (OFF,), signals=WATCHED)
    from server.ops.background import edge_laps_cycle

    assert edge_laps_cycle() == 1 and _status(edge, grass) == [None, "not_scored"]
    assert edge_laps_cycle() == 0


def test_the_leaderboard_shows_and_filters_the_day_it_was_driven(client):
    me = register(client, "Late")
    old = _row(me, 90.0, track="Spa", car="Car A")
    now = int(time.time())
    with SessionLocal() as db:
        db.get(Lap, old).recorded_at = now - 40 * 86400              # driven 40 days ago, uploaded today
        db.commit()
    (entry,) = client.get("/api/v1/public/leaderboards/class/Spa/GT3").json()
    assert entry["driven_at"][:10] == time.strftime("%Y-%m-%d", time.gmtime(now - 40 * 86400)) and entry["uploaded_at"] > entry["driven_at"]
    assert client.get("/api/v1/public/leaderboards/class/Spa/GT3", params={"days": 30}).json() == []
    with SessionLocal() as db:
        db.get(Lap, old).recorded_at = now + 40 * 86400              # the PC's clock is wrong
        db.commit()
    (entry,) = client.get("/api/v1/public/leaderboards/class/Spa/GT3").json()
    assert entry["driven_at"] == entry["uploaded_at"][:len(entry["driven_at"])] or entry["driven_at"] <= entry["uploaded_at"]


def test_a_lap_without_a_clock_shows_its_upload(client):
    me = register(client, "Clockless")
    lap = _row(me, 90.0, track="Spa")
    with SessionLocal() as db:
        db.get(Lap, lap).recorded_at = 0
        db.commit()
    (entry,) = client.get("/api/v1/public/leaderboards/class/Spa/GT3").json()
    assert entry["driven_at"] == entry["uploaded_at"]


def test_a_channel_of_zeros_is_not_measured(tmp_path):
    from server.analysis.telemetry_analysis import channel_values, load_lap

    df = clean_lap(seed=3)
    df["tire_load_fl"], df["tire_load_fr"] = np.zeros(len(df), np.float32), np.full(len(df), 4000.0, np.float32)
    df["turbo_boost_pressure"] = np.full(len(df), 101325.0)
    df.to_parquet(tmp_path / "lap.parquet")
    series = load_lap(tmp_path / "lap.parquet", ["tire_load_fl", "tire_load_fr", "turbo_boost", "brake"])
    assert channel_values(series, "tire_load_fl") is None and channel_values(series, "tire_load_fr") is not None
    assert channel_values(series, "turbo_boost")[0] == pytest.approx(1.01325, abs=1e-3), "bar, not pascals"
    assert channel_values(series, "brake") is not None, "a brake may be 0 all the way"


def test_a_record_message_links_to_its_lap(monkeypatch):
    bot = pytest.importorskip("discord_bot.bot")
    monkeypatch.setenv("GARAGE16_FRONTEND_URL", "https://example.org/")
    assert bot._lap_url(12) == "https://example.org/analysis/12" and bot._lap_url(None) is None
    monkeypatch.setenv("GARAGE16_FRONTEND_URL", "http://localhost:5173")
    assert bot._lap_url(12) is None
