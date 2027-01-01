"""The LLM interface (V1.0.4) — see server/llm/__init__.py.

  /llm/...                      the tools, read-only, with a personal key (Authorization: Bearer g16_…)
  /llm/mcp                      the same tools over MCP (POST, JSON-RPC)
  /llm/mcp/k/{key}              MCP with the key in the address — for clients that cannot send a header
                                (claude.ai "custom connector" without OAuth). Treat that address like a password.
  /accounts/llm, /accounts/llm/keys   the signed-in driver: may I, my keys, create, delete
  /admin/llm, /admin/drivers/{id}/llm the admin: mode off | selected | all, and who is selected
"""

from __future__ import annotations

import gzip
import json
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.api.v1.admin import require_admin
from server.core.database import get_db
from server.core.models import Driver
from server.core.rate_limit import rate_limit
from server.core.request_context import current_request_id
from server.laps.official import VALIDITY_HELP, VALIDITY_PATTERN
from server.llm import access, digest, mcp
from server.llm.places import llm_place
from server.ops import audit

router = APIRouter(tags=["llm"])

GZIP_FROM_BYTES = 1024


def _server_version() -> str:
    from server.main import VERSION

    return VERSION


def _json(request: Request, data, status_code: int = 200) -> Response:
    """Compact JSON; gzip above 1 KB when the client accepts it (the NAS's upload is the bottleneck)."""
    body = json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")
    headers = {"Cache-Control": "no-store", "Vary": "Accept-Encoding, Authorization"}
    if len(body) >= GZIP_FROM_BYTES and "gzip" in (request.headers.get("accept-encoding") or "").lower():
        body = gzip.compress(body, compresslevel=6)
        headers["Content-Encoding"] = "gzip"
    return Response(content=body, status_code=status_code, media_type="application/json", headers=headers)


_llm_limit = rate_limit("llm", per_driver=True)


def _llm_use(_counted: None = Depends(_llm_limit), _place: None = Depends(llm_place)) -> None:
    """The rate limit, then a place (server/llm/places.py)."""


# ---------------------------------------------------------------------------
# REST
# ---------------------------------------------------------------------------

@router.get("/llm/overview")
def llm_overview(request: Request, driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
                 _rl: None = Depends(_llm_use)) -> Response:
    """Who the key belongs to and what they have driven (best valid lap per track and car)."""
    return _json(request, digest.overview(db, driver))


@router.get("/llm/laps")
def llm_laps(request: Request,
             track: Optional[str] = Query(default=None, max_length=100),
             car: Optional[str] = Query(default=None, max_length=100),
             valid_only: bool = False,
             validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
             limit: int = Query(default=20, ge=1, le=100),
             before_id: Optional[int] = Query(default=None, ge=1),
             driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
             _rl: None = Depends(_llm_use)) -> Response:
    """Your laps, newest first (a table: columns + rows)."""
    return _json(request, digest.list_laps(db, driver, track=track, car=car, valid_only=valid_only,
                                           limit=limit, before_id=before_id, validity=validity))


@router.get("/llm/laps/{lap_id}")
def llm_lap(request: Request, lap_id: int, driver: Driver = Depends(access.llm_driver),
            db: Session = Depends(get_db), _rl: None = Depends(_llm_use)) -> Response:
    """One lap: times, conditions, validity, figures, available channels."""
    return _json(request, digest.lap_summary(db, driver, lap_id))


@router.get("/llm/laps/{lap_id}/telemetry")
def llm_telemetry(request: Request, lap_id: int,
                  channels: Optional[str] = Query(default=None, max_length=600, description="Comma-separated keys."),
                  step_m: float = Query(default=digest.DEFAULT_STEP_M, ge=1, le=20),
                  start_m: Optional[float] = Query(default=None, ge=0),
                  end_m: Optional[float] = Query(default=None, ge=0),
                  max_rows: int = Query(default=digest.MAX_ROWS, ge=20, le=digest.MAX_ROWS),
                  mode: str = Query(default="sample", pattern="^(sample|minmax)$"),
                  driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
                  _rl: None = Depends(_llm_use)) -> Response:
    """One lap's channels on a distance grid, as CSV text. mode=minmax: + min/max of the raw samples per row."""
    return _json(request, digest.lap_telemetry(db, driver, lap_id, channels=channels, step_m=step_m,
                                               start_m=start_m, end_m=end_m, max_rows=max_rows, mode=mode))


@router.get("/llm/setup")
def llm_setup(request: Request,
              laps: str = Query(min_length=1, max_length=300, pattern=r"^\d+(,\d+)*$",
                                description="One lap id or a stint: up to 20 ids, comma-separated."),
              driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
              _rl: None = Depends(_llm_use)) -> Response:
    """Setup figures from every sample of one lap or a stint (server/llm/setup_data.py)."""
    return _json(request, digest.setup_data(db, driver, laps.split(",")))


@router.get("/llm/compare")
def llm_compare(request: Request,
                lap_a: int = Query(ge=1),
                lap_b: Optional[int] = Query(default=None, ge=1),
                reference: Optional[str] = Query(default=None, pattern="^(garage16_best|team_best|my_best)$"),
                scope: str = Query(default="model", pattern="^(model|class)$"),
                segment_m: float = Query(default=100.0, ge=25, le=1000),
                driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
                _rl: None = Depends(_llm_use)) -> Response:
    """Lap A against lap B or a reference: sectors, corners, delta along the lap."""
    return _json(request, digest.compare_laps(db, driver, lap_a, lap_b=lap_b, reference=reference, scope=scope,
                                              segment_m=segment_m))


@router.get("/llm/laps/{lap_id}/session")
def llm_session(request: Request, lap_id: int, driver: Driver = Depends(access.llm_driver),
                db: Session = Depends(get_db), _rl: None = Depends(_llm_use)) -> Response:
    """The session (stints, pit stops, tyre sets) a lap belongs to."""
    return _json(request, digest.stint_session(db, driver, lap_id))


@router.get("/llm/leaderboard")
def llm_leaderboard(request: Request,
                    track: str = Query(min_length=1, max_length=200),
                    car_class: Optional[str] = Query(default=None, max_length=60),
                    car: Optional[str] = Query(default=None, max_length=100),
                    limit: int = Query(default=10, ge=1, le=50),
                    driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
                    _rl: None = Depends(_llm_use)) -> Response:
    """The public leaderboard of a track, by class or car model."""
    return _json(request, digest.leaderboard(db, track=track, car_class=car_class, car=car, limit=limit))


@router.get("/llm/tracks")
def llm_tracks(request: Request, driver: Driver = Depends(access.llm_driver), db: Session = Depends(get_db),
               _rl: None = Depends(_llm_use)) -> Response:
    return _json(request, digest.tracks(db))


@router.get("/llm/channels")
def llm_channels(request: Request, driver: Driver = Depends(access.llm_driver),
                 _rl: None = Depends(_llm_use)) -> Response:
    return _json(request, digest.channels())


# ---------------------------------------------------------------------------
# MCP
# ---------------------------------------------------------------------------

def _mcp(request: Request, db: Session, driver: Driver, message) -> Response:
    version = request.headers.get("mcp-protocol-version")
    if version and version not in mcp.PROTOCOL_VERSIONS:
        return _json(request, {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32600, "message": f"Unsupported MCP-Protocol-Version {version}; supported: "
                                       f"{', '.join(mcp.PROTOCOL_VERSIONS)}"}}, status_code=400)
    answer = mcp.handle(db, driver, message, _server_version())
    if answer is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return _json(request, answer)


def _mcp_driver(db: Session, request: Request, key: Optional[str]) -> Driver:
    try:
        driver = access.driver_for_key(db, key)
    except HTTPException as exc:
        # MCP clients start the OAuth flow on 401 + WWW-Authenticate; a plain Bearer challenge tells
        # them a static key is expected instead
        raise HTTPException(exc.status_code, exc.detail, headers={"WWW-Authenticate": 'Bearer realm="garage16"'})
    request.state.driver_id = driver.id
    _llm_limit(request)
    return driver


def _mcp_by_header(request: Request, authorization: Optional[str] = Header(None),
                   x_api_key: Optional[str] = Header(None), db: Session = Depends(get_db)) -> Driver:
    """The key in `Authorization: Bearer g16_…` — checked before the body is even read."""
    return _mcp_driver(db, request, access.key_from_headers(authorization, x_api_key))


def _mcp_by_path(key: str, request: Request, db: Session = Depends(get_db)) -> Driver:
    return _mcp_driver(db, request, key)


@router.post("/llm/mcp")
def llm_mcp(request: Request, message=Body(...), driver: Driver = Depends(_mcp_by_header),
            db: Session = Depends(get_db), _place: None = Depends(llm_place)) -> Response:
    """MCP endpoint (Streamable HTTP, JSON answers). Key in `Authorization: Bearer g16_…`."""
    return _mcp(request, db, driver, message)


@router.post("/llm/mcp/k/{key}")
def llm_mcp_keyed(request: Request, message=Body(...), driver: Driver = Depends(_mcp_by_path),
                  db: Session = Depends(get_db), _place: None = Depends(llm_place)) -> Response:
    """MCP with the key in the address, for clients that cannot send headers."""
    return _mcp(request, db, driver, message)


def _no_stream() -> Response:
    """No server-to-client stream and no sessions: nothing waits open on the NAS."""
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"})


@router.get("/llm/mcp")
@router.delete("/llm/mcp")
def llm_mcp_no_stream(driver: Driver = Depends(_mcp_by_header)) -> Response:
    return _no_stream()


@router.get("/llm/mcp/k/{key}")
@router.delete("/llm/mcp/k/{key}")
def llm_mcp_keyed_no_stream(driver: Driver = Depends(_mcp_by_path)) -> Response:
    return _no_stream()


# ---------------------------------------------------------------------------
# The signed-in driver: may I, my keys
# ---------------------------------------------------------------------------

class KeyCreate(BaseModel):
    name: str = Field(default="LLM", max_length=60)


def _account_state(db: Session, driver: Driver) -> dict:
    mode = access.get_mode(db)
    allowed = access.is_allowed(db, driver, mode)
    return {
        "allowed": allowed,
        "mode": mode,
        "message": None if allowed else access.not_allowed_message(mode),
        "keys": [access.key_out(k) for k in access.active_keys(db, driver)] if allowed else [],
        "max_keys": access.MAX_ACTIVE_KEYS,
        "tools": [t["name"] for t in mcp.tool_list()],
    }


@router.get("/accounts/llm")
def account_llm(driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    """Whether this driver may use the LLM interface, and their keys (never the keys themselves)."""
    return _account_state(db, driver)


@router.post("/accounts/llm/keys", status_code=status.HTTP_201_CREATED)
def account_llm_create_key(body: KeyCreate, driver: Driver = Depends(get_current_driver),
                           db: Session = Depends(get_db),
                           _rl: None = Depends(rate_limit("app_session", per_driver=True))) -> dict:
    """A new key. The key is in this answer once and never again."""
    mode = access.get_mode(db)
    if not access.is_allowed(db, driver, mode):
        raise HTTPException(status.HTTP_403_FORBIDDEN, access.not_allowed_message(mode))
    row, clear = access.create_key(db, driver, body.name)
    audit.append(db, "llm.key_created", actor="driver", driver_id=driver.id, request_id=current_request_id(),
                 detail={"prefix": row.prefix})
    db.commit()
    return {**access.key_out(row), "key": clear}


@router.delete("/accounts/llm/keys/{key_id}")
def account_llm_delete_key(key_id: int, driver: Driver = Depends(get_current_driver),
                           db: Session = Depends(get_db)) -> dict:
    access.revoke_key(db, driver, key_id)
    audit.append(db, "llm.key_revoked", actor="driver", driver_id=driver.id, request_id=current_request_id(),
                 detail={"key_id": key_id})
    db.commit()
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

class ModeIn(BaseModel):
    mode: str = Field(pattern="^(off|selected|all)$")


class DriverAccessIn(BaseModel):
    enabled: bool


@router.get("/admin/llm", dependencies=[Depends(require_admin)])
def admin_llm(db: Session = Depends(get_db)) -> dict:
    """The mode and the drivers selected for it."""
    selected: List[Driver] = db.query(Driver).filter(Driver.llm_access.is_(True)).order_by(Driver.id).all()
    return {
        "mode": access.get_mode(db),
        "modes": list(access.MODES),
        "selected": [{"driver_id": d.id, "display_name": d.display_name,
                      "keys": len(access.active_keys(db, d))} for d in selected],
    }


@router.put("/admin/llm", dependencies=[Depends(require_admin)])
def admin_llm_mode(body: ModeIn, db: Session = Depends(get_db)) -> dict:
    """off = nobody, selected = only the selected drivers, all = every driver."""
    mode = access.set_mode(db, body.mode)
    audit.append(db, "llm.mode", actor="admin", request_id=current_request_id(), detail={"mode": mode})
    db.commit()
    return {"mode": mode}


@router.put("/admin/drivers/{driver_id}/llm", dependencies=[Depends(require_admin)])
def admin_llm_driver(driver_id: int, body: DriverAccessIn, db: Session = Depends(get_db)) -> dict:
    driver = db.get(Driver, driver_id)
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Driver not found.")
    driver.llm_access = bool(body.enabled)
    audit.append(db, "llm.driver_access", actor="admin", driver_id=driver.id, request_id=current_request_id(),
                 detail={"enabled": driver.llm_access})
    db.commit()
    return {"driver_id": driver.id, "llm_access": driver.llm_access}
