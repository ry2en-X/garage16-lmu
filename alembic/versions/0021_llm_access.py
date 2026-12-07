"""LLM interface: personal API keys and the admin's switch (V1.0.4)

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-07

* drivers.llm_access (bool, default false): may this driver use the LLM interface while the
  admin's mode is "selected".
* api_keys: personal read-only keys for the LLM interface (only the hash is stored).
* app_settings: settings the admin changes in the admin area; row llm_access = "selected".

Purely additive. Downgrade drops the two tables and the column.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: Union[str, None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("drivers", sa.Column("llm_access", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("key_hash", sa.String(), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_api_keys_driver_id", "api_keys", ["driver_id"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.String(length=400), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.bulk_insert(
        sa.table("app_settings", sa.column("key", sa.String), sa.column("value", sa.String)),
        [{"key": "llm_access", "value": "selected"}],
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_index("ix_api_keys_key_hash", table_name="api_keys")
    op.drop_index("ix_api_keys_driver_id", table_name="api_keys")
    op.drop_table("api_keys")
    with op.batch_alter_table("drivers") as batch:
        batch.drop_column("llm_access")
