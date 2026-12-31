"""V1.2.1.1: no plan is faster than the one the calculator names, or it says how much faster one could be. Compared with
strategy_reference.py, which tries everything and shares no code; many more races: python -m tests.client.strategy_evidence."""
from __future__ import annotations

import ast
import inspect
import itertools
import math
import random
from dataclasses import replace

import pytest

from client import config, i18n
from client.strategy import calc, figures, store, texts
from client.strategy.calc import Now, Race, Stop, Tyres, Use
from client.strategy.solver import Solver, Unsolved, Work
from tests.client import strategy_cases as cases, strategy_evidence as evidence, strategy_reference as reference
from tests.client.strategy_reference import Case

INDY, RULES = Use(77.5, 2.17, 1.74), Stop(least=54.0)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")
    i18n.use_language("en")
    calc._plans.cache_clear()
    return tmp_path


def best(result):
    return next(plan for plan in result.plans if plan.best)


# ---------------------------------------------------------------------- against the reference

def test_the_reference_shares_no_code_with_the_calculator():
    tree = ast.parse(inspect.getsource(reference))
    imported = {name.name for node in ast.walk(tree) if isinstance(node, ast.Import) for name in node.names} | \
               {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"__future__", "itertools", "math", "dataclasses", "typing"}


@pytest.mark.parametrize("check, seed, number", [
    (evidence.reference_itself, 101, 400), (evidence.one_number_of_stops, 102, 3000), (evidence.equally_fast, 103, 1200), (evidence.whole_races, 104, 300),
    (evidence.running_races, 105, 300), (evidence.out_of_work, 106, 200)], ids=lambda value: getattr(value, "__name__", None))
def test_nothing_is_faster(check, seed, number):
    tally = check(seed, number)
    assert not tally.wrong, tally.wrong[0]
    assert tally.counts["the same"] == number and tally.absolute < 1e-6


# every kind of race once by name, so that none is left to chance
NAMED = {
    "no stop": Case(90.0, 2, 24, 0, 1.0, laps=10),
    "one stop": Case(90.0, 2, 12, 0, 1.0, laps=10),
    "over time": Case(90.0, 2, 10, 1, 1.0, seconds=900.0),
    "the clock runs out on the line": Case(90.0, 2, 12, 0, 1.0, seconds=9 * 90.0 + 25 + 14.0),
    "a minimum that is always reached": Case(90.0, 2, 10, 0, 2.0, laps=12, least=4.0),
    "a minimum that is never reached": Case(90.0, 2, 10, 0, 0.4, laps=12, least=60.0),
    "a minimum in between": Case(90.0, 2, 10, 0, 1.0, laps=12, tyres=6.0, least=8.0),
    "a minimum as long as a full tank": Case(90.0, 2, 10, 0, 1.0, laps=12, least=10.0),
    "tyres that get slow": Case(90.0, 2, 14, 0, 0.4, laps=12, tyres=4.0, loss=2.5),
    "tyres that last": Case(90.0, 2, 14, 0, 0.4, laps=12, tyres=4.0, loss=0.0),
    "worn after four laps": Case(90.0, 2, 14, 0, 0.4, laps=12, tyres=4.0, life=4),
    "just enough sets": Case(90.0, 2, 8, 0, 0.4, laps=12, tyres=4.0, life=4, sets=3),
    "sets and slow tyres": Case(90.0, 2, 8, 0, 0.4, laps=12, tyres=4.0, loss=0.6, sets=2),
    "a change is prescribed": Case(90.0, 2, 24, 0, 1.0, laps=8, tyres=9.0, must_change=True),
    "stops are prescribed": Case(90.0, 2, 24, 0, 1.0, laps=8, min_stops=3),
    "driving time": Case(90.0, 2, 24, 0, 1.0, laps=11, longest=4),
    "all at once": Case(120.5, 3, 14, 1, 0.4, seconds=1200.0, tyres=2.0, least=4.4, loss=0.1, life=7, sets=3, must_change=True, min_stops=1, longest=5),
    "a reserve of a lap": Case(90.0, 2, 10, 2, 1.0, laps=12, least=6.0),
    "one lap": Case(90.0, 2, 10, 0, 1.0, laps=1),
}


@pytest.mark.parametrize("name", NAMED)
def test_every_kind_of_race(name):
    case = NAMED[name]
    result = calc.plans(*cases.as_input(case))
    plan = best(result)
    expected = reference.fastest(case, max(plan.stops + 2, 5))
    assert (plan.rank, plan.cost) == pytest.approx(expected[:2], abs=1e-6) and (plan.laps, plan.stops) == expected[2:] and result.sure
    assert plan.time == pytest.approx(plan.laps * case.lap_time + plan.cost)


@pytest.mark.parametrize("case", [
    Case(90.0, 2, 8, 0, 0.4, laps=13, life=4, sets=3), Case(90.0, 2, 8, 0, 0.4, laps=12, life=3, sets=3, longest=3)], ids=["a lap too many", "not enough tyres"])
def test_what_is_not_possible_is_said(case):
    assert reference.fastest(case, 11) is None
    result = calc.plans(*cases.as_input(case))
    assert not result.plans and result.problem == "tyres"


def test_what_is_shown_can_be_driven_and_adds_up():
    """Lap by lap, with what the window shows: fillings, tyres, times."""
    rng, stops = random.Random(31), 0
    for _ in range(300):
        case = cases.whole(rng, 14)
        result = calc.plans(*cases.as_input(case))
        for plan in result.plans:
            full, unit = 100.0, 100 * case.unit / case.tank                        # % on board, % per lap
            level, age, sets, lost = plan.start_energy, 0, 1, 0.0
            for index, count in enumerate(plan.stints):
                for _ in range(count):
                    lost += case.loss * age
                    level, age = level - unit, age + 1
                assert level >= case.reserve / case.unit * unit - 1e-6 and (case.life is None or age <= case.life)
                if index < plan.stops:
                    service, there = plan.services[index], level
                    assert service.lap == sum(plan.stints[:index + 1]) and there - 1e-9 <= service.energy <= full + 1e-9
                    level, stops = service.energy, stops + 1
                    filling = (level - there) / unit * case.unit * case.per_unit
                    standing = max(case.least, filling + case.tyres * service.change)
                    assert service.parts.refuelling == pytest.approx(filling, abs=1e-6) and service.total == pytest.approx(case.lane + standing, abs=1e-6)
                    lost += case.lane + standing
                    age, sets = (0, sets + 1) if service.change else (age, sets)
            assert (case.sets is None or sets <= case.sets) and (sets > 1 or not case.must_change) and plan.stops >= case.min_stops
            assert plan.cost == pytest.approx(lost, abs=1e-6)
    assert stops > 800


# ---------------------------------------------------------------------- what the old search missed

def test_waiting_is_used_to_fill_in():
    """In the time the rules prescribe more goes into the tank than the next stint needs; then a later stop is no longer than the minimum."""
    use, race = Use(100.0, 10.0), Race(laps=26, reserve=0.0)                       # ten laps per filling, 1 s per % …
    result = calc.plans(race, use, Stop(20.0, 3.0, 4, 60.0, 1.0))                  # … and 60 s have to be stood
    plan = best(result)
    assert plan.stops == 2 and plan.stints == (10, 10, 6)
    assert plan.cost == pytest.approx(2 * 20 + 160), "160 % are missing at the start, more than two minimums"
    plan = best(calc.plans(replace(race, laps=24), use, Stop(20.0, 3.0, 4, 75.0, 1.0)))
    assert plan.cost == pytest.approx(2 * 20 + 2 * 75) and plan.services[0].energy + 1e-6 >= 100 - 10 * 4, "none of the two stops is longer than the minimum"


def test_the_race_that_was_a_minute_slower():
    """Many stops, the tyres' life and the minimum together: the two searches before V1.2.1.1 did not see it."""
    rng, better = random.Random(17), 0
    for _ in range(40):
        question = cases.large(rng)
        result = calc.plans(*question)
        for plan in result.plans:
            better += not plan.best
            assert plan.behind >= 0 and (plan.best or plan.behind + 1e-9 >= -result.gap)
    assert better > 40


def test_more_stops_are_looked_at_as_long_as_they_can_pay_off():
    """Two worse numbers of stops in a row were the end of the search. Here the third one is the best."""
    found = 0
    for tyres, loss in itertools.product((0.5, 1.0, 2.0), (0.3, 0.6, 1.2)):
        case = Case(60.0, 1, 12, 0, 0.2, laps=12, lane=2.0, tyres=tyres, loss=loss)
        plan = best(calc.plans(*cases.as_input(case)))
        expected = reference.fastest(case, min(plan.stops + 2, 11))
        assert plan.stops == expected[3] and plan.cost == pytest.approx(expected[1])
        found += plan.stops >= 3
    assert found >= 5


def test_indianapolis_stays_what_it_was():
    race = Race(480, tyre_sets=5)
    plan = best(calc.plans(race, INDY, RULES, 110, Tyres(0.0, 95)))
    assert (plan.stops, plan.laps, plan.stints, round(plan.cost)) == (8, 364, (45,) * 8 + (4,), 632)
    assert [index for index, service in enumerate(plan.services, 1) if service.change] == [2, 4, 6]
    plan = best(calc.plans(replace(race, reserve=0.0), INDY, RULES, 110, Tyres(0.0, 95)))
    assert (plan.stops, plan.laps, plan.stints, round(plan.cost)) == (7, 365, (46,) * 7 + (43,), 553)


# ---------------------------------------------------------------------- equally fast

def test_full_stints_first_only_decides_between_equally_fast_plans():
    even = Case(90.0, 2, 10, 0, 1.0, laps=12)                                     # nothing speaks against full stints
    assert best(calc.plans(*cases.as_input(even))).stints == (5, 5, 2)
    slow = replace(even, loss=2.5, tyres=2.0)                                     # now short stints on every set are faster
    plan = best(calc.plans(*cases.as_input(slow)))
    assert max(plan.stints) - min(plan.stints) <= 1 and plan.cost == pytest.approx(reference.fastest(slow, 6)[1])
    assert reference.of_plan(slow, plan.stints, tuple(service.change for service in plan.services))[0] == pytest.approx(plan.rank)


def test_the_same_question_gets_the_same_answer():
    rng = random.Random(41)
    for _ in range(60):
        question = cases.large(rng)
        first = calc.plans(*question)
        calc._plans.cache_clear()
        assert calc.plans(*question) == first


def test_more_never_makes_it_slower():
    """A longer stint, a set more, no minimum: whoever has more choice is not slower."""
    rng = random.Random(43)
    for _ in range(150):
        case = replace(cases.whole(rng), seconds=None, laps=rng.randint(4, 14))
        plan = next((plan for plan in calc.plans(*cases.as_input(case)).plans if plan.best), None)
        if plan is None:
            continue
        for easier in (replace(case, least=0.0), replace(case, sets=None), replace(case, life=None), replace(case, longest=None), replace(case, must_change=False),
                       replace(case, min_stops=0), replace(case, loss=0.0)):
            assert best(calc.plans(*cases.as_input(easier))).rank <= plan.rank + 1e-6


# ---------------------------------------------------------------------- the limits of the search

HARD = (Race(minutes=1440, min_stops=3), Use(82.14545160592272, 5.04627810697571, 3.767551327625481), Stop(15, 3.9158378272802787, 4, 54), 75.64903835123766, Tyres(0, 36))


def test_a_search_that_ends_early_says_so():
    result = calc.plans(*HARD)
    assert result.plans and result.gap > 0 and not result.sure
    assert texts.plan_row(best(result), result.sure)[-1] == "probably fastest" and f"{result.gap:.1f} s" in texts.proof_line(result)
    sure = calc.plans(Race(480, tyre_sets=5), INDY, RULES, 110, Tyres(0.0, 95))
    assert sure.sure and texts.plan_row(best(sure), sure.sure)[-1] == "fastest" and texts.proof_line(sure) == ""


def test_the_work_is_limited_for_the_whole_question(monkeypatch):
    """Not per number of stops: a race with 100 of them would take 100 times as long. Counted, so that every PC says the same."""
    given = []

    class Counted(Work):
        def __init__(self, left=0):
            super().__init__(left)
            given.append((self, left))
    monkeypatch.setattr(calc, "Work", Counted)
    calc.plans(*HARD)
    assert 2 <= len(given) <= 3 and all(left - work.left <= left + 1000 for work, left in given)
    given.clear()
    calc.advise(HARD[0], HARD[1], Now(0.5, 60.0, 40.0, 70_000.0), *HARD[2:])
    assert 1 <= len(given) <= 2 and all(left == calc.LIVE_WORK for _, left in given)


def test_without_any_work_there_is_still_a_plan_or_the_truth():
    case = Case(90.0, 2, 10, 0, 1.0, laps=14, least=7.0, tyres=5.0, loss=0.3)
    full = cases.as_solver(case, 14, 3).best()
    none = cases.as_solver(case, 14, 3, Work(0)).best()
    assert none.rank - none.gap <= full.rank + 1e-6 <= none.rank + 2e-6
    with pytest.raises(Unsolved) as unsolved:                                     # a comparison that cannot be made is not guessed
        cases.as_solver(case, 14, 3, Work(0)).best(running=full.rank)
    assert unsolved.value.proven <= full.rank + 1e-6


def test_too_many_stops_are_not_left_out_in_silence(monkeypatch):
    case = Case(60.0, 1, 16, 0, 0.2, laps=16, lane=3.0, tyres=1.0, loss=1.2)
    question = cases.as_input(case)
    right = best(calc.plans(*question))
    monkeypatch.setattr(calc, "MAX_STOPS", right.stops - 2)
    calc._plans.cache_clear()
    result = calc.plans(*question)
    assert best(result).rank - result.gap <= right.rank + 1e-6 and not result.sure


def test_the_limit_of_stops_is_no_claim_that_there_is_no_plan(monkeypatch):
    """The sets last for 8 of 14 laps; with stops enough the race is over before. Not looked at is not impossible."""
    race, use, stop, tyres = Race(20, tyre_sets=2, reserve=0.0), Use(90.0, 10.0), Stop(40.0), Tyres(0.0, 5)
    assert best(calc.plans(race, use, stop, None, tyres)).stops > 5
    monkeypatch.setattr(calc, "MAX_STOPS", 4)
    calc._plans.cache_clear()
    assert calc.plans(race, use, stop, None, tyres).problem == "unsolved"
    dry = calc.plans(replace(race, refuelling=False, tyre_sets=None), use, stop, None, Tyres())
    assert dry.problem == "no_fuel", "that one is certain"


def test_no_sensible_plan_is_no_claim_that_there_is_none():
    """Eight sets are not enough for the laps; only 120 stops would use the time up."""
    result = calc.plans(Race(minutes=1440, min_stops=1, max_stint_minutes=120, tyre_change=True, tyre_sets=8, reserve=1), Use(89.11833199554137, 2.673636048928482),
                        Stop(40, 3, 4, 0, 2.4), None, Tyres(0, 113))
    assert not result.plans and result.problem == "unsolved" and "sensibly" in texts.PROBLEMS[result.problem]


def test_the_lower_bounds_are_none_too_high():
    """What is left out is left out because of them: roughly() <= least() <= the best plan <= most()."""
    rng, checked = random.Random(47), 0
    for _ in range(1500):
        case = cases.whole(rng)
        laps = case.laps or rng.randint(2, 9)
        stops = rng.randint(0, min(5, laps - 1))
        solver, wanted = cases.as_solver(case, laps, stops), reference.least_time_lost(case, laps, stops)
        if wanted is None:
            continue
        checked += 1
        assert solver.roughly(stops) <= wanted[0] + 1e-6 and solver.roughly(max(stops - 1, 0), or_more=True) <= wanted[0] + 1e-6
        assert solver.least() <= wanted[0] + 1e-6 <= solver.most() + 2e-6
    assert checked > 900


# ---------------------------------------------------------------------- while driving

def test_the_last_set_has_to_last():
    """Its life was still counted as the end of a stint, for a stop nobody needs."""
    race, use = Race(laps=18, tyre_sets=2, reserve=0.0), Use(90.0, 5.0)
    advice = calc.advise(race, use, Now(0.0, 40.0, None, None, 18, 1, 0.0, 2, None, 1), Stop(), None, Tyres(0.0, 6))
    assert advice.stops == 1 and not advice.change
    assert calc.advise(replace(race, tyre_sets=5), use, Now(0.0, 40.0, None, None, 18, 1, 0.0, 2, None, 1), Stop(), None, Tyres(0.0, 6)).stops == 3


def test_every_moment_of_a_race_has_an_answer():
    rng = random.Random(53)
    for _ in range(400):
        race, use, stop, tank, tyres = cases.large(rng)
        left = rng.random()
        now = Now(rng.choice((0.0, rng.random(), 1.0)), rng.uniform(0, 100) if use.energy else None, rng.uniform(0, tank) if use.fuel else None,
                  left * race.minutes * 60 if race.minutes else None, max(1, int(race.laps * left)) if race.laps else None, rng.randint(0, 5), rng.uniform(0, 8000),
                  rng.randint(0, 40), rng.choice((None, rng.uniform(0, 40))), rng.randint(0, 3))
        advice = calc.advise(race, use, now, stop, tank, tyres)
        assert advice.lines >= 1 and (advice.stops == 0 or 1 <= advice.first <= advice.last and sum(advice.stints) == advice.lines)
        texts.advice_lines(advice, figures.Figures(use, stop, tank, tyres, race))


def test_the_plan_and_the_advice_on_the_grid_agree():
    rng, compared = random.Random(59), 0
    for _ in range(60):
        case = cases.whole(rng)
        plan = next((plan for plan in calc.plans(*cases.as_input(case)).plans if plan.best), None)
        if plan is None or not plan.stops:
            continue
        race, use, stop, tank, tyres = cases.as_input(case)
        now = Now(0.0, plan.start_energy, None, None if case.laps else case.seconds, case.laps)
        advice = calc.advise(race, use, now, stop, tank, tyres)
        compared += 1
        assert (advice.stops, advice.lines) == (plan.stops, plan.laps)
    assert compared > 30


# ---------------------------------------------------------------------- a car nobody knows the refuelling of

def unknown(**rules):
    own = {"lap_time": 100.0, "fuel": 3.0, "tank": 90.0}
    return figures.choose(store.Rules(minutes=120.0, own=own, own_for="k", **rules), store.Kept(), key="k")


def test_an_unknown_time_is_not_zero_seconds():
    lmp3 = unknown()
    result = figures.plans(lmp3)
    assert result.rate_missing and not result.sure and result.gap == 0
    for service in best(result).services:
        assert not service.parts.known and service.litres > 0
    assert Stop(fuel_rate=2.0).parts(40.0, 0.0, True).known and Stop().parts(40.0, 50.0, True).known, "known: typed, or by the energy"
    assert Stop().parts(0.0, 0.0, True).known, "tyres alone"
    assert not calc.plans(Race(120), Use(100.0, None, 3.0), Stop(fuel_rate=2.0), 90).rate_missing


def test_no_plan_is_called_the_fastest_without_it():
    lmp3 = unknown(least_stop=54.0)
    result = figures.plans(lmp3)
    assert texts.plan_row(best(result), result.sure)[-1] == "probably fastest"
    assert "Another plan may be faster" in texts.refuel_line(lmp3)
    titles, rows = texts.service_table(best(result), lmp3)
    row = dict(zip(titles, rows[0]))
    assert row["Refuelling"] == "?" and row["Waiting"] == "?" and row["Standing"] == "54 s + ?" and row["In total"].endswith("+ ?")
    assert row["Fill up to"] != "–", "what is known stays"


def test_window_and_overlay_say_the_same():
    lmp3 = unknown(least_stop=54.0)
    advice = calc.advise(lmp3.race, lmp3.use, Now(0.5, None, 40.0, 6000.0), lmp3.stop, lmp3.tank, lmp3.tyres)
    assert not advice.parts.known
    line = texts.advice_lines(advice, lmp3)[3][0]
    assert line == "Standing 54 s + ? = refuelling ? + minimum ?" and texts.service_row(best(figures.plans(lmp3)).services[0], 1)[7] == "54 s + ?"


def test_whether_saving_pays_off_is_left_open_without_it():
    use, race = Use(97.0, None, 3.1), Race(laps=59)                                # 28 laps per filling, 30 with 4 % less
    assert "The stop costs" in texts.saving_lines(calc.plans(race, use, Stop(fuel_rate=2.0), 90).saving, use, 2)[1]
    open_ = calc.plans(race, use, Stop(), 90)
    head, text = texts.saving_lines(open_.saving, use, best(open_).stops, open_.rate_missing)
    assert head == "One stop less is possible by saving fuel" and "cannot be said" in text


def test_every_new_text_is_there_in_german():
    i18n.use_language("de")
    assert texts.t(texts.PROBLEMS["unsolved"]).startswith("Es wurde kein sinnvoll fahrbarer Plan") and texts.t("probably fastest") == "wohl am schnellsten"
    assert "Ein anderer Plan kann schneller" in texts.refuel_line(unknown())
    assert texts.proof_line(calc.Result(gap=12.34)) == "Dieses Rennen ist schwer zu berechnen: Ein anderer Plan könnte bis zu 12,3 s schneller sein."


# ---------------------------------------------------------------------- how much it takes

@pytest.mark.parametrize("minutes, stops", [(60, 1), (240, 4), (480, 8), (1440, 24)])
def test_the_work_grows_with_the_race_and_not_with_the_possibilities(minutes, stops, monkeypatch):
    works = []
    monkeypatch.setattr(calc, "Work", lambda left=100_000: works.append((Work(left), left)) or works[-1][0])
    assert best(calc.plans(Race(minutes, tyre_sets=14), INDY, RULES, 110, Tyres(0.0, 95))).stops == stops
    steps = sum(left - work.left for work, left in works)
    assert steps <= 1000 * stops + 1000, "about 400 steps per stop; the possibilities are 45 ** stops"


def test_a_state_is_not_looked_at_twice():
    solver = Solver(60, 5, 12, 12, 12.5, 12.5, 4.0, 0.3, 0.3, 25.0, 12.0, 30.0, 0.2, None)
    assert solver.best().gap == 0 and solver.work.left > 0 and math.isfinite(solver.least())


# Found among 294,001 random races: here the search is only right because it compares states correctly (solver._proven, _least_missing).
# Of all plans that are equally fast this is the one the rule names, worked out by listing every one of them (reference.equally_fast).
TIES = {
    "less fuel is worth its price": (Case(90.0, 2, 7, 2, 2.0, laps=13, lane=40.0, tyres=22.0, least=26.0, loss=2.5, sets=3), 13,
                                     (2, 2, 2, 2, 1, 2, 2), (False, True, False, False, True, False)),
    "younger tyres are better": (Case(90.0, 2, 10, 0, 3.3, seconds=2199.8, lane=40.0, tyres=26.4, least=36.3, loss=0.6, must_change=True, longest=6), 19,
                                 (5, 2, 2, 4, 2, 4), (True, False, True, True, False)),
    "tyres that last longer are better": (Case(90.0, 3, 12, 3, 3.3, seconds=579.9, lane=15.0, tyres=36.3, least=23.1, life=4, longest=4), 14,
                                          (3, 3, 1, 3, 1, 1, 2), (True, False, True, False, True, False)),
    "the tank is as full as it can be at the end": (Case(120.5, 2, 10, 1, 2.0, seconds=2818.7, lane=15.0, tyres=16.0, least=28.0, loss=0.1, life=5), 20,
                                                    (4, 4, 3, 2, 4, 3), (True, True, False, True, True)),
}


@pytest.mark.parametrize("name", TIES)
def test_the_rule_for_equally_fast_plans_holds_in_long_races_too(name):
    case, laps, stints, changes = TIES[name]
    found = cases.as_solver(case, laps, len(changes)).best()
    assert (found.stints, found.changes) == (stints, changes) and found.gap == 0
    assert reference.of_plan(case, stints, changes)[0] == pytest.approx(found.rank)


def test_a_whole_race_cut_short_is_as_good_as_it_says(monkeypatch):
    """Also when the search ends while it is not yet clear how many laps the race has."""
    rng, open_ = random.Random(61), 0
    questions = [cases.as_input(replace(cases.whole(rng), laps=None, seconds=rng.uniform(4, 16) * 90.0, loss=rng.choice((0.0, 0.1, 0.6)))) for _ in range(1200)]
    right = [calc.plans(*question) for question in questions]
    monkeypatch.setattr(calc, "Work", lambda left=0: Work(rng.randint(0, 60)))
    calc._plans.cache_clear()
    for question, full in zip(questions, right):
        result = calc.plans(*question)
        if not full.plans or not result.plans:
            assert not full.plans or result.problem == "unsolved"
            continue
        open_ += result.gap > 0
        assert best(result).rank - result.gap <= best(full).rank + 1e-6, (question, result.gap)
        assert best(result).rank + 1e-6 >= best(full).rank
    assert open_ > 30
