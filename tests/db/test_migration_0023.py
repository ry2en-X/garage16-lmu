"""Migration 0023 (V1.0.5): session notes and goals — additive, reversible, and the model matches it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "alembic" / "versions" / "0023_session_notes_goals.py").read_text(encoding="utf-8")


def _alembic(url, *args):
    env = {**os.environ, "GARAGE16_DB_URL": url, "GARAGE16_ENV": "development"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)


def test_it_follows_0022_and_only_adds():
    assert 'revision: str = "0023"' in TEXT and 'down_revision: Union[str, None] = "0022"' in TEXT
    upgrade = TEXT.split("def upgrade", 1)[1].split("def downgrade", 1)[0]
    assert "drop" not in upgrade.lower() and "session_notes" in upgrade and "track_goals" in upgrade


def test_upgrade_creates_the_tables_and_downgrade_removes_them(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    up = _alembic(url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert "0022 -> 0023" in up.stderr
    inspector = sa.inspect(sa.create_engine(url))
    assert {"session_notes", "track_goals"} <= set(inspector.get_table_names())
    columns = {c["name"] for c in inspector.get_columns("session_notes")}
    assert {"driver_id", "track_name", "car_model", "session_type", "session_start", "setup_name", "text"} <= columns
    assert {"target_time", "sector_times", "start_time"} <= {c["name"] for c in inspector.get_columns("track_goals")}
    down = _alembic(url, "downgrade", "0022")
    assert down.returncode == 0, down.stderr
    assert not {"session_notes", "track_goals"} & set(sa.inspect(sa.create_engine(url)).get_table_names())
    assert _alembic(url, "upgrade", "head").returncode == 0


def test_the_migration_and_the_models_have_the_same_columns(tmp_path):
    from server.core.models import SessionNote, TrackGoal

    url = f"sqlite:///{tmp_path / 'same.db'}"
    assert _alembic(url, "upgrade", "head").returncode == 0
    inspector = sa.inspect(sa.create_engine(url))
    for model in (SessionNote, TrackGoal):
        assert {c["name"] for c in inspector.get_columns(model.__tablename__)} == {c.name for c in model.__table__.columns}
