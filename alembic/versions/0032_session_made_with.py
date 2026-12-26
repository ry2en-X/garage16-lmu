"""sessions: which PC's token opened a session (V1.1.2)

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-26

A session that a PC opened ends together with that PC. For sessions from before, nobody knows which PC it was: they
end here. The app opens a new one by itself the next time its analysis window is opened.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: Union[str, None] = "0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("made_with", sa.String(), nullable=True))
    op.execute("UPDATE sessions SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL "
               "AND user_agent = 'Garage16 desktop app (analysis window)'")


def downgrade() -> None:
    op.drop_column("sessions", "made_with")
