"""Sector times 0 -> NULL, admin review rules (V1.0.5)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-08

* laps.sector_times is a JSON list of three numbers. LMU writes the sector times late and the client
  then sends 0 for the ones it does not know ([S1, 0, 0]). Since V1.0.5 the server stores such an
  entry as null ("missing"); this migration does the same for the laps stored before: every entry
  that is not a number > 0 becomes null. Done row by row in Python on the JSON value, so it is the
  same on SQLite and PostgreSQL. Nothing else about the lap changes (the integrity MAC covers the
  identity, the file and the lap time, not the sectors).
* The review settings (auto release on/off, days) need no schema change: they are rows of
  app_settings, created when the admin saves them; without a row the default (off, 7 days) applies.

Downgrade: every null goes back to 0.0 — V1.0.4's schemas and validation.py expect numbers only (a
leaderboard with [32.46, null, null] would answer 500 there). Found in the V1.0.5 review.
"""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: Union[str, None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _clean(value):
    """The sector list with every entry that is not a number > 0 set to None; None if nothing changes."""
    if isinstance(value, (str, bytes)):          # a driver may hand the JSON back as text
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, list):
        return None
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not item > 0:
            out.append(None)
        else:
            out.append(item)
    return out if out != value else None


def upgrade() -> None:
    bind = op.get_bind()
    laps = sa.table("laps", sa.column("id", sa.Integer), sa.column("sector_times", sa.JSON))
    # read as plain text where the driver allows it: a row that is not valid JSON must not stop the upgrade
    raw = sa.table("laps", sa.column("id", sa.Integer), sa.column("sector_times", sa.Text))
    changes = []
    for lap_id, sectors in bind.execute(sa.select(raw.c.id, raw.c.sector_times)).fetchall():
        cleaned = _clean(sectors)
        if cleaned is not None:
            changes.append((lap_id, cleaned))
    for lap_id, cleaned in changes:
        bind.execute(laps.update().where(laps.c.id == lap_id).values(sector_times=cleaned))


def _zeroed(value):
    """The sector list with every None set back to 0.0 (what V1.0.4 stored); None if nothing changes."""
    if isinstance(value, (str, bytes)):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, list) or None not in value:
        return None
    return [0.0 if item is None else item for item in value]


def downgrade() -> None:
    # V1.0.4 expects numbers only (its schemas and validation.py sum the sectors): every null — migrated
    # by upgrade() or stored by a V1.0.5 upload — goes back to 0.0. Which zeros were "never timed" cannot
    # be told apart afterwards, exactly as before V1.0.5.
    bind = op.get_bind()
    laps = sa.table("laps", sa.column("id", sa.Integer), sa.column("sector_times", sa.JSON))
    raw = sa.table("laps", sa.column("id", sa.Integer), sa.column("sector_times", sa.Text))
    changes = []
    for lap_id, sectors in bind.execute(sa.select(raw.c.id, raw.c.sector_times)).fetchall():
        zeroed = _zeroed(sectors)
        if zeroed is not None:
            changes.append((lap_id, zeroed))
    for lap_id, zeroed in changes:
        bind.execute(laps.update().where(laps.c.id == lap_id).values(sector_times=zeroed))
