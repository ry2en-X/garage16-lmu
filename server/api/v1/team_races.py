"""
server/api/v1/team_races.py — V1.2.1.1: a race with driver changes as one race, and one's own stints recorded apart as one.

  GET    /team-races                      the races of your teams and your own
  POST   /team-races                      make one from the session of one of your laps
  GET    /team-races/{id}                 the whole race, built like one session of the Stint Analyzer
  POST   /team-races/{id}/parts           give one of YOUR sessions into it
  POST   /team-races/{id}/parts/{part}/confirm   the owner: yes, that was our car
  DELETE /team-races/{id}/parts/{part}    take a session out: its driver or the owner
  DELETE /team-races/{id}                 the owner, or owner / admin of the team

What may become part of a race, and why two cars can never get mixed up: server/analysis/team_races.py. Who gives a session
into a team race shows all its laps (also those that do not count) to the team; the page says so before.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts.auth import get_current_driver
from server.accounts.team_lifecycle import delete_races
from server.analysis import team_races as rules
from server.analysis.session_cut import car_of, read_session
from server.analysis.stints import analyse_session
from server.api.v1.notes_goals import _clean
from server.api.v1.stints import _FULL, _lap_dict, _rule_sets_payload
from server.catalog.catalog import canonical_class
from server.core.database import get_db
from server.core.models import Driver, Lap, Team, TeamMembership, TeamRace, TeamRacePart
from server.core.rate_limit import rate_limit
from server.laps.lap_marks import marks_for_ids

router = APIRouter(prefix="/team-races", tags=["team-races"])

MAX_RACES = 100                # per owner
MAX_LAPS = 3000                # of one race
_COLUMNS = _FULL + (Lap.driver_id, Lap.started_at, Lap.car_class)
_limit = rate_limit("analysis", per_driver=True)

REFUSALS = {
    "other_server": "This session was driven on another game server.",
    "other_car": "LMU says this was another car of the same race.",
    "other_race": "This session was not driven in this race: its clock started at another time.",
    "simultaneous": "Somebody else was driving the car of this race at the same moment. This was another car.",
    "recorded_twice": "These laps are in the race already, recorded by somebody else in the same car.",
    "other_combination": "Track, car or kind of session are not those of this race.",
    "already_in": "This session is part of the race already.",
    "no_laps": "This session has no laps that fit.",
}


class RaceIn(BaseModel):
    lap_id: int = Field(ge=1)
    team_id: Optional[int] = Field(default=None, ge=1)
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        value = _clean(value, True)
        if not value:
            raise ValueError("a name is needed")
        return value


class PartIn(BaseModel):
    lap_id: int = Field(ge=1)


def _refuse(code: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, {"code": code, "message": REFUSALS[code]})


def _role(db: Session, team_id: Optional[int], driver_id: int) -> Optional[str]:
    return db.execute(select(TeamMembership.role).where(TeamMembership.team_id == team_id,
                                                        TeamMembership.driver_id == driver_id)).scalar() if team_id else None


def _race(db: Session, race_id: int, viewer: Driver, *, write: bool = False) -> TeamRace:
    """The race, or 404 for everybody it is not for. write: the row is locked, so two changes come one after the other."""
    query = db.query(TeamRace).filter(TeamRace.id == race_id)
    race = (query.with_for_update().populate_existing() if write else query).one_or_none()
    if race is None or not (_role(db, race.team_id, viewer.id) if race.team_id else race.owner_id == viewer.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Race not found.")
    return race


def _own_lap(db: Session, lap_id: int, viewer: Driver):
    lap = db.execute(select(*_COLUMNS).where(Lap.id == lap_id, Lap.driver_id == viewer.id)).first()
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Lap {lap_id} not found.")
    return lap


def _car_model(lap) -> str:
    return lap.car_model or lap.car_name


def _session(db: Session, driver_id: int, lap_id: int) -> list:
    """All laps of the recorded session this lap belongs to, in the order driven."""
    return read_session(db, _COLUMNS, driver_id, lap_id)


def _laps_of(db: Session, race: TeamRace, part: TeamRacePart) -> list:
    """What a part stands for now. Said by LMU to be this car: everything the driver drove in this race. Otherwise the
    session that was running at `anchor_at`, and nothing else."""
    mine = (Lap.driver_id == part.driver_id, Lap.track_name == race.track_name, car_of(Lap.car_model, Lap.car_name) == race.car_model)
    if race.team_id is not None and part.proven:
        return list(db.execute(select(*_COLUMNS).where(
            *mine, Lap.session_type == race.session_type, Lap.recorded_at >= race.zero_at - rules.ZERO_TOLERANCE_S,
            Lap.recorded_at <= race.zero_at + rules.LONGEST_RACE_S).order_by(Lap.recorded_at, Lap.id).limit(MAX_LAPS)).all())
    near = db.execute(select(Lap.id, Lap.recorded_at).where(*mine).order_by(
        func.abs(Lap.recorded_at - part.anchor_at), Lap.id).limit(1)).first()
    if near is None or abs(near.recorded_at - part.anchor_at) > rules.ZERO_TOLERANCE_S:
        return []                       # the laps around it were deleted
    return [lap for lap in _session(db, part.driver_id, near.id) if lap.track_name == race.track_name and _car_model(lap) == race.car_model]


def _car(race: TeamRace) -> rules.Car:
    return rules.Car(race.zero_at, race.race_server, race.slot, race.car_name)


def _gather(db: Session, race: TeamRace, parts: List[TeamRacePart]) -> Tuple[Dict[int, tuple], Dict[int, dict]]:
    """({lap id: (lap, part id)}, {part id: why how many of its laps were left out}). Who came first stays; every lap is
    checked again. Without a team only one's own laps are in it: nothing to mix up, a lap just counts once."""
    taken: Dict[int, tuple] = {}
    left: Dict[int, dict] = {}
    for part in parts:
        laps = _laps_of(db, race, part)
        if race.team_id is not None:
            laps, left[part.id] = rules.sort_out([lap for lap in laps if lap.session_type == race.session_type], _car(race),
                                                 [lap for lap, _ in taken.values()], proven=part.proven)
            if part.proven:             # his other races are no laps missing here
                left[part.id] = {why: n for why, n in left[part.id].items() if why not in ("other_race", "other_server")}
        for lap in laps:
            taken.setdefault(lap.id, (lap, part.id))
    return taken, left


def _parts(db: Session, race: TeamRace, confirmed: Optional[bool] = None) -> List[TeamRacePart]:
    query = db.query(TeamRacePart).filter(TeamRacePart.race_id == race.id)
    if confirmed is not None:
        query = query.filter(TeamRacePart.confirmed.is_(confirmed))
    return query.order_by(TeamRacePart.id).all()


def _names(db: Session, ids) -> Dict[int, str]:
    return dict(db.execute(select(Driver.id, Driver.display_name).where(Driver.id.in_(set(ids)))).all())


def _head(race: TeamRace, viewer: Driver, role: Optional[str], names: Dict[int, str], team: Optional[Team]) -> dict:
    return {"id": race.id, "name": race.name, "track_name": race.track_name, "car_model": race.car_model, "session_type": race.session_type,
            "started": int(race.zero_at), "team": {"id": team.id, "name": team.name} if team is not None else None,
            "owner": {"id": race.owner_id, "name": names.get(race.owner_id)}, "own": race.owner_id == viewer.id,
            "may_delete": race.owner_id == viewer.id or role in ("owner", "admin")}


@router.get("")
def list_races(
    lap_id: Optional[int] = Query(default=None, ge=1, description="Only races the session of this lap of yours could be part of"),
    viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db), _rl: None = Depends(_limit),
) -> dict:
    teams = {t.id: (t, role) for t, role in db.execute(select(Team, TeamMembership.role).join(
        TeamMembership, TeamMembership.team_id == Team.id).where(TeamMembership.driver_id == viewer.id)).all()}
    query = db.query(TeamRace).filter(TeamRace.team_id.in_(teams) | (TeamRace.team_id.is_(None) & (TeamRace.owner_id == viewer.id)))
    if lap_id is not None:
        lap = _own_lap(db, lap_id, viewer)
        query = query.filter(TeamRace.track_name == lap.track_name, TeamRace.car_model == _car_model(lap))
        near = TeamRace.zero_at.between(rules.zero_at(lap) - rules.ZERO_TOLERANCE_S, rules.zero_at(lap) + rules.ZERO_TOLERANCE_S)
        query = query.filter(TeamRace.team_id.is_(None) | (near & (TeamRace.session_type == lap.session_type)))
    races = query.order_by(TeamRace.zero_at.desc(), TeamRace.id.desc()).limit(MAX_RACES).all()
    parts: Dict[int, list] = {}
    for race_id, driver_id, confirmed in db.execute(select(TeamRacePart.race_id, TeamRacePart.driver_id, TeamRacePart.confirmed)
                                                    .where(TeamRacePart.race_id.in_([r.id for r in races])).order_by(TeamRacePart.id)):
        parts.setdefault(race_id, []).append((driver_id, confirmed))
    names = _names(db, [r.owner_id for r in races] + [d for found in parts.values() for d, _ in found])
    out = []
    for race in races:
        team, role = teams.get(race.team_id, (None, None))
        found = parts.get(race.id, [])
        out.append({**_head(race, viewer, role, names, team), "drivers": [names.get(d) for d in dict.fromkeys(d for d, ok in found if ok)],
                    "waiting": sum(1 for _, ok in found if not ok)})
    return {"races": out, "teams": [{"id": t.id, "name": t.name} for t, _ in sorted(teams.values(), key=lambda x: x[0].name.lower())]}


@router.post("", status_code=status.HTTP_201_CREATED)
def make_race(body: RaceIn, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    lap = _own_lap(db, body.lap_id, viewer)
    if body.team_id is not None:
        if _role(db, body.team_id, viewer.id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found.")
        if not rules.is_race(lap.session_type):
            raise HTTPException(status.HTTP_409_CONFLICT, {"code": "no_race", "message": "A team race is made from a race session."})
    if db.query(TeamRace.id).filter(TeamRace.owner_id == viewer.id).count() >= MAX_RACES:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "too_many", "message": f"At most {MAX_RACES} races. Delete one you no longer need."})
    car = rules.car_of_lap(lap)
    race = TeamRace(owner_id=viewer.id, team_id=body.team_id, name=body.name, track_name=lap.track_name, car_model=_car_model(lap), car_name=lap.car_name,
                    session_type=lap.session_type, race_server=car.server, slot=car.slot, zero_at=car.zero_at)
    db.add(race)
    db.flush()
    db.add(TeamRacePart(race_id=race.id, driver_id=viewer.id, anchor_at=int(lap.recorded_at), proven=car.server is not None, confirmed=True))
    db.commit()
    return {"id": race.id}


@router.post("/{race_id}/parts", status_code=status.HTTP_201_CREATED)
def add_part(race_id: int, body: PartIn, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
             _rl: None = Depends(_limit)) -> dict:
    """Your own session, nobody else's. {"status": "in" | "waiting"}: waiting means the owner has to confirm it. 409 with a
    code of REFUSALS when it cannot have been this car."""
    race = _race(db, race_id, viewer, write=True)
    lap = _own_lap(db, body.lap_id, viewer)
    parts = _parts(db, race)
    if len(parts) >= rules.MAX_PARTS:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "too_many", "message": "This race has too many parts."})
    if lap.track_name != race.track_name or _car_model(lap) != race.car_model or (race.team_id and lap.session_type != race.session_type):
        raise _refuse("other_combination")
    taken, _ = _gather(db, race, [p for p in parts if p.confirmed])
    if lap.id in taken or any(lap.id in {x.id for x in _laps_of(db, race, p)} for p in parts if not p.confirmed and p.driver_id == viewer.id):
        raise _refuse("already_in")
    proven = False
    if race.team_id is not None:
        picked = rules.verdict(lap, _car(race))           # the lap he chose says which car he means
        if picked in rules.REFUSED:
            raise _refuse(picked)
        problem, proven = rules.check(_session(db, viewer.id, lap.id), _car(race), [x for x, _ in taken.values()])
        if problem is not None:
            raise _refuse(problem)
    confirmed = proven or race.owner_id == viewer.id
    part = TeamRacePart(race_id=race.id, driver_id=viewer.id, anchor_at=int(lap.recorded_at), proven=proven, confirmed=confirmed)
    db.add(part)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _refuse("already_in")
    return {"part_id": part.id, "status": "in" if confirmed else "waiting", "proven": proven}


def _part(db: Session, race: TeamRace, part_id: int) -> TeamRacePart:
    part = db.query(TeamRacePart).filter(TeamRacePart.id == part_id, TeamRacePart.race_id == race.id).one_or_none()
    if part is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found.")
    return part


@router.post("/{race_id}/parts/{part_id}/confirm")
def confirm_part(race_id: int, part_id: int, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    """The owner says it was the car of this race. What cannot be stays refused: somebody else may be in by now."""
    race = _race(db, race_id, viewer, write=True)
    part = _part(db, race, part_id)
    if race.owner_id != viewer.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the driver who made the race can confirm a session.")
    if not part.confirmed:
        taken, _ = _gather(db, race, _parts(db, race, True))
        problem, _ = rules.check([x for x in _laps_of(db, race, part) if x.session_type == race.session_type], _car(race), [x for x, _ in taken.values()])
        if problem is not None:
            raise _refuse(problem)
        part.confirmed = True
        db.commit()
    return {"status": "in"}


@router.delete("/{race_id}/parts/{part_id}")
def remove_part(race_id: int, part_id: int, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    race = _race(db, race_id, viewer, write=True)
    part = _part(db, race, part_id)
    if viewer.id not in (part.driver_id, race.owner_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the driver of the session or the driver who made the race can take it out.")
    db.delete(part)
    db.commit()
    return {"status": "ok"}


@router.delete("/{race_id}")
def delete_race(race_id: int, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> dict:
    """Only the combination goes, every lap stays."""
    race = _race(db, race_id, viewer, write=True)
    if race.owner_id != viewer.id and _role(db, race.team_id, viewer.id) not in ("owner", "admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the driver who made the race, or the team's owner or an admin, can delete it.")
    delete_races(db, [race.id])
    db.commit()
    return {"status": "ok"}


@router.get("/{race_id}")
def read_race(race_id: int, viewer: Driver = Depends(get_current_driver), db: Session = Depends(get_db), _rl: None = Depends(_limit)) -> dict:
    """Like GET /stints/session, over all drivers, plus: race, parts, drivers (figures per driver), driver_changes."""
    race = _race(db, race_id, viewer)
    parts = _parts(db, race)
    taken, left = _gather(db, race, [p for p in parts if p.confirmed])
    team = race.team_id is not None
    # In a team race the clock of the session orders the laps (a PC clock may be off), one's own stints go by time
    order = sorted(taken.values(), key=(lambda x: (x[0].started_at, x[0].recorded_at, x[0].id)) if team else (lambda x: (x[0].recorded_at, x[0].id)))[:MAX_LAPS]
    dicts, number, previous = [], 0, None
    for lap, part_id in order:                 # every time another recording goes on, a new part begins
        number += previous != (lap.driver_id, part_id)
        previous = (lap.driver_id, part_id)
        dicts.append({**_lap_dict(lap), "driver_id": lap.driver_id, "part": number})
        if lap.driver_id != viewer.id:
            dicts[-1]["invalid_reason"] = None
    result = analyse_session(dicts, session_type=race.session_type)
    laps = {lap.id: lap for lap, _ in order}
    marks = marks_for_ids(db, [i for i, lap in laps.items() if lap.driver_id == viewer.id])
    for row in result["laps"]:
        row.update(marks.get(row["id"], {}))
    names = _names(db, [race.owner_id, *(p.driver_id for p in parts)])
    counted: Dict[int, int] = {}
    for _, part_id in order:
        counted[part_id] = counted.get(part_id, 0) + 1
    first = order[0][0] if order else None
    result.update({
        "race": _head(race, viewer, _role(db, race.team_id, viewer.id), names, db.get(Team, race.team_id) if team else None),
        "parts": [{"id": p.id, "driver": {"id": p.driver_id, "name": names.get(p.driver_id)}, "own": p.driver_id == viewer.id,
                   "status": "in" if p.confirmed else "waiting", "proven": bool(p.proven), "laps": counted.get(p.id, 0),
                   "left_out": left.get(p.id) or {}, "may_remove": viewer.id in (p.driver_id, race.owner_id),
                   "may_confirm": not p.confirmed and race.owner_id == viewer.id} for p in parts],
        "drivers": rules.driver_figures(result, names) if order else [],
        "driver_changes": rules.driver_changes(result["laps"], laps),
        "driver": {"id": None, "name": race.name, "own": False}, "partial": False,
        "track_name": race.track_name, "car_model": race.car_model, "car_class": canonical_class(first.car_class) if first else None,
        "session_type": race.session_type, "started": first.recorded_at if first else None, "ended": order[-1][0].recorded_at if order else None,
        "rule_sets": _rule_sets_payload(db, race.track_name),
    })
    return result
