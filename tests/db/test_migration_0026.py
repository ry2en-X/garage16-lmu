"""Migration 0026 (V1.0.9): "LMP2" becomes "LMP2 ELMS" in laps and race rule sets; car_class_raw stays; the
downgrade gives back exactly what was changed. SQLite always, PostgreSQL when GARAGE16_TEST_PG_ADMIN_URL is set."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "alembic" / "versions" / "0026_lmp2_is_lmp2_elms.py").read_text(encoding="utf-8")
ADMIN = os.environ.get("GARAGE16_TEST_PG_ADMIN_URL")

# id: (car_class, car_class_raw) before the upgrade
LAPS = {1: ("LMP2", "LMP2"), 2: ("LMP2 ELMS", "LMP2_ELMS"), 3: ("LMP2 WEC", "LMP2_WEC"), 4: ("GT3", "LMGT3"),
        5: (None, None), 6: ("lmp2", " lmp2 ")}
RULES = {1: "LMP2", 2: "LMP2 ELMS", 3: "GT3", 4: None}


def _alembic(url, *args):
    env = {**os.environ, "GARAGE16_DB_URL": url, "GARAGE16_ENV": "development"}
    result = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


@pytest.fixture(params=["sqlite", "postgres"])
def url(request, tmp_path):
    if request.param == "sqlite":
        yield f"sqlite:///{tmp_path / 'm.db'}"
        return
    if not ADMIN:
        pytest.skip("no PostgreSQL (GARAGE16_TEST_PG_ADMIN_URL)")
    name = f"g16_webdata_{uuid.uuid4().hex[:10]}"
    admin = sa.create_engine(ADMIN, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    try:
        yield sa.engine.make_url(ADMIN).set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def _fill(engine):
    meta = sa.MetaData()
    meta.reflect(engine, only=["drivers", "laps", "race_rule_sets"])
    drivers, laps, rules = meta.tables["drivers"], meta.tables["laps"], meta.tables["race_rule_sets"]
    with engine.begin() as conn:
        conn.execute(drivers.insert().values(id=1, display_name="A", token_hash="t", client_secret="c", is_locked=False,
                                             email_verified=False, llm_access=False))
        for lap_id, (cls, raw) in LAPS.items():
            conn.execute(laps.insert().values(
                id=lap_id, driver_id=1, track_name="Monza", car_name="C", car_class=cls, car_class_raw=raw, session_type=10,
                lap_number=1, lap_time=100.0, sector_times=[30, 30, 40], is_valid=True, client_claimed_valid=True,
                started_at=0, recorded_at=0, telemetry_hash=f"{lap_id:064d}", telemetry_path="/x", integrity_mac=f"mac{lap_id}"))
        for rule_id, cls in RULES.items():
            conn.execute(rules.insert().values(id=rule_id, name=f"r{rule_id}", car_class=cls, rules={"race_laps": 10}))


def _state(engine):
    with engine.connect() as conn:
        laps = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(sa.text("SELECT id, car_class, car_class_raw, integrity_mac FROM laps"))}
        rules = dict(conn.execute(sa.text("SELECT id, car_class FROM race_rule_sets")).fetchall())
        notes = conn.execute(sa.text("SELECT COUNT(*) FROM app_settings WHERE key LIKE 'migration_0026%'")).scalar()
    return laps, rules, notes


def test_it_follows_0025():
    assert 'revision: str = "0026"' in TEXT and 'down_revision: Union[str, None] = "0025"' in TEXT


def test_up_and_down_on_a_filled_database(url):
    _alembic(url, "upgrade", "0025")
    engine = sa.create_engine(url)
    _fill(engine)
    before = _state(engine)

    _alembic(url, "upgrade", "0026")
    laps, rules, notes = _state(engine)
    assert {i: v[0] for i, v in laps.items()} == {1: "LMP2 ELMS", 2: "LMP2 ELMS", 3: "LMP2 WEC", 4: "GT3", 5: None, 6: "LMP2 ELMS"}
    assert {i: v[1:] for i, v in laps.items()} == {i: v[1:] for i, v in before[0].items()}, "raw class and MAC untouched"
    assert rules == {1: "LMP2 ELMS", 2: "LMP2 ELMS", 3: "GT3", 4: None} and notes == 1

    _alembic(url, "downgrade", "0025")
    assert _state(engine) == before, "exactly the changed rows go back"
    _alembic(url, "upgrade", "head")
    assert _state(engine)[0][1][0] == "LMP2 ELMS"
    engine.dispose()
