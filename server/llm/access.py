"""Who may use the LLM interface, and the personal keys.

Two switches, both in the admin area (no .env edit, no restart):
  * the mode (AppSetting "llm_access"): "off" = nobody, "selected" = only drivers whose
    Driver.llm_access is set (the default — the admin switches himself on first), "all" = every
    driver with an account;
  * per driver, Driver.llm_access (only read in mode "selected").

A key belongs to one driver and acts as that driver only — exactly the laps the driver may open on the
website (own laps, valid laps of others for comparison). Read-only: no tool changes anything. A key
of a locked driver, a revoked key, or any key while the driver is not allowed (mode off, or not
selected) is refused — taking access away works at once, the keys need not be revoked one by one.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from server.core.database import get_db
from server.core.models import ApiKey, AppSetting, Driver
from server.core.security import hash_token

MODES = ("off", "selected", "all")
DEFAULT_MODE = "selected"
SETTING_KEY = "llm_access"
KEY_PREFIX = "g16_"
MAX_ACTIVE_KEYS = 5
_TOUCH_EVERY = timedelta(minutes=10)


def get_mode(db: Session) -> str:
    row = db.get(AppSetting, SETTING_KEY)
    value = row.value if row is not None else DEFAULT_MODE
    return value if value in MODES else DEFAULT_MODE


def set_mode(db: Session, mode: str) -> str:
    if mode not in MODES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"mode must be one of {', '.join(MODES)}.")
    row = db.get(AppSetting, SETTING_KEY)
    if row is None:
        db.add(AppSetting(key=SETTING_KEY, value=mode))
    else:
        row.value = mode
    db.commit()
    return mode


def is_allowed(db: Session, driver: Driver, mode: Optional[str] = None) -> bool:
    mode = mode or get_mode(db)
    if driver.is_locked or mode == "off":
        return False
    return mode == "all" or bool(driver.llm_access)


def not_allowed_message(mode: str) -> str:
    if mode == "off":
        return "The LLM interface is switched off on this server."
    return "The LLM interface is not enabled for your account. An admin can enable it."


# ---------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------

def _naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def active_keys(db: Session, driver: Driver) -> List[ApiKey]:
    return (db.query(ApiKey).filter(ApiKey.driver_id == driver.id, ApiKey.revoked_at.is_(None))
            .order_by(ApiKey.id).all())


def create_key(db: Session, driver: Driver, name: str) -> tuple:
    """Returns (row, the key in clear) — the clear key is shown once and never stored."""
    if len(active_keys(db, driver)) >= MAX_ACTIVE_KEYS:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"At most {MAX_ACTIVE_KEYS} keys at a time — delete one you no longer use.")
    clear = KEY_PREFIX + secrets.token_urlsafe(32)
    row = ApiKey(driver_id=driver.id, key_hash=hash_token(clear), prefix=clear[:10],
                 name=(name or "").strip()[:60] or "LLM")
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, clear


def revoke_key(db: Session, driver: Driver, key_id: int) -> None:
    row = db.get(ApiKey, key_id)
    if row is None or row.driver_id != driver.id or row.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Key not found.")
    row.revoked_at = _naive_now()
    db.commit()


def key_out(row: ApiKey) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
    }


def _touch(db: Session, row: ApiKey) -> None:
    now = _naive_now()
    last = row.last_used_at.replace(tzinfo=None) if row.last_used_at is not None else None
    if last is None or now - last >= _TOUCH_EVERY:
        row.last_used_at = now
        try:
            db.commit()
        except Exception:   # a busy database must never turn a valid request into an error
            db.rollback()


def driver_for_key(db: Session, clear: Optional[str]) -> Driver:
    """The driver of a key — or 401/403 (the same 401 for an unknown and a revoked key)."""
    clear = (clear or "").strip()
    if not clear.startswith(KEY_PREFIX) or len(clear) > 200:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid Garage16 API key.",
                            headers={"WWW-Authenticate": "Bearer"})
    row = db.query(ApiKey).filter(ApiKey.key_hash == hash_token(clear)).one_or_none()
    if row is None or row.revoked_at is not None or row.driver is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid Garage16 API key.",
                            headers={"WWW-Authenticate": "Bearer"})
    driver = row.driver
    mode = get_mode(db)
    if driver.is_locked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been locked.")
    if not is_allowed(db, driver, mode):
        raise HTTPException(status.HTTP_403_FORBIDDEN, not_allowed_message(mode))
    _touch(db, row)
    return driver


def key_from_headers(authorization: Optional[str], x_api_key: Optional[str]) -> Optional[str]:
    if authorization and authorization.startswith("Bearer "):
        return authorization[len("Bearer "):].strip()
    return x_api_key


def llm_driver(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> Driver:
    """FastAPI dependency for every /llm/* endpoint: the key in `Authorization: Bearer g16_…`
    (or `X-API-Key`). Sets request.state.driver_id for the per-driver rate limit."""
    driver = driver_for_key(db, key_from_headers(authorization, x_api_key))
    request.state.driver_id = driver.id
    return driver
