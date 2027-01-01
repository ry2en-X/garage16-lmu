"""
main.py — Server entry point.

Run with:  uvicorn server.main:app --reload
Production: see docker/entrypoint.sh (runs `alembic upgrade head` first,
then starts uvicorn without --reload, optionally with --workers N).
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import os
import time
import uuid
from typing import Optional

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, TimeoutError as PoolTimeout
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from server.analysis import lap_file
from server.api.v1 import (
    account_data,
    accounts,
    admin,
    admin_accounts,
    analysis,
    auth_providers,
    circuits,
    drivers,
    leaderboard,
    legal,
    llm,
    my_laps,
    my_storage,
    overlays,
    notes_goals,
    page_content,
    stints,
    dashboard,
    team_races,
    teams,
    telemetry,
    web_sessions,
    pages,
    references,
)
from server.api.caching import CacheMiddleware
from server.api.body_limit import BodyLimitMiddleware
from server.api.legacy import LegacyPathMiddleware
from server.api.v1.legal import registration_mode
from server.api.v1.teams import invitations_router, team_invitations_router
from server.core import request_context
from server.core.config import MIN_ADMIN_TOKEN_LENGTH, settings
from server.core.database import Base, SessionLocal, engine
from server.core.versioning import LATEST_CLIENT_VERSION, is_client_outdated
from server.core.env import env

VERSION = "1.2.1.1"


def _configure_logging() -> None:
    """settings.log_format: "text" (default, human-readable — fine for
    local dev / journald) or "json" (one JSON object per line, for feeding
    a log aggregator like Loki/ELK). See config.py."""
    if settings.log_format == "json":
        class _JsonFormatter(logging.Formatter):
            def format(self, record: logging.LogRecord) -> str:
                payload = {
                    "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
                    "level": record.levelname,
                    "logger": record.name,
                    "message": record.getMessage(),
                }
                # The ids that let one upload be followed end to end
                for key in ("request_id", "lap_id", "driver_id", "outcome", "status", "duration_ms"):
                    value = getattr(record, key, None)
                    if value is not None:
                        payload[key] = value
                if record.exc_info:
                    payload["exc_info"] = self.formatException(record.exc_info)
                return json.dumps(payload)

        handler = logging.StreamHandler()
        handler.setFormatter(_JsonFormatter())
        logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    else:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s %(message)s"
        )


_configure_logging()
logger = logging.getLogger("garage16.main")

# create_all() only in development — production must use Alembic migrations.
# Running create_all on multi-worker deployments races, and it can't add
# columns to existing tables (only Alembic can).
if not settings.is_production:
    Base.metadata.create_all(bind=engine)

def _docs_urls(cfg) -> dict:
    """Pure decision, factored out so it's unit-testable without spinning
    up (or reloading) a real app/settings singleton — see
    tests/security/test_security_headers.py. `cfg` is anything with
    `.is_production` and `.enable_api_docs` (in practice, always the real
    `settings`, but a test can pass a stand-in)."""
    enabled = (not cfg.is_production) or cfg.enable_api_docs
    return {
        "docs_url": "/docs" if enabled else None,
        "redoc_url": "/redoc" if enabled else None,
        "openapi_url": "/openapi.json" if enabled else None,
    }


def _prune_unverified_signups() -> None:
    """Sign-ups whose email was never confirmed (server/accounts/driver_lifecycle.py)."""
    from server.accounts.driver_lifecycle import prune_unverified_signups

    db = SessionLocal()
    try:
        prune_unverified_signups(db, settings.unverified_account_days)
    except Exception:  # noqa: BLE001 — housekeeping must never stop the server from starting
        db.rollback()
        logger.exception("Could not remove unconfirmed sign-ups")
    finally:
        db.close()


@contextlib.asynccontextmanager
async def _lifespan(_app):
    """Maintenance at start — the upload log's 30 days, whatever the upload frequency
    (server/ops/upload_log.py); a warning when several workers split the in-memory state."""
    from server.ops.upload_log import maybe_prune

    await run_in_threadpool(maybe_prune, True)
    await run_in_threadpool(_prune_unverified_signups)
    from server.ops import client_releases

    problem = settings.frontend_url_problem()
    if problem:
        # V1.0.3.1: the links in every email start with this address
        logger.warning("GARAGE16_FRONTEND_URL=%r looks wrong (%s): the links in verification and "
                       "password emails point there. Set it to the site's address (https://garage16.de) "
                       "in .env and restart.", settings.frontend_url, problem)
    if settings.admin_token_problem():
        # V1.0.9: said, never enforced — an update must not lock the owner out
        logger.warning("GARAGE16_ADMIN_TOKEN IS TOO SHORT (%d characters, at least %d are recommended): it can be guessed. "
                       "Make a new one with  python3 -c \"import secrets; print(secrets.token_urlsafe(32))\"  , "
                       "put it into .env and run  docker compose up -d server  (a plain restart does not read .env again).", len(settings.admin_token), MIN_ADMIN_TOKEN_LENGTH)
    if client_releases.override_problem():
        logger.warning("GARAGE16_LATEST_CLIENT_VERSION=%r in .env is %s: this server was built with client %s, so drivers are not told about "
                       "updates. Remove the line, then the newest release on GitHub counts, and run  docker compose up -d server .",
                       client_releases.override(), "older than the current client" if client_releases.override_problem() == "old" else "no version",
                       LATEST_CLIENT_VERSION)
    workers = int(env("WORKERS", "1") or 1)
    if workers > 1:
        logger.warning("GARAGE16_WORKERS=%d: rate limits and the analysis cache are per worker process "
                       "(each worker allows the full limit) — see server/core/rate_limit.py", workers)
    # V1.0.6: the automatic release of reviewed laps and the warm-up of the circuit outlines run in the
    # background (server/ops/background.py) — the start does not wait for either
    from server.accounts import identities
    from server.ops import alerts, background
    from server.references import ohne_speed

    tasks = background.BackgroundTasks() if background.enabled() else None
    monitor = alerts.begin(tasks)       # V1.0.9: the alarm per Discord, None when it is off
    if tasks is not None:
        tasks.start(alerts=monitor.cycle if monitor is not None else None,
                    references=ohne_speed.cycle if ohne_speed.enabled() else None, sign_ins=identities.sweep_cycle,
                    client_releases=client_releases.cycle if client_releases.enabled() else None, edge_laps=background.edge_laps_cycle, corner_lists=background.corner_lists_cycle)
    try:
        yield
    finally:
        if monitor is not None:
            monitor.stopping()
        if tasks is not None:
            await tasks.shutdown()


class _RedactLlmKey(logging.Filter):
    """V1.0.4: uvicorn's access log prints the full path — an LLM key in the address
    (/api/v1/llm/mcp/k/<key>) must not land there (docker logs keep it).
    V1.1: nor the one-time code and state a sign-in service sends the browser back with."""

    _PATTERNS = ((re.compile(r"/llm/mcp/k/[^/?\s\"]+"), "/llm/mcp/k/REDACTED"),
                 (re.compile(r"(/auth/[^/?\s\"]+/(?:start|callback)/?)\?[^\s\"]*"), r"\1?REDACTED"))

    def _clean(self, value):
        if isinstance(value, str) and ("/llm/mcp/k/" in value or "/auth/" in value):
            for pattern, replacement in self._PATTERNS:
                value = pattern.sub(replacement, value)
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._clean(a) for a in record.args)
        record.msg = self._clean(record.msg)
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactLlmKey())


app = FastAPI(title="LMU Garage Backend", version=VERSION, lifespan=_lifespan, **_docs_urls(settings))
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """V0.7.2 security pass (§14). A handful of response headers that cost
    nothing and have no compatibility downside for a JSON API + a
    same-origin-by-default static frontend:

      - X-Content-Type-Options: nosniff — stops a browser from
        second-guessing a response's declared Content-Type (the classic
        vector: an uploaded file served back as if it were HTML/JS).
      - X-Frame-Options: DENY — this API/frontend has no legitimate
        reason to be framed by another site; blocks clickjacking-style
        embedding outright.
      - Referrer-Policy: strict-origin-when-cross-origin — a reasonable
        modern default; doesn't leak full URLs (which could contain
        query-string tokens) to third-party origins.
      - Strict-Transport-Security — only when require_https is on (i.e.
        only for a deployment that's told this app it's actually served
        over HTTPS via a reverse proxy). Sending HSTS for a plain-HTTP
        local dev server would be actively harmful (browsers remember it).

    No Content-Security-Policy here: this process serves a JSON API (and,
    optionally, the Swagger UI under /docs, which needs jsdelivr.net for
    its own assets) — it does not render the driver-facing web/ frontend
    itself (that's Caddy's job, a separate static file server). A CSP
    tuned for a JSON API buys little; one tuned for the frontend belongs
    in that frontend's own <meta> tag or Caddy's response headers, next
    to the actual HTML/fonts/CDN scripts it loads, not here.
    """
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.require_https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def _path_for_log(request: Request) -> str:
    path = request.url.path
    if "/llm/mcp/k/" in path:   # V1.0.4: the LLM key in the address never goes into the log
        path = path.split("/llm/mcp/k/", 1)[0] + "/llm/mcp/k/REDACTED"
    return path


@app.middleware("http")
async def request_id_and_timing(request: Request, call_next):
    """Attaches a request id (X-Request-ID, or a fresh uuid4 if the proxy
    didn't set one) to every request/response and logs method, path,
    status, and duration. Cheap, dependency-free structured-ish logging —
    enough to correlate a slow/failed request across proxy and app logs
    without pulling in a tracing stack."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    # An incoming id is only reused when it looks like one (it ends up in logs and the DB)
    if not (0 < len(request_id) <= 64 and all(c.isalnum() or c in "-_." for c in request_id)):
        request_id = uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    token = request_context.set_request_id(request_id)   # For code without the Request
    start = time.monotonic()
    try:
        response = await call_next(request)
    finally:
        request_context.reset(token)
    duration_ms = (time.monotonic() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    path = _path_for_log(request)
    logger.info(
        "%s %s -> %d (%.1fms) [%s]",
        request.method, path, response.status_code, duration_ms, request_id,
        extra={"request_id": request_id, "status": response.status_code, "duration_ms": round(duration_ms, 1)},
    )
    return response


@app.middleware("http")
async def require_https(request: Request, call_next):
    """No-op unless GARAGE16_REQUIRE_HTTPS is set (see config.py).

    uvicorn itself only ever speaks plain HTTP here — this process is
    meant to sit behind a TLS-terminating reverse proxy (Caddy, nginx,
    Cloudflare Tunnel, ...) for anything beyond localhost, not to
    terminate TLS itself. When require_https is on, that proxy is expected
    to set X-Forwarded-Proto so this can tell a real HTTPS request from a
    plaintext one reaching it directly. /health, /health/live and /health/ready
    are exempt — they must stay reachable over plain HTTP for the reverse
    proxy's / orchestrator's own healthcheck, which hits the container
    directly (docker-compose.yml probes /health/ready). The two
    V0.9.8 endpoints were missing here, so with GARAGE16_REQUIRE_HTTPS=1
    (the compose default) the healthcheck got 400 and the server never
    became healthy. V1.0.2: the same for the /api/v1/health aliases — they answered 400 to the
    check in the NAS update guide (found on the NAS, 22.11.2026).
    """
    if (
        settings.require_https
        and request.url.path not in HEALTH_PATHS
        and request.headers.get("x-forwarded-proto", "http") != "https"
    ):
        return JSONResponse(
            status_code=400,
            content={"detail": "HTTPS required. Access this server via its https:// URL."},
        )
    return await call_next(request)


# Short public caching of /api/v1/public/* (server/api/caching.py), then — outermost, so it
# runs first — the translation of the old API paths (server/api/legacy.py).
app.add_middleware(CacheMiddleware)
app.add_middleware(LegacyPathMiddleware)
app.add_middleware(BodyLimitMiddleware)      # V1.1.2: outermost, before anything reads the body

# The whole API lives under /api/v1 (server/api/v1/, one module per area). The paths of
# V1.0.1 and older are translated by LegacyPathMiddleware below (server/api/legacy.py).
API_V1 = "/api/v1"
# Reachable over plain HTTP even with GARAGE16_REQUIRE_HTTPS (see require_https_middleware).
HEALTH_PATHS = frozenset(p + s for p in ("", API_V1) for s in ("/health", "/health/live", "/health/ready"))
for _router in (
    telemetry.router, analysis.router, circuits.router, stints.router, leaderboard.router, accounts.router,
    web_sessions.router, account_data.router, teams.router, team_invitations_router, invitations_router, admin.router, admin_accounts.router, drivers.router,
    legal.router, pages.router, page_content.router, llm.router, dashboard.router, notes_goals.router,
    references.router, team_races.router, my_laps.router, my_storage.router, auth_providers.router, overlays.router,
):
    app.include_router(_router, prefix=API_V1)


@app.get("/health")
@app.get(API_V1 + "/health", tags=["health"])
def health(client_version: Optional[str] = Query(default=None, max_length=32)) -> dict:
    """Checks DB connectivity (a plain SELECT 1), not just "the process is
    alive" — a process that's up but can't reach its database should fail
    an orchestrator's healthcheck, not report 'ok'. Also reports version
    info so a client (or a human) can tell if the server has moved past
    what a given desktop client expects."""
    db_ok = True
    db_error: str | None = None
    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 — healthcheck must never itself 500
        db_ok = False
        # The details (host, user, driver message) go to the log, not to anybody asking
        logger.warning("Health check: database not reachable: %s", exc)
        db_error = "database not reachable"

    return {
        "status": "ok" if db_ok else "degraded",
        "version": VERSION,
        "min_client_version": settings.min_client_version,
        "telemetry_format": lap_file.NEWEST,      # V1.2: what lap files this server reads (client/telemetry/compact_file.py)
        "db_ok": db_ok,
        **({"db_error": db_error} if db_error else {}),
        # Present only during a deliberate server migration
        # (GARAGE16_MIGRATED_TO set on this, the OLD instance) — see
        # client/main.py's startup health-check for how a client acts on it.
        **({"migrated_to": settings.migrated_to_url} if settings.migrated_to_url else {}),
        # V0.8.6 version negotiation: a client that passes its own
        # version (?client_version=0.8.1) gets the server's verdict
        # directly, so the "am I too old" rule lives in exactly one place
        # (server/core/versioning.py) instead of being re-implemented per client.
        **({"update_required": is_client_outdated(client_version, settings.min_client_version)} if client_version else {}),
        # The newest desktop client — a client that is older shows "a new version is
        # available" (optional, unlike update_required)
        "latest_client_version": settings.latest_client_version,
        **({"update_available": is_client_outdated(client_version, settings.latest_client_version)} if client_version else {}),
        **({"client_download_url": settings.client_download_url} if settings.client_download_url else {}),
        # The "Client + analysis app" edition (see config.py) — the website's download
        # page offers both, and an outdated app-edition client points its user here.
        **({"client_app_download_url": settings.client_app_download_url} if settings.client_app_download_url else {}),
        # Every download of the newest release, and how a new driver gets an account
        **({"client_release_page_url": settings.client_release_page_url} if settings.client_release_page_url else {}),
        "registration": registration_mode(settings),
    }


# ---------------------------------------------------------------------------
# Liveness / readiness, and a request id in every error response
# ---------------------------------------------------------------------------

DISK_WARN_FREE_BYTES = int(env("DISK_WARN_FREE_MB", "2048")) * 1024 * 1024


@app.get("/health/live")
@app.get(API_V1 + "/health/live", tags=["health"])
def health_live() -> dict:
    """The process answers — nothing else checked (a restart is the only cure when this fails)."""
    return {"status": "ok", "version": VERSION}


@app.get("/health/ready")
@app.get(API_V1 + "/health/ready", tags=["health"])
def health_ready() -> JSONResponse:
    """Can this server do its job right now? 200 = yes, 503 = no (with which part is missing).

    Required: the database answers, the telemetry storage exists and is writable. Reported but
    NOT failing: a running backup (uploads wait a moment, reading works), little free disk space
    (a warning below GARAGE16_DISK_WARN_FREE_MB, default 2048), optional integrations."""
    import shutil

    from server.ops.write_lock import maintenance_active

    checks: dict = {}
    warnings: list = []
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Readiness: database not reachable: %s", exc)
        checks["database"] = "unreachable"
    storage = settings.telemetry_storage_dir
    try:
        storage.mkdir(parents=True, exist_ok=True)
        ok = os.access(storage, os.W_OK)
        checks["storage"] = "ok" if ok else "not writable"
        free = shutil.disk_usage(storage).free
        if free < DISK_WARN_FREE_BYTES:
            warnings.append({"code": "DISK_LOW", "free_mb": free // (1024 * 1024)})
    except OSError as exc:
        logger.warning("Readiness: storage problem: %s", exc)
        checks["storage"] = "unavailable"
    try:
        if maintenance_active():
            warnings.append({"code": "MAINTENANCE"})
    except OSError:
        pass
    problem = settings.frontend_url_problem()
    if problem:
        # not a reason to take the server out of service — but the emails' links are broken
        warnings.append({"code": "FRONTEND_URL", "reason": problem, "value": settings.frontend_url})
    ready = all(v == "ok" for v in checks.values())
    return JSONResponse({"status": "ready" if ready else "not_ready", "version": VERSION, "checks": checks,
                         "warnings": warnings}, status_code=200 if ready else 503)


def _rid(request: Request) -> Optional[str]:
    return getattr(request.state, "request_id", None)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Every error answer carries the request id (also in X-Request-ID) — the id a driver can read
    out and an admin finds in the log and in Admin -> Operations."""
    rid = _rid(request)
    headers = dict(getattr(exc, "headers", None) or {})
    if rid:
        headers["X-Request-ID"] = rid
    # V1.1: a lap whose telemetry cannot be used says why in a code (server/analysis/lap_access.py LapDataError)
    extra = {k: getattr(exc, k) for k in ("code", "lap_id") if getattr(exc, k, None) is not None}
    return JSONResponse({"detail": exc.detail, **extra, "request_id": rid}, status_code=exc.status_code, headers=headers)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    from fastapi.encoders import jsonable_encoder

    rid = _rid(request)
    # V1.1.2: without `input` (what was sent, once per missing field) and `ctx`
    errors = [{k: v for k, v in error.items() if k not in ("input", "ctx")} for error in exc.errors()]
    return JSONResponse({"detail": jsonable_encoder(errors), "request_id": rid}, status_code=422,
                        headers={"X-Request-ID": rid} if rid else None)


@app.exception_handler(DataError)
@app.exception_handler(OverflowError)
async def _value_out_of_range(request: Request, exc: Exception) -> JSONResponse:
    """V1.2.1: a number that fits into no column (/laps/99999999999) is the caller's mistake, not the server's.
    PostgreSQL says DataError, SQLite OverflowError."""
    rid = _rid(request)
    logger.warning("Value out of range [%s] %s %s: %s", rid, request.method, _path_for_log(request), type(exc).__name__, extra={"request_id": rid})
    return JSONResponse({"detail": "A value in this request is out of range.", "request_id": rid}, status_code=422,
                        headers={"X-Request-ID": rid} if rid else None)


@app.exception_handler(ValueError)
async def _null_character(request: Request, exc: ValueError) -> JSONResponse:
    """The PostgreSQL driver refuses a text with a NUL in it. In an address BodyLimitMiddleware stops it; this is for a body."""
    if "NUL" not in str(exc):
        raise exc
    return await _value_out_of_range(request, exc)


@app.exception_handler(PoolTimeout)
async def _no_connection(request: Request, exc: PoolTimeout) -> JSONResponse:
    """Every connection was busy for POOL_TIMEOUT_S: overload, not a fault."""
    rid = _rid(request)
    logger.warning("No database connection was free [%s] %s %s", rid, request.method, _path_for_log(request), extra={"request_id": rid})
    return JSONResponse({"detail": {"code": "BUSY", "message": "The server is busy. Please try again in a moment."}, "request_id": rid}, status_code=503,
                        headers={"Retry-After": "15", **({"X-Request-ID": rid} if rid else {})})


@app.exception_handler(Exception)
async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """No stack trace, path or message leaves the server — only the id to find them in the log."""
    rid = _rid(request)
    logger.exception("Unhandled error [%s] %s %s", rid, request.method, _path_for_log(request), extra={"request_id": rid})
    return JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500,
                        headers={"X-Request-ID": rid} if rid else None)

