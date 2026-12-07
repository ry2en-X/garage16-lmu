"""Team invitations (V0.7.2 §9.2) — split off server/api/v1/teams.py in V1.0.4, unchanged.

A team owner/admin invites a SPECIFIC existing driver (POST /teams/{id}/invitations); the driver sees
it under /invitations/mine and accepts or declines it. Opposite direction to Team.invite_code (a code
anyone who has it can redeem). Invitations expire after TEAM_INVITATION_LIFETIME.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.accounts.team_schemas import TeamInvitationCreateRequest, TeamInvitationOut
from server.core.database import get_db
from server.core.models import Driver, TeamInvitation, TeamMembership
from server.core.rate_limit import rate_limit
from server.api.v1.teams import (
    TEAM_INVITATION_LIFETIME,
    _get_membership,
    _get_team_or_404,
    _require_role,
)

router = APIRouter(prefix="/teams", tags=["teams"])
invitations_router = APIRouter(prefix="/invitations", tags=["teams"])


# --- Team invitations ---------------------------------------

def _expire_if_due(db: Session, invitation: TeamInvitation, now: datetime) -> None:
    """Lazy expiry — no background job. Called wherever a pending
    invitation is read; persists the transition so subsequent reads (and
    anyone else's) see the correct status too, not just this response."""
    if invitation.status == "pending" and invitation.expires_at < now:
        invitation.status = "expired"
        db.add(invitation)


def _invitation_out(invitation: TeamInvitation) -> TeamInvitationOut:
    return TeamInvitationOut(
        id=invitation.id, team_id=invitation.team_id, team_name=invitation.team.name,
        invited_driver_id=invitation.invited_driver_id,
        invited_display_name=invitation.invited_driver.display_name,
        created_by_driver_id=invitation.created_by_driver_id,
        created_by_display_name=invitation.created_by.display_name,
        status=invitation.status,
        created_at=invitation.created_at.isoformat() if invitation.created_at else None,
        expires_at=invitation.expires_at.isoformat(),
        accepted_at=invitation.accepted_at.isoformat() if invitation.accepted_at else None,
        declined_at=invitation.declined_at.isoformat() if invitation.declined_at else None,
        revoked_at=invitation.revoked_at.isoformat() if invitation.revoked_at else None,
    )


@router.post("/{team_id}/invitations", response_model=TeamInvitationOut)
def create_invitation(
    team_id: int, body: TeamInvitationCreateRequest,
    driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("team_invite", per_driver=True)),
) -> TeamInvitationOut:
    _get_team_or_404(db, team_id)          # 404 for a team that does not exist
    membership = _get_membership(db, team_id, driver.id)
    _require_role(membership, "owner", "admin")

    invited = db.query(Driver).filter(Driver.id == body.invited_driver_id).one_or_none()
    if invited is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No driver with that id.")

    already_member = db.query(TeamMembership).filter(
        TeamMembership.team_id == team_id, TeamMembership.driver_id == invited.id
    ).one_or_none()
    if already_member is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{invited.display_name} is already on this team.")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    existing_pending = db.query(TeamInvitation).filter(
        TeamInvitation.team_id == team_id,
        TeamInvitation.invited_driver_id == invited.id,
        TeamInvitation.status == "pending",
    ).one_or_none()
    if existing_pending is not None:
        _expire_if_due(db, existing_pending, now)
        if existing_pending.status == "pending":
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"{invited.display_name} already has a pending invitation to this team."
            )

    invitation = TeamInvitation(
        team_id=team_id, invited_driver_id=invited.id, created_by_driver_id=driver.id,
        status="pending", expires_at=now + TEAM_INVITATION_LIFETIME,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)


@router.get("/{team_id}/invitations", response_model=List[TeamInvitationOut])
def list_invitations(
    team_id: int, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
) -> List[TeamInvitationOut]:
    """Every invitation this team has ever sent, most recent first —
    owner/admin only (the invited driver's own name is visible to
    everyone on the team already via the member list once accepted; this
    view additionally shows who's pending/declined/revoked, which is
    exactly the "who have we already asked" question a manager needs
    answered before inviting more people)."""
    _get_team_or_404(db, team_id)
    membership = _get_membership(db, team_id, driver.id)
    _require_role(membership, "owner", "admin")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = db.query(TeamInvitation).filter(TeamInvitation.team_id == team_id).order_by(
        TeamInvitation.created_at.desc()
    ).all()
    for row in rows:
        _expire_if_due(db, row, now)
    db.commit()
    return [_invitation_out(r) for r in rows]


@router.post("/{team_id}/invitations/{invitation_id}/revoke", response_model=TeamInvitationOut)
def revoke_invitation(
    team_id: int, invitation_id: int,
    driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
) -> TeamInvitationOut:
    _get_team_or_404(db, team_id)
    membership = _get_membership(db, team_id, driver.id)
    _require_role(membership, "owner", "admin")

    invitation = db.query(TeamInvitation).filter(
        TeamInvitation.id == invitation_id, TeamInvitation.team_id == team_id
    ).one_or_none()
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    _expire_if_due(db, invitation, now)
    if invitation.status != "pending":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invitation is {invitation.status}, not pending.")

    invitation.status = "revoked"
    invitation.revoked_at = now
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)


@router.post("/{team_id}/invitations/{invitation_id}/resend", response_model=TeamInvitationOut)
def resend_invitation(
    team_id: int, invitation_id: int,
    driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("team_invite", per_driver=True)),
) -> TeamInvitationOut:
    """Only valid for a pending or already-expired invitation — a nudge,
    extending the deadline (and reviving an expired one back to pending).
    Deliberately NOT usable on a declined or revoked invitation: reviving
    a decision the driver (or the team) already explicitly made would be
    surprising. Send a brand-new invitation instead for that case — a
    fresh, deliberate ask rather than a silently resurrected old one."""
    _get_team_or_404(db, team_id)
    membership = _get_membership(db, team_id, driver.id)
    _require_role(membership, "owner", "admin")

    invitation = db.query(TeamInvitation).filter(
        TeamInvitation.id == invitation_id, TeamInvitation.team_id == team_id
    ).one_or_none()
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    _expire_if_due(db, invitation, now)
    if invitation.status not in ("pending", "expired"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Invitation is {invitation.status} — send a new invitation instead of resending this one.",
        )

    invitation.status = "pending"
    invitation.expires_at = now + TEAM_INVITATION_LIFETIME
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)


@invitations_router.get("/mine", response_model=List[TeamInvitationOut])
def my_invitations(
    driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
) -> List[TeamInvitationOut]:
    """Every invitation addressed to the caller, across all teams, most
    recent first — including past accepted/declined/expired/revoked ones
    (a short history is more useful than "pending only" and costs nothing
    extra to include)."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = db.query(TeamInvitation).filter(TeamInvitation.invited_driver_id == driver.id).order_by(
        TeamInvitation.created_at.desc()
    ).all()
    for row in rows:
        _expire_if_due(db, row, now)
    db.commit()
    return [_invitation_out(r) for r in rows]


@invitations_router.post("/{invitation_id}/accept", response_model=TeamInvitationOut)
def accept_invitation(
    invitation_id: int, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
) -> TeamInvitationOut:
    invitation = db.query(TeamInvitation).filter(TeamInvitation.id == invitation_id).one_or_none()
    if invitation is None or invitation.invited_driver_id != driver.id:
        # Same 404 whether it doesn't exist or belongs to someone else —
        # distinguishing would leak which invitation ids exist for other
        # drivers.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    _expire_if_due(db, invitation, now)
    if invitation.status != "pending":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invitation is {invitation.status}, not pending.")

    existing_membership = db.query(TeamMembership).filter(
        TeamMembership.team_id == invitation.team_id, TeamMembership.driver_id == driver.id
    ).one_or_none()
    if existing_membership is None:
        db.add(TeamMembership(team_id=invitation.team_id, driver_id=driver.id, role="member"))

    invitation.status = "accepted"
    invitation.accepted_at = now
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)


@invitations_router.post("/{invitation_id}/decline", response_model=TeamInvitationOut)
def decline_invitation(
    invitation_id: int, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
) -> TeamInvitationOut:
    invitation = db.query(TeamInvitation).filter(TeamInvitation.id == invitation_id).one_or_none()
    if invitation is None or invitation.invited_driver_id != driver.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    _expire_if_due(db, invitation, now)
    if invitation.status != "pending":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invitation is {invitation.status}, not pending.")

    invitation.status = "declined"
    invitation.declined_at = now
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)
