"""V1.0.5 — Stint Analyzer, server side.

  * /stints/session delivers the driver's best valid lap on the track with this car
    (summary.combination_best): the floor of the forecast (F1/E1)
  * the session list's trend: without the warm-up laps, "significant" only when the 95 % range of
    the slope does not contain 0 — the same numbers as web/js/stints/stats.js (F1)
"""
from __future__ import annotations

from tests.helpers.v093 import headers, register

TRACK = "Monza"
CAR = "499P"
START = 1_700_000_000


def _add_laps(driver_id, laps):
    """laps: [(lap_number, lap_time, recorded_at, extra-columns)] straight into the database (no telemetry
    file is read by the Stint Analyzer)."""
    from server.core.database import SessionLocal
    from server.core.models import Lap

    ids = []
    with SessionLocal() as db:
        for number, lap_time, recorded_at, extra in laps:
            row = dict(driver_id=driver_id, track_name=TRACK, car_name=f"{CAR} #7", car_model=CAR, session_type=10,
                       lap_number=number, lap_time=lap_time, sector_times=[lap_time / 3] * 3, is_valid=True,
                       started_at=0.0, recorded_at=recorded_at, telemetry_hash=f"h-{driver_id}-{number}-{recorded_at}",
                       telemetry_path="x.parquet")
            row.update(extra)
            lap = Lap(**row)
            db.add(lap)
            db.flush()
            ids.append(lap.id)
        db.commit()
    return ids


def test_the_session_names_the_best_lap_of_the_driver_on_this_track_with_this_car(client):
    me = register(client, "Floor")
    # an older session: the best valid lap (96.165), a faster invalid one, a faster one in another car
    _add_laps(me["driver_id"], [
        (1, 96.165, START, {}),
        (2, 95.0, START + 100, {"is_valid": False}),
        (3, 94.0, START + 200, {"car_model": "Oreca 07", "car_name": "Oreca 07 #1"}),
    ])
    ids = _add_laps(me["driver_id"], [(n, 97.0 + n * 0.1, START + 86_400 + 100 * n, {}) for n in range(1, 6)])
    body = client.get("/telemetry/analysis/stints/session", params={"lap_id": ids[2]}, headers=headers(me)).json()
    assert [lap["id"] for lap in body["laps"]] == ids, "only this session's laps"
    assert body["summary"]["combination_best"] == 96.165
    assert body["summary"]["best"] == 97.1, "the session's own best is still there"


MONZA_AFTER_PIT = [100.375, 98.536, 97.721, 97.143, 97.08, 96.632, 96.785, 97.823, 96.753, 97.353, 97.252, 96.854,
                   96.725, 96.755, 96.457, 97.486, 96.463, 96.838]


def test_the_session_trend_leaves_the_warm_up_laps_out_and_says_when_it_is_no_trend():
    from server.analysis.stints import session_trend, theil_sen

    rows = [{"clean": True, "lap_time": t, "tyre_age": i + 1, "stint": 1} for i, t in enumerate(MONZA_AFTER_PIT)]
    trend = session_trend(rows)
    assert trend["laps"] == 16 and trend["warmup"] == 2
    assert trend["per_lap"] == -0.0416 and trend["ci"] == [-0.0963, 0.0133]   # the same as stats.js
    assert trend["significant"] is False
    with_warmup = theil_sen(range(1, 19), MONZA_AFTER_PIT)
    assert with_warmup["ci"][1] < 0, "with the two warm-up laps it looked like a trend"
    wear = [{"clean": True, "lap_time": 100 + 0.05 * i, "tyre_age": i, "stint": 1} for i in range(1, 21)]
    assert session_trend(wear)["significant"] is True and session_trend(wear)["per_lap"] == 0.05
    assert session_trend(wear[:5]) is None, "3 laps after the warm-up: no trend"


# ---------------------------------------------------------------------------
# A4: read only what is needed — and the same answer as before
# ---------------------------------------------------------------------------

HEAVY = {"validation": {"findings": [{"code": "x" * 200}] * 20}, "check_inputs": {"tail": list(range(500))}}


def _stats(i, fuel_end):
    return {"version": 3, "fuel_used_l": 2.0 + 0.01 * i, "fuel_end_l": fuel_end, "energy_used_pct": 3.0,
            "pit": {"lane_s": 0.0}, "traffic": {"ahead_close_share": 0.0},
            "wheels": {w: {"wear_left_pct": 100.0 - i, "wear_used_pct": 0.5, "temp_avg_c": 80.0} for w in ("fl", "fr", "rl", "rr")}}


def _three_sessions(driver_id):
    """Three sessions on Monza (two in the 499P, one in another car) and one on Spa — with heavy JSON
    columns the Stint Analyzer must not read."""
    ids = {}
    day = 86_400
    for k, (track, car) in enumerate([(TRACK, CAR), (TRACK, "Oreca 07"), ("Spa", CAR), (TRACK, CAR)]):
        laps = []
        for n in range(1, 11):
            extra = {"track_name": track, "car_model": car, "car_name": f"{car} #7", "lap_stats": _stats(n, 80.0 - 2 * n),
                     "lap_context": {"pitstops": 0, "compound_front_name": "Medium", "compound_rear_name": "Medium"}, **HEAVY}
            laps.append((n, 96.0 + 0.06 * n + (0.9 if n <= 2 else 0.0) + 0.03 * ((n * 7) % 3), START + k * day + 100 * n, extra))
        ids[k] = _add_laps(driver_id, laps)
    return ids


def _old_session_answer(lap_id, driver_id):
    """What V1.0.4 computed: every full lap of the driver on the track, grouped, then analysed."""
    from server.analysis.lap_insights import group_sessions
    from server.analysis.stints import analyse_session
    from server.api.v1.stints import _lap_dict
    from server.core.database import SessionLocal
    from server.core.models import Lap

    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        rows = db.query(Lap).filter(Lap.driver_id == driver_id, Lap.track_name == lap.track_name).order_by(Lap.id.desc()).all()
        session = next(s for s in group_sessions([_lap_dict(r, with_stats=False) for r in rows]) if any(i["id"] == lap_id for i in s["laps"]))
        by_id = {r.id: r for r in rows}
        return analyse_session([_lap_dict(by_id[i["id"]]) for i in session["laps"]], session_type=session["session_type"])


class _Statements:
    def __init__(self):
        from server.core.database import engine
        self.engine, self.items = engine, []

    def __enter__(self):
        from sqlalchemy import event
        event.listen(self.engine, "before_cursor_execute", self._add)
        return self.items

    def __exit__(self, *exc):
        from sqlalchemy import event
        event.remove(self.engine, "before_cursor_execute", self._add)

    def _add(self, conn, cursor, statement, parameters, *args):
        self.items.append((statement, parameters))


def test_the_session_is_found_from_slim_columns_and_only_its_laps_are_read_in_full(client):
    me = register(client, "Slim")
    ids = _three_sessions(me["driver_id"])
    key = ids[3][4]
    with _Statements() as statements:
        body = client.get("/telemetry/analysis/stints/session", params={"lap_id": key}, headers=headers(me)).json()
    laps_sql = [(s, p) for s, p in statements if "FROM laps" in s]
    assert not any("check_inputs" in s or "validation" in s for s, _ in laps_sql), "never the heavy columns"
    full = [(s, p) for s, p in laps_sql if "lap_stats" in s]
    assert len(full) == 1, "one query for the full figures"
    params = full[0][1]
    values = list(params.values()) if isinstance(params, dict) else list(params)
    assert sorted(v for v in values if isinstance(v, int) and v > 3) == sorted(ids[3]), "exactly the laps of the session"
    assert len(statements) <= 8, [s for s, _ in statements]
    # the same answer as the V1.0.4 way (every full lap of the track read)
    old = _old_session_answer(key, me["driver_id"])
    assert [{k: lap[k] for k in old["laps"][0]} for lap in body["laps"]] == old["laps"] and body["stints"] == old["stints"] and body["pit_stops"] == old["pit_stops"]
    assert body["tyre_sets"] == old["tyre_sets"]
    assert {k: v for k, v in body["summary"].items() if k != "combination_best"} == old["summary"]
    assert [lap["id"] for lap in body["laps"]] == ids[3]
    assert "rule_sets" not in body and "compare" not in body and "team" not in body, "without include: as before"


def test_the_session_list_reads_full_figures_only_for_the_sessions_shown(client):
    me = register(client, "List")
    ids = _three_sessions(me["driver_id"])
    with _Statements() as statements:
        body = client.get("/telemetry/analysis/stints/sessions", params={"limit": 1}, headers=headers(me)).json()
    assert body["total"] == 4 and [s["key_lap_id"] for s in body["sessions"]] == [ids[3][-1]]
    full = [p for s, p in statements if "FROM laps" in s and "lap_stats" in s]
    assert len(full) == 1
    values = list(full[0].values()) if isinstance(full[0], dict) else list(full[0])
    assert sorted(v for v in values if isinstance(v, int) and v > 3) == sorted(ids[3])
    session = body["sessions"][0]
    assert session["fuel_per_lap_l"] == 2.05 and session["energy_per_lap_pct"] == 3.0 and session["wear_per_lap_pct"] == 0.5
    assert session["trend"]["laps"] == 8 and session["trend"]["warmup"] == 1, "lap 1 is the race start (not clean), lap 2 a warm-up lap"
    # the same figures as V1.0.4 (group_sessions over the full laps)
    from server.analysis.lap_insights import group_sessions
    from server.api.v1.stints import _lap_dict
    from server.core.database import SessionLocal
    from server.core.models import Lap
    with SessionLocal() as db:
        rows = db.query(Lap).filter(Lap.driver_id == me["driver_id"]).order_by(Lap.id.desc()).all()
        old = group_sessions([_lap_dict(r) for r in rows])[0]
    assert {k: v for k, v in session.items() if k in old and k != "laps"} == {k: v for k, v in old.items() if k != "laps"}
    assert [{k: lap[k] for k in old["laps"][0]} for lap in session["laps"]] == old["laps"]


def test_include_brings_rule_sets_sessions_and_team_in_one_answer(client):
    me = register(client, "Include")
    ids = _three_sessions(me["driver_id"])
    client.post("/admin/rule-sets", json={"name": "Monza 1h", "track_name": TRACK, "rules": {"race_minutes": 60}},
                headers={"X-Admin-Token": "test-admin-token"})
    body = client.get("/telemetry/analysis/stints/session", params={"lap_id": ids[3][0], "include": "rule_sets,compare,team,nonsense"},
                      headers=headers(me)).json()
    assert [r["name"] for r in body["rule_sets"]] == ["Monza 1h"]
    compare = body["compare"]
    assert compare["own"] is True and compare["drivers"] == [{"id": me["driver_id"], "name": "Include", "own": True}]
    assert [s["key_lap_id"] for s in compare["sessions"]] == [ids[3][-1], ids[0][-1]], "Monza in the 499P only"
    assert "fuel_per_lap_l" not in compare["sessions"][0], "figures that were not read are not sent"
    team = body["team"]
    assert team["in_team"] is False and [d["name"] for d in team["drivers"]] == ["Include"]
    assert team["drivers"][0]["consistency"]["laps"] == 20
    # the LLM interface calls the endpoint as a function: no include, same answer
    from server.api.v1.stints import stint_session
    from server.core.database import SessionLocal
    from server.core.models import Driver
    with SessionLocal() as db:
        direct = stint_session(lap_id=ids[3][0], viewer=db.get(Driver, me["driver_id"]), db=db, _rl=None)
    assert "rule_sets" not in direct and [lap["id"] for lap in direct["laps"]] == ids[3]


def test_in_team_says_whether_the_driver_has_a_team(client):
    me = register(client, "Captain5")
    mate = register(client, "Mate5")
    _add_laps(me["driver_id"], [(1, 96.5, START, {})])
    alone = client.get("/telemetry/analysis/stints/drivers", params={"track_name": TRACK}, headers=headers(me)).json()
    assert alone["in_team"] is False
    team = client.post("/teams", json={"name": "Five"}, headers=headers(me)).json()
    client.post("/teams/join", json={"invite_code": team["invite_code"]}, headers=headers(mate))
    body = client.get("/telemetry/analysis/stints/drivers", params={"track_name": TRACK, "car_model": CAR}, headers=headers(me)).json()
    assert body["in_team"] is True and [d["name"] for d in body["drivers"]] == ["Captain5"], "in a team, no team mate here"
