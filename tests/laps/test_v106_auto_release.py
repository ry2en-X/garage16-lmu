"""V1.0.6 WP-6: the automatic release goes through ALL candidates (V1.0.5 looked at the first 300 open laps
and stopped), block after block, every lap in its own short transaction; laps that do not qualify never hold up
the ones behind them; several runs at the same time (workers, a manual run) never release or audit a lap twice;
an admin's decision that falls in between is never overwritten; a shutdown ends it cleanly; one failing lap does
not end the run; while the setting is off nothing is read or written but that setting.

The rules themselves (which lap qualifies) are unchanged and tested in test_v105_review_batch.py."""
from __future__ import annotations

import contextlib
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from server.core.database import SessionLocal, engine
from server.core.models import AuditEvent, Lap
from server.laps import review
from server.laps import track_limits as tl
from tests.helpers.v106_wp6 import add_driver, add_lap

OLD = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)


def _finding(code="four_wheels_off", severity="review"):
    return {"code": code, "severity": severity, "source": "surface_type", "at": 500.0, "tier": tl.tier_of(code)}


def _open_lap(db, driver_id, qualifies=True, **kw):
    findings = [_finding()] if qualifies else [_finding(), _finding("edge_exceeded")]
    fields = dict(review_status="held", validation={"status": "review", "findings": findings},
                  uploaded_at=OLD, track_name=f"Track {len(findings)}")
    fields.update(kw)
    return add_lap(db, driver_id, **fields)


def _setup(db, qualifying, other=0, enabled=True):
    """`other` laps that do not qualify FIRST (the lowest ids), then `qualifying` laps."""
    d = add_driver(db)
    bad = [_open_lap(db, d.id, qualifies=False).id for _ in range(other)]
    good = [_open_lap(db, d.id).id for _ in range(qualifying)]
    db.commit()
    if enabled:
        review.set_auto_settings(db, True, 7)
    return d, bad, good


def _status(ids):
    with SessionLocal() as db:
        return {i: s for i, s in db.query(Lap.id, Lap.review_status).filter(Lap.id.in_(ids))}


def _auto_audits():
    with SessionLocal() as db:
        return [e.lap_id for e in db.query(AuditEvent).filter(AuditEvent.kind == "lap.reviewed", AuditEvent.actor == "system")]


# ---------------------------------------------------------------- more than 300 candidates

def test_all_candidates_are_checked_not_only_the_first_300(client):
    with SessionLocal() as db:
        _, bad, good = _setup(db, qualifying=120, other=380)   # 380 that stay come first by id
        out = review.auto_release(db)
    assert out["released"] == good and out["checked"] == 500 and out["complete"] and not out["failed"] and not out["busy"]
    assert set(_status(good).values()) == {"cleared"} and set(_status(bad).values()) == {"held"}
    assert sorted(_auto_audits()) == sorted(good), "one audit entry per released lap"


def test_laps_that_do_not_qualify_never_hold_up_the_ones_behind_them(client):
    with SessionLocal() as db:
        _, bad, good = _setup(db, qualifying=5, other=40)
        out = review.auto_release(db, block_size=10)    # four blocks of 'no' before the first 'yes'
    assert out["released"] == good and out["checked"] == 45


def test_max_blocks_cuts_the_call_and_says_so_and_the_next_call_goes_on(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=25)
        first = review.auto_release(db, block_size=10, max_blocks=1)
        assert first["released"] == good[:10] and first["complete"] is False
        second = review.auto_release(db, block_size=10)
    assert second["released"] == good[10:] and second["complete"] is True


def test_the_age_and_the_days_setting_still_decide(client):
    with SessionLocal() as db:
        d = add_driver(db)
        old = _open_lap(db, d.id, uploaded_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=8)).id
        young = _open_lap(db, d.id, uploaded_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=6)).id
        db.commit()
        review.set_auto_settings(db, True, 7)
        out = review.auto_release(db)
    assert out["released"] == [old] and _status([young])[young] == "held"


def test_a_pending_lap_and_an_invalid_one(client):
    with SessionLocal() as db:
        d = add_driver(db)
        pending = _open_lap(db, d.id, review_status="pending").id
        invalid = _open_lap(db, d.id, is_valid=False).id
        quarantined = _open_lap(db, d.id, review_status="quarantined").id
        claimed_bad = _open_lap(db, d.id, client_claimed_valid=False).id
        db.commit()
        review.set_auto_settings(db, True, 7)
        out = review.auto_release(db)
    assert out["released"] == [pending]
    assert _status([invalid, quarantined, claimed_bad]) == {invalid: "held", quarantined: "quarantined", claimed_bad: "held"}


# ---------------------------------------------------------------- off: nothing happens

def test_while_off_only_the_setting_is_read_and_nothing_is_written(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=10, enabled=False)
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def spy(conn, cursor, statement, *a):
        statements.append(statement)

    try:
        with SessionLocal() as db:
            out = review.auto_release(db, stop=threading.Event())
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert out["enabled"] is False and out["released"] == [] and out["checked"] == 0
    touched = [s for s in statements if "laps" in s.lower() or "audit" in s.lower()]
    assert touched == [], f"the laps and the audit log are not touched while off: {touched}"
    assert set(_status(good).values()) == {"held"} and _auto_audits() == []


# ---------------------------------------------------------------- several runs at once

def test_a_second_run_while_one_is_going_on_does_nothing_and_says_busy(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=6)
    seen = {}
    started, release_it = threading.Event(), threading.Event()
    real = review._release_one

    def slow(db, lap_id, settings):
        started.set()
        release_it.wait(10)
        return real(db, lap_id, settings)

    def first_run():
        with SessionLocal() as db:
            seen["first"] = review.auto_release(db)

    review._release_one = slow
    try:
        t = threading.Thread(target=first_run)
        t.start()
        assert started.wait(10)
        with SessionLocal() as db:
            second = review.auto_release(db)
        release_it.set()
        t.join(20)
    finally:
        review._release_one = real
    assert second["busy"] is True and second["released"] == []
    assert seen["first"]["released"] == good and not seen["first"]["busy"]
    assert sorted(_auto_audits()) == sorted(good)


@contextlib.contextmanager
def _no_run_lock():
    yield True


def test_without_the_run_lock_two_runs_still_release_and_audit_each_lap_once(client, monkeypatch):
    """The run lock only saves work: the per-lap lock and re-check is what prevents a double release."""
    monkeypatch.setattr(review, "_single_run", _no_run_lock)
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=60)
    results, barrier = [], threading.Barrier(4)

    def run():
        with SessionLocal() as db:
            barrier.wait(10)
            results.append(review.auto_release(db, block_size=15))

    threads = [threading.Thread(target=run) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    released = [i for r in results for i in r["released"]]
    assert len(results) == 4
    assert len(released) == len(set(released)), "no lap is released by two runs"
    audits = _auto_audits()
    assert len(audits) == len(set(audits)), "no duplicate audit entry"
    assert sorted(audits) == sorted(released), "every release has its one audit entry, nothing else does"
    with SessionLocal() as db:   # what a run lost to a lock timeout is taken by the next run
        released += review.auto_release(db)["released"]
    assert sorted(released) == good and sorted(_auto_audits()) == good


def test_a_manual_run_and_the_background_cycle_at_the_same_time(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=40)
    from server.ops import background

    results, barrier = [], threading.Barrier(2)

    def manual():
        with SessionLocal() as db:
            barrier.wait(10)
            results.append(review.auto_release(db, block_size=10))

    def cycle():
        barrier.wait(10)
        results.append(background.release_cycle(threading.Event()))

    threads = [threading.Thread(target=manual), threading.Thread(target=cycle)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    released = [i for r in results for i in r["released"]]
    assert sorted(released) == good, "every lap once, whoever did it"
    assert sum(1 for r in results if r["busy"]) + sum(1 for r in results if r["released"]) >= 1
    audits = _auto_audits()
    assert sorted(audits) == good and len(audits) == len(set(audits))
    assert set(_status(good).values()) == {"cleared"}


# ---------------------------------------------------------------- an admin decision is never overwritten

def test_an_admin_decision_between_reading_and_releasing_is_not_overwritten(client, monkeypatch):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=4)
    victim = good[1]
    real = review._release_one

    def admin_comes_first(db, lap_id, settings):
        if lap_id == victim:
            with SessionLocal() as other:     # the admin invalidates the lap right now
                review.apply_review(other, other.get(Lap, lap_id), "invalidate", "my decision")
                other.commit()
        return real(db, lap_id, settings)

    monkeypatch.setattr(review, "_release_one", admin_comes_first)
    with SessionLocal() as db:
        out = review.auto_release(db)
    assert victim not in out["released"] and out["released"] == [i for i in good if i != victim]
    with SessionLocal() as db:
        lap = db.get(Lap, victim)
        assert lap.review_status == "invalidated" and lap.is_valid is False
        assert lap.validation["review"]["decision"] == "invalidate" and "auto" not in lap.validation["review"]
    mine = [e for e in _auto_audits() if e == victim]
    assert mine == [], "no automatic audit entry for the lap the admin decided"


def test_an_admin_clear_in_between_is_not_audited_a_second_time_as_automatic(client, monkeypatch):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=2)
    victim = good[0]
    real = review._release_one

    def admin_comes_first(db, lap_id, settings):
        if lap_id == victim:
            with SessionLocal() as other:
                review.apply_review(other, other.get(Lap, lap_id), "clear", "ok")
                other.commit()
        return real(db, lap_id, settings)

    monkeypatch.setattr(review, "_release_one", admin_comes_first)
    with SessionLocal() as db:
        out = review.auto_release(db)
    assert out["released"] == [good[1]]
    with SessionLocal() as db:
        events = [(e.actor, e.detail.get("auto")) for e in db.query(AuditEvent).filter(AuditEvent.lap_id == victim, AuditEvent.kind == "lap.reviewed")]
    assert events == [("admin", None)]


def test_release_one_reports_what_happened(client):
    with SessionLocal() as db:
        _, bad, good = _setup(db, qualifying=1, other=1)
        settings = review.auto_settings(db)
        assert review._release_one(db, 999_999, settings) is False, "a lap that is gone"
        assert review._release_one(db, bad[0], settings) is False, "a lap that does not qualify"
        assert review._release_one(db, good[0], settings) is True
        assert review._release_one(db, good[0], settings) is False, "already released: never twice"
    assert _auto_audits() == good


# ---------------------------------------------------------------- shutdown, errors, setting switched off meanwhile

def test_stop_ends_the_run_between_two_laps_and_the_next_run_continues(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=12)
    stop = threading.Event()
    real = review._release_one
    count = {"n": 0}

    def stopping(db, lap_id, settings):
        out = real(db, lap_id, settings)
        count["n"] += 1
        if count["n"] == 5:
            stop.set()
        return out

    review._release_one = stopping
    try:
        with SessionLocal() as db:
            first = review.auto_release(db, stop=stop, block_size=4)
    finally:
        review._release_one = real
    assert first["released"] == good[:5] and first["complete"] is False
    assert set(_status(good[5:]).values()) == {"held"}
    with SessionLocal() as db:
        second = review.auto_release(db)
    assert second["released"] == good[5:] and second["complete"]
    assert sorted(_auto_audits()) == sorted(good)


def test_a_stop_before_the_start_does_nothing(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=3)
        stop = threading.Event()
        stop.set()
        out = review.auto_release(db, stop=stop)
    assert out["released"] == [] and out["complete"] is False and set(_status(good).values()) == {"held"}


def test_one_failing_lap_does_not_end_the_run(client, monkeypatch):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=5)
    real = review.apply_review

    def flaky(db, lap, decision, *a, **kw):
        if lap.id == good[2]:
            raise RuntimeError("boom")
        return real(db, lap, decision, *a, **kw)

    monkeypatch.setattr(review, "apply_review", flaky)
    with SessionLocal() as db:
        out = review.auto_release(db)
    assert out["released"] == [i for i in good if i != good[2]] and out["failed"] == 1
    assert _status([good[2]])[good[2]] == "held", "rolled back: nothing half-written"
    assert good[2] not in _auto_audits()
    monkeypatch.setattr(review, "apply_review", real)
    with SessionLocal() as db:
        assert review.auto_release(db)["released"] == [good[2]], "the next run takes it"


def test_switching_the_setting_off_while_it_runs_stops_it(client):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=20)
    real = review._release_one
    state = {"n": 0}

    def switch_off(db, lap_id, settings):
        out = real(db, lap_id, settings)
        state["n"] += 1
        if state["n"] == 3:
            with SessionLocal() as other:
                review.set_auto_settings(other, False, 7)
        return out

    review._release_one = switch_off
    try:
        with SessionLocal() as db:
            out = review.auto_release(db, block_size=5)
    finally:
        review._release_one = real
    assert out["released"] == good[:5] and out["complete"] is False, "the block in progress is finished, then it stops"
    assert set(_status(good[5:]).values()) == {"held"}


def test_the_admin_list_looks_at_one_block_and_the_manual_run_at_all(client):
    admin = {"X-Admin-Token": "test-admin-token"}
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=review.AUTO_BLOCK + 30)
    groups = client.get("/admin/review/groups", headers=admin).json()
    assert len(groups["auto_released"]) == review.AUTO_BLOCK, "opening the list does one block"
    out = client.post("/admin/review/auto-release/run", headers=admin).json()
    assert len(out["released"]) == 30 and out["complete"] is True and out["busy"] is False
    assert set(_status(good).values()) == {"cleared"}


def test_the_pre_check_is_not_stricter_than_the_rules(client):
    """The block query reads a few columns only; the rules must give the same answer on such a row."""
    with SessionLocal() as db:
        d = add_driver(db)
        lap = _open_lap(db, d.id)
        db.commit()
        row = db.query(Lap.id, Lap.review_status, Lap.is_valid, Lap.client_claimed_valid, Lap.validation).filter(Lap.id == lap.id).one()
        assert review.auto_release_reason(row) is None and review.auto_release_reason(db.get(Lap, lap.id)) is None


@pytest.mark.parametrize("blocks", [1, 3])
def test_a_run_that_ends_exactly_on_a_block_edge_reports_complete(client, blocks):
    with SessionLocal() as db:
        _, _, good = _setup(db, qualifying=10 * blocks)
        out = review.auto_release(db, block_size=10)
    assert out["released"] == good and out["complete"] is True
