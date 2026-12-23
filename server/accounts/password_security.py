"""password_security.py — what ends when a password changes (V1.0.9).

Before, a password reset only replaced the hash: a browser signed in with the OLD password (perhaps
the reason for the reset) stayed signed in, and a second reset link asked for earlier still worked.

    what                      reset link used     password changed while signed in
    web sessions              all                 all others (this browser stays)
    open reset links          all                 all
    open Discord link codes   all                 all        10 minutes, tie a Discord account to the driver
    connected PCs             stay                stay       a credential of their own, on purpose
    LLM key                   stays               stays      the same
    email confirmation link   stays               stays      it only confirms the address the account has now

A window of the desktop app is a web session (POST /accounts/app-session), its hand-over token IS that
session, so both end here too; the client opens a new one with its own token when the driver clicks "Analyse".

The callers lock the driver's row first (lock_driver). Two reset links used in the same second then come
one after the other, and the second one finds its link already ended. SQLite does the same with BEGIN IMMEDIATE.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from server.accounts import email_provider
from server.accounts.sessions import revoke_all_sessions_for_driver
from server.core.config import settings
from server.core.models import Driver, LinkCode, PasswordResetToken
from server.core.rate_limit import count_key, key_blocked

logger = logging.getLogger("garage16.accounts")

MAIL_BUCKET = "password_changed_mail"


def lock_driver(db: Session, driver_id: int) -> Optional[Driver]:
    """The driver as the database has him NOW, locked until this transaction ends. FOR NO KEY UPDATE: laps
    being uploaded for this driver do not wait for it."""
    return (db.query(Driver).filter(Driver.id == driver_id)
            .with_for_update(key_share=True).populate_existing().one_or_none())


def end_other_access(db: Session, driver_id: int, *, keep_session: Optional[str] = None) -> None:
    """Ends the web sessions (except the one with the raw token `keep_session`), reset links and Discord link codes
    of the account. The caller commits, together with the new password."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    revoke_all_sessions_for_driver(db, driver_id, except_token=keep_session)
    for model in (PasswordResetToken, LinkCode):
        db.query(model).filter(model.driver_id == driver_id, model.used_at.is_(None), model.expires_at > now).update(
            {model.expires_at: now}, synchronize_session=False)


def send_password_changed_mail(driver_id: int, email: Optional[str], new_email: Optional[str] = None) -> None:
    """Tells the owner. Never raises: the password is changed already, a mail server that does not answer must not
    turn that into an error. Runs after the answer (BackgroundTasks). `new_email`: the address was changed in the
    same step, and `email` is the OLD one, the only place where the owner would notice."""
    if not email or key_blocked(MAIL_BUCKET, str(driver_id)):
        return
    count_key(MAIL_BUCKET, str(driver_id))
    account = f"{settings.site_url()}/account"
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    moved_en = "The email address of the account was changed too, so this address no longer belongs to it.\n" if new_email else ""
    moved_de = "Auch die E-Mail-Adresse des Kontos wurde geändert. Diese Adresse gehört nicht mehr dazu.\n" if new_email else ""
    help_en = ("Contact the operator (see Legal on the website)." if new_email else
               f"Set a new one right away: {account} (\"Forgot password?\"). Then disconnect PCs you do not know there.")
    help_de = ("Melde dich beim Betreiber (siehe Rechtliches auf der Website)." if new_email else
               f"Lege sofort ein neues fest: {account} („Passwort vergessen?“). Trenne dort danach PCs, die du nicht kennst.")
    try:
        email_provider.get_email_provider().send(
            to=email,
            subject="Garage16: Your password was changed / Dein Passwort wurde geändert",
            body=(
                f"The password of your Garage16 account was changed ({when}).\n{moved_en}"
                "Other browsers were signed out and older reset links no longer work. Connected PCs stay connected.\n"
                f"Was it you? Then there is nothing to do.\nIt was not you? {help_en}\n\n"
                "---\n\n"
                f"Das Passwort deines Garage16-Kontos wurde geändert ({when}).\n{moved_de}"
                "Andere Browser wurden abgemeldet, ältere Links zum Zurücksetzen gelten nicht mehr. Verbundene PCs bleiben verbunden.\n"
                f"Warst du das? Dann musst du nichts tun.\nWarst du das nicht? {help_de}\n"
            ),
        )
    except Exception:  # noqa: BLE001 — see above
        logger.exception("Could not send the password-changed email to driver %s", driver_id)
