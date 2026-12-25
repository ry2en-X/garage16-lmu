"""Reference laps (V1.1)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-24

reference_laps: the lap a driver keeps as his reference for one track layout and car model. lap_id is NULL once
that lap is deleted; the row stays so the pages can say so.

Purely additive. Downgrade drops the table.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: Union[str, None] = "0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reference_laps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("track_name", sa.String(), nullable=False),
        sa.Column("car_model", sa.String(), nullable=False),
        sa.Column("lap_id", sa.Integer(), sa.ForeignKey("laps.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
        sa.UniqueConstraint("driver_id", "track_name", "car_model", name="uq_reference_lap"),
    )
    op.create_index("ix_reference_laps_driver_id", "reference_laps", ["driver_id"])
    op.create_index("ix_reference_laps_lap_id", "reference_laps", ["lap_id"])


def downgrade() -> None:
    op.drop_table("reference_laps")
