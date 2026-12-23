"""V1.0.9: python -m server.ops.check_lap_integrity — how far reported lap times and telemetry are apart over all
stored laps, per client version, and how many would be held at 0.3 / 0.5 / 1.0 s. Reads only."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from server.core.database import SessionLocal
from server.core.models import AuditEvent, Lap
from server.ops import check_lap_integrity as check
from tests.helpers.driven_laps import HYPERCAR, drive
from tests.helpers.v093 import clean_lap, lap_row, register, upload_df


def _state():
    with SessionLocal() as db:
        return ([(l.id, l.is_valid, l.review_status, json.dumps(l.validation, sort_keys=True), json.dumps(l.lap_stats, sort_keys=True))
                 for l in db.query(Lap).order_by(Lap.id)], db.query(AuditEvent).count())


def _store(client, account, n, off):
    """A lap whose telemetry is `off` seconds longer than its time, counting as V1.0.8 let it count."""
    lap_id = upload_df(client, account, clean_lap(lap_time=90.0 + off, seed=n), lap_time=90.0, lap_number=n,
                       recorded_at=1_700_000_000 + 100 * n, started_at=100.0 * n, driven=False)["lap_id"]
    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        lap.review_status, lap.client_version = None, "1.0.6" if n % 2 else "1.0.8"
        db.commit()
    return lap_id


def test_the_distribution_and_the_three_limits(client, capsys):
    me = register(client, "Measured")
    offs = [0.0, 0.05, -0.1, 0.1, 0.35, -0.4, 0.7, 1.4]
    # 89.9996 and the like are not on whole seconds; 90.0 is, so its limit is at least 0.7 (LMU's rounding)
    ids = []
    for n, off in enumerate(offs, start=1):
        ids.append(_store(client, me, n, off))
        with SessionLocal() as db:
            lap = db.get(Lap, ids[-1])
            lap.lap_time = 90.01
            db.commit()
    before = _state()
    with SessionLocal() as db:
        result = check.measure(db)
    assert result["laps_read"] == 8 and result["skipped"] == {}
    assert result["would_be_held"] == {"0.3": 4, "0.5": 2, "1.0": 1}
    assert set(result["per_client"]) == {"1.0.6", "1.0.8"} and sum(v["laps"] for v in result["per_client"].values()) == 8
    sizes = np.abs(np.array(offs) - 0.01)
    assert abs(result["all"]["median"] - np.median(sizes)) < 0.002 and abs(result["all"]["max"] - 1.39) < 0.002
    assert abs(result["all"]["p95"] - np.percentile(sizes, 95)) < 0.002 and result["counting"]["laps"] == 8
    assert [w["lap_id"] for w in result["worst"][:2]] == [ids[7], ids[6]] and result["worst"][0]["difference_s"] == 1.39
    assert check.main(["--details", "1"]) == 0
    out = capsys.readouterr().out
    assert "client 1.0.6" in out and "limit 0.5 s: 2 (25.0 %)   <- set now" in out and f"lap {ids[7]}:" in out and "Nothing was changed." in out
    assert _state() == before


def test_missing_and_damaged_files_are_counted(client, capsys):
    me = register(client, "Damaged")
    paths = [Path(lap_row(_store(client, me, n, 0.0)).telemetry_path) for n in (1, 2, 3, 4)]
    for path in paths[:3]:
        path.chmod(0o600)
    paths[0].unlink()
    paths[1].write_bytes(b"this is not a lap")
    paths[2].write_bytes(paths[2].read_bytes()[:2000])
    with SessionLocal() as db:
        lap = db.query(Lap).filter(Lap.telemetry_path == str(paths[3])).one()
        lap.telemetry_path = "/etc/hostname"                       # outside the storage folder: never opened
        db.commit()
    with SessionLocal() as db:
        result = check.measure(db, compare=True)
    assert result["skipped"] == {check.MISSING: 2, check.UNREADABLE: 2} and result["all"] is None
    assert "Nothing to measure." in check.report(result)


def test_the_comparison_names_copies_and_the_most_similar_lap(client, capsys):
    me = register(client, "Compared")
    laps = [drive("Short GP", HYPERCAR, 1, n) for n in (1, 2, 3)]
    for n, lap in enumerate([*laps, laps[0]], start=1):
        df = lap.df.copy()
        if n == 4:
            df["speed"] += 0.01
        upload_df(client, me, df, driven=False, **{**lap.meta(), "lap_number": n, "recorded_at": 1_700_000_000 + 100 * n, "started_at": 100.0 * n})
    with SessionLocal() as db:
        lap = db.query(Lap).order_by(Lap.id.desc()).first()
        assert lap.review_status == "held"
        lap.review_status = None                                  # as if V1.0.8 had stored it
        db.commit()
    before = _state()
    with SessionLocal() as db:
        result = check.measure(db, compare=True)
    assert result["comparison"]["findings"] == {"telemetry_near_copy": 1}
    assert result["comparison"]["most_similar_earlier_lap_pct"]["max"] == 100.0
    assert "telemetry_near_copy: 1" in check.report(result) and "highest 100 %" in check.report(result)
    assert _state() == before


def test_the_laps_are_read_in_batches_newest_first(client, monkeypatch):
    me = register(client, "Batches")
    ids = [_store(client, me, n, 0.0) for n in range(1, 6)]
    monkeypatch.setattr(check, "BATCH", 2)
    with SessionLocal() as db:
        assert [row.id for row in check._laps(db, None)] == ids[::-1]
        assert [row.id for row in check._laps(db, 3)] == ids[:1:-1]
        assert check.measure(db, limit=3)["laps_read"] == 3


def test_an_empty_server_and_the_command_line(client, capsys):
    assert check.main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["laps_read"] == 0
    root = Path(__file__).resolve().parents[2]
    shown = subprocess.run([sys.executable, "-m", "server.ops.check_lap_integrity", "--help"], cwd=root, capture_output=True, text=True, timeout=120)
    assert shown.returncode == 0 and "--compare" in shown.stdout, shown.stderr
