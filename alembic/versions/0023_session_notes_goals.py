"""Set-up diary (session notes) and lap-time goals (V1.0.5)

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-08

* session_notes: a driver's note (set-up name + text) on one driving session. A session has no
  row of its own; the note keeps track, car model, session type and the time of the session's
  first lap (see server/analysis/training_history.py).
* track_goals: a driver's lap-time goal per track and car model (optional sector goals).

Purely additive. Downgrade drops the two tables.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: Union[str, None] = "0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "session_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("track_name", sa.String(), nullable=False),
        sa.Column("car_model", sa.String(), nullable=False),
        sa.Column("session_type", sa.Integer(), nullable=False),
        sa.Column("session_start", sa.Integer(), nullable=False),
        sa.Column("setup_name", sa.String(length=80), nullable=True),
        sa.Column("text", sa.String(length=2000), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("driver_id", "track_name", "car_model", "session_type", "session_start",
                            name="uq_session_note_session"),
    )
    op.create_index("ix_session_notes_driver_track", "session_notes", ["driver_id", "track_name"])
    op.create_table(
        "track_goals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("track_name", sa.String(), nullable=False),
        sa.Column("car_model", sa.String(), nullable=False),
        sa.Column("target_time", sa.Float(), nullable=False),
        sa.Column("sector_times", sa.JSON(), nullable=True),
        sa.Column("start_time", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("driver_id", "track_name", "car_model", name="uq_track_goal"),
    )
    op.create_index("ix_track_goals_driver_id", "track_goals", ["driver_id"])


def downgrade() -> None:
    op.drop_index("ix_track_goals_driver_id", table_name="track_goals")
    op.drop_table("track_goals")
    op.drop_index("ix_session_notes_driver_track", table_name="session_notes")
    op.drop_table("session_notes")
