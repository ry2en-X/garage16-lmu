"""request_context.py — the current request id, for code that has no Request object.

Set by the request middleware (server/main.py); copied into the worker thread of a sync endpoint
(Starlette runs them via anyio, which carries context variables along). None outside a request
(scripts, background work)."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Optional

_request_id: ContextVar[Optional[str]] = ContextVar("garage16_request_id", default=None)
# V1.2.1.1: who decides as an admin in this request. A dict made once per request: what a dependency notes in its worker
# thread has to be seen by the endpoint, and a context variable set there would not be
_notes: ContextVar[Optional[dict]] = ContextVar("garage16_request_notes", default=None)


def set_request_id(value: Optional[str]):
    _notes.set({})
    return _request_id.set(value)


def reset(token) -> None:
    _request_id.reset(token)


def current_request_id() -> Optional[str]:
    return _request_id.get()


def set_admin(driver_id: int) -> None:
    """This request acts with the rights of an appointed admin (not with the admin token)."""
    notes = _notes.get()
    if notes is not None:
        notes["admin"] = driver_id


def admin_actor() -> str:
    """Who an event of the audit log is written for: "admin" (the admin token) or "admin:12" (that driver)."""
    driver_id = (_notes.get() or {}).get("admin")
    return f"admin:{driver_id}" if driver_id is not None else "admin"
