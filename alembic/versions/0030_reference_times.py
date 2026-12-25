"""Reference lap times of Ohne Speed (V1.1)

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-24

reference_times: one row per source, class and track (server/references/ohne_speed.py), filled by the server's
daily task. Nothing of the drivers is in it. Downgrade drops the table; the next upgrade fetches it again.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: Union[str, None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reference_times",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("car_class", sa.String(length=64), nullable=False),
        sa.Column("track_key", sa.String(length=64), nullable=False),
        sa.Column("track_label", sa.String(length=80), nullable=False),
        sa.Column("patch", sa.String(length=16), nullable=True),
        sa.Column("hotlap", sa.Float(), nullable=True),
        sa.Column("pace", sa.JSON(), nullable=False),
        sa.Column("calculated", sa.Boolean(), nullable=False),
        sa.Column("sheet_date", sa.Date(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("source", "car_class", "track_key", name="uq_reference_time"),
    )


def downgrade() -> None:
    op.drop_table("reference_times")
    # the fetch state too: with it, the next upgrade would wait up to a day before it fetches again
    op.execute(sa.text("DELETE FROM app_settings WHERE key = 'references_ohne_speed'"))
