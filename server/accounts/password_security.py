"""password_security.py — what ends when a password changes (V1.0.9).

Before, a password reset only replaced the hash: a browser signed in with the OLD password (perhaps
the reason for the reset) stayed signed in, and a second reset link asked for earlier still worked.

    what                      reset link used     password changed while signed in
    web sessions              all                 all others (this browser stays)
    open reset links          all                 all
    open Discord link codes   all                 all        10 minutes, tie a Discord account to the driver
    connected PCs             stay *              stay       a credential of their own, on purpose
    sign-ins under way (V1.1) all                 all        linking a service, a PC confirmed but not connected yet
    linked sign-in services   stay *              stay       the email names them, the account page unlinks them
    LLM key                   stays *             stays      the same
    ... of an unconfirmed account (V1.1)  all of it ends  -   the link proves the mailbox: identities.end_unproven_access
    email confirmation link   stays               stays      it only confirms the address the account has now; ends when that changes

A window of the desktop app is a web session (POST /accounts/app-session), its hand-over token IS that
session, so both end here too; the client opens a new one with its own token when the driver clicks "Analyse".

* A reset also ends these, and the bot's link, when the driver ticks that on the page (identities.end_all_access). The
new password and the mailbox are what is left. It is his choice: most resets are a forgotten password, and then the rig must keep uploading.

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
from server.core.models import ApiKey, ClientSignIn, DeviceToken, Driver, DriverIdentity, EmailVerificationToken, LinkCode, PasswordResetToken, SignInFlow
from server.core.rate_limit import count_key, key_blocked
from server.core.security import generate_token, hash_token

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
    for model in (PasswordResetToken, LinkCode, SignInFlow, ClientSignIn):
        db.query(model).filter(model.driver_id == driver_id, model.used_at.is_(None), model.expires_at > now).update(
            {model.expires_at: now}, synchronize_session=False)


def end_devices(db: Session, driver: Driver) -> None:
    """Disconnects every PC, the token from before V1.0.1 included, and ends the LLM keys. The caller commits."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    driver.token_hash = hash_token(generate_token())
    for model in (DeviceToken, ApiKey):
        db.query(model).filter(model.driver_id == driver.id, model.revoked_at.is_(None)).update({model.revoked_at: now}, synchronize_session=False)


def end_confirmation_links(db: Session, driver_id: int) -> None:
    """The account has another address now: links sent to the earlier one confirm nothing. The caller commits."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    db.query(EmailVerificationToken).filter(EmailVerificationToken.driver_id == driver_id, EmailVerificationToken.used_at.is_(None),
                                            EmailVerificationToken.expires_at > now).update({EmailVerificationToken.expires_at: now}, synchronize_session=False)


def linked_services(db: Session, driver_id: int) -> str:
    """"Discord, Steam" for the emails, "" without any."""
    names = [p for (p,) in db.query(DriverIdentity.provider).filter(DriverIdentity.driver_id == driver_id).order_by(DriverIdentity.provider)]
    return ", ".join(name.capitalize() for name in names)


def send_password_changed_mail(driver_id: int, email: Optional[str], new_email: Optional[str] = None, services: str = "",
                               all_ended: bool = False) -> None:
    """Tells the owner. Never raises: the password is changed already, a mail server that does not answer must not
    turn that into an error. Runs after the answer (BackgroundTasks). `new_email`: the address was changed in the
    same step, and `email` is the OLD one, the only place where the owner would notice."""
    if not email or key_blocked(MAIL_BUCKET, str(driver_id)):
        return
    count_key(MAIL_BUCKET, str(driver_id))
    account = f"{settings.site_url()}/account"
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pcs_en = "Linked sign-in services and the Discord bot were unlinked, connected PCs disconnected and AI keys ended." if all_ended else "Connected PCs stay connected."
    pcs_de = "Verknüpfte Anmelde-Dienste und der Discord-Bot wurden getrennt, verbundene PCs getrennt und KI-Schlüssel beendet." if all_ended else "Verbundene PCs bleiben verbunden."
    linked_en = f"Signing in with {services} still works; unlink what you do not know under Account.\n" if services else ""
    linked_de = f"Die Anmeldung mit {services} geht weiterhin. Trenne unter Account, was du nicht kennst.\n" if services else ""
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
                f"Other browsers were signed out and older reset links no longer work. {pcs_en}\n"
                f"{linked_en}"
                f"Was it you? Then there is nothing to do.\nIt was not you? {help_en}\n\n"
                "---\n\n"
                f"Das Passwort deines Garage16-Kontos wurde geändert ({when}).\n{moved_de}"
                f"Andere Browser wurden abgemeldet, ältere Links zum Zurücksetzen gelten nicht mehr. {pcs_de}\n"
                f"{linked_de}"
                f"Warst du das? Dann musst du nichts tun.\nWarst du das nicht? {help_de}\n"
            ),
        )
    except Exception:  # noqa: BLE001 — see above
        logger.exception("Could not send the password-changed email to driver %s", driver_id)
