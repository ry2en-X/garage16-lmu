"""Lock-up spots per lap (V1.0.6)

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-15

laps.lock_spots: where on the lap a wheel locked under braking, [{"wheel", "at", "until", "peak"}].
The brake-balance hint of the analysis only appears when the same spot locked in several of the
last laps — that needs the spots of the earlier laps without reading their files again.

NULL = not computed yet (laps stored before V1.0.6 until the background recomputation of the lap
figures has been through them; a file without wheel-slip channels stays NULL). An empty list = computed,
nothing locked. The two must never be mixed up.

Purely additive. Downgrade drops the column.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: Union[str, None] = "0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("laps", sa.Column("lock_spots", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("laps") as batch:
        batch.drop_column("lock_spots")
