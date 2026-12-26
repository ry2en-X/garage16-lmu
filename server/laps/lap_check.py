"""
server/laps/lap_check.py — everything the server decides about an uploaded lap, in one
place: plausibility
(server/laps/validation.py), track limits (server/laps/track_limits.py), the stored per-lap figures
(server/analysis/lap_insights.py) and the car's model identity (server/catalog/car_identity.py).

The upload endpoint calls `check_lap()` once; scripts/ops/revalidate_laps.py calls the same
function for laps already stored, so a lap is always judged by exactly one set of
rules, whether it arrives today or is re-checked later.

Check inputs
-----------------------
The verdict depends on more than the telemetry file: the client's yes/no and its reasons,
its game summary, the tail samples after the line, the late window, LMU's step/point
ratios. They are stored per lap (laps.check_inputs, `inputs_from_metadata`), so a stored
lap can be judged again with the current rules without a new upload. For laps stored
before 0.9.3.1, `legacy_inputs` recovers what is still there (alembic 0014 does the same).

Comparison with other laps (V1.0.9)
-----------------------------------
The upload is also compared with the laps stored before it (server/laps/lap_compare.py); the figures this
needs are stored with the lap (lap_stats["trace"], server/laps/lap_trace.py). Only an upload and
scripts/ops/revalidate_laps.py do that. Recomputing the figures after an update (server/ops/figures_refresh.py)
fills the comparison figures in and touches no verdict.

Neighbours
---------------------
LMU may report a track-limits offence of the end of a lap only after the finish line.
When a lap's file shows such a report in its first seconds, the lap BEFORE it gets a
"late_track_limits" finding (review) — `link_neighbours`. These linked findings live in
laps.validation["linked"] and survive re-judging.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from server.analysis import lap_insights, lock_history
from server.catalog import car_identity
from server.catalog.catalog import canonical_class
from server.core.config import settings
from server.core.models import Lap
from server.laps import lap_compare, lap_decision, lap_trace, track_limits
from server.laps.official import official_filter
from server.laps.validation import (
    PLAUSIBILITY_REASON_PREFIXES,
    ValidationResult,
    validate_and_read,
)

logger = logging.getLogger("garage16.lap_check")

# The "usual" driven distance of a layout: median over this many recent valid laps,
# and only once at least REFERENCE_MIN_LAPS exist.
REFERENCE_LAPS = 25
REFERENCE_MIN_LAPS = 3
CLASS_MIN_LAPS = 3          # counting laps of a car before another class of it is looked at (V1.1.2)

INPUTS_VERSION = 1
MEASURED = "measured"         # laps.lap_time_source: LMU gave no lap time, the client measured it
CLIENT_INVALID_TEXT = "client flagged this lap as invalid (pit lane / track limits / etc.)"

# A neighbour lap: the previous lap's start + its time must meet this lap's start within
# this many seconds (same session clock), and both must have been recorded within an hour.
LINK_TOLERANCE_SECONDS = 2.0
LINK_MAX_RECORDED_GAP_SECONDS = 3600


def promoted_codes() -> frozenset:
    return track_limits.parse_promote(getattr(settings, "track_limits_invalidating", ""))


@dataclass
class LapCheck:
    validation: ValidationResult
    verdict: track_limits.Verdict
    stats: dict
    inputs: dict = field(default_factory=dict)
    lock_spots: Optional[list] = None          # only with `spots=True`

    @property
    def is_valid(self) -> bool:
        return self.validation.is_valid and self.verdict.status != track_limits.STATUS_INVALID

    @property
    def review_status(self) -> Optional[str]:
        # "held" — a REVIEW lap is stored but not official until an admin clears it
        # (server/laps/official.py). "pending" (counts provisionally) remains only on laps judged before.
        if self.is_valid and self.verdict.status == track_limits.STATUS_REVIEW:
            return "held"
        return None

    @property
    def status(self) -> str:
        """VALID / INVALID / REVIEW of the whole check (server/laps/lap_decision.py)."""
        if not self.is_valid:
            return track_limits.STATUS_INVALID
        return self.verdict.status

    def invalid_reason(self) -> Optional[list]:
        if self.is_valid:
            return None
        reasons = list(self.validation.reasons)
        for finding in self.verdict.invalidating:
            if finding.code == "client_invalid":
                reasons.append(CLIENT_INVALID_TEXT)
            else:
                reasons.append(track_limits.reason_text(finding.code, finding.at))
        return reasons or None


def is_automatic_reason(text) -> bool:
    """Was this laps.invalid_reason entry written by the automatic check (and not by an
    admin, a report or a moderation decision)? Only such laps may be re-judged valid."""
    if not isinstance(text, str):
        return False
    if text == CLIENT_INVALID_TEXT or text.startswith("track limits:"):
        return True
    # The plausibility check's own reasons (server/laps/validation.py) — e.g. the lap whose file
    # ended with the next lap's first metres, which the current check reads correctly
    return text.startswith(PLAUSIBILITY_REASON_PREFIXES)


def reference_distance(db: Session, track_name: str, exclude_lap_id: Optional[int] = None,
                       driver_id: Optional[int] = None) -> Optional[float]:
    """Median driven distance of the most recent valid laps on this layout. V1.1.2: at most PER_DRIVER laps of each
    driver, and one driver alone says what is normal only for himself (`driver_id`), not for the others."""
    query = db.query(Lap.lap_stats, Lap.driver_id).filter(Lap.track_name == track_name, official_filter(), Lap.lap_stats.is_not(None))
    if exclude_lap_id is not None:
        query = query.filter(Lap.id != exclude_lap_id)
    values: List[float] = []
    count: Dict[int, int] = {}
    for stats, of_driver in query.order_by(Lap.id.desc()).limit(REFERENCE_LAPS * 10):
        value = stats.get("driven_m") if isinstance(stats, dict) else None
        if not isinstance(value, (int, float)) or value <= 0 or count.get(of_driver, 0) >= lap_compare.PER_DRIVER:
            continue
        count[of_driver] = count.get(of_driver, 0) + 1
        values.append(float(value))
        if len(values) >= REFERENCE_LAPS:
            break
    if driver_id is not None and len(count) == 1 and driver_id not in count:
        return None
    return statistics.median(values) if len(values) >= REFERENCE_MIN_LAPS else None


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------

def _dump(value):
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True, by_alias=True)
    return value


def sectors_ok(sector_times) -> Optional[bool]:
    """Plausible sector times as the client reports them ([S1, S2, S3]; a client that found
    LMU's sectors implausible sends [S1, 0, 0])."""
    if not isinstance(sector_times, (list, tuple)) or len(sector_times) < 2:
        return None
    if sector_times[0] is None or sector_times[1] is None:   # stored as missing (V1.0.5)
        return False
    try:
        return float(sector_times[0]) > 0 and float(sector_times[1]) > 0
    except (TypeError, ValueError):
        return None


def inputs_from_metadata(metadata, client_valid: bool) -> dict:
    report = _dump(getattr(metadata, "lap_report", None)) or {}
    reasons = report.get("reasons") if isinstance(report, dict) and "reasons" in report else None
    return {
        "version": INPUTS_VERSION,
        "client_valid": bool(client_valid),
        "client_reasons": list(reasons) if reasons is not None else None,
        "client_state": _dump(getattr(metadata, "game_lap_state", None)) or None,
        "late": report.get("late") if isinstance(report, dict) else None,
        "tail_samples": getattr(metadata, "tail_samples", None),
        "steps_per_point": getattr(metadata, "track_limits_steps_per_point", None),
        "steps_per_penalty": getattr(metadata, "track_limits_steps_per_penalty", None),
        "sectors_ok": sectors_ok(getattr(metadata, "sector_times", None)),
        # The client corrected LMU's lap time in the late window / could not confirm it
        # V1.1: decides the verdict (below), whatever else the client claims
        **({"lap_time_source": MEASURED} if getattr(metadata, "lap_time_source", None) == MEASURED else {}),
        **{key: report[key] for key in ("lap_time_corrected", "lap_time_unconfirmed")
           if isinstance(report, dict) and report.get(key)},
    }


def repeated_time(inputs: dict) -> Optional[float]:
    """V1.1: the lap time when LMU still showed an earlier lap's after the whole late window, else None. The client says
    lap_time_unconfirmed for two reasons (client/telemetry/parser.py): the time does not fit the recording — then
    lap_time_mismatch holds the lap — or it fits but never changed, which only this tells. Clients before 1.1 report it, too."""
    said, late = inputs.get("lap_time_unconfirmed"), inputs.get("late")
    if not isinstance(said, dict) or not isinstance(late, dict) or not late.get("complete"):
        return None
    lmu, measured = float(said.get("lmu") or 0.0), float(said.get("measured") or 0.0)
    if lmu <= 0 or abs(float(late.get("last_lap_time") or 0.0) - lmu) >= 1e-3:
        return None
    # as the client compares (parser.py LAP_TIME_MATCH_…); measured <= 0: it could not measure the lap
    return lmu if measured <= 0 or abs(lmu - measured) <= max(0.5, 0.02 * measured) + 1e-3 else None


def legacy_inputs(lap: Lap) -> dict:
    """What can be recovered for a lap stored before 0.9.3.1 (KEEP IN SYNC with alembic
    0014 inputs_for — enforced by a test)."""
    state = None
    verdict = lap.validation if isinstance(lap.validation, dict) else None
    if verdict:
        for finding in verdict.get("findings") or []:
            if isinstance(finding, dict) and finding.get("code") == "client_invalid":
                detail = finding.get("detail")
                if isinstance(detail, dict) and detail and "state" not in detail and "reasons" not in detail:
                    state = detail
    stats = lap.lap_stats if isinstance(lap.lap_stats, dict) else {}
    session = stats.get("session") if isinstance(stats.get("session"), dict) else {}
    return {
        "version": INPUTS_VERSION,
        "client_valid": bool(lap.client_claimed_valid) if lap.client_claimed_valid is not None else True,
        "client_reasons": None,
        "client_state": state,
        "late": None,
        "tail_samples": None,
        "steps_per_point": session.get("track_limits_steps_per_point"),
        "steps_per_penalty": session.get("track_limits_steps_per_penalty"),
        "sectors_ok": sectors_ok(lap.sector_times),
        "recovered": True,
    }


def inputs_for_lap(lap: Lap) -> dict:
    inputs = lap.check_inputs if isinstance(lap.check_inputs, dict) and lap.check_inputs else legacy_inputs(lap)
    return {**inputs, "lap_time_source": MEASURED} if lap.lap_time_source == MEASURED else inputs


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------

def check_lap(db: Session, path: Path, metadata, *, client_valid: bool, exclude_lap_id: Optional[int] = None,
              inputs: Optional[dict] = None, promote: Optional[frozenset] = None,
              client_version: Optional[str] = None, reused_by_others: int = 0,
              reference: Optional[float] = None, driver_id: Optional[int] = None, car_model: Optional[str] = None,
              compare: bool = True, spots: bool = False) -> LapCheck:
    """`metadata`: LapMetadata (or anything with the same attributes). `inputs`: stored
    check inputs (re-judging); built from `metadata` when not given. V0.9.9: `client_version`
    decides which signals the file must contain; `reused_by_others`: how many OTHER drivers
    already uploaded exactly this file. `db` may be None (the reference dataset,
    scripts/ops/trackcheck_eval.py): the layout's usual distance is then `reference`.
    V1.0.9: `driver_id` and `car_model` (the model identity) are for the comparison with stored laps
    (server/laps/lap_compare.py). `compare=False` leaves it out: a recomputation of the figures needs no
    verdict. `spots` (V1.2): the lock-up spots, too, from the same one reading of the file. `exclude_lap_id`: a stored lap is judged again, against the laps stored before it."""
    if inputs is None:
        inputs = inputs_from_metadata(metadata, client_valid)
    if promote is None:
        promote = promoted_codes()
    extra = tuple(dict.fromkeys([*track_limits.COLUMNS, *lap_insights.COLUMNS, *lap_trace.COLUMNS,
                                *(lock_history.spot_columns() if spots else ())]))
    try:
        validation, columns = validate_and_read(path, metadata, extra)
    except Exception as exc:  # noqa: BLE001 — a crash in a check must never become a 500
        logger.warning("Lap check crashed for %s: %s", Path(path).name, exc)
        validation, columns = ValidationResult(is_valid=False, reasons=[f"validation error: {exc}"]), {}

    tail = int(inputs.get("tail_samples") or 0)
    # The next lap's first samples at the end of the file (LMU reset the distance
    # before the client switched laps) are tail too — for the track limits and the figures
    tail = max(tail, int(getattr(validation, "reset_tail", 0) or 0))
    client_ok = bool(inputs.get("client_valid", client_valid))
    try:
        if db is not None:
            reference = reference_distance(db, metadata.track_name, exclude_lap_id, driver_id) if columns else None
        verdict = track_limits.assess(
            columns, tail_samples=tail, client_valid=client_ok, client_state=inputs.get("client_state"),
            reference_distance=reference, client_reasons=inputs.get("client_reasons"), late=inputs.get("late"),
            steps_per_point=inputs.get("steps_per_point"), steps_per_penalty=inputs.get("steps_per_penalty"),
            sectors_ok=inputs.get("sectors_ok"), promote=promote,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Track-limits check crashed for %s: %s", Path(path).name, exc)
        # A crash is never a pass — REVIEW (or the client's own rejection)
        findings = [track_limits.Finding("check_failed", track_limits.severity_of("check_failed"), "decision",
                                         detail={"error": type(exc).__name__})]
        if not client_ok:
            findings.append(track_limits.Finding("client_invalid", track_limits.INVALID, "client"))
        verdict = track_limits._verdict(findings, ["client"])
    if inputs.get("lap_time_source") == MEASURED and not any(f.code == "no_lap_time" for f in verdict.findings):
        # A time LMU did not give never counts, also when a changed client leaves the reason out or claims "valid"
        verdict.add([track_limits.Finding("no_lap_time", track_limits.INVALID, "client")])
    repeated = repeated_time(inputs) if inputs.get("lap_time_source") != MEASURED else None
    if repeated is not None:
        verdict.add([track_limits.Finding("lap_time_repeated", track_limits.severity_of("lap_time_repeated"), "client",
                                          detail={"lap_time": round(repeated, 3)})])
    trace, compared, missing_s = None, [], 0.0
    sector_times = getattr(metadata, "sector_times", None)
    tolerance_s = settings.lap_time_tolerance_s
    try:
        trace = lap_trace.compute(columns, tail=tail, sector_times=sector_times) if columns else None
        if trace is not None and db is not None and compare:
            compared, missing_s = _compare(db, trace, metadata, driver_id, car_model, exclude_lap_id, tolerance_s)
            if reused_by_others:           # the same bytes: said once
                compared = [c for c in compared if c[0] != "telemetry_near_copy"]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Comparing %s with the stored laps crashed: %s", Path(path).name, exc)
        verdict.add([track_limits.Finding("check_failed", track_limits.severity_of("check_failed"), "decision",
                                          detail={"error": type(exc).__name__, "step": "compare"})])
    if db is not None and compare and class_unknown_for_car(db, car_model, getattr(metadata, "car_class", None), exclude_lap_id):
        compared = [*compared, ("class_mismatch", {"class": str(metadata.car_class)[:100]})]
    try:
        lap_decision.assess(
            columns, verdict, client_version=client_version, tail_samples=tail, plausible=validation.is_valid,
            plausibility_reasons=validation.reasons, reused_by_others=reused_by_others,
            inputs_version=inputs.get("version"), known_inputs_version=INPUTS_VERSION,
            lap_time=getattr(metadata, "lap_time", None), sector_times=sector_times,
            time_tolerance_s=tolerance_s, missing_s=missing_s, compared=compared,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Lap decision crashed for %s: %s", Path(path).name, exc)
        verdict.add([track_limits.Finding("check_failed", track_limits.severity_of("check_failed"), "decision",
                                          detail={"error": type(exc).__name__, "step": "decision"})])
    if verdict.decision is not None:
        # what else the verdict depended on, so a later re-check can be compared exactly
        verdict.decision["reference_distance_m"] = round(reference, 1) if reference else None
        verdict.decision["promoted"] = sorted(promote)
    try:
        stats = lap_insights.compute(columns, lap_time=metadata.lap_time, tail_samples=tail,
                                      sector_times=getattr(metadata, "sector_times", None)) if columns else {}
    except Exception as exc:  # noqa: BLE001 — figures are a convenience, never a reason to fail
        logger.warning("Lap figures failed for %s: %s", Path(path).name, exc)
        stats = {}
    if stats and trace is not None:
        stats["trace"] = trace.stored
    session = {key: getattr(metadata, key, None) for key in (
        "track_grip_level", "fixed_setup", "track_limits_steps_per_point", "track_limits_steps_per_penalty")}
    session = {k: v for k, v in session.items() if v is not None}
    if not session.get("track_limits_steps_per_point") and inputs.get("steps_per_point"):
        session["track_limits_steps_per_point"] = inputs["steps_per_point"]
    if not session.get("track_limits_steps_per_penalty") and inputs.get("steps_per_penalty"):
        session["track_limits_steps_per_penalty"] = inputs["steps_per_penalty"]
    if session:
        stats["session"] = session
    return LapCheck(validation=validation, verdict=verdict, stats=stats, inputs=inputs,
                    lock_spots=lock_history.spots_of_columns(columns, Path(path).name) if spots and columns else None)


def class_unknown_for_car(db: Session, car_model: Optional[str], car_class: Optional[str], exclude_lap_id: Optional[int]) -> bool:
    """V1.1.2: the class is what the client says, and the class leaderboard believes it. True when this car already has
    counting laps, but none in this class. One lap an admin cleared makes the class known (a car may race in two)."""
    name = canonical_class(car_class)
    if not car_model or not name:
        return False
    query = db.query(Lap.id).filter(Lap.car_model == car_model, Lap.car_class.is_not(None), official_filter())
    if exclude_lap_id is not None:
        query = query.filter(Lap.id != exclude_lap_id)
    return (query.filter(Lap.car_class == name).first() is None
            and len(query.limit(CLASS_MIN_LAPS).all()) >= CLASS_MIN_LAPS)


def _compare(db: Session, trace: "lap_trace.LapTrace", metadata, driver_id, car_model, exclude_lap_id, tolerance_s) -> tuple:
    """(findings of the comparison with stored laps, seconds missing up to where this layout's laps end)."""
    refs = lap_compare.load(db, metadata.track_name, car_model, before_lap_id=exclude_lap_id)
    limit = lap_decision.time_limit(float(metadata.lap_time), tolerance_s or lap_decision.LAP_TIME_TOLERANCE_S)
    found = lap_compare.compare(
        trace, refs, driver_id=driver_id, sector_times=getattr(metadata, "sector_times", None),
        sector_tolerance_s=lap_compare.SECTOR_TOLERANCE_FACTOR * limit,
        tank=lap_compare.tank_of(getattr(metadata, "lap_context", None)))
    return found, lap_compare.missing_seconds(trace.stored, refs, driver_id)


# ---------------------------------------------------------------------------
# stored verdict: own findings + findings linked from a neighbour lap
# ---------------------------------------------------------------------------

def stored_validation(verdict: track_limits.Verdict, previous: Optional[dict] = None) -> dict:
    """The verdict as stored in laps.validation, keeping what does not come from this lap's
    own check: findings linked from a neighbour and an admin's review decision."""
    out = verdict.as_dict()
    previous = previous if isinstance(previous, dict) else {}
    for key in ("linked", "review", "restored", "fair_play"):   # Fair_play (server/laps/fair_play.py)
        if previous.get(key):
            out[key] = previous[key]
    if out.get("linked"):
        out["status"] = combined_status(out)
    return out


def combined_status(validation: dict) -> str:
    severities = [f.get("severity") for f in validation.get("findings") or [] if isinstance(f, dict)]
    severities += [f.get("severity") for f in validation.get("linked") or [] if isinstance(f, dict)]
    return track_limits.status_of(s for s in severities if s)


def _early_reports(validation: Optional[dict]) -> List[dict]:
    """A lap's step rises in its first seconds that (may) belong to the lap before it."""
    out = []
    for f in (validation or {}).get("findings") or []:
        if not isinstance(f, dict) or f.get("source") != "track_limits_steps":
            continue
        detail = f.get("detail") or {}
        if f.get("code") == "track_limits_points_previous_lap" or (
                f.get("code") == "track_limits_points" and detail.get("attribution") == track_limits.ATTR_AMBIGUOUS):
            out.append(f)
    return out


def _has_client_late(validation: Optional[dict]) -> bool:
    return any(isinstance(f, dict) and f.get("code") == "late_track_limits" and f.get("source") == "late_window"
               for f in (validation or {}).get("findings") or [])


def _neighbour(db: Session, lap: Lap, offset: int) -> Optional[Lap]:
    candidates = (
        db.query(Lap)
        .filter(Lap.driver_id == lap.driver_id, Lap.track_name == lap.track_name,
                Lap.lap_number == lap.lap_number + offset, Lap.id != lap.id)
        .limit(20).all()
    )
    best, best_gap = None, None
    for other in candidates:
        if (other.car_model_raw or other.car_name) != (lap.car_model_raw or lap.car_name):
            continue
        before, after = (other, lap) if offset < 0 else (lap, other)
        gap = abs((before.started_at or 0.0) + (before.lap_time or 0.0) - (after.started_at or 0.0))
        if gap > LINK_TOLERANCE_SECONDS:
            continue
        if lap.recorded_at and other.recorded_at and abs(lap.recorded_at - other.recorded_at) > LINK_MAX_RECORDED_GAP_SECONDS:
            continue
        if best_gap is None or gap < best_gap:
            best, best_gap = other, gap
    return best


def _link(target: Lap, source: Lap, reports: List[dict], hold: bool = False) -> bool:
    """Adds the late_track_limits findings `source`'s early reports imply to `target` (the
    lap before it). Idempotent; never if the client already observed the late window.
    V0.9.9 `hold`: `target` is the lap being uploaded right now — it is held (not official). A lap
    that was already stored keeps counting provisionally ("pending"): a record it may hold is never
    taken away silently by a later upload; the admin decides in the review queue."""
    validation = dict(target.validation or {})
    if not validation or _has_client_late(validation):
        return False
    linked = [f for f in validation.get("linked") or [] if isinstance(f, dict)]
    if any((f.get("detail") or {}).get("next_lap_id") == source.id for f in linked):
        return False
    for report in reports:
        detail = report.get("detail") or {}
        attribution = track_limits.ATTR_THIS if report.get("code") == "track_limits_points_previous_lap" else track_limits.ATTR_AMBIGUOUS
        new = {"added": detail.get("added"), "seconds_after_line": report.get("t"), "attribution": attribution,
               "from": "next_lap", "next_lap_id": source.id}
        if detail.get("points") is not None:
            new["points"] = detail["points"]
        linked.append(track_limits.Finding(
            "late_track_limits", track_limits.severity_of("late_track_limits"), "next_lap", detail=new).as_dict())
    validation["linked"] = linked
    validation["status"] = combined_status(validation)
    target.validation = validation
    if target.is_valid and validation["status"] == track_limits.STATUS_REVIEW and not target.review_status:
        target.review_status = "held" if hold else "pending"
    return True


def link_neighbours(db: Session, lap: Lap, new_lap: bool = False, linked: Optional[List[Lap]] = None) -> int:
    """Attributes track-limits reports LMU sent after the finish line (see the module
    docstring). Call after the lap row is flushed; runs in the caller's transaction.
    Returns how many laps got a linked finding; `linked` collects those that were stored before."""
    changed = 0
    try:
        reports = _early_reports(lap.validation)
        if reports:
            previous = _neighbour(db, lap, -1)
            if previous is not None and _link(previous, lap, reports):
                db.add(previous)
                changed += 1
                if linked is not None:
                    linked.append(previous)
        following = _neighbour(db, lap, +1)
        if following is not None:
            reports = _early_reports(following.validation)
            if reports and _link(lap, following, reports, hold=new_lap):
                db.add(lap)
                changed += 1
    except Exception as exc:  # noqa: BLE001 — attribution is a refinement, never a reason to fail an upload
        logger.warning("Linking lap %s to its neighbours failed: %s", getattr(lap, "id", "?"), exc)
    return changed


# ---------------------------------------------------------------------------
# car identity
# ---------------------------------------------------------------------------

def identity_fields(db: Session, metadata) -> dict:
    """The lap's car identity columns (server/catalog/car_identity.py), before the lap is added."""
    raw = getattr(metadata, "car_model", None)
    vehicle_model = getattr(metadata, "vehicle_model", None)
    identity = car_identity.resolve(vehicle_model, raw, lambda key: car_identity.lookup_alias(db, key))
    return {
        "car_model": identity.key,
        "car_model_raw": raw,
        "car_vehicle_model": car_identity.clean_text(vehicle_model),
        "car_identity_source": identity.source,
    }


def learn_from_upload(db: Session, metadata) -> dict:
    """Learns what the upload reports about the cars of the session (after the lap row was
    flushed). Runs inside the caller's transaction. Returns the alias-learning counts."""
    raw = getattr(metadata, "car_model", None)
    vehicle_model = getattr(metadata, "vehicle_model", None)
    grid = getattr(metadata, "grid_vehicles", None) or []
    grid = [g.model_dump(by_alias=True) if hasattr(g, "model_dump") else g for g in grid]
    pairs = car_identity.observations(raw, vehicle_model, grid)
    return car_identity.learn_aliases(db, pairs) if pairs else {}
