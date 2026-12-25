"""laps and race rule sets: the names LMU may use for the Garage 56 car become "NASCAR" (V1.1)

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-24

Up to V1.0.9 the class was unknown and stored as LMU sent it. car_class_raw keeps what LMU sent and is the way back.
A rule set has no raw value, so it keeps "NASCAR" on the downgrade.
"""
from __future__ import annotations

import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: Union[str, None] = "0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TARGET = "NASCAR"
ALIASES = {"NASCAR", "NASCARCUP", "NASCARGARAGE56", "GARAGE56", "GARAGE56NASCAR", "G56"}      # as in server/catalog/catalog.py


def _is_nascar(value) -> bool:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper()) in ALIASES


def upgrade() -> None:
    conn = op.get_bind()
    for table in ("laps", "race_rule_sets"):
        for (name,) in conn.execute(sa.text(f"SELECT DISTINCT car_class FROM {table} WHERE car_class IS NOT NULL")).fetchall():
            if name != TARGET and _is_nascar(name):
                conn.execute(sa.text(f"UPDATE {table} SET car_class = :new WHERE car_class = :old"), {"new": TARGET, "old": name})


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE laps SET car_class = TRIM(car_class_raw) WHERE car_class = :new AND car_class_raw IS NOT NULL "
                         "AND TRIM(car_class_raw) <> ''"), {"new": TARGET})
