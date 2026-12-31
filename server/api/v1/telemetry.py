"""
server/api/v1/telemetry.py — Receives the payload built by client/uploader.py's
Uploader._build_payload(): a multipart POST with a `telemetry` file plus
`envelope` (JSON string) and `signature` (hex HMAC) form fields.

Verification order matters here:
  1. Parse envelope JSON — must be a JSON object, not array/string/number.
  2. Recompute the HMAC over the envelope bytes and compare to `signature`,
     using *this driver's* client_secret. Reject before touching the file
     or DB, and before spending any effort on detailed content validation.
  3. Only once the signature checks out: validate envelope.metadata against
     LapMetadata (schemas.py).
  4. Stream the telemetry file to a temp path while computing its size and
     sha256 incrementally, enforcing settings.max_upload_bytes as we go.
  5. Persist: run telemetry through server/laps/validation.py, AND the result
     with the client's own validity claim (see P0-3), insert the lap,
     evaluate records, and commit — all in one transaction.

Upload is idempotent on (driver_id, telemetry_hash).

Hardening:
  - P0-1: The client now strips local-only fields (`uploaded`) before
    sending. The server rejects unknown fields via extra="forbid".
  - P0-2: Envelope type checked, signature validated as hex before
    compare_digest, file extension forced to .parquet, validator
    exceptions caught as is_valid=False (not 500).
  - P0-3: is_valid = server_valid AND client_valid.
  - P0-4a: pg_advisory_xact_lock serializes record evaluation per
    (track, car) on PostgreSQL.
  - P0-4b: IntegrityError branch does NOT delete the content-addressed
    file (belongs to the winning concurrent upload).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from pydantic import ValidationError
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.api.upload_gate import UploadRoute
from server.catalog.catalog import canonical_class, track_matches_query
from server.core.config import settings
from server.core.crypto import decrypt_secret
from server.core.database import acquire_record_lock, get_db
from server.core.models import Driver, Lap, LapReport
from server.core.rate_limit import rate_limit
from server.core.security import verify_hmac
from server.core.storage import StorageOutside, telemetry_storage_dir
from server.accounts.client_versions import remember_device_version
from server.core.versioning import data_level_for_client_version, is_client_outdated
from server.laps import fair_play, integrity
from server.laps.facets import lap_facets
from server.laps.lap_marks import marks_for_laps
from server.laps.lap_check import (
    MEASURED,
    check_lap,
    identity_fields,
    learn_from_upload,
    link_neighbours,
    stored_validation,
)
from server.laps.record_news import record_news
from server.laps import scoring
from server.laps.official import NOT_SCORED, VALIDITY_HELP, VALIDITY_PATTERN, is_official, validity_filter
from server.laps.records import evaluate_and_record
from server.laps.review import OPEN_STATES, review_news
from server.laps.sector_times import clean_sector_times
from server.laps.schemas import (
    LapMetadata,
    LapReportOut,
    LapReportRequest,
    LapSummary,
    UploadResponse,
)
from server.ops import audit
from server.ops.upload_log import reason_of, record_upload
from server.ops.write_lock import RETRY_AFTER_S, MaintenanceActive, writing

router = APIRouter(prefix="/laps", tags=["laps"])
logger = logging.getLogger("garage16.telemetry")

_UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MiB


def _format_validation_error(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:3]:
        field = ".".join(str(loc) for loc in err["loc"])
        parts.append(f"{field}: {err['msg']}")
    return "; ".join(parts)


def _check_space(db: Session, driver_id: int, size: int, folder: Path) -> None:
    """V1.1.2: 503 when the disk is nearly full or the driver's laps have used up their share. Not a 4xx: the client
    would give the lap up for good, and with a 503 it keeps the lap and asks again later."""
    if settings.upload_min_free_gb > 0 and shutil.disk_usage(folder).free < settings.upload_min_free_gb * GB:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, headers={"Retry-After": "900"}, detail={
            "code": "STORAGE_FULL", "message": "The server is short of disk space. The lap is kept and sent again later."})
    if settings.driver_quota_gb > 0:
        used = db.query(func.coalesce(func.sum(Lap.telemetry_bytes), 0)).filter(Lap.driver_id == driver_id).scalar()
        if int(used) + size > settings.driver_quota_gb * GB:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, headers={"Retry-After": "900"}, detail={
                "code": "DRIVER_QUOTA", "message": "Your laps have used up your storage on the server. Delete laps on the website under Account, Storage."})


GB = 1024 ** 3


def _stream_to_temp_file(upload: UploadFile, dest_dir: Path) -> tuple[Path, str, int]:
    """Streams `upload` into a temp file inside `dest_dir`, computing its
    sha256 and total size incrementally. Enforces settings.max_upload_bytes
    while streaming. Returns (temp_path, sha256_hex, total_bytes).

    Plain `def`, not `async def` (V0.8-NAS fix — see upload_lap's
    docstring for the full story): reads via upload.file (the underlying
    SpooledTemporaryFile Starlette wraps), a genuinely synchronous
    file-like object, instead of `await upload.read(...)`."""
    tmp_path = dest_dir / f".upload-{uuid.uuid4().hex}.tmp"
    sha256 = hashlib.sha256()
    total = 0
    # A NEW file only (O_EXCL), never through a symlink (O_NOFOLLOW), readable by the
    # server only; the bytes are hashed exactly as they arrive, before anything parses them
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        with os.fdopen(os.open(tmp_path, flags, 0o600), "wb") as out:
            while True:
                chunk = upload.file.read(_UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.max_upload_bytes:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE, "Telemetry file too large."
                    )
                sha256.update(chunk)
                out.write(chunk)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return tmp_path, sha256.hexdigest(), total


def _discard_unreferenced_file(db: Session, path: Path) -> bool:
    """Removes `path` after a failed upload — unless a committed lap points at it.

    The path is content-addressed, so on PostgreSQL (real concurrency; SQLite
    serialises every request behind one write lock, so it cannot happen there) an
    identical upload may have committed its row against this very file between our
    move and our failure. Deleting it then would leave a lap whose file is gone —
    the one thing that must never happen. Called after rollback(), i.e. it sees
    committed rows only. Returns whether the file was removed.
    """
    if db.query(Lap.id).filter(Lap.telemetry_path == str(path)).first() is not None:
        return False
    path.unlink(missing_ok=True)
    return True


def upload_lap(
    request: Request,
    telemetry: UploadFile = File(...),
    envelope: str = Form(...),
    signature: str = Form(...),
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> UploadResponse:
    """Every attempt is recorded (server/ops/upload_log.py) — outcome, reason, request id,
    lap id, duration — for the operations view; the log line carries the same ids."""
    started = time.monotonic()
    info: dict = {}
    request_id = getattr(request.state, "request_id", None)
    driver_id = driver.id

    def log(**kw) -> None:
        # end this request's transaction first: on SQLite (BEGIN IMMEDIATE) it holds the write
        # lock until the session closes, and the log is written in a session of its own
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        record_upload(request_id=request_id, driver_id=driver_id, started=started, **info, **kw)
        # V1.0.6 WP-2: the connected PC remembers its client version (old driver tokens have no PC)
        remember_device_version(getattr(request.state, "device_token_id", None), info.get("client_version"),
                                uploaded=kw.get("outcome") in ("accepted", "duplicate"))

    try:
        # Rows and file are written under the shared write lock — a backup (which takes it
        # exclusively) sees either the whole upload or none of it (server/ops/write_lock.py)
        with writing():
            result = _upload_lap(telemetry, envelope, signature, driver, db, info, request_id)
    except MaintenanceActive:
        log(status_code=503, outcome="rejected", reason="MAINTENANCE")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "MAINTENANCE", "message": "A backup is running — the lap is kept and sent again shortly."},
            headers={"Retry-After": str(RETRY_AFTER_S)},
        )
    except HTTPException as exc:
        log(status_code=exc.status_code, outcome="rejected", reason=reason_of(exc.detail))
        raise
    except Exception as exc:  # noqa: BLE001 — recorded, then the normal 500 handling
        log(status_code=500, outcome="error", reason=type(exc).__name__)
        raise
    log(status_code=200, lap_id=result.lap_id, outcome="duplicate" if result.duplicate else "accepted")
    return result


# V1.0.9: UploadRoute checks token, free places, rate limit ("upload", counted there and only there) and size
# before FastAPI reads the form (server/api/upload_gate.py)
router.add_api_route("/upload", upload_lap, methods=["POST"], response_model=UploadResponse, route_class_override=UploadRoute)


def _upload_lap(telemetry: UploadFile, envelope: str, signature: str, driver: Driver, db: Session,
                info: dict, request_id: Optional[str] = None) -> UploadResponse:
    """Plain `def`, not `async def` — a real V0.8-NAS fix, not a style
    choice. This endpoint does purely synchronous, blocking work
    throughout (SQLAlchemy calls, disk I/O) with no genuinely async
    operations of its own. As `async def`, FastAPI runs it directly on
    the single event-loop thread; the previous version's `await
    upload.read(...)` and `await run_in_threadpool(...)` calls gave the
    event loop points to switch tasks, but a SQLite transaction (BEGIN
    IMMEDIATE, see server/core/database.py) opened before such an await stays
    open across it — so a second concurrent request's SQLite lock wait
    (itself a blocking C-level call, not awaitable) could freeze the
    only event-loop thread before the first request ever got scheduled
    again to COMMIT and release that lock. A genuine, reproducible
    deadlock, not just contention: found via
    tests/laps/test_concurrency.py's duplicate-upload race test, which failed
    intermittently in exactly this way regardless of how long
    PRAGMA busy_timeout was set to (confirmed by testing 5s and 15s —
    the failure duration tracked the timeout, meaning the lock was never
    released, not just slow).

    As a plain `def`, FastAPI runs this on its worker thread pool
    instead — genuine OS-thread concurrency, where one request blocking
    on SQLite's lock never prevents another's transaction from actually
    progressing and committing. This matches every other route handler
    in this project already (this was the only `async def` endpoint in
    routers/), and PostgreSQL (this project's real production database)
    was never subject to this specific failure mode in the first place —
    it doesn't single-thread transactions the way SQLite's file lock
    does — but the underlying bug (blocking calls on an async event
    loop) is a genuine correctness issue independent of which database
    is behind it.
    """

    # --- 1. Parse envelope JSON ---
    try:
        envelope_dict = json.loads(envelope)
    except json.JSONDecodeError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "envelope is not valid JSON.")

    # P0-2: envelope must be a JSON object — an array, string, or number
    # would cause AttributeError on `.get()` below, surfacing as 500.
    if not isinstance(envelope_dict, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "envelope must be a JSON object.")

    # Reject clients older than settings.min_client_version before
    # doing any other work. Prevents a known-broken old client (like
    # V0.5.2's P0-1 bug) from silently piling up permanent failures.
    client_version = envelope_dict.get("client_version", "0.0.0")
    info["client_version"] = str(client_version)[:32]
    if is_client_outdated(client_version, settings.min_client_version):
        # 426 Upgrade Required with a machine-readable body
        # instead of a generic 400 — the desktop client recognizes
        # code == "UPDATE_REQUIRED" and (crucially) does NOT mark the lap
        # as permanently rejected, so it uploads normally after the
        # friend updates. A plain 400 used to get every pending lap
        # rejected forever.
        raise HTTPException(
            status.HTTP_426_UPGRADE_REQUIRED,
            {
                "code": "UPDATE_REQUIRED",
                "message": f"Client version {client_version} is too old (minimum: "
                f"{settings.min_client_version}). Update the desktop client.",
                "min_client_version": settings.min_client_version,
                "download_url": settings.client_download_url,
                # V0.9.2, additive and only when configured: the analysis-app
                # edition's download (see config.py)
                **({"app_download_url": settings.client_app_download_url} if settings.client_app_download_url else {}),
            },
        )

    metadata_raw = envelope_dict.get("metadata")
    if not isinstance(metadata_raw, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "envelope.metadata is missing or not an object.")

    # --- 2. HMAC signature check (before content validation) ---
    envelope_bytes = json.dumps(envelope_dict, sort_keys=True).encode()
    signing_key = decrypt_secret(driver.client_secret)

    # P0-2: Validate signature is pure hex — compare_digest raises
    # TypeError on non-ASCII, which would surface as an unhandled 500.
    if not signature or not all(c in '0123456789abcdefABCDEF' for c in signature):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Signature must be a hex string.")

    if not verify_hmac(signing_key.encode(), envelope_bytes, signature):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature verification failed.")

    # --- 3. Validate metadata schema ---
    try:
        metadata = LapMetadata.model_validate(metadata_raw)
    except ValidationError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"envelope.metadata is invalid: {_format_validation_error(exc)}",
        )

    # --- 4. Stream telemetry to temp file ---
    info["track_name"] = metadata.track_name[:120]
    try:
        out_dir = telemetry_storage_dir(driver.id, metadata.track_name, metadata.car_name)
    except StorageOutside:
        logger.error("Telemetry folder for driver %s resolves outside the storage root — upload refused", driver.id)
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            {"code": "STORAGE_UNAVAILABLE", "message": "Telemetry storage is not available."})
    tmp_path, actual_hash, _size = _stream_to_temp_file(telemetry, out_dir)
    info["file_bytes"] = int(_size)

    if actual_hash != envelope_dict.get("telemetry_hash"):
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "telemetry_hash does not match uploaded file.")

    # --- 5. Idempotency check ---
    existing = (
        db.query(Lap)
        .filter(Lap.driver_id == driver.id, Lap.telemetry_hash == actual_hash)
        .one_or_none()
    )
    if existing is not None:
        tmp_path.unlink(missing_ok=True)
        return UploadResponse(status="ok", lap_id=existing.id, duplicate=True, duplicate_of="file",
                              is_valid=existing.is_valid, personal_best=False, **_scoring(existing))

    # --- 5b. V1.0.4: the same lap recorded twice (Garage16 running twice on one PC — autostart plus a
    #     manual start, or two installations). The files differ by a few samples, so the hash check
    #     above cannot see it: same track, car, lap number and lap time, the same moment in the game
    #     session, saved within minutes of each other. The second copy is not stored; the client
    #     is told (duplicate_of="same_lap") and says "is Garage16 running twice?".
    twin = _same_lap_already_stored(db, driver.id, metadata)
    if twin is not None:
        tmp_path.unlink(missing_ok=True)
        logger.warning("Driver %s uploaded lap %s of %s a second time (other file) — Garage16 running twice?",
                       driver.id, metadata.lap_number, metadata.track_name)
        return UploadResponse(status="ok", lap_id=twin.id, duplicate=True, duplicate_of="same_lap",
                              is_valid=twin.is_valid, personal_best=False, **_scoring(twin))

    # --- 5c. V1.1.2: room for it? ---
    try:
        _check_space(db, driver.id, int(_size), out_dir)
    except HTTPException:
        tmp_path.unlink(missing_ok=True)
        raise

    # --- 6. Move to final content-addressed path ---
    # P0-2: Always use .parquet — never trust the client-supplied filename
    # extension (could be .exe, .html, or pathologically long).
    dest_path = out_dir / f"{actual_hash}.parquet"
    try:
        tmp_path.replace(dest_path)
    except Exception:
        # A failed move must not leave the upload's temp file behind.
        tmp_path.unlink(missing_ok=True)
        raise

    # --- 7. Check, insert, evaluate records (one transaction) ---
    try:
        # One read of the file for every check (server/laps/lap_check.py):
        # plausibility (server/laps/validation.py), track limits from the telemetry itself
        # (server/laps/track_limits.py), the stored per-lap figures (server/analysis/lap_insights.py).
        # A crash in any of them is caught there — never a 500.
        # P0-3 stays: the client's own verdict (pit lane, its game reading) is one of
        # the inputs, so both sides can still reject a lap.
        # The same bytes from ANOTHER driver are a replay candidate (server/laps/lap_decision.py)
        reused = db.query(func.count(func.distinct(Lap.driver_id))).filter(
            Lap.telemetry_hash == actual_hash, Lap.driver_id != driver.id).scalar() or 0
        identity = identity_fields(db, metadata)
        check = check_lap(db, dest_path, metadata, client_valid=metadata.is_valid,
                          client_version=str(client_version), reused_by_others=int(reused),
                          driver_id=driver.id, car_model=identity["car_model"], spots=True)
        is_valid = check.is_valid

        lap = Lap(
            driver_id=driver.id,
            track_name=metadata.track_name,
            car_name=metadata.car_name,
            car_class=canonical_class(metadata.car_class),
            car_class_raw=metadata.car_class,
            # Car_model is the MODEL identity; the raw values stay alongside
            **identity,
            session_type=metadata.session_type,
            lap_number=metadata.lap_number,
            lap_time=metadata.lap_time,
            # V1.0.5: a sector time of 0 is "missing" (None), never stored as 0
            sector_times=clean_sector_times(metadata.sector_times),
            is_valid=is_valid,
            client_claimed_valid=metadata.is_valid,
            invalid_reason=check.invalid_reason(),
            validation=stored_validation(check.verdict),
            # What the verdict depends on beyond the file (re-judging later)
            check_inputs=check.inputs or None,
            # The car and the session at the end of the lap (Stint Analyzer)
            lap_context=metadata.lap_context.model_dump(exclude_none=True) if metadata.lap_context else None,
            lap_time_source=metadata.lap_time_source,
            game_version=metadata.game_version or None,          # 0: LMU had not written it
            review_status=check.review_status,
            lap_stats=check.stats or None,
            # V1.0.6: where wheels locked under braking (None: no wheel-slip channels in the file)
            lock_spots=check.lock_spots,
            started_at=metadata.started_at,
            recorded_at=metadata.recorded_at,
            ambient_temp=metadata.ambient_temp,
            track_temp=metadata.track_temp,
            sample_count=metadata.sample_count,
            telemetry_hash=actual_hash,
            telemetry_path=str(dest_path),
            client_version=envelope_dict.get("client_version"),
            sent_at=envelope_dict.get("sent_at"),
            # The received original — size and the request that stored it (server/laps/integrity.py)
            telemetry_bytes=int(_size),
            upload_request_id=(request_id or None) and str(request_id)[:64],
        )
        db.add(lap)
        try:
            db.flush()
        except IntegrityError:
            # P0-4b: Do NOT delete dest_path — it's content-addressed,
            # the winner's Lap row points at this exact file.
            db.rollback()
            existing = (
                db.query(Lap)
                .filter(Lap.driver_id == driver.id, Lap.telemetry_hash == actual_hash)
                .one()
            )
            return UploadResponse(status="ok", lap_id=existing.id, duplicate=True, duplicate_of="file",
                              is_valid=existing.is_valid, personal_best=False, **_scoring(existing))

        # The server's MAC over the lap's identity, file hash, size and lap time
        lap.integrity_mac = integrity.lap_mac(lap)

        # Track-limits reports LMU sent after the finish line belong to the lap
        # before — link this lap with its neighbours (server/laps/lap_check.py)
        linked: List[Lap] = []
        link_neighbours(db, lap, new_lap=True, linked=linked)

        # What the upload says about the cars of the session (car_identity.py)
        learned = learn_from_upload(db, metadata)
        if learned.get("learned") or learned.get("conflicts"):
            logger.info("Car identity: %s", learned)

        # P0-4a: Advisory lock serializes record evaluation per (track, car)
        # on PostgreSQL; no-op on SQLite (BEGIN IMMEDIATE handles it).
        # Keyed by the car MODEL — records compare models (records.py), so two
        # liveries of one model racing for the same record must take the same lock.
        acquire_record_lock(db, metadata.track_name, lap.car_model or metadata.car_name)
        # A new driver beating the Garage16 Best of others waits for an admin (fair_play.py)
        if fair_play.apply(db, lap, settings.new_driver_review_laps):
            db.flush()
        # V1.1: a lap that only left the track waits for an admin only if it would be a best
        scoring.settle(db, lap)
        records = evaluate_and_record(db, lap)
        for neighbour in linked:
            scoring.settle(db, neighbour, actor="system")
        if learned.get("laps_moved"):        # laps changed their car model: another lap may be the best of its car now
            scoring.requeue(db, "car_model")
        # The audit log (last before the commit — it holds the chain lock)
        decision = (lap.validation or {}).get("decision") or {}
        audit.append(db, "lap.accepted", lap_id=lap.id, driver_id=driver.id, request_id=request_id, detail={
            "sha256": actual_hash, "bytes": int(_size), "format": "parquet", "status": check.status,
            "review_status": lap.review_status,
            "codes": [f.code for f in check.verdict.findings if f.severity != "info"][:20],
            "evidence": (decision.get("evidence") or {}).get("level"),
            "validators": decision.get("validators"), "records": [e.record_type for e in records],
            "client_version": str(client_version)[:32],
        })
        db.commit()
    except Exception:
        db.rollback()
        _discard_unreferenced_file(db, dest_path)
        raise
    try:
        os.chmod(dest_path, 0o440)        # The original is never written again
    except OSError:
        pass

    db.refresh(lap)
    # "WR" is the Garage16 Best event, "PR" the personal best (records.py) — the same results the Discord
    # announcement uses; a lap held for review or not official sets neither (evaluate_and_record returns [])
    return UploadResponse(status="ok", lap_id=lap.id, duplicate=False,
                          garage16_best=any(e.record_type == "WR" for e in records),
                          is_valid=bool(lap.is_valid), personal_best=any(e.record_type == "PR" for e in records),
                          **_scoring(lap))


@router.get("/facets")
def my_lap_facets(validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
                  driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    """V1.0.6 WP-3: what you have driven — [{track_name, car_model, session_type, laps}], one row per
    combination, over ALL your laps (the lap picker's track and car filters offer older laps too)."""
    return {"facets": lap_facets(db, driver.id, own=True, validity=validity)}


@router.get("/review-news")
def my_review_news(
    since: Optional[str] = Query(default=None, max_length=40, description="`until` of the last answer; without it no decisions are listed"),
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """V1.0.7, for the desktop client: how many of your laps wait for an admin's review, and what was decided since
    the last look. {"waiting", "until", "decisions": [{lap_id, decision "clear"|"invalidate", at, lap_number, track_name, lap_time,
    garage16_best, personal_best (V1.0.8: what the approval made of the lap)}]}, oldest decision first."""
    return review_news(db, driver.id, since)


@router.get("/record-news")
def others_record_news(
    since: Optional[str] = Query(default=None, max_length=40, description="`until` of the last answer; without it no records are listed"),
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("analysis", per_driver=True)),
) -> dict:
    """V1.0.9, for the desktop client's record window: the Garage16 Bests other drivers set since the last look, the newest per
    track and car. {"until", "total", "records": [{lap_id, driver_name, track_name, car_model, lap_time, previous_best, at}]},
    newest first, at most 10 named; `total` counts all of them."""
    return record_news(db, driver.id, since)


@router.get("", response_model=List[LapSummary])
def list_my_laps(
    track_name: Optional[str] = None,
    car_name: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    car_model: Optional[str] = Query(default=None, max_length=100, description="V1.0.6: the car model (or livery name), exact"),
    exact: bool = Query(default=False, description="V1.0.6: track_name is an exact track name, not a search"),
    validity: Optional[str] = Query(default=None, pattern=VALIDITY_PATTERN, description=VALIDITY_HELP),
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> List[LapSummary]:
    query = db.query(Lap).filter(Lap.driver_id == driver.id, *validity_filter(validity))
    if track_name and exact is True:
        query = query.filter(Lap.track_name == track_name)
    elif track_name:
        # A search, not an exact match — case-insensitive, and
        # venue-aware ("fuji" finds every Fuji layout). An exact raw name
        # still matches itself, so callers passing a full name are unaffected.
        mine = [t for (t,) in db.query(Lap.track_name).filter(Lap.driver_id == driver.id).distinct().all()]
        wanted = [t for t in mine if t == track_name or track_matches_query(t, track_name)]
        query = query.filter(Lap.track_name.in_(wanted)) if wanted else query.filter(Lap.id < 0)
    if car_name:
        query = query.filter(Lap.car_name == car_name)
    if isinstance(car_model, str) and car_model:
        query = query.filter(or_(Lap.car_model == car_model, Lap.car_name == car_model))
    # V1.0.6: the id as a tie-break, so that paging by offset never repeats or skips a lap of one upload batch
    laps = query.order_by(Lap.uploaded_at.desc(), Lap.id.desc()).offset(max(offset, 0)).limit(min(limit, 500)).all()
    marks = marks_for_laps(db, laps)
    return [
        LapSummary(
            id=lap.id,
            track_name=lap.track_name,
            car_name=lap.car_name,
            session_type=lap.session_type,
            lap_number=lap.lap_number,
            lap_time=lap.lap_time,
            sector_times=lap.sector_times,
            invalid_reason=lap.invalid_reason,
            ambient_temp=lap.ambient_temp,
            track_temp=lap.track_temp,
            uploaded_at=lap.uploaded_at.isoformat(),
            data_level=data_level_for_client_version(lap.client_version),
            car_model=lap.car_model,
            validation_status=(lap.validation or {}).get("status") if isinstance(lap.validation, dict) else None,
            game_version=lap.game_version,
            **marks[lap.id],
        )
        for lap in laps
    ]


@router.post("/{lap_id}/report", response_model=LapReportOut, status_code=status.HTTP_201_CREATED)
def report_lap(
    lap_id: int,
    body: LapReportRequest,
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("report", per_driver=True)),
) -> LapReportOut:
    """Any authenticated driver can flag a lap as suspicious. Purely
    advisory: it does not change is_valid by itself — an admin reviews
    reports via GET /admin/reports and acts (invalidate the lap, or mark
    the report resolved with no action) through the admin router."""
    lap = db.query(Lap).filter(Lap.id == lap_id).one_or_none()
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found.")

    report = LapReport(lap_id=lap_id, reported_by_driver_id=driver.id, reason=body.reason)
    db.add(report)
    try:
        db.flush()
        answer = LapReportOut(            # before the commit: right after it the lap and the report may be gone
            id=report.id,
            lap_id=report.lap_id,
            reported_by_driver_id=report.reported_by_driver_id,
            reason=report.reason,
            created_at=report.created_at.isoformat(),
            resolved_at=None,
            resolution=None,
        )
        db.commit()
    except IntegrityError:                # its driver deleted it at this very moment
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found.") from None
    return answer


# V1.0.4: how close two uploads must be to be the same lap recorded twice (see step 5b above)
SAME_LAP_TIME_S = 0.0005        # LMU's lap time, read from the same shared memory by both copies
SAME_LAP_MEASURED_S = 0.2       # V1.1: a time each copy measured from its own samples (server/laps/lap_check.py MEASURED)
SAME_LAP_START_S = 0.5          # the lap's start in session time (each copy polls at its own moment)
SAME_LAP_SAVED_WITHIN_S = 300   # both copies save the lap at the end of the same lap


def _scoring(lap: Lap) -> dict:
    """The upload answer's in_review / not_scored / counts for a stored lap."""
    return {"in_review": lap.review_status in OPEN_STATES, "not_scored": bool(lap.is_valid) and lap.review_status == NOT_SCORED,
            "counts": is_official(lap)}


def _same_lap_already_stored(db: Session, driver_id: int, metadata) -> "Optional[Lap]":
    lap_time = getattr(metadata, "lap_time", None)
    started_at = getattr(metadata, "started_at", None)
    recorded_at = getattr(metadata, "recorded_at", None)
    if lap_time is None or started_at is None or recorded_at is None:
        return None
    candidates = (
        db.query(Lap)
        .filter(
            Lap.driver_id == driver_id,
            Lap.track_name == metadata.track_name,
            Lap.car_name == metadata.car_name,
            Lap.lap_number == metadata.lap_number,
            Lap.recorded_at.between(int(recorded_at) - SAME_LAP_SAVED_WITHIN_S, int(recorded_at) + SAME_LAP_SAVED_WITHIN_S),
        )
        .limit(5)
        .all()
    )
    source = getattr(metadata, "lap_time_source", None) or "lmu"
    limit = SAME_LAP_MEASURED_S if source == MEASURED else SAME_LAP_TIME_S
    for lap in candidates:
        if (lap.lap_time is not None and (lap.lap_time_source or "lmu") == source and abs(lap.lap_time - float(lap_time)) <= limit
                and lap.started_at is not None and abs(lap.started_at - float(started_at)) <= SAME_LAP_START_S):
            return lap
    return None

