"""Migration 0024 (V1.0.6): client version and last upload per PC — additive, reversible, matches the model."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[2]
NEW = {"client_version", "last_upload_at"}


def _alembic(url, *args):
    env = {**os.environ, "GARAGE16_DB_URL": url, "GARAGE16_ENV": "development"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)


def _columns(url):
    return {c["name"] for c in sa.inspect(sa.create_engine(url)).get_columns("device_tokens")}


def test_upgrade_adds_the_columns_keeps_the_rows_and_downgrade_removes_them(tmp_path):
    from server.core.models import DeviceToken

    url = f"sqlite:///{tmp_path / 'm.db'}"
    assert _alembic(url, "upgrade", "0023").returncode == 0
    assert not NEW & _columns(url)
    with sa.create_engine(url).begin() as db:
        db.execute(sa.text("INSERT INTO device_tokens (driver_id, token_hash, name) VALUES (1, 'h', 'RIG')"))
    up = _alembic(url, "upgrade", "0024")
    assert up.returncode == 0, up.stderr
    assert _columns(url) == {c.name for c in DeviceToken.__table__.columns}
    down = _alembic(url, "downgrade", "0023")
    assert down.returncode == 0, down.stderr
    assert not NEW & _columns(url)
    with sa.create_engine(url).begin() as db:
        assert db.execute(sa.text("SELECT name FROM device_tokens")).scalar() == "RIG"
    assert _alembic(url, "upgrade", "head").returncode == 0
