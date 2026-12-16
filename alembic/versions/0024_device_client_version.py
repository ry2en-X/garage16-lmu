"""Client version and last upload per connected PC (V1.0.6)

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-15

device_tokens.client_version / last_upload_at: what this PC's client reported with its newest lap.
NULL until the PC uploads again (older uploads do not say which PC they came from).

Purely additive. Downgrade drops the two columns.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: Union[str, None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("device_tokens", sa.Column("client_version", sa.String(length=32), nullable=True))
    op.add_column("device_tokens", sa.Column("last_upload_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("device_tokens") as batch:
        batch.drop_column("last_upload_at")
        batch.drop_column("client_version")
