"""server/api/v1/admin_accounts.py — V1.2.1.1: admins with their own account.

  PUT    /admin/drivers/{id}/admin   the head admin appoints a driver, or takes the right away
  GET    /admin/accounts             the head admin: who is appointed
  POST   /admin/session              an appointed admin opens the admin area in this browser, after proving again who he is
  DELETE /admin/session              ... and closes it

There is no second password and nothing to send around: the right belongs to the account and is bound to one browser session
for ADMIN_HOURS. What an appointed admin may do is decided in server/api/v1/admin.py (require_reviewer)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from server.accounts import identities
from server.accounts.auth import get_current_driver
from server.accounts.sessions import SESSION_COOKIE_NAME
from server.api.v1.admin import require_admin
from server.core.database import get_db
from server.core.models import Driver, Session as WebSession
from server.core.rate_limit import rate_limit
from server.core.request_context import current_request_id, set_admin
from server.core.security import hash_token
from server.ops import audit

router = APIRouter(prefix="/admin", tags=["admin"])

ADMIN_HOURS = 8


class AdminIn(BaseModel):
    enabled: bool


class OpenIn(BaseModel):
    current_password: Optional[str] = Field(default=None, max_length=200)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _web_session(db: Session, driver: Driver, cookie: Optional[str]) -> Optional[WebSession]:
    return db.query(WebSession).filter(WebSession.session_token_hash == hash_token(cookie),
                                       WebSession.driver_id == driver.id).one_or_none() if cookie else None


@router.get("/accounts", dependencies=[Depends(require_admin)])
def admin_accounts(db: Session = Depends(get_db)) -> dict:
    found = db.query(Driver).filter(Driver.is_admin.is_(True)).order_by(Driver.display_name).all()
    return {"admins": [{"driver_id": d.id, "display_name": d.display_name, "is_locked": bool(d.is_locked)} for d in found]}


@router.put("/drivers/{driver_id}/admin", dependencies=[Depends(require_admin)])
def appoint(driver_id: int, body: AdminIn, db: Session = Depends(get_db)) -> dict:
    """Only an account that can sign in on the website can become an admin. Taken away, it ends at once."""
    driver = db.get(Driver, driver_id)
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    if body.enabled and (driver.is_locked or not identities.ways_left(db, driver, "")):
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "no_sign_in", "message": "This driver cannot sign in on the website, or the account is locked."})
    if bool(driver.is_admin) != body.enabled:
        driver.is_admin = body.enabled
        db.query(WebSession).filter(WebSession.driver_id == driver.id).update({WebSession.admin_until: None}, synchronize_session=False)
        audit.append(db, "admin.appointed" if body.enabled else "admin.dismissed", actor="admin", driver_id=driver.id,
                     request_id=current_request_id())
        db.commit()
    return {"driver_id": driver.id, "is_admin": bool(driver.is_admin)}


@router.post("/session", dependencies=[Depends(rate_limit("app_session"))])
def open_admin(body: Optional[OpenIn] = None, session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME),
               driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    """403 for everybody who is not appointed; otherwise the same proof as before the ways to sign in are changed."""
    if not driver.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_admin", "message": "This account is not an admin."})
    web_session = _web_session(db, driver, session_cookie)
    if web_session is None or web_session.made_with is not None:       # a token of the desktop app opens no admin area
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "browser_only", "message": "Sign in on the website in your browser for this."})
    if not identities.ways_left(db, driver, ""):                       # nothing he could prove it with
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "no_sign_in", "message": "Set a password or link a sign-in service first."})
    identities.require_proof(db, driver, session_cookie, body.current_password if body else None)
    web_session.admin_until = _now() + timedelta(hours=ADMIN_HOURS)
    set_admin(driver.id)
    audit.append(db, "admin.opened", actor="admin", driver_id=driver.id, request_id=current_request_id())
    db.commit()
    return {"role": "admin", "hours": ADMIN_HOURS}


@router.delete("/session")
def close_admin(session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME),
                driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    if not driver.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "not_admin", "message": "This account is not an admin."})
    web_session = _web_session(db, driver, session_cookie)
    if web_session is not None and web_session.admin_until is not None:
        web_session.admin_until = None
        db.commit()
    return {"status": "ok"}
