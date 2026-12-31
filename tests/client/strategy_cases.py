"""strategy_cases.py — random races for client/strategy/calc.py and strategy_reference.py, the same ones for the same seed.

The amounts are whole units of the reference: also what a prescribed minimum and the tyres take is a whole number of units to fill
in, otherwise the reference could not try the best filling. Everything else is as wild as it gets: tyre sets that are nearly not enough,
tyres that hardly last, more stops prescribed than are needed, a minimum longer than a full tank takes."""

from __future__ import annotations

import math
import random
from typing import Optional

from client.strategy import calc
from client.strategy.solver import Solver, Work
from tests.client.strategy_reference import Case


def _common(rng: random.Random) -> dict:
    unit = rng.choice((2, 2, 3))
    per_unit = rng.choice((0.4, 1.0, 2.0, 3.3))
    return {"lap_time": rng.choice((60.0, 90.0, 120.5)), "unit": unit, "tank": rng.randint(3 * unit, 6 * unit), "reserve": rng.randint(0, unit), "per_unit": per_unit,
            "lane": rng.choice((15.0, 25.0, 40.0)), "tyres": per_unit * rng.randint(1, 12), "least": rng.choice((0, 0, 1, 1, 1)) * per_unit * rng.randint(1, 30),
            "loss": rng.choice((0.0, 0.0, 0.0, 0.1, 0.6, 2.5)), "must_change": rng.random() < 0.2, "min_stops": rng.choice((0, 0, 0, 1, 2)),
            "longest": rng.choice((None, None, None, rng.randint(2, 6)))}


def whole(rng: random.Random, most_laps: int = 10) -> Case:
    """A race from the grid."""
    fields = _common(rng)
    fields.update(life=rng.choice((None, None, rng.randint(3, 9))), sets=rng.choice((None, None, 2, 3)))
    if rng.random() < 0.5:
        fields["laps"] = rng.randint(2, most_laps)
    else:
        fields["seconds"] = round(rng.uniform(2, most_laps - 1) * fields["lap_time"], 1)
    return Case(**fields)


def running(rng: random.Random, most_laps: int = 9) -> Case:
    """What is left of a race: a lap that is partly driven, some fuel, used tyres."""
    fields = _common(rng)
    unit, tank, longest = fields["unit"], fields["tank"], fields["longest"]
    driven, used, age, life = rng.randint(0, unit - 1), rng.choice((1, 1, 2, 3)), rng.randint(0, 5), rng.choice((None, None, rng.randint(3, 9)))
    sets = rng.choice((None, None, used, used + 1, used + 2))
    last = sets == used                                  # these tyres have to last
    fields.update(driven=driven, used=used, age=age, sets=sets, life=None if last else life, set_left=None if life is None or last else max(life - age, 1),
                  fuel=rng.randint(unit - driven, tank - driven), first=None if longest is None else rng.randint(1, longest))
    if fields["must_change"] and used < 2:               # as advise() counts it
        fields["min_stops"] = max(fields["min_stops"], 1)
    if rng.random() < 0.5:
        fields["laps"] = rng.randint(1, most_laps)
    else:
        fields["seconds"] = round(rng.uniform(0.1, most_laps - 1) * fields["lap_time"], 1)
    return Case(**fields)


def large(rng: random.Random) -> tuple:
    """What a driver could type in, up to 24 hours, crooked numbers: too much for the reference, for run time and for what has to hold always.
    (Race, Use, Stop, tank, Tyres)."""
    with_energy = rng.random() < 0.7
    use = calc.Use(rng.uniform(60, 220), rng.uniform(1.8, 9) if with_energy else None, rng.uniform(1.5, 6) if not with_energy or rng.random() < 0.7 else None)
    timed = rng.random() < 0.85
    race = calc.Race(minutes=rng.choice((20, 45, 60, 120, 240, 360, 480, 720, 1440)) if timed else None, laps=None if timed else rng.randint(5, 800),
                     min_stops=rng.choice((0, 0, 0, 1, 3)), max_stint_minutes=rng.choice((None, None, None, 65, 120)), tyre_change=rng.random() < 0.1,
                     tyre_sets=rng.choice((None, None, rng.randint(2, 14))), reserve=rng.choice((0, 0.3, 0.3, 1)))
    stop = calc.Stop(rng.choice((15, 25, 40)), rng.choice((1.5, 3, rng.uniform(0, 5))), 4, rng.choice((0, 0, 54, rng.uniform(1, 120))),
                     rng.choice((2.4, 2.4, rng.uniform(1, 4))) if with_energy else calc.ENERGY_PER_S, None if with_energy else rng.choice((2.0, 2.5, 3.1)))
    tyres = calc.Tyres(rng.choice((0, 0, 0, round(rng.uniform(0.01, 0.5), 2))), rng.choice((None, None, rng.randint(12, 120))))
    return race, use, stop, rng.uniform(60, 110) if use.fuel else None, tyres


def as_input(case: Case) -> tuple:
    """(Race, Use, Stop, tank, Tyres) for calc.plans()."""
    use = calc.Use(case.lap_time, 100 * case.unit / case.tank)
    race = calc.Race(minutes=None if case.laps else case.seconds / 60, laps=case.laps, min_stops=case.min_stops, tyre_change=case.must_change, tyre_sets=case.sets,
                     max_stint_minutes=None if case.longest is None else case.longest * case.lap_time / 60 + 1e-6, reserve=case.reserve / case.unit)
    return race, use, calc.Stop(case.lane, case.tyres / 4, 4, case.least, 100 / case.tank / case.per_unit), None, calc.Tyres(case.loss, case.life)


def as_question(case: Case) -> tuple:
    """The same for calc.advise(), with calc.Now."""
    race, use, stop, tank, tyres = as_input(case)
    to_line = 1 - case.driven / case.unit
    stint = 0.0 if case.longest is None else (case.longest - (case.first - 1 + 0.01 + to_line)) * case.lap_time
    now = calc.Now(case.driven / case.unit, 100 * case.fuel / case.tank, None, None if case.laps else case.seconds, case.laps, 0, stint, case.age,
                   None if case.set_left is None else case.set_left - 1 + to_line, case.used - 1)
    return calc.replace(race, minutes=None if case.laps else 1.0), use, now, stop, tank, tyres


def as_solver(case: Case, laps: int, stops: int, work: Optional[Work] = None) -> Solver:
    """One number of laps and stops, straight to the solver."""
    longest = min(value for value in (math.floor((case.tank - case.reserve) / case.unit), case.longest, case.life, laps) if value is not None)
    return Solver(laps, stops, longest, longest, case.tank / case.unit, min(laps * case.unit + case.spare, case.tank) / case.unit, case.per_unit * case.unit,
                  case.reserve / case.unit, case.spare / case.unit, case.lane, case.tyres, case.least, case.loss, case.life, None, 0,
                  None if case.sets is None else case.sets - 1, case.must_change, work)
