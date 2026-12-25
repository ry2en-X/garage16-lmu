"""Where a lap time comes from, and LMU's version per lap (V1.1)

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-24

laps.lap_time_source: "lmu" or "measured". LMU gives no time for some laps; since V1.1 the client measures it
from the recording and says so. Such a lap is never valid (server/laps/lap_check.py). NULL = "lmu": every lap
stored before, and every lap of an older client.

laps.game_version: the number LMU itself reports as its version while the lap was driven. NULL = unknown.

Purely additive. Downgrade drops both columns; the measured laps stay, invalid as before.
"""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: Union[str, None] = "0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("laps", sa.Column("lap_time_source", sa.String(length=16), nullable=True))
    op.add_column("laps", sa.Column("game_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    # V1.0.9 does not know "not_scored" and would count these laps: they wait for an admin again
    op.execute(sa.text("UPDATE laps SET review_status = 'held' WHERE review_status = 'not_scored'"))
    # ... and a quarantined one gets the status it had before when the admin releases it (server/laps/integrity.py)
    conn = op.get_bind()
    laps = sa.table("laps", sa.column("id", sa.Integer), sa.column("review_status", sa.String), sa.column("validation", sa.JSON))
    for lap_id, validation in conn.execute(sa.select(laps.c.id, laps.c.validation).where(laps.c.review_status == "quarantined")).all():
        validation = json.loads(validation) if isinstance(validation, str) else validation
        entry = validation.get("quarantine") if isinstance(validation, dict) else None
        if isinstance(entry, dict) and entry.get("previous_review_status") == "not_scored":
            changed = {**validation, "quarantine": {**entry, "previous_review_status": "held"}}
            conn.execute(laps.update().where(laps.c.id == lap_id).values(validation=changed))
    with op.batch_alter_table("laps") as batch:
        batch.drop_column("game_version")
        batch.drop_column("lap_time_source")
