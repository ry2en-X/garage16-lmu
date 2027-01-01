"""team_lifecycle.py — team deletion and ownership-transfer logic shared
between routers/teams.py's own DELETE /teams/{id} and account deletion
(routers/accounts.py, routers/admin.py — see V0.7.2's account-deletion
ownership guard). One implementation, not two copies that could drift.
"""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy.orm import Session

from server.core.models import DiscordChannel, RecordEvent, Team, TeamInvitation, TeamMembership, TeamRace, TeamRacePart


def delete_team_cascade(db: Session, team: Team) -> None:
    """FK-safe team deletion: null out RecordEvent.team_id (records stay,
    same principle as admin lap invalidation — history isn't destroyed
    just because the team is gone), delete DiscordChannel rows pointing
    at this team (previously missed here — harmless on SQLite, which
    doesn't enforce the FK, but a real IntegrityError on PostgreSQL, the
    actual production database), delete TeamMembership rows, then the
    Team row itself. Does not commit — caller owns the transaction.
    """
    db.query(RecordEvent).filter(RecordEvent.team_id == team.id).update({RecordEvent.team_id: None})
    db.query(DiscordChannel).filter(DiscordChannel.team_id == team.id).delete(synchronize_session=False)
    db.query(TeamMembership).filter(TeamMembership.team_id == team.id).delete(synchronize_session=False)
    # V1.1.2: every invitation, also accepted and revoked ones. PostgreSQL refused to delete the team before
    db.query(TeamInvitation).filter(TeamInvitation.team_id == team.id).delete(synchronize_session=False)
    delete_races(db, [race_id for (race_id,) in db.query(TeamRace.id).filter(TeamRace.team_id == team.id)])   # V1.2.1.1
    db.delete(team)


def delete_races(db: Session, race_ids: list) -> None:
    """Team races with their parts. The laps stay as they are. Does not commit."""
    if race_ids:
        db.query(TeamRacePart).filter(TeamRacePart.race_id.in_(race_ids)).delete(synchronize_session=False)
        db.query(TeamRace).filter(TeamRace.id.in_(race_ids)).delete(synchronize_session=False)


def hand_over_races(db: Session, driver_id: int, team_id: Optional[int] = None) -> None:
    """The races this driver made (in this team) go to the driver who has been in the race longest after him; a race without
    anybody else is deleted. His own part must be gone already. Does not commit."""
    races = db.query(TeamRace).filter(TeamRace.owner_id == driver_id)
    if team_id is not None:
        races = races.filter(TeamRace.team_id == team_id)
    alone = []
    for race in races.all():
        heir = (db.query(TeamRacePart.driver_id).filter(TeamRacePart.race_id == race.id, TeamRacePart.driver_id != driver_id,
                                                        TeamRacePart.confirmed.is_(True)).order_by(TeamRacePart.id).first())
        if heir is None:
            alone.append(race.id)
        else:
            race.owner_id = heir[0]
    db.flush()
    delete_races(db, alone)


def leave_races(db: Session, driver_id: int, team_id: int) -> None:
    """Somebody is no longer in the team: his part of its races goes with him. Does not commit."""
    races = [race_id for (race_id,) in db.query(TeamRace.id).filter(TeamRace.team_id == team_id)]
    if races:
        db.query(TeamRacePart).filter(TeamRacePart.driver_id == driver_id, TeamRacePart.race_id.in_(races)).delete(synchronize_session=False)
        hand_over_races(db, driver_id, team_id)


def transfer_ownership_to_next_member(db: Session, team: Team, *, excluding_driver_id: int) -> TeamMembership:
    """Promotes the earliest-joined remaining member to owner. Same
    heuristic as migration 0006's original backfill (lowest membership id
    = joined first, since team creation didn't record anything more
    precise before that migration). Caller must already know at least one
    other member exists — this raises LookupError if not, rather than
    silently doing nothing."""
    next_membership = (
        db.query(TeamMembership)
        .filter(TeamMembership.team_id == team.id, TeamMembership.driver_id != excluding_driver_id)
        .order_by(TeamMembership.id.asc())
        .first()
    )
    if next_membership is None:
        raise LookupError(f"Team {team.id} has no other member to transfer ownership to.")
    next_membership.role = "owner"
    db.add(next_membership)
    return next_membership


class TeamOwnershipConflict(Exception):
    """Raised by delete_driver_cascade when the driver being deleted owns
    at least one team that still has other members — deleting the account
    outright would leave that team without an owner. Carries the teams
    so the caller can report exactly which ones need resolving."""

    def __init__(self, teams: List[Team]):
        self.teams = teams
        super().__init__(
            "Driver owns team(s) with other members: " + ", ".join(t.name for t in teams)
        )


def resolve_owned_teams_before_driver_deletion(
    db: Session, driver_id: int, *, force: bool
) -> None:
    """Must be called, and succeed, before the rest of a driver-deletion
    cascade touches anything. Two cases per owned team:

      - Solo-owned (driver is the only member): deleted outright as part
        of removing the driver — there's no one to hand it to and no one
        left to miss it.
      - Owned with other members: BLOCKED by default (raises
        TeamOwnershipConflict, before any row is touched) — the spec is
        explicit that the preferred resolution is the owner explicitly
        transferring ownership or deleting the team themselves first, not
        an automatic silent transfer. force=True (admin-only escalation,
        e.g. removing a banned cheater who won't do that themselves)
        instead auto-transfers to the next-earliest-joined member.

    Deliberately computes ALL conflicts before mutating anything: if
    force=False and any conflict exists, nothing is written — the caller
    can raise straight to a 409 with a clean, still-fully-intact DB.
    """
    owned_memberships = (
        db.query(TeamMembership)
        .filter(TeamMembership.driver_id == driver_id, TeamMembership.role == "owner")
        .all()
    )
    if not owned_memberships:
        return

    with_others: List[Team] = []
    solo: List[Team] = []
    for membership in owned_memberships:
        team = db.get(Team, membership.team_id)
        if team is None:
            continue  # already gone somehow — nothing to resolve
        other_count = (
            db.query(TeamMembership)
            .filter(TeamMembership.team_id == team.id, TeamMembership.driver_id != driver_id)
            .count()
        )
        (with_others if other_count > 0 else solo).append(team)

    if with_others and not force:
        raise TeamOwnershipConflict(with_others)

    for team in with_others:  # only reached when force=True
        transfer_ownership_to_next_member(db, team, excluding_driver_id=driver_id)
    for team in solo:
        delete_team_cascade(db, team)
