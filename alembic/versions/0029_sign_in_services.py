"""Sign-in with Google, Discord and Steam, and the client's sign-in in the browser (V1.1)

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-24

driver_identities: which account at a service signs which driver in. sign_in_flows and client_sign_ins: what is under
way, for minutes. sessions.reauth_at: when the driver last proved who he is. link_codes.discord_user_id: a bot code
only for the Discord account the driver signs in with.
password_reset_tokens.email: the address a reset link went to.

Downgrade drops all of it. A driver without a password then has no way to sign in on the website; "Forgot password?"
of V1.0.9 does not help him either (it needs a password). His laps and connected PCs stay.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: Union[str, None] = "0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "driver_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("provider", "subject", name="uq_identity_subject"),
        sa.UniqueConstraint("driver_id", "provider", name="uq_identity_driver_provider"),
    )
    op.create_table(
        "sign_in_flows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("browser_hash", sa.String(length=64), nullable=True),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("purpose", sa.String(length=8), nullable=False),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=True),
        sa.Column("session_hash", sa.String(length=64), nullable=True),
        sa.Column("return_to", sa.String(length=300), nullable=True),
        sa.Column("subject", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("email_verified", sa.Boolean(), nullable=False),
        sa.Column("display_name", sa.String(length=60), nullable=True),
        sa.Column("terms_version", sa.String(length=32), nullable=True),
        sa.Column("code_hash", sa.String(length=64), nullable=True),
        sa.Column("code_email", sa.String(length=254), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("nonce_hash", sa.String(length=64), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_sign_in_flows_driver_id", "sign_in_flows", ["driver_id"])
    op.create_index("ix_sign_in_flows_expires_at", "sign_in_flows", ["expires_at"])
    op.create_table(
        "client_sign_ins",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("poll_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("device_name", sa.String(length=80), nullable=False),
        sa.Column("client_version", sa.String(length=32), nullable=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("denied_at", sa.DateTime(), nullable=True),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_client_sign_ins_driver_id", "client_sign_ins", ["driver_id"])
    op.create_index("ix_client_sign_ins_expires_at", "client_sign_ins", ["expires_at"])
    op.add_column("sessions", sa.Column("reauth_at", sa.DateTime(), nullable=True))
    op.add_column("link_codes", sa.Column("discord_user_id", sa.String(), nullable=True))
    op.add_column("password_reset_tokens", sa.Column("email", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("password_reset_tokens") as batch:
        batch.drop_column("email")
    with op.batch_alter_table("link_codes") as batch:
        batch.drop_column("discord_user_id")
    with op.batch_alter_table("sessions") as batch:
        batch.drop_column("reauth_at")
    op.drop_table("client_sign_ins")
    op.drop_table("sign_in_flows")
    op.drop_table("driver_identities")
