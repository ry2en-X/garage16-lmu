"""V1.1 (A3): only a lap that would be a best needs an admin when all it did was leave the track.

Until V1.0.9 every such lap waited in the review queue, also one that was 11 s slower than the driver's own best."""
from __future__ import annotations

import itertools

import numpy as np
import pytest

from server.core.database import SessionLocal
from server.core.models import AuditEvent, Lap, RecordEvent
from server.laps import integrity, review, scoring, track_limits as tl
from tests.helpers.v093 import clean_lap, headers, lap_row, register, upload_df

ADMIN = {"X-Admin-Token": "test-admin-token"}
OFF = {"code": "four_wheels_off", "severity": "review", "at": 100, "tier": "heuristic"}
FRAUD = {"code": "lap_time_mismatch", "severity": "review", "tier": "quality"}
_n = itertools.count(1)


def _off_track(seed):
    df = clean_lap(seed=seed)
    for wheel in tl.WHEELS:
        col = np.zeros(len(df), dtype=np.float32)
        col[1000:1010] = 2.0
        df[f"surface_type_{wheel}"] = col
    return df


def _row(driver, lap_time, status=None, findings=(OFF,), valid=True, track="Ring", car="Car A", car_class="GT3", **extra):
    n = next(_n)
    validation = {"status": "review", "findings": list(findings) if status else [], **extra}
    with SessionLocal() as db:
        lap = Lap(driver_id=driver["driver_id"], track_name=track, car_name=f"{car} #7", car_model=car, car_class=car_class,
                  session_type=10, lap_number=n, lap_time=lap_time, sector_times=[30.0, 30.0, 30.0], is_valid=valid, started_at=0.0,
                  recorded_at=1_765_000_000 + n * 200, telemetry_hash=f"p2-{n}", telemetry_path="x", review_status=status,
                  validation=validation)
        db.add(lap)
        db.commit()
        return lap.id


def _status(*ids):
    with SessionLocal() as db:
        found = [db.get(Lap, i).review_status for i in ids]
    return found[0] if len(ids) == 1 else found


def _audit(kind):
    with SessionLocal() as db:
        return [(e.lap_id, e.actor, e.detail) for e in db.query(AuditEvent).filter(AuditEvent.kind == kind).order_by(AuditEvent.id)]


def _decide(client, lap_id, decision):
    response = client.post(f"/admin/laps/{lap_id}/review", json={"decision": decision}, headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- the upload

def test_a_slow_lap_off_the_track_is_not_scored_and_a_fast_one_waits(client):
    me = register(client, "Grass")
    first = upload_df(client, me, _off_track(1), lap_time=91.3)
    assert (_status(first["lap_id"]), first["in_review"], first["not_scored"]) == ("held", True, False), "nothing official yet"
    _decide(client, first["lap_id"], "clear")
    slow = upload_df(client, me, _off_track(2), lap_time=95.3, lap_number=2)
    assert (_status(slow["lap_id"]), slow["in_review"], slow["not_scored"], slow["is_valid"]) == ("not_scored", False, True, True)
    assert slow["personal_best"] is False and slow["garage16_best"] is False
    fast = upload_df(client, me, _off_track(3), lap_time=90.3, lap_number=3)
    assert (_status(fast["lap_id"]), fast["in_review"]) == ("held", True)

    assert [q["id"] for q in client.get("/admin/review", headers=ADMIN).json()] == [fast["lap_id"]]
    assert client.get("/api/v1/admin/review/groups", headers=ADMIN).json()["laps"] == 1
    assert [q["id"] for q in client.get("/admin/review", params={"status": "not_scored"}, headers=ADMIN).json()] == [slow["lap_id"]]
    with SessionLocal() as db:
        assert {e.lap_id for e in db.query(RecordEvent)} == {first["lap_id"]}
        assert review.review_news(db, me["driver_id"], None)["waiting"] == 1
    # the driver still sees and opens the lap
    mine = {lap["id"]: lap for lap in client.get("/telemetry/laps", headers=headers(me)).json()}
    assert mine[slow["lap_id"]]["review_status"] == "not_scored" and mine[slow["lap_id"]]["is_valid"] is True


def test_the_same_file_again_gives_the_same_answer(client):
    me = register(client, "Twice")
    upload_df(client, me, clean_lap(seed=1), lap_time=90.3)
    sent = [upload_df(client, me, _off_track(2), lap_time=95.3, lap_number=2) for _ in range(2)]
    assert [(a["duplicate"], a["not_scored"], a["in_review"]) for a in sent] == [(False, True, False), (True, True, False)]


def test_a_suspicious_lap_waits_however_slow_it_is(client):
    me = register(client, "Forger")
    upload_df(client, me, clean_lap(seed=1), lap_time=80.3)
    # 90 s of telemetry reported as 89 s: 9 s slower than the own best, and off the track as well
    df = _off_track(2)
    answer = upload_df(client, me, df, lap_time=89.0, lap_number=2, driven=False)
    lap = lap_row(answer["lap_id"])
    codes = {f["code"] for f in lap.validation["findings"] if f["severity"] == "review"}
    assert {"lap_time_mismatch", "four_wheels_off"} <= codes
    assert lap.review_status == "held" and answer["in_review"] is True and answer["not_scored"] is False


@pytest.mark.parametrize("code", ["lap_time_mismatch", "sector_times_mismatch", "track_length_mismatch", "track_path_mismatch",
                                  "car_signals_mismatch", "telemetry_near_copy", "telemetry_reused", "signals_missing", "short_distance",
                                  "check_failed", "client_invalid_unexplained"])
def test_no_other_reason_is_ever_put_aside(client, code):
    me = register(client, "Suspect")
    _row(me, 80.0)
    alone = _row(me, 99.0, "held", [{"code": code, "severity": "review"}])
    with_limits = _row(me, 99.0, "held", [OFF, {"code": code, "severity": "review"}])
    assert client.get("/admin/review/cleanup", headers=ADMIN).json()["count"] == 0
    client.post("/admin/review/cleanup", json={"lap_ids": [alone, with_limits]}, headers=ADMIN)
    assert _status(alone, with_limits) == ["held", "held"]


def test_a_new_drivers_record_and_a_penalty_alone_stay(client):
    me = register(client, "New")
    _row(me, 80.0)
    ids = [_row(me, 99.0, "held", fair_play={"reason": "new_driver_record"}),
           _row(me, 99.0, "held", [{"code": "penalty_added", "severity": "review"}])]
    with_grass = _row(me, 99.0, "held", [OFF, {"code": "penalty_added", "severity": "review"}])
    assert client.get("/admin/review/cleanup", headers=ADMIN).json()["lap_ids"] == [with_grass]
    assert _status(*ids) == ["held", "held"]


# ---------------------------------------------------------------- what is compared

def test_car_model_class_and_track_are_compared_like_the_leaderboards(client):
    me, other = register(client, "Me"), register(client, "Other")
    _row(me, 80.0)
    _row(other, 70.0, car="Car B")
    same = _row(me, 90.0, "held")
    ids = [_row(me, 90.0, "held", car="Car B"), _row(me, 90.0, "held", car_class="LMP2"), _row(me, 90.0, "held", track="Oval")]
    assert client.get("/admin/review/cleanup", headers=ADMIN).json()["lap_ids"] == [same]
    assert _status(*ids) == ["held"] * 3, "the own best in that car, class or track waits, although others are faster"


def test_a_waiting_faster_lap_does_not_put_the_slower_one_aside(client):
    me = register(client, "Two Waiting")
    _row(me, 100.0)
    fast, slow = _row(me, 97.0, "held"), _row(me, 98.0, "held")
    assert client.get("/admin/review/cleanup", headers=ADMIN).json()["count"] == 0
    _decide(client, fast, "invalidate")
    assert _status(slow) == "held"
    assert _decide(client, slow, "clear")["records"] == ["PR", "WR"]


def test_of_two_equal_times_one_stays(client):
    me = register(client, "Equal")
    first, second = _row(me, 90.0, "pending"), _row(me, 90.0, "pending")
    assert client.get("/admin/review/cleanup", headers=ADMIN).json()["lap_ids"] == [second]
    client.post("/admin/review/cleanup", json={"lap_ids": [first, second]}, headers=ADMIN)
    assert _status(first, second) == ["pending", "not_scored"]


# ---------------------------------------------------------------- a best goes away

def _invalidate(client, lap_id):
    assert client.patch(f"/admin/laps/{lap_id}/invalidate", json={"reason": "cut a corner"}, headers=ADMIN).status_code == 200


def _review_no(client, lap_id):
    _decide(client, lap_id, "invalidate")


def _batch_no(client, lap_id):
    out = client.post("/admin/review/batch", json={"lap_ids": [lap_id], "decision": "invalidate"}, headers=ADMIN).json()
    assert out["done"] == [lap_id]


def _admin_integrity(client, lap_id):          # its file "x" does not exist
    client.post(f"/admin/laps/{lap_id}/integrity", headers=ADMIN)
    assert _status(lap_id) == "quarantined"


def _reader_finds_it(client, lap_id):
    integrity.quarantine_by_id(lap_id, integrity.Result(integrity.MISSING))
    assert _status(lap_id) == "quarantined"


def _script(client, lap_id):
    from scripts.ops import integrity_check
    integrity_check.run(["--apply", "--lap", str(lap_id)])
    assert _status(lap_id) == "quarantined"


@pytest.mark.parametrize("take_away", [_invalidate, _review_no, _batch_no, _admin_integrity, _reader_finds_it, _script])
def test_when_the_best_is_gone_the_next_one_goes_to_review(client, take_away):
    me, other = register(client, "Loser"), register(client, "Bystander")
    best = _row(me, 90.0, "pending")             # counts provisionally, and can be decided in every way
    second = _row(me, 92.0, "not_scored")
    _row(me, 94.0)
    slow = _row(me, 95.0, "not_scored")
    elsewhere = _row(me, 99.0, "not_scored", track="Oval")
    _row(me, 98.0, track="Oval")
    _row(other, 91.0)
    theirs = _row(other, 93.0, "not_scored")
    take_away(client, best)
    assert _status(second, slow, elsewhere, theirs) == ["held", "not_scored", "not_scored", "not_scored"]
    [(lap_id, _, detail)] = _audit("lap.requeued")
    assert lap_id == second and detail["because_of_lap"] == best
    assert _decide(client, second, "clear")["records"][0] == "PR"


def test_an_admin_can_count_a_lap_that_is_not_scored(client):
    me = register(client, "Asked")
    _row(me, 90.0)
    lap_id = _row(me, 92.0, "not_scored")
    assert _decide(client, lap_id, "clear")["records"] == []
    assert _status(lap_id) == "cleared"


def test_a_released_lap_is_compared_again(client, monkeypatch):
    me = register(client, "Released")
    lap_id = _row(me, 92.0, "not_scored")
    best = _row(me, 90.0)
    with SessionLocal() as db:
        integrity.quarantine(db, db.get(Lap, lap_id), integrity.Result(integrity.MISSING))
        db.commit()
    _invalidate(client, best)
    assert _status(lap_id) == "quarantined"
    monkeypatch.setattr(integrity, "verify", lambda lap: integrity.Result(integrity.OK))
    client.post(f"/admin/laps/{lap_id}/integrity", params={"release": True}, headers=ADMIN)
    assert _status(lap_id) == "held", "it is the best now"


def test_team_changes_and_deleted_drivers_never_make_it_a_best(client):
    """The driver's own official best is ahead of a not_scored lap in every team and for everybody."""
    boss, me = register(client, "Boss"), register(client, "Mover")
    team = client.post("/teams", json={"name": "Movers"}, headers=headers(boss)).json()
    _row(boss, 80.0)
    best, slow = _row(me, 90.0), _row(me, 92.0, "not_scored")
    client.post("/teams/join", json={"invite_code": team["invite_code"]}, headers=headers(me))

    def bests():
        car = client.get("/leaderboard/car/Ring/Car A").json()
        records = client.get(f"/teams/{team['id']}/records", headers=headers(me)).json()
        return [e["lap_id"] for e in car], [r["lap_time"] for r in records]
    assert bests()[1] == [80.0]
    from server.accounts.driver_lifecycle import delete_driver_rows
    from server.core.models import Driver, TeamMembership
    with SessionLocal() as db:
        db.query(TeamMembership).filter(TeamMembership.driver_id == boss["driver_id"]).delete()
        db.commit()
    assert bests()[1] == [90.0] and _status(slow) == "not_scored"
    with SessionLocal() as db:
        db.query(Driver).filter(Driver.id == boss["driver_id"]).one()
        delete_driver_rows(db, db.get(Driver, boss["driver_id"]))
    assert client.get("/leaderboard/car/Ring/Car A").json()[0]["lap_id"] == best
    with SessionLocal() as db:
        assert scoring.requeue(db, "test") == []


def test_when_cars_are_regrouped_the_laps_are_compared_again(client):
    """The game reports the model of a file name: its laps leave the group whose best had put a lap aside."""
    me, other = register(client, "Alias"), register(client, "Reporter")
    key = "Ferrari 499P"
    slow = _row(me, 99.0, "not_scored", car="397_25_499P", car_class="Hypercar", track="Le Mans")
    best = _row(me, 90.0, car="397_25_499P", car_class="Hypercar", track="Le Mans")
    with SessionLocal() as db:            # only the best is known by its file name
        db.get(Lap, best).car_identity_source = "veh_file"
        from server.catalog.car_identity import fallback_identity
        group = fallback_identity("397_25_499P")
        for lap_id in (slow, best):
            db.get(Lap, lap_id).car_model = group
        db.commit()
    upload_df(client, other, clean_lap(seed=5), lap_time=93.3, vehicle_model="Ferrari 499P")
    assert lap_row(best).car_model == key and lap_row(slow).car_model == group
    assert _status(slow) == "held"


def test_a_late_report_puts_only_a_slower_stored_lap_aside(client):
    me = register(client, "Late")
    from server.laps.lap_check import link_neighbours
    report = {"code": "track_limits_points_previous_lap", "severity": "info", "source": "track_limits_steps", "t": 0.5, "detail": {"added": 1}}
    for best_time, expected in ((90.0, "not_scored"), (99.0, "pending")):
        track = f"Late {best_time}"
        _row(me, best_time, track=track)
        stored = _row(me, 95.0, track=track)
        after = _row(me, 97.0, track=track)
        with SessionLocal() as db:
            a, b = db.get(Lap, stored), db.get(Lap, after)
            a.validation = {"status": "valid", "findings": []}
            a.lap_number, b.lap_number, b.started_at = 1, 2, 95.0
            b.validation = {"status": "valid", "findings": [report]}
            db.flush()
            linked = []
            assert link_neighbours(db, b, new_lap=True, linked=linked) == 1
            for lap in linked:
                scoring.settle(db, lap, actor="system")
            db.commit()
        assert _status(stored) == expected


# ---------------------------------------------------------------- the revalidation script

def test_the_revalidation_uses_the_same_rule(client, capsys):
    from scripts.ops import revalidate_laps
    me = register(client, "Again")
    best = upload_df(client, me, clean_lap(seed=1), lap_time=90.3)["lap_id"]
    flagged = upload_df(client, me, _off_track(2), lap_time=95.3, lap_number=2)["lap_id"]
    waiting = upload_df(client, me, _off_track(3), lap_time=96.3, lap_number=3)["lap_id"]
    suspect = upload_df(client, me, _off_track(4), lap_time=97.3, lap_number=4)["lap_id"]
    assert _status(best, flagged, waiting, suspect) == [None] + ["not_scored"] * 3
    with SessionLocal() as db:
        db.get(Lap, flagged).review_status = None          # as if stored before the rule that finds it
        db.get(Lap, waiting).review_status = "held"
        db.get(Lap, suspect).client_version = "1.0.9"
        db.get(Lap, suspect).lap_time = 96.0               # the re-check finds the time wrong now
        db.get(Lap, suspect).integrity_mac = None
        db.commit()
    assert revalidate_laps.main(["--apply", "--driver", str(me["driver_id"])]) == 0
    assert _status(best, flagged, waiting, suspect) == [None, "not_scored", "held", "held"], "a lap that waited already stays in the queue"


# ---------------------------------------------------------------- the admin's button

def test_the_preview_changes_nothing_and_the_click_takes_exactly_these_laps(client):
    me = register(client, "Queue")
    best = _row(me, 90.0)
    slow, counting = _row(me, 94.0, "held"), _row(me, 101.0, "pending")
    fast, fraud = _row(me, 89.0, "held"), _row(me, 99.0, "held", [OFF, FRAUD])
    assert client.get("/admin/review/cleanup").status_code == 403
    preview = client.get("/admin/review/cleanup", headers=ADMIN).json()
    assert (preview["waiting"], preview["count"], preview["counting_now"], preview["lap_ids"]) == (4, 2, 1, [slow, counting])
    assert [(l["driver_name"], l["lap_time"], l["best_time"]) for l in preview["laps"]] == [("Queue", 94.0, 90.0), ("Queue", 101.0, 90.0)]
    assert _status(slow, counting, fast, fraud) == ["held", "pending", "held", "held"]
    assert _audit("lap.not_scored") == [] and _audit("review.cleanup") == []

    later = _row(me, 95.0, "held")               # came after the preview: not part of what was confirmed
    out = client.post("/admin/review/cleanup", json={"lap_ids": preview["lap_ids"] + [fast, fraud, best, 999999]}, headers=ADMIN).json()
    assert out == {"status": "ok", "done": [slow, counting], "skipped": 4}
    assert _status(slow, counting, fast, fraud, later, best) == ["not_scored", "not_scored", "held", "held", "held", None]
    assert [(i, actor, d["previous"]) for i, actor, d in _audit("lap.not_scored")] == [(slow, "admin", "held"), (counting, "admin", "pending")]
    [(_, actor, detail)] = _audit("review.cleanup")
    assert (actor, detail["laps"], detail["skipped"]) == ("admin", 2, 4)
    assert client.post("/admin/review/cleanup", json={"lap_ids": [slow]}).status_code == 403


def test_a_best_lost_between_preview_and_click_keeps_the_lap_in_the_queue(client):
    me = register(client, "Meanwhile")
    best, slow = _row(me, 90.0), _row(me, 94.0, "held")
    ids = client.get("/admin/review/cleanup", headers=ADMIN).json()["lap_ids"]
    assert ids == [slow]
    _invalidate(client, best)
    assert client.post("/admin/review/cleanup", json={"lap_ids": ids}, headers=ADMIN).json()["done"] == []
    assert _status(slow) == "held"


def test_nothing_tidies_up_by_itself(client):
    me = register(client, "Alone")
    _row(me, 90.0)
    slow = _row(me, 94.0, "held")
    client.get("/admin/review/groups", headers=ADMIN)
    upload_df(client, me, clean_lap(seed=1), track="Ring")
    with SessionLocal() as db:
        assert review.auto_settings(db)["enabled"] is False
        review.auto_release(db)
    assert _status(slow) == "held"


def test_the_automatic_release_leaves_not_scored_laps_alone(client):
    from datetime import datetime, timedelta, timezone
    me = register(client, "Auto")
    _row(me, 90.0)
    lap_id, held = _row(me, 94.0, "not_scored"), _row(me, 89.0, "held")
    with SessionLocal() as db:
        review.set_auto_settings(db, True, 1)
        out = review.auto_release(db, now=datetime.now(timezone.utc) + timedelta(days=30))
        assert out["released"] == [held]
    assert _status(lap_id) == "not_scored"


# ---------------------------------------------------------------- the figures and the lists

def test_the_figures_of_the_profile_add_up(client):
    me = register(client, "Figures")
    for lap_time, status, valid in ((90.0, None, True), (91.0, "cleared", True), (89.0, "held", True), (95.0, "not_scored", True),
                                    (96.0, "not_scored", True), (97.0, "not_scored", False), (98.0, "quarantined", True)):
        _row(me, lap_time, status, valid=valid)
    body = client.get(f"/api/v1/public/drivers/{me['driver_id']}").json()
    figures = [body[k] for k in ("laps_accepted", "laps_invalid", "laps_review", "laps_not_scored")]
    assert figures == [2, 2, 1, 2] and sum(figures) == body["laps_all"] == 7
    assert body["total_laps"] == 2
    assert [e["lap_time"] for e in client.get("/leaderboard/car/Ring/Car A").json()] == [90.0]


def test_the_ai_is_told_that_the_lap_does_not_count(client):
    from server.core.models import Driver
    from server.llm import digest
    me = register(client, "Asks AI")
    _row(me, 90.0)
    _row(me, 95.0, "not_scored")
    _row(me, 89.0, "held")
    with SessionLocal() as db:
        out = digest.list_laps(db, db.get(Driver, me["driver_id"]))
    column = out["columns"].index("scoring")
    assert [row[column] for row in out["rows"]] == ["in review, not counted yet", "not scored: left the track", "counts"]
