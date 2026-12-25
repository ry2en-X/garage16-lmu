"""client_sign_in.py — the desktop client's "sign in in the browser" (V1.1).

  1. The client asks for a sign-in and gets two secrets: a long poll token it keeps for itself, and a short code it
     shows.
  2. The signed-in driver types that code on the website, sees the name the PC gave itself, and confirms.
  3. The client asks with its poll token and gets, exactly once, the normal token of a connected PC (models.DeviceToken).

The short code alone gives nobody a token, and the poll token alone nothing before the driver confirmed. What remains
is somebody sending a driver HIS code. So the address the client opens does not contain the code and the website never
fills it in: a link alone connects nothing, the driver has to read the code off a client and type it. The page and the
email say what confirming means, and the code is valid for ten minutes. Only hashes are stored.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Optional, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts.discord_link import CODE_LENGTH, format_code, generate_code, normalize_code
from server.accounts.identities import sweep, utcnow
from server.accounts.password_security import lock_driver
from server.core.models import ClientSignIn, Driver
from server.core.security import generate_token, hash_token

LIFETIME = timedelta(minutes=10)
FETCH_LIFETIME = timedelta(minutes=2)       # from confirming until the client must have fetched its token
POLL_EVERY_S = 3


def start(db: Session, device_name: str, client_version: Optional[str]) -> Tuple[str, str]:
    """(poll token, code as shown). Commits."""
    sweep(db)
    for _ in range(5):
        poll, code, now = generate_token(), generate_code(), utcnow()
        db.add(ClientSignIn(code_hash=hash_token(code), poll_hash=hash_token(poll), device_name=device_name,
                            client_version=client_version, created_at=now, expires_at=now + LIFETIME))
        try:
            db.commit()
            return poll, format_code(code)
        except IntegrityError:
            db.rollback()
    raise RuntimeError("could not allocate a unique code")  # pragma: no cover


def shown(raw_code: str) -> str:
    return format_code(normalize_code(raw_code))


def device_name(db: Session, raw_poll: str) -> Optional[str]:
    return db.query(ClientSignIn.device_name).filter(ClientSignIn.poll_hash == hash_token(raw_poll)).scalar()


def _open(db: Session, raw_code: str):
    code = normalize_code(raw_code)
    return db.query(ClientSignIn).filter(
        ClientSignIn.code_hash == hash_token(code if len(code) == CODE_LENGTH else ""), ClientSignIn.approved_at.is_(None),
        ClientSignIn.denied_at.is_(None), ClientSignIn.used_at.is_(None), ClientSignIn.expires_at > utcnow())


def find(db: Session, raw_code: str) -> Optional[ClientSignIn]:
    """The sign-in waiting for this code, or None."""
    return _open(db, raw_code).one_or_none()


def decide(db: Session, raw_code: str, driver_id: int, approve: bool) -> bool:
    """One statement, so a code is decided once. The caller commits. False: unknown, expired or decided already."""
    now = utcnow()
    values = ({ClientSignIn.driver_id: driver_id, ClientSignIn.approved_at: now, ClientSignIn.expires_at: now + FETCH_LIFETIME}
              if approve else {ClientSignIn.denied_at: now})
    return _open(db, raw_code).update(values, synchronize_session=False) == 1


def poll(db: Session, raw_poll: str) -> Tuple[str, Optional[Driver]]:
    """("pending" | "denied" | "expired" | "approved", the driver, locked). "approved" comes once: it uses the sign-in
    up. The caller commits together with the new PC token."""
    row = db.query(ClientSignIn).filter(ClientSignIn.poll_hash == hash_token(raw_poll)).one_or_none()
    now = utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        return ("denied" if row is not None and row.denied_at is not None else "expired"), None
    if row.denied_at is not None:
        return "denied", None
    if row.approved_at is None:
        return "pending", None
    driver = lock_driver(db, row.driver_id)     # a password reset at this moment comes first or after, not in between
    taken = (db.query(ClientSignIn).filter(ClientSignIn.id == row.id, ClientSignIn.used_at.is_(None), ClientSignIn.expires_at > now)
             .update({ClientSignIn.used_at: now}, synchronize_session=False))
    return ("approved", driver) if taken == 1 else ("expired", None)
