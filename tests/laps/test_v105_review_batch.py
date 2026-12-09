"""V1.0.5 WP-D: review in bulk (groups, batch decision, audit), the map's outline endpoint and the
automatic release (off by default; on: only laps that LMU counted and that show only four_wheels_off)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from server.core.database import SessionLocal
from server.core.models import AuditEvent, Lap
from server.laps import review
from server.laps import track_limits as tl
from tests.helpers.v093 import clean_lap, lap_row, register, upload_df

ADMIN = {"X-Admin-Token": "test-admin-token"}


def _grass(seed, at=1000):
    df = clean_lap(seed=seed)
    for w in tl.WHEELS:
        col = np.zeros(len(df), dtype=np.float32)
        col[at:at + 10] = 2.0
        df[f"surface_type_{w}"] = col
    return df


def _held(c, me, seed, number, **kw):
    out = upload_df(c, me, _grass(seed), lap_time=88.0 + seed / 100, lap_number=number,
                    recorded_at=1_700_000_000 + number * 100, **kw)
    lap = lap_row(out["lap_id"])
    assert lap.review_status == "held"
    return lap.id


def _age(lap_id, days):
    with SessionLocal() as db:
        db.get(Lap, lap_id).uploaded_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
        db.commit()


def _audits(kind="lap.reviewed"):
    with SessionLocal() as db:
        return [(e.actor, e.lap_id, e.detail) for e in db.query(AuditEvent).filter(AuditEvent.kind == kind).order_by(AuditEvent.id)]


def test_groups_batch_clear_and_audit(client):
    me = register(client, "Batch Driver")
    ids = [_held(client, me, 21 + i, i + 1) for i in range(3)]
    groups = client.get("/admin/review/groups", headers=ADMIN).json()
    assert groups["laps"] == 3 and groups["auto_release"] == {"enabled": False, "days": 7, "default_days": 7}
    assert sum(g["count"] for g in groups["groups"]) == 3
    group = groups["groups"][0]
    assert group["session"]["driver_name"] == "Batch Driver" and group["codes"] == ["four_wheels_off"]
    assert group["spot_m"] and len(group["places_m"]) == group["count"]
    # one decision for the whole group
    resp = client.post("/admin/review/batch", json={"lap_ids": [l["id"] for l in group["laps"]], "decision": "clear", "note": "kerb"}, headers=ADMIN)
    assert resp.status_code == 200 and sorted(resp.json()["done"]) == sorted(l["id"] for l in group["laps"])
    audits = _audits()
    assert len(audits) == group["count"] and all(a[0] == "admin" and a[2]["batch"] is True for a in audits)
    for lap_id in resp.json()["done"]:
        assert lap_row(lap_id).review_status == "cleared"
    # a second decision on the same laps is skipped, not an error
    again = client.post("/admin/review/batch", json={"lap_ids": [ids[0], 999999], "decision": "invalidate"}, headers=ADMIN).json()
    assert again["done"] == [] or lap_row(again["done"][0]).review_status == "invalidated"
    assert {s["reason"] for s in again["skipped"]} >= {"not_found"}


def test_batch_invalidate_and_single_decision_still_work(client):
    me = register(client, "Batch Two")
    a, b = _held(client, me, 31, 1), _held(client, me, 32, 2)
    assert client.post("/admin/review/batch", json={"lap_ids": [a], "decision": "invalidate", "note": "cut"}, headers=ADMIN).json()["done"] == [a]
    lap = lap_row(a)
    assert lap.is_valid is False and lap.review_status == "invalidated" and lap.invalid_reason == ["admin review: cut"]
    assert client.post(f"/admin/laps/{b}/review", json={"decision": "clear"}, headers=ADMIN).json()["review_status"] == "cleared"


def test_batch_needs_the_admin_token(client):
    assert client.post("/admin/review/batch", json={"lap_ids": [1], "decision": "clear"}).status_code in (401, 403)
    assert client.get("/admin/review/groups").status_code in (401, 403)
    assert client.put("/admin/review/auto-release", json={"enabled": True, "days": 3}).status_code in (401, 403)
    assert client.post("/admin/review/batch", json={"lap_ids": [], "decision": "clear"}, headers=ADMIN).status_code == 422


def test_auto_release_is_off_by_default_and_does_nothing(client):
    me = register(client, "Auto Off")
    lap_id = _held(client, me, 41, 1)
    _age(lap_id, 30)
    assert client.get("/admin/review/auto-release", headers=ADMIN).json() == {"enabled": False, "days": 7, "default_days": 7}
    out = client.post("/admin/review/auto-release/run", headers=ADMIN).json()
    assert out["released"] == [] and lap_row(lap_id).review_status == "held"
    assert client.get("/admin/review/groups", headers=ADMIN).json()["auto_released"] == []


def test_auto_release_on_releases_only_old_matching_laps(client):
    me = register(client, "Auto On")
    old, young = _held(client, me, 51, 1), _held(client, me, 52, 2)
    # a lap with another reason than four_wheels_off must stay (here: a second finding added by hand)
    other = _held(client, me, 53, 3)
    for lap_id in (old, other):
        _age(lap_id, 10)
    with SessionLocal() as db:
        lap = db.get(Lap, other)
        v = dict(lap.validation)
        v["findings"] = list(v["findings"]) + [{"code": "edge_exceeded", "severity": "review", "source": "track_edge", "at": 500.0, "tier": "heuristic"}]
        lap.validation = v
        db.commit()
    resp = client.put("/admin/review/auto-release", json={"enabled": True, "days": 7}, headers=ADMIN)
    assert resp.json() == {"enabled": True, "days": 7, "default_days": 7}
    out = client.post("/admin/review/auto-release/run", headers=ADMIN).json()
    assert out["released"] == [old]
    assert lap_row(old).review_status == "cleared" and lap_row(young).review_status == "held" and lap_row(other).review_status == "held"
    audit = [a for a in _audits() if a[1] == old]
    assert audit and audit[0][0] == "system" and audit[0][2]["auto"] is True and audit[0][2]["days"] == 7
    assert "auto release after 7 days" in audit[0][2]["note"]
    assert lap_row(old).validation["review"]["auto"] is True
    # the settings change is in the audit log, too
    assert _audits("review.auto_release_set")[0][2]["enabled"] is True


def test_auto_release_reason_rules():
    def lap(findings, **kw):
        base = dict(review_status="held", is_valid=True, client_claimed_valid=True, validation={"findings": findings})
        base.update(kw)
        from types import SimpleNamespace
        return SimpleNamespace(**base)

    f4 = {"code": "four_wheels_off", "severity": "review", "source": "surface_type", "at": 10.0}
    assert review.auto_release_reason(lap([f4])) is None
    assert review.auto_release_reason(lap([f4, {"code": "wheels_off", "severity": "info"}])) is None
    assert review.auto_release_reason(lap([f4, {"code": "track_limits_points", "severity": "info"}])) == "lmu_finding"
    assert review.auto_release_reason(lap([f4, {"code": "game_invalidated", "severity": "invalid"}])) == "lmu_finding"
    assert review.auto_release_reason(lap([f4, {"code": "edge_exceeded", "severity": "review"}])) == "other_reason"
    assert review.auto_release_reason(lap([])) == "other_reason"
    assert review.auto_release_reason(lap([f4], client_claimed_valid=False)) == "client_invalid"
    assert review.auto_release_reason(lap([f4], review_status="cleared")) == "not_open"
    assert review.auto_release_reason(lap([f4], validation={"findings": [f4], "fair_play": {"x": 1}})) == "decided_or_fair_play"


def test_days_are_validated(client):
    assert client.put("/admin/review/auto-release", json={"enabled": True, "days": 0}, headers=ADMIN).status_code == 422
    assert client.put("/admin/review/auto-release", json={"enabled": True, "days": 91}, headers=ADMIN).status_code == 422


def test_outline_for_the_map(client):
    me = register(client, "Map Driver")
    upload_df(client, me, clean_lap(seed=5), lap_time=90.0)
    out = client.get("/admin/review/outline", params={"track_name": "Le Mans"}, headers=ADMIN)
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["x"] and body["grid"]["step"] > 0
    assert client.get("/admin/review/outline", params={"track_name": "Nowhere"}, headers=ADMIN).status_code == 404


# ---------------------------------------------------------------- whole-second lap times (Le Mans 207.000 ...)

def test_a_whole_second_lap_with_exact_sectors_is_a_warning_listed_for_the_admin(client):
    me = register(client, "Round Time")
    out = upload_df(client, me, clean_lap(seed=7, lap_time=207.0), lap_time=207.0, sector_times=[70.0, 68.5, 68.5])
    lap = lap_row(out["lap_id"])
    finding = next(f for f in lap.validation["findings"] if f["code"] == "lap_time_whole_seconds")
    assert finding["severity"] == "info" and finding["detail"]["lap_time"] == 207.0
    assert "telemetry_s" in finding["detail"] and "difference_s" in finding["detail"]
    assert lap.is_valid is True and lap.review_status is None      # keeps counting
    hints = client.get("/admin/review/groups", headers=ADMIN).json()["data_hints"]
    assert [h["id"] for h in hints] == [lap.id]
    # an admin look removes it from the list
    assert client.post("/admin/review/batch", json={"lap_ids": [lap.id], "decision": "clear"}, headers=ADMIN).json()["done"] == [lap.id]
    assert client.get("/admin/review/groups", headers=ADMIN).json()["data_hints"] == []


def test_no_warning_without_exact_sectors_or_with_a_normal_time(client):
    me = register(client, "Normal Time")
    a = upload_df(client, me, clean_lap(seed=8, lap_time=207.0), lap_time=207.0, sector_times=[70.0, 68.5, 68.0], lap_number=1)   # sectors do not add up
    b = upload_df(client, me, clean_lap(seed=9, lap_time=207.321), lap_time=207.321, sector_times=[70.0, 68.5, 68.821], lap_number=2)
    for body in (a, b):
        lap = lap_row(body["lap_id"])
        assert not any(f["code"] == "lap_time_whole_seconds" for f in (lap.validation or {}).get("findings", []))


def test_236_9998_counts_as_whole_seconds():
    import numpy as np

    from server.laps.lap_decision import _whole_seconds

    cols = {"t": np.linspace(0, 237.0, 100), "lap_dist": np.linspace(0, 13000, 100)}
    out = _whole_seconds(cols, 0, 236.9998, [80.0, 78.0, 236.9998 - 158.0])
    assert out and out[0].detail["telemetry_s"] == 237.0 and out[0].detail["difference_s"] == pytest.approx(0.0002, abs=1e-3)
    assert _whole_seconds(cols, 0, 236.9998, [80.0, None, None]) == []
