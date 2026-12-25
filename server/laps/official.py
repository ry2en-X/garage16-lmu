"""
official.py — which laps count for leaderboards and records.

One rule, used by every query that ranks laps or decides a record:

    official = is_valid AND review_status NOT IN ("held", "quarantined", "not_scored")

  held         the lap check said REVIEW (server/laps/lap_decision.py): stored and analysable, but not
               official until an admin clears it — then its record events are evaluated
               (routers/admin.py review_lap).
  quarantined  its file failed the integrity check (server/laps/integrity.py).
  not_scored   V1.1: it left the track and would be no best anyway (server/laps/scoring.py): no admin has to look.

Unchanged on purpose: "pending" (laps flagged before V0.9.9) keeps counting provisionally, exactly
as before — existing leaderboards and records do not change on the day of the update. An admin can
hold such a lap explicitly (scripts/ops/revalidate_laps.py --apply --hold).
"""

from __future__ import annotations

from sqlalchemy import case, func, or_

from server.core.models import Lap

HELD = "held"
QUARANTINED = "quarantined"
NOT_SCORED = "not_scored"
NOT_OFFICIAL = (HELD, QUARANTINED, NOT_SCORED)


def lap_figures(lap=Lap) -> tuple:
    """(valid, in_review, not_scored) as SQL sums — the figures of the driver profile and of the driven laps
    (V1.1). The rest of a driver's laps is "invalid", so the four always add up to the uploaded ones.
    "In review" is held or pending; such a lap is in neither of the other two, even a "pending" one that still
    counts on the leaderboards. A quarantined lap is "invalid"."""
    in_review = func.coalesce(lap.review_status, "").in_((HELD, "pending"))
    return (
        func.coalesce(func.sum(case((in_review, 0), (official_filter(lap), 1), else_=0)), 0),
        func.coalesce(func.sum(case((in_review, 1), else_=0)), 0),
        func.coalesce(func.sum(case((lap.is_valid.is_(True) & (lap.review_status == NOT_SCORED), 1), else_=0)), 0),
    )


def official_filter(lap=Lap):
    """SQL condition for `official` (NULL review_status counts). `lap`: an alias of Lap, when a query needs two."""
    return lap.is_valid.is_(True) & or_(lap.review_status.is_(None), lap.review_status.not_in(NOT_OFFICIAL))


def is_official(lap) -> bool:
    return bool(lap.is_valid) and lap.review_status not in NOT_OFFICIAL


def lap_counts(lap: dict) -> bool:
    """The same for a lap already read into a dict ("counts"; a dict without it says only whether it is valid)."""
    return bool(lap.get("counts", lap.get("is_valid")))


# V1.1: the filter all / only valid / only invalid of every list a driver picks his own laps from (`validity=`)
VALIDITY_PATTERN = "^(all|valid|invalid)$"
VALIDITY_HELP = "V1.1: all (default), valid or invalid laps"


def validity_filter(validity, lap=Lap) -> list:
    """The SQL conditions for `validity`: none for "all", for None and for an omitted query parameter."""
    return [lap.is_valid.is_(validity == "valid")] if validity in ("valid", "invalid") else []


def matches_validity(lap: dict, validity) -> bool:
    return validity not in ("valid", "invalid") or bool(lap.get("is_valid")) is (validity == "valid")


def visible_filter():
    """Laps other drivers may see and analyse: valid and not quarantined (a held lap is visible —
    it is a normal lap waiting for a decision, a not_scored one a normal lap that does not count — a quarantined one only to its owner and admins)."""
    return Lap.is_valid.is_(True) & or_(Lap.review_status.is_(None), Lap.review_status != QUARANTINED)


def is_visible(lap) -> bool:
    return bool(lap.is_valid) and lap.review_status != QUARANTINED
