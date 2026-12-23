"""laps and race rule sets: "LMP2" without a suffix is "LMP2 ELMS" (V1.0.9)

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-23

LMU sends "LMP2" for the ELMS car; up to V1.0.8 that was kept as a class of its own. The server now
stores "LMP2 ELMS" (server/catalog/catalog.py); this rewrites what is stored already. car_class_raw keeps
what LMU sent and is not touched — the way back is built on it.

laps.car_class and race_rule_sets.car_class are the only stored class names (records and leaderboards are
computed from the laps at request time; record_events are kept per car model). lap_mac does not cover the
class (server/laps/integrity.py lap_message), so no MAC changes. race_rule_sets is unique by name only,
so a rule set that already says "LMP2 ELMS" is no conflict.

A rule set has no raw value: the ids changed here are noted in app_settings, so the downgrade gives back
exactly those.

Downgrade: laps whose raw class is a bare "LMP2" get it back — also laps uploaded after the upgrade,
which is what the older server would have stored for them.
"""
from __future__ import annotations

import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: Union[str, None] = "0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_SETS_KEY = "migration_0026_rule_sets"      # app_settings: "3:LMP2,7:lmp2"
TARGET = "LMP2 ELMS"


def _is_bare_lmp2(value) -> bool:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper()) == "LMP2"


def upgrade() -> None:
    conn = op.get_bind()
    for (name,) in conn.execute(sa.text("SELECT DISTINCT car_class FROM laps WHERE car_class IS NOT NULL")).fetchall():
        if _is_bare_lmp2(name):
            conn.execute(sa.text("UPDATE laps SET car_class = :new WHERE car_class = :old"), {"new": TARGET, "old": name})
    changed = []
    rows = conn.execute(sa.text("SELECT id, car_class FROM race_rule_sets WHERE car_class IS NOT NULL ORDER BY id")).fetchall()
    for rule_id, name in rows:
        if _is_bare_lmp2(name):
            conn.execute(sa.text("UPDATE race_rule_sets SET car_class = :new WHERE id = :id"), {"new": TARGET, "id": rule_id})
            changed.append(f"{rule_id}:{name}")
    if changed:
        note = ""
        for item in changed:                    # app_settings.value holds 400 characters
            if len(note) + len(item) + 1 > 400:
                break
            note = f"{note},{item}" if note else item
        conn.execute(sa.text("INSERT INTO app_settings (key, value, updated_at) VALUES (:k, :v, CURRENT_TIMESTAMP)"),
                     {"k": OLD_SETS_KEY, "v": note})


def downgrade() -> None:
    conn = op.get_bind()
    raws = conn.execute(sa.text("SELECT DISTINCT car_class_raw FROM laps WHERE car_class = :new AND car_class_raw IS NOT NULL"),
                        {"new": TARGET}).fetchall()
    for (raw,) in raws:
        if _is_bare_lmp2(raw):
            conn.execute(sa.text("UPDATE laps SET car_class = :old WHERE car_class = :new AND car_class_raw = :raw"),
                         {"old": raw.strip(), "new": TARGET, "raw": raw})
    note = conn.execute(sa.text("SELECT value FROM app_settings WHERE key = :k"), {"k": OLD_SETS_KEY}).scalar()
    for item in (note or "").split(","):
        rule_id, _, name = item.partition(":")
        if rule_id.isdigit():
            conn.execute(sa.text("UPDATE race_rule_sets SET car_class = :old WHERE id = :id AND car_class = :new"),
                         {"old": name, "id": int(rule_id), "new": TARGET})
    conn.execute(sa.text("DELETE FROM app_settings WHERE key = :k"), {"k": OLD_SETS_KEY})
