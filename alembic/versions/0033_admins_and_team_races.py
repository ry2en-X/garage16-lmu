"""admins with their own account, team races

Revision ID: 0033
Revises: 0032
Create Date: 2027-01-01

drivers.is_admin: may decide about laps and reports with his own account (nobody at first; the holder of the admin token
appoints them). sessions.admin_until: until when this browser may do so without a new proof. team_races /
team_race_parts: which recorded sessions are looked at as one race. Only additions: a server before this version runs
with the new database.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: Union[str, None] = "0032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("drivers", sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("sessions", sa.Column("admin_until", sa.DateTime(), nullable=True))
    op.create_table(
        "team_races",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id"), nullable=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("track_name", sa.String(), nullable=False),
        sa.Column("car_model", sa.String(), nullable=False),
        sa.Column("car_name", sa.String(), nullable=False),
        sa.Column("session_type", sa.Integer(), nullable=False),
        sa.Column("race_server", sa.String(16), nullable=True),
        sa.Column("slot", sa.Integer(), nullable=True),
        sa.Column("zero_at", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_team_races_owner_id", "team_races", ["owner_id"])
    op.create_index("ix_team_races_team_id", "team_races", ["team_id"])
    op.create_table(
        "team_race_parts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("race_id", sa.Integer(), sa.ForeignKey("team_races.id"), nullable=False),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("anchor_at", sa.Integer(), nullable=False),
        sa.Column("proven", sa.Boolean(), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("race_id", "driver_id", "anchor_at", name="uq_team_race_part"),
    )
    op.create_index("ix_team_race_parts_race_id", "team_race_parts", ["race_id"])
    op.create_index("ix_team_race_parts_driver_id", "team_race_parts", ["driver_id"])


def downgrade() -> None:
    op.drop_table("team_race_parts")
    op.drop_table("team_races")
    op.drop_column("sessions", "admin_until")
    with op.batch_alter_table("drivers") as batch:
        batch.drop_column("is_admin")
