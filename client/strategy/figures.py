"""figures.py — which figure counts, and where it comes from.

    lap time, fuel     typed in > this session > an earlier race here > an earlier practice here > the website
    virtual energy     the same without the website: per lap it differs too much from one race to the next
    pit lane           typed in > this race > an earlier one > the website (stops of all drivers) > a standard value
    standing           8 s + litres / 2.2, the 8 s learned from the car's own stops
    tyres              typed in > 3 s per tyre, added to the refuelling
    saving             typed in > calc.SAVING_COST"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from statistics import median
from typing import Dict, Optional, Sequence, Tuple

from client.i18n import N_
from client.strategy import calc
from client.strategy.store import Kept, Rules
from client.strategy.tracker import SessionTracker

OWN, SESSION, LAST_RACE, LAST_PRACTICE, WEBSITE, STANDARD, MISSING = "own", "session", "last_race", "last_practice", "website", "standard", "missing"
SOURCES = {OWN: N_("typed in"), SESSION: N_("this session"), LAST_RACE: N_("your last race here"), LAST_PRACTICE: N_("your last practice here"),
           WEBSITE: N_("average on the website"), STANDARD: N_("standard value"), MISSING: N_("missing")}
MIN_LAPS = 2                    # so many laps of this session beat every older figure
BASE_LIMITS = (3.0, 20.0)       # a stop with repairs says nothing about refuelling
MIN_LITRES = 5.0


@dataclass(frozen=True)
class Website:
    """GET /strategy/averages."""
    lap_time: Optional[float] = None
    fuel: Optional[float] = None
    tank: Optional[float] = None
    lane: Optional[float] = None
    lane_stops: int = 0
    has_energy: bool = False                # laps of this car use virtual energy
    rule_sets: Tuple[dict, ...] = ()


@dataclass(frozen=True)
class Figures:
    use: calc.Use = field(default_factory=lambda: calc.Use(0.0))
    stop: calc.Stop = field(default_factory=calc.Stop)
    tank: Optional[float] = None
    tyres: calc.Tyres = field(default_factory=calc.Tyres)
    race: calc.Race = field(default_factory=calc.Race)
    price: Optional[float] = None           # seconds per lap that 1 % less costs
    sources: Dict[str, str] = field(default_factory=dict)          # store.OWN's names -> SOURCES
    energy_missing: bool = False            # the car has virtual energy, but nobody knows how much a lap needs: no plan by fuel alone


def refuel_base(stops: Sequence[Tuple[float, float]], standard: float = calc.Stop.base, rate: float = calc.Stop.rate) -> float:
    """The fixed part of a stop, from the car's own stops. A tyre change or a repair makes a stop longer, never shorter: the lower half counts."""
    bases = sorted(seconds - litres / rate for litres, seconds in stops if litres >= MIN_LITRES)
    bases = [base for base in bases if BASE_LIMITS[0] <= base <= BASE_LIMITS[1]]
    return median(bases[: (len(bases) + 1) // 2]) if bases else standard


def race_of(rules: Rules) -> calc.Race:
    return calc.Race(None if rules.laps else rules.minutes, rules.laps, rules.min_stops, rules.max_stint_minutes, rules.tyre_change, rules.tyre_sets,
                     rules.refuelling, rules.reserve)


def choose(rules: Rules, kept: Kept, tracker: Optional[SessionTracker] = None, tank: Optional[float] = None, website: Website = Website(),
           key: str = "", for_race: bool = True) -> Figures:
    """`tank`: what LMU says now. `key`: store.combination() of track and car, typed-in figures count only there.
    `for_race`: a plan for a race made during practice takes the energy of the last race here, when there is one."""
    own = rules.own if rules.own_for == key else {}
    found: Dict[str, Tuple[Optional[float], str]] = {}
    live = tracker.use() if tracker is not None and len(tracker.laps) >= MIN_LAPS else None
    in_race = tracker is not None and tracker.race

    def first(name: str, *candidates) -> Optional[float]:
        value, source = next(((value, source) for value, source in ((own.get(name), OWN), *candidates) if value), (None, MISSING))
        found[name] = (value, source)
        return value

    def lap_figure(name: str, website_value: Optional[float]) -> Optional[float]:
        session = (getattr(live, name) if live else None, SESSION)
        race = (getattr(kept.race, name) if kept.race else None, LAST_RACE)
        practice = (getattr(kept.practice, name) if kept.practice else None, LAST_PRACTICE)
        order = (race, session, practice) if for_race and not in_race and name == "energy" else (session, race, practice)
        return first(name, *order, (website_value, WEBSITE))

    use = calc.Use(lap_figure("lap_time", website.lap_time) or 0.0, lap_figure("energy", None), lap_figure("fuel", website.fuel))
    lanes = [stop.lane for stop in tracker.stops if stop.lane is not None] if tracker is not None else []
    stops = list(kept.stops) + ([(stop.litres, stop.standing) for stop in tracker.stops] if tracker is not None else [])
    stop = calc.Stop(
        lane=first("lane", (median(lanes) if lanes else None, SESSION), (kept.lane, LAST_RACE), (website.lane, WEBSITE), (calc.Stop.lane, STANDARD)),
        base=refuel_base(stops), tyre=first("tyre", (calc.Stop.tyre, STANDARD)), count=rules.tyres_changed, least=rules.least_stop or 0.0)
    tyres = calc.Tyres(own.get("loss", 0.0), rules.tyre_life)
    found["loss"] = (tyres.loss, OWN if "loss" in own else STANDARD)
    price = own.get("price", use.lap_time * calc.SAVING_COST if use.lap_time else None)
    found["price"] = (price, OWN if "price" in own else STANDARD)
    size = first("tank", (tank, SESSION), (kept.tank, LAST_RACE if kept.race else LAST_PRACTICE), (website.tank, WEBSITE))
    state = tracker.state if tracker is not None else None
    has_energy = website.has_energy or any(use is not None and use.energy for use in (kept.race, kept.practice)) or \
        (state is not None and 0 < state.virtual_energy <= 1.5)
    return Figures(use, stop, size, tyres, race_of(rules), price, {name: source for name, (_, source) in found.items()}, has_energy and not use.energy)


def plans(figures: Figures) -> calc.Result:
    if figures.energy_missing and figures.use.lap_time:
        return calc.Result(problem="energy")
    return calc.plans(figures.race, figures.use, figures.stop, figures.tank, figures.tyres, figures.price)


def energy_from_practice(figures: Figures, tracker: Optional[SessionTracker]) -> bool:
    """The energy per lap was not measured in a race: there it may be a good deal more."""
    source = figures.sources.get("energy")
    return bool(figures.use.energy) and (source == LAST_PRACTICE or (source == SESSION and not (tracker is not None and tracker.race)))


def advice(figures: Figures, tracker: SessionTracker) -> Optional[calc.Advice]:
    """What is left of the race that is being driven."""
    now = tracker.now(figures.use.lap_time) if tracker.race and not figures.energy_missing else None
    return calc.advise(figures.race, figures.use, now, figures.stop, figures.tank, figures.tyres, figures.price) if now is not None else None


def without_own(rules: Rules) -> Rules:
    return replace(rules, own={}, own_for="")
