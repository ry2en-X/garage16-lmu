"""V1.1 (B1): every lap can be analysed, only official ones count.

For each figure Garage16 works out: a lap FASTER than everything else (lap time, sectors, time profile) that is invalid,
in review, not scored, measured or set aside is added, and the figure must stay exactly what it was."""
from __future__ import annotations

import itertools
import json
from types import SimpleNamespace

import pytest

from server.core.database import SessionLocal
from server.core.models import Driver, Lap, RecordEvent
from tests.helpers.v093 import clean_lap, headers, register, upload_df

TRACK, CAR, CLASS = "Ring", "Car A", "Hypercar"
T0 = 1_765_000_000
_n = itertools.count(1)

SPECIAL = {
    "invalid": dict(is_valid=False, invalid_reason=["track limits: beyond the track edge at 500 m"]),
    "held": dict(review_status="held"),
    "not_scored": dict(review_status="not_scored"),
    "measured": dict(is_valid=False, lap_time_source="measured", invalid_reason=["track limits: LMU reported no lap time"]),
    "quarantined": dict(review_status="quarantined"),
}


@pytest.fixture(autouse=True)
def no_outline(monkeypatch):
    """The laps here have no file: the card's track outline would open it and set the lap aside."""
    from fastapi import HTTPException

    from server.api.v1 import circuits

    def missing(*_a, **_k):
        raise HTTPException(404, "no outline")
    monkeypatch.setattr(circuits, "_outline_for_track", missing)


def add(driver, lap_time, at, **over):
    n = next(_n)
    row = dict(driver_id=driver["driver_id"], track_name=TRACK, car_name=f"{CAR} #7", car_model=CAR, car_class=CLASS, session_type=10,
               lap_number=(at - T0) % 7200 // 100 + 1, lap_time=lap_time, sector_times=[lap_time * 0.3, lap_time * 0.3, lap_time * 0.4],
               is_valid=True, started_at=0.0, recorded_at=at, telemetry_hash=f"p4-{n}", telemetry_path="x",
               lap_stats={"profile": {"step": 100.0, "t": [lap_time * k / 30 for k in range(31)]}, "fuel_used_l": 2.0})
    row.update(over)
    with SessionLocal() as db:
        lap = Lap(**row)
        db.add(lap)
        db.commit()
        return lap.id


def team_of(client, *drivers):
    team = client.post("/teams", json={"name": "Five"}, headers=headers(drivers[0])).json()
    for d in drivers[1:]:
        assert client.post("/teams/join", json={"invite_code": team["invite_code"]}, headers=headers(d)).status_code == 200
    return team["id"]


class World:
    def __init__(self, client):
        self.client, self.me, self.mate = client, register(client, "Me"), register(client, "Mate")
        self.team = team_of(client, self.me, self.mate)
        for s, base in enumerate((92.0, 91.0)):
            for k, extra in enumerate((0.9, 0.3, 0.0, 0.2, 0.4, 0.1, 0.5, 0.35)):
                self.last = add(self.me, base + extra, T0 + 7200 * s + 100 * k)
        add(self.mate, 91.4, T0)
        client.put("/api/v1/goals", json={"track_name": TRACK, "car_model": CAR, "target_time": 90.0}, headers=headers(self.me))

    def get(self, url, who=None, **params):
        r = self.client.get(f"/api/v1{url}", params=params, headers=headers(who or self.me))
        assert r.status_code == 200, (url, r.text)
        return r.json()


def pick(d, *keys):
    return {k: d[k] for k in keys}


def _reference(kind):
    def read(w):
        from server.analysis.analysis_reference import LapContext, resolve_reference
        with SessionLocal() as db:
            lap = resolve_reference(db, db.get(Driver, w.me["driver_id"]), kind, LapContext(TRACK, CAR, f"{CAR} #7", CLASS)).lap
            return lap.id, lap.lap_time
    return read


def _training(w):
    h = w.get("/training/history", track_name=TRACK, car_model=CAR)
    return ([pick(s, "best", "median", "consistency", "improvement", "personal_best", "sectors") for s in h["sessions"]],
            pick(h["summary"], "best", "best_lap_id", "first_best", "sectors", "ideal"), h["goal"])


def _dashboard(w):
    body = w.get("/dashboard/sessions")
    return ([pick(s, "best", "best_lap_id", "median", "stdev", "clean_laps") for s in body["sessions"]],
            pick(body["report"], "best", "personal_best", "prior_best", "gap_to_pb", "new_pb", "improvement", "sectors", "strongest_sector"))


def _discord_report(w):
    from server.analysis.session_report import discord_text, report_for
    with SessionLocal() as db:
        text = discord_text(report_for(db, w.me["driver_id"]), "Me")
    return text["title"], text["description"].split("\n")[1:]       # line 1 says how many laps were driven


def _discord_best(w):
    pytest.importorskip("discord")
    import discord_bot.bot as bot
    with SessionLocal() as db:
        return [bot._best_lap(db, TRACK, CAR, **q).id for q in ({}, {"driver_id": w.me["driver_id"]}, {"team_id": w.team})]


def _session_page(w):
    s = w.get("/stints/session", lap_id=w.last)
    return (pick(s["summary"], "best", "median_clean", "clean_laps", "combination_best", "fuel_per_lap_l"), s["reference_lap_time"],
            [pick(x, "best", "median", "clean_laps") for x in s["stints"]])


FIGURES = {
    "leaderboard by class": lambda w: w.get(f"/public/leaderboards/class/{TRACK}/{CLASS}"),
    "leaderboard by car": lambda w: w.get(f"/public/leaderboards/car/{TRACK}/{CAR}"),
    "recent laps": lambda w: w.get("/public/activity"),
    "Garage16 Best": _reference("wr"),
    "Team Best": _reference("team_best"),
    "own best (reference, overlays)": _reference("my_best"),
    "team records": lambda w: w.get(f"/teams/{w.team}/records"),
    "team leaderboard": lambda w: w.get(f"/teams/{w.team}/leaderboard/car/{TRACK}/{CAR}"),
    "circuit card": lambda w: pick(w.get("/circuits/cards", track_name=TRACK)["tracks"][TRACK], "my_best", "my_class_bests"),
    "profile": lambda w: {k: v for k, v in w.get(f"/public/drivers/{w.me['driver_id']}").items() if "laps" not in k and k != "last_lap_at"},
    "progress": lambda w: w.get(f"/public/drivers/{w.me['driver_id']}/progress"),
    "theoretical best": lambda w: w.get("/analysis/theoretical-best", track_name=TRACK, car_model=CAR)["result"],
    "best sectors": lambda w: pick(w.get("/analysis/lap-sectors", lap_id=w.last), "session_best", "session_ideal", "personal_best",
                                   "personal_ideal", "potential_session", "potential_personal"),
    "goals": lambda w: w.get("/goals"),
    "training history": _training,
    "consistency (session list)": lambda w: [pick(s, "consistency", "trend") for s in w.get("/stints/sessions")["sessions"]],
    "consistency (analysis)": lambda w: [s["consistency"] for s in w.get("/analysis/sessions")["sessions"]],
    "consistency (team)": lambda w: w.get("/stints/drivers", track_name=TRACK, car_model=CAR)["drivers"],
    "session page and forecast": _session_page,
    "dashboard and report": _dashboard,
    "Discord report": _discord_report,
    "Discord commands": _discord_best,
    "assistant overview": lambda w: _overview(w),
}


def _overview(w):
    from server.llm import digest
    with SessionLocal() as db:
        driven = digest.overview(db, db.get(Driver, w.me["driver_id"]))["driven"]
    return [dict(zip(driven["columns"], row))["best_valid_lap_time"] for row in driven["rows"]]


@pytest.mark.parametrize("kind", SPECIAL)
def test_a_faster_lap_that_does_not_count_changes_no_figure(client, kind):
    w = World(client)
    before = {name: json.loads(json.dumps(read(w), default=str)) for name, read in FIGURES.items()}
    assert before["own best (reference, overlays)"][1] == 91.0 and before["theoretical best"] and before["goals"]["goals"][0]["best"] == 91.0
    fast = add(w.me, 70.0, T0 + 7200 + 800, **SPECIAL[kind])
    changed = [name for name, read in FIGURES.items() if json.loads(json.dumps(read(w), default=str)) != before[name]]
    assert changed == []
    # ... and it is there to be picked
    assert fast in {lap["id"] for lap in w.get("/laps")} and fast in {lap["id"] for lap in w.get("/stints/session", lap_id=w.last)["laps"]}


def test_the_figures_do_react_to_a_faster_lap_that_counts(client):
    """The check above would also pass if it looked at nothing."""
    w = World(client)
    before = {name: json.dumps(read(w), default=str) for name, read in FIGURES.items()}
    add(w.me, 70.0, T0 + 7200 + 800)
    assert [name for name, read in FIGURES.items() if json.dumps(read(w), default=str) == before[name]] == []


@pytest.mark.parametrize("kind", ["invalid", "measured"])
def test_no_record_event_is_written_for_an_uploaded_one(client, kind):
    """Record events are what the bot announces and what the record window shows."""
    me = register(client, "Up")
    first = upload_df(client, me, clean_lap(seed=1), lap_time=91.0)
    extra = {"lap_time_source": "measured"} if kind == "measured" else {}
    answer = upload_df(client, me, clean_lap(seed=2), lap_time=88.0, lap_number=2, is_valid=False, **extra)
    assert (answer["is_valid"], answer["personal_best"], answer["garage16_best"]) == (False, False, False)
    with SessionLocal() as db:
        assert {e.lap_id for e in db.query(RecordEvent)} == {first["lap_id"]}


@pytest.mark.parametrize("meta", [{"is_valid": False}, {"is_valid": False, "lap_time_source": "measured"}, {"is_valid": True, "server_is_valid": False}])
def test_the_clients_own_best_ignores_them(tmp_path, meta):
    from client.telemetry.own_best import OwnBests

    folder = tmp_path / "ring" / "x"
    folder.mkdir(parents=True)
    base = {"track_name": "Ring", "car_name": "A #1", "car_model": "A", "car_class": "GT3", "vehicle_model": ""}
    for name, lap_time, more in (("good", 90.0, {"is_valid": True}), ("fast", 70.0, meta)):
        (folder / f"{name}.json").write_text(json.dumps({**base, "lap_time": lap_time, "sector_times": [lap_time / 3] * 3, **more}))
    lap = SimpleNamespace(**base, lap_time=91.0, sector_times=[30.0, 30.0, 31.0], is_valid=True)
    assert OwnBests(tmp_path).compare(lap).best_time == 90.0
