"""Migration 0022 (V1.0.5): stored sector times of 0 become null, the rest stays."""
from __future__ import annotations

import json

import sqlalchemy as sa

from tests.db.test_migrations import _run_alembic


def _insert(conn, lap_id, sectors):
    conn.execute(sa.text(
        "INSERT INTO laps (id, driver_id, track_name, car_name, session_type, lap_number, lap_time, sector_times, "
        "is_valid, started_at, recorded_at, sample_count, telemetry_hash, telemetry_path, uploaded_at) VALUES "
        "(:id, 1, 'Bahrain', 'Cadillac', 10, 1, 90.0, :s, 1, 0, 0, 100, :h, '/x', '2026-12-01 10:00:00')"),
        {"id": lap_id, "s": json.dumps(sectors), "h": f"{lap_id:064d}"})


def test_zero_sectors_become_null_and_the_downgrade_runs(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    assert _run_alembic("upgrade", "0021", db_url=url).returncode == 0
    engine = sa.create_engine(url)
    cols = {c["name"]: c for c in sa.inspect(engine).get_columns("drivers")}
    with engine.begin() as conn:
        required = [n for n, c in cols.items() if not c["nullable"] and c["default"] is None and n != "id"]
        values = {n: ("2026-12-01 10:00:00" if "at" in n else ("0" if "access" in n else "x")) for n in required}
        conn.execute(sa.text(f"INSERT INTO drivers (id, {', '.join(required)}) VALUES (1, {', '.join(':' + n for n in required)})"), values)
        _insert(conn, 1, [32.46, 0.0, 0.0])
        _insert(conn, 2, [30.0, 31.0, 29.0])
        _insert(conn, 3, [0, 0, 0])
        _insert(conn, 4, [30.0, None, 29.0])
    up = _run_alembic("upgrade", "0022", db_url=url)
    assert up.returncode == 0, up.stderr
    with engine.connect() as conn:
        rows = {i: json.loads(s) for i, s in conn.execute(sa.text("SELECT id, sector_times FROM laps"))}
    assert rows == {1: [32.46, None, None], 2: [30.0, 31.0, 29.0], 3: [None, None, None], 4: [30.0, None, 29.0]}
    down = _run_alembic("downgrade", "0021", db_url=url)
    assert down.returncode == 0, down.stderr
    # V1.0.4 expects numbers only: every null is a 0.0 again (review finding W1)
    with engine.connect() as conn:
        rows = {i: json.loads(s) for i, s in conn.execute(sa.text("SELECT id, sector_times FROM laps"))}
    assert rows == {1: [32.46, 0.0, 0.0], 2: [30.0, 31.0, 29.0], 3: [0.0, 0.0, 0.0], 4: [30.0, 0.0, 29.0]}
    again = _run_alembic("upgrade", "head", db_url=url)
    assert again.returncode == 0, again.stderr
