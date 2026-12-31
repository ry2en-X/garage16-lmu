"""V1.2.1: the calculator finds the fastest plan (checked against a search of its own), knows what a stop is made of, and works out tyres."""
from __future__ import annotations

import itertools
import json
import math
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

from client import config, i18n
from client.strategy import calc, figures, store, texts
from client.strategy.calc import Now, Race, Stop, Tyres, Use
from client.strategy.tracker import PitStop, SessionTracker

INDY = Use(77.5, 2.17, 1.74)                          # BMW M Hybrid V8, the driver's own eight-hour race
# Real stops, levels before and after from the recordings: (energy added %, litres added, seconds standing, tyres changed)
MEASURED = ((95.73, 85.4, 40.5, 0), (99.0, 86.1, 41.7, 0), (99.1, 86.0, 40.4, 0),                 # Le Mans, BMW M Hybrid V8
            (43.89, 26.9, 18.3, 0), (44.96, 27.7, 18.8, 0), (41.28, 24.5, 17.3, 0),              # Paul Ricard, Porsche 963
            (98.77, 81.9, 52.4, 4), (99.28, 81.0, 53.2, 4))                                      # Indianapolis, BMW M Hybrid V8


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")
    i18n.use_language("en")
    return tmp_path


def best(result):
    return next(plan for plan in result.plans if plan.best)


# ---------------------------------------------------------------------- what a stop is made of

@pytest.mark.parametrize("energy, litres, seconds, tyres", MEASURED)
def test_the_standing_time_fits_every_stop_that_was_measured(energy, litres, seconds, tyres):
    assert Stop().standing(litres, energy, tyres > 0) == pytest.approx(seconds, abs=1.3)


def test_the_parts_of_a_stop_add_up_and_nothing_is_made_up():
    stop = Stop()
    energy = 41 * calc.ENERGY_PER_S                    # the driver's own measurement: 41 s energy, 12 s tyres, 53 s both
    assert stop.parts(82.0, energy, False)[:3] == (pytest.approx(41), 0, 0)
    assert stop.parts(0.0, 0.0, True)[:3] == (0, 12, 0), "tyres alone: no time for refuelling"
    assert stop.parts(82.0, energy, True).total == pytest.approx(53)
    assert stop.parts(0.0, 0.0, False).total == 0
    assert replace(stop, count=2).standing(82.0, energy, True) == pytest.approx(47)
    least = replace(stop, least=54.0)
    assert least.parts(82.0, energy, True)[:3] == (pytest.approx(41), 12, pytest.approx(1)) and least.standing(0, 0, False) == 54
    assert replace(stop, least=50.0).parts(82.0, energy, True).waiting == 0, "a minimum that is reached costs nothing"


@pytest.mark.parametrize("rate, seconds", [(2.0, 25.0), (2.5, 20.0), (5.0, 10.0)])
def test_without_virtual_energy_the_litres_count(rate, seconds):
    assert Stop(fuel_rate=rate).standing(50.0, 0.0, False) == pytest.approx(seconds)


def test_an_unknown_refuelling_rate_is_said_and_not_guessed():
    lmp3 = figures.choose(store.Rules(minutes=120.0, own={"lap_time": 100.0, "fuel": 3.0, "tank": 90.0}, own_for="k"), store.Kept(), key="k")
    assert lmp3.refuelling_missing and lmp3.sources["refuel"] == figures.MISSING and lmp3.stop.fuel_rate is None
    plan = best(figures.plans(lmp3))
    titles, rows = texts.service_table(plan, lmp3)
    assert rows[0][titles.index("Refuelling")] == "?" and rows[0][titles.index("Standing")].endswith("+ ?")
    assert "not known" in texts.refuel_line(lmp3)
    typed = figures.choose(replace(store.Rules(minutes=120.0), own={"lap_time": 100.0, "fuel": 3.0, "tank": 90.0, "refuel": 2.0}, own_for="k"), store.Kept(), key="k")
    assert not typed.refuelling_missing and texts.refuel_line(typed) == ""
    service = best(figures.plans(typed)).services[0]
    assert service.standing == pytest.approx(service.litres / 2.0)


# ---------------------------------------------------------------------- the reference race

def test_indianapolis_eight_hours():
    """480 min, 77.5 s, 2.17 % and 1.74 l per lap, 110 l, 54 s minimum, 5 sets of 95 laps, 4 tyres. By hand: a filling lasts
    100 / 2.17 = 46.08 laps, with 0.3 in reserve 45. Seven stops: 8 x 45 = 360 laps, but (28800 - 7 x 79) / 77.5 = 364.5 have to be
    driven: not enough. Eight stops: (28800 - 8 x 79) / 77.5 = 363.5, so 364 laps, 8 x 45 + 4."""
    race = Race(480, tyre_sets=5)
    result = calc.plans(race, INDY, Stop(least=54.0), 110, Tyres(0.0, 95))
    plan = best(result)
    assert (plan.stops, plan.laps, plan.stints) == (8, 364, (45,) * 8 + (4,)) and result.stint == 45 and result.limit == "energy"
    assert plan.cost == pytest.approx(8 * (25 + 54)) and plan.time == pytest.approx(364 * 77.5 + 632)
    assert [service.change for service in plan.services] == [False, True, False, True, False, True, False, False], "two stints of 45 on a set of 95"
    assert all(service.standing == pytest.approx(54) for service in plan.services)
    # what the driver asked for: seven stops are possible with 2.16 % per lap, or without saving with 0.08 laps in reserve
    assert result.saving.stops == 7 and result.saving.energy == pytest.approx(100 / 46.3) and result.saving.share < 0.005 and result.saving.pays
    assert result.saving.bare == pytest.approx(100 / 2.17 - 46)


def test_indianapolis_without_a_reserve_needs_seven_stops():
    result = calc.plans(Race(480, reserve=0.0, tyre_sets=5), INDY, Stop(least=54.0), 110, Tyres(0.0, 95))
    plan = best(result)
    assert (plan.stops, plan.laps, plan.stints) == (7, 365, (46,) * 7 + (43,)) and plan.cost == pytest.approx(7 * 79)
    assert next(other for other in result.plans if other.stops == 8).behind == pytest.approx(79, abs=1)


def test_indianapolis_without_the_minimum_shows_what_the_tyres_cost():
    """54 s was the driver's estimate for refuelling and tyres together, no rule: without it the two kinds of stops differ by 12 s."""
    plan = best(calc.plans(Race(480, tyre_sets=5), INDY, Stop(), 110, Tyres(0.0, 95)))
    keep, change = plan.services[2], plan.services[1]
    assert (keep.change, change.change) == (False, True)
    assert keep.parts[:3] == (pytest.approx(45 * 2.17 / 2.4), 0, 0) and change.standing - keep.standing == pytest.approx(12)
    assert plan.stops == 8 and plan.services[-1].standing < 7, "the short stint at the end needs a short filling"


# ---------------------------------------------------------------------- nothing is faster

def splits(laps, stints, longest):
    if stints == 1:
        yield from ((laps,),) if 1 <= laps <= longest else ()
        return
    for count in range(1, min(longest, laps - stints + 1) + 1):
        for rest in splits(laps - count, stints - 1, longest):
            yield (count, *rest)


def fastest_by_trying(race, use, stop, tyres, laps, stops, longest):
    """Every way to split the laps and to change tyres, with arithmetic of its own. Seconds not spent driving, None: impossible."""
    hand, found = race.reserve + (0 if race.laps else 1), None
    for stints in splits(laps, stops + 1, longest):
        level, fillings, missing = min((laps + hand) * use.energy, 100.0), [], 0.0
        for index in range(1, stops + 1):
            left = level - stints[index - 1] * use.energy
            need = (stints[index] + (hand if index == stops else race.reserve)) * use.energy
            missing = max(need - 100.0, 0.0) if index == stops else 0.0
            level = max(left, min(need, 100.0))
            fillings.append(level - left)
        for changes in itertools.product((False, True), repeat=stops):
            if (race.tyre_sets and sum(changes) + 1 > race.tyre_sets) or (race.tyre_change and not any(changes)):
                continue
            age, seconds = 0, missing / 2.4
            for index, count in enumerate(stints):
                age = 0 if index and changes[index - 1] else age
                if tyres.life and age + count > tyres.life:
                    break
                seconds += sum(tyres.loss * (age + lap) for lap in range(count))
                age += count
            else:
                seconds += sum(stop.lane + max(stop.least, filling / 2.4 + 3.0 * stop.count * change) for filling, change in zip(fillings, changes))
                found = seconds if found is None else min(found, seconds)
    return found


def test_no_other_split_and_no_other_tyre_change_is_faster():
    rng, checked = random.Random(121), 0
    for _ in range(700):
        use, laps, stops = Use(100.0, rng.uniform(11, 33)), rng.randint(4, 18), rng.randint(1, 4)
        race = Race(*((60, None) if rng.random() < 0.5 else (None, laps)), tyre_change=rng.random() < 0.2, tyre_sets=rng.choice((None, None, 2, 3)),
                    reserve=rng.choice((0.0, 0.3)))
        tyres = Tyres(rng.choice((0.0, 0.0, 0.1, 0.5, 2.0)), rng.choice((None, None, rng.randint(3, 14))))
        stop = Stop(count=rng.choice((2, 4)))
        longest, _ = calc.longest_stint(race, use, None, tyres)
        if longest < 1:
            continue
        wanted = fastest_by_trying(race, use, stop, tyres, laps, stops, int(longest))
        way = calc._way(race, use, stop, None, tyres, laps, stops, longest, calc.GRID)
        assert (way is None) == (wanted is None), (race, use, tyres, laps, stops)
        if way is not None:
            hand = race.reserve + (0 if race.laps else 1)
            missing = max((way.stints[-1] + hand) * use.energy - 100.0, 0.0) / 2.4
            assert way.cost + missing == pytest.approx(wanted, abs=1e-6), (race, use, tyres, stop, laps, stops, way)
            checked += 1
    assert checked > 300


def test_a_prescribed_minimum_is_planned_well_too():
    """No plan with these fillings is faster. (Until V1.2.1 one in 250 was, by up to 2.5 s.) The solver may be: here a stop fills in what
    the next stint needs and no more, though the minimum leaves time for it. test_v1211_strategy.py tries that out as well."""
    rng, checked = random.Random(4), 0
    for _ in range(300):
        use, laps, stops = Use(100.0, rng.uniform(11, 33)), rng.randint(4, 16), rng.randint(1, 4)
        race, stop = Race(laps=laps, reserve=0.3), Stop(least=rng.choice((10.0, 20.0, 30.0, 60.0)))
        longest, _ = calc.longest_stint(race, use, None)
        wanted, way = fastest_by_trying(race, use, stop, Tyres(), laps, stops, int(longest)), calc._way(race, use, stop, None, Tyres(), laps, stops, longest, calc.GRID)
        assert (way is None) == (wanted is None)
        if way is not None:
            checked += 1
            assert way.cost <= wanted + 1e-6
    assert checked > 150


def test_no_timed_race_gets_a_stop_too_many():
    """The bug of V1.2.0 (44 of 250 races): the fewest stops that work, found lap by lap from below."""
    rng = random.Random(1)
    for _ in range(250):
        race = Race(rng.choice((60, 120, 240, 360, 480, 720)))
        use, stop = Use(rng.uniform(80, 215), rng.uniform(2, 9)), Stop(lane=rng.choice((20, 25, 30, 35)))
        result = calc.plans(race, use, stop)
        longest = result.stint

        def possible(stops):
            for laps in range(stops + 1, (stops + 1) * longest + 1):
                need = (laps + 1.3) * use.energy                # filled in altogether, the lap in hand included
                in_pits = stops * stop.lane + max(need - 100, 0) / 2.4
                if (race.minutes * 60 - in_pits) / use.lap_time <= laps + 1e-6:
                    return True
            return False
        fewest = next(stops for stops in range(200) if possible(stops))
        assert min(plan.stops for plan in result.plans) == fewest, (race, use, stop)


# ---------------------------------------------------------------------- one figure changes, the numbers follow

@pytest.mark.parametrize("change, stops, laps, stints", [
    ({}, 2, 55, (22, 22, 11)),                                                        # 100 / 4.4 = 22.7, minus 0.3
    ({"minutes": 45}, 1, 28, (22, 6)),
    ({"minutes": 180}, 4, 109, (22, 22, 22, 22, 21)),
    ({"lap_time": 120.0}, 2, 45, (22, 22, 1)),
    ({"energy": 8.8}, 4, 54, (11, 11, 11, 11, 10)),
    ({"fuel": 6.0}, 3, 55, (17, 17, 17, 4)),                                           # now the tank ends the stint: 105 / 6 = 17.5
    ({"fuel": 6.0, "tank": 60.0}, 5, 54, (9, 9, 9, 9, 9, 9)),
    ({"lane": 60.0}, 2, 54, (22, 22, 10)),
    ({"energy_rate": 1.0}, 2, 54, (22, 22, 10)),
    ({"life": 12}, 4, 54, (12, 12, 12, 12, 6)),
    ({"least": 120.0}, 2, 53, (22, 22, 9)),
    ({"min_stops": 3}, 3, 55, (22, 22, 10, 1)),
])
def test_the_numbers_follow_every_figure(change, stops, laps, stints):
    given = {"minutes": 90, "lap_time": 97.0, "energy": 4.4, "fuel": 2.78, "tank": 105.0, "lane": 25.0, "energy_rate": 2.4, "life": None, "least": 0.0, "min_stops": 0, **change}
    plan = best(calc.plans(Race(given["minutes"], min_stops=given["min_stops"]), Use(given["lap_time"], given["energy"], given["fuel"]),
                           Stop(lane=given["lane"], energy_rate=given["energy_rate"], least=given["least"]), given["tank"], Tyres(0.0, given["life"])))
    assert (plan.stops, plan.laps, plan.stints) == (stops, laps, stints)
    assert plan.laps * given["lap_time"] + plan.cost >= given["minutes"] * 60 > (plan.laps - 1) * given["lap_time"] + plan.cost - 60


def test_the_fastest_plan_is_not_always_the_one_with_the_fewest_stops():
    """Tyres that lose 0.35 s with every lap: one stop is possible, three are faster. By hand: 3 x 20 s pit lane, 3 x 12 s tyres,
    (60.3 x 3 % - 100 %) / 2.4 of refuelling and 4 x 0.35 x (0 + 1 + … + 14) for the age of the tyres."""
    result = calc.plans(Race(laps=60), Use(100.0, 3.0), Stop(lane=20.0), None, Tyres(0.35))
    assert result.plans[0].stops == 1 and best(result).stops == 3 and result.plans[0].behind > 90
    one, three = result.plans[0], best(result)
    assert three.cost == pytest.approx(3 * 20 + 3 * 12 + (60.3 * 3 - 100) / 2.4 + 4 * 0.35 * 105)
    assert one.time - three.time == pytest.approx(one.behind), "a race over laps: the difference is the race time"
    assert three.stints == (15, 15, 15, 15), "even stints: old tyres would cost more in full ones"
    assert result.saving is None, "one stop less needs no saving, it is slower"


def test_too_few_tyres_and_too_little_fuel():
    use = Use(100.0, 5.0)
    assert calc.plans(Race(laps=60, tyre_sets=2), use, Stop(), None, Tyres(0.0, 25)).problem == "tyres"
    assert best(calc.plans(Race(laps=60, tyre_sets=3), use, Stop(), None, Tyres(0.0, 25))).stops >= 3
    assert calc.plans(Race(laps=60, refuelling=False), use).problem == "no_fuel"
    assert calc.plans(Race(60), Use(100.0, 80.0)).problem == "short"


def test_full_stints_only_where_they_cost_nothing():
    """44 laps, a filling lasts 12, a set of tyres 22. Full stints (12, 12, 12, 8) would need three sets, 12 + 10 on each only two."""
    arranged = best(calc.plans(Race(laps=44), Use(100.0, 7.8), Stop(), None, Tyres(0.0, 22)))
    assert sum(service.change for service in arranged.services) == 1 and arranged.stints == (12, 10, 12, 10)


def test_24_hours_are_worked_out_at_once():
    import time

    begin = time.perf_counter()
    result = calc.plans(Race(1440), INDY, Stop(least=54.0), 110, Tyres(0.0, 95))
    assert time.perf_counter() - begin < 1.0 and best(result).stops == 24
    assert calc.plans(Race(1440), INDY, Stop(least=54.0), 110, Tyres(0.0, 95)) is result, "asked again every second: remembered"


# ---------------------------------------------------------------------- the overlay says the same as the window

@pytest.mark.parametrize("minutes, use, stop, tyres, sets", [
    (480, INDY, Stop(least=54.0), Tyres(0.0, 95), 5), (480, INDY, Stop(), Tyres(0.0, 95), 5), (120, Use(97.0, 4.75, 2.78), Stop(), Tyres(), None),
    (90, Use(97.0, 4.4, 2.78), Stop(), Tyres(0.0, 12), None)])
def test_at_the_start_the_overlay_has_the_plan_of_the_window(minutes, use, stop, tyres, sets):
    race = Race(minutes, tyre_sets=sets)
    plan = best(calc.plans(race, use, stop, 110, tyres))
    advice = calc.advise(race, use, Now(0.0, 100.0, 100.0 * use.fuel / use.energy, minutes * 60.0), stop, 110, tyres)
    assert advice.stops == plan.stops and advice.stints == plan.stints and advice.lines == plan.laps
    first = plan.services[0]
    assert (advice.change, advice.at) == (first.change, first.lap) and advice.parts.total == pytest.approx(first.standing, abs=0.6)


def test_a_race_driven_by_the_overlay_changes_tyres_in_time():
    race, stop, tyres, energy, age, changes, clock, stops = Race(480, tyre_sets=5), Stop(), Tyres(0.0, 95), 100.0, 0, 0, 0.0, 0
    while clock < 480 * 60:
        advice = calc.advise(race, INDY, Now(0.0, energy, 90.0, 480 * 60 - clock, None, stops, 0.0, age, None, changes), stop, 110, tyres)
        clock, energy, age = clock + INDY.lap_time, energy - INDY.energy, age + 1
        assert energy > 0 and age <= 95
        if advice.stops and advice.last == 1:
            clock += stop.lane + advice.parts.total
            energy, stops = advice.energy, stops + 1
            if advice.change:
                age, changes = 0, changes + 1
    assert (stops, changes) == (8, 3)


def test_worn_tyres_call_the_car_in_before_the_energy_does():
    race, use = Race(120), Use(97.0, 4.75, 2.78)
    advice = calc.advise(race, use, Now(0.0, 95.0, 57.0, 5000.0, tyre_left=6.4), Stop(), 110, Tyres(0.0, 40))
    assert advice.last == 6 and advice.change and advice.tyres_end
    assert not calc.advise(race, use, Now(0.0, 95.0, 57.0, 5000.0, tyre_left=80.0), Stop(), 110, Tyres(0.0, 90)).change
    no_set = calc.advise(replace(race, tyre_sets=2), use, Now(0.0, 95.0, 57.0, 5000.0, tyre_left=6.4, changes=1), Stop(), 110, Tyres(0.0, 40))
    assert not no_set.change and no_set.last > 6, "no set left: these have to last"


def test_the_overlay_shows_what_the_stop_is_made_of():
    found = figures.Figures(INDY, tank=110.0)
    advice = calc.advise(Race(480), INDY, Now(0.0, 3.0, 2.4, 20000.0, tyre_left=13.0), Stop(), 110, Tyres(0.0, 95))
    lines = [text for text, _ in texts.advice_lines(advice, found)]
    assert len(lines) == 6 and lines[2].endswith("new tyres") and lines[3].startswith("Standing 5") and "refuelling 41 + tyres 12" in lines[3]
    assert lines[4] == "2.17 % per lap · then 5 × 45 · 27 laps"
    i18n.use_language("de")
    assert "Tanken 41 + Reifen 12" in texts.advice_lines(advice, found)[3][0]


# ---------------------------------------------------------------------- measured while driving

STATE = dict(et=0.0, dist=0.0, lap_time=0.0, last_lap_time=0.0, speed=50.0, fuel=80.0, virtual_energy=1.0, session_left=3600.0, session=10, max_laps=0, lap=1,
             lap_serial=1, context_serial=1, hidden=0, invalidated=0, count_lap_flag=2, in_pits=0, wear_fl=1.0, wear_fr=1.0, wear_rl=1.0, wear_rr=1.0)


def driven(rate=2.4, litres_per_s=2.0, change=4, hz=50, repair=0.0, wear=(0.7, 0.5, 0.65, 0.6), laps=5):
    """Laps of 100 s, then 40 s of refuelling and a tyre change after it, one frame every 1/hz s in the pits."""
    from client.overlays.shared import PITS

    tracker, now = SessionTracker(), dict(STATE)
    tracker.track_length = 5000.0
    tracker.feed(SimpleNamespace(**now))
    for lap in range(laps):
        for step in range(1, 101):
            now.update(et=lap * 100.0 + step, lap_time=float(step if step < 100 else 0), last_lap_time=100.0 if lap else 0.0, dist=50.0 * (step % 100),
                       lap_serial=lap + 1 + (step == 100), lap=lap + 1, fuel=now["fuel"] - 0.0278, virtual_energy=now["virtual_energy"] - 0.0475 / 100)
            now.update({name: now[name] - loss / 100 / 100 for name, loss in zip(("wear_fl", "wear_fr", "wear_rl", "wear_rr"), wear)})
            tracker.feed(SimpleNamespace(**now))
    begin = now["et"]
    fuel, energy = now["fuel"], now["virtual_energy"]
    now["hidden"], filling, whole = PITS, 20.0, 20.0 + 3.0 * change + repair
    for step in range(int((whole + 10) * hz)):
        since = step / hz
        standing = 5.0 <= since < 5.0 + whole
        done = min(max(since - 5.0, 0.0), filling)
        now.update(et=begin + since, speed=0.0 if standing else 15.0, fuel=fuel + done * litres_per_s, virtual_energy=energy + done * rate / 100)
        if since >= 5.0 + filling + 3.0 * change and change:
            now.update({name: 1.0 for name in ("wear_fl", "wear_fr", "wear_rl", "wear_rr")[:change]})
        tracker.feed(SimpleNamespace(**now))
    now.update(hidden=0, speed=50.0, et=now["et"] + 0.1)
    tracker.feed(SimpleNamespace(**now))
    return tracker


@pytest.mark.parametrize("hz", [20, 50, 100, 200])
def test_nothing_that_was_filled_in_gets_lost_however_often_lmu_writes(hz):
    """V1.2.0 added up the rises above 0.02 l per frame: at 2 l/s and more than 100 frames a second nothing was left."""
    (stop,) = driven(hz=hz).stops
    assert stop.litres == pytest.approx(40.0, abs=0.1) and stop.energy == pytest.approx(48.0, abs=0.1)
    assert stop.standing == pytest.approx(32.0, abs=0.2) and stop.filling == pytest.approx(20.0, abs=0.2) and stop.tyres == 4


def test_the_tyres_are_watched():
    tracker = driven()
    assert tracker.tyre_changes == 1 and tracker.tyre_age == 0 and tracker.wear() == pytest.approx((0.7, 0.5, 0.65, 0.6), abs=0.02), "of the set before, the new one has no lap"
    before = driven(change=0)
    assert before.tyre_changes == 0 and before.tyre_age == 5 and before.stops[0].tyres == 0
    assert before.tyre_left(before.wear(), 20.0) == pytest.approx((96.5 - 20) / 0.7, abs=2.0), "the front left ends it"
    assert driven(change=2).stops[0].tyres == 2
    assert SessionTracker().wear() is None and SessionTracker().tyre_left((1, 1, 1, 1), 20.0) is None


def test_a_car_whose_wear_lmu_does_not_say():
    from client.overlays.stint import wear_of

    assert wear_of(SimpleNamespace(speed=1.0)) is None and wear_of(SimpleNamespace(wear_fl=math.nan, wear_fr=1.0, wear_rl=1.0, wear_rr=1.0)) is None
    assert wear_of(SimpleNamespace(wear_fl=0.0, wear_fr=0.0, wear_rl=0.0, wear_rr=0.0)) is None
    tracker = SessionTracker()
    for step in range(3):
        tracker.feed(SimpleNamespace(**{name: value for name, value in {**STATE, "et": float(step)}.items() if not name.startswith("wear")}))
    assert tracker.wear() is None


def test_the_refuelling_rate_comes_from_the_cars_own_stops():
    stops = [PitStop(seconds, litres, energy, None, seconds - 3 * tyres, tyres) for energy, litres, seconds, tyres in MEASURED]
    assert figures.refuel_rate(stops, True, 3.0) == pytest.approx(2.4, abs=0.05)
    assert figures.refuel_rate([PitStop(90.0, 82.0, 98.0, None, 41.0, 0)], True, 3.0) is None, "49 s of repairs"
    assert figures.refuel_rate([PitStop(12.0, 0.0, 0.0, None, 0.0, 4)], True, 3.0) is None, "tyres only"
    assert figures.refuel_rate([PitStop(20.0, 50.0, 0.0, None, 20.0, 0)], False, 3.0) == pytest.approx(2.5)
    assert figures.refuel_rate([], True, 3.0) is None


# ---------------------------------------------------------------------- tyres: worked out or typed in

@pytest.mark.parametrize("tread, life", [(20.0, 114), (50.0, 71), (0.0, 142), (95.0, 7)])
def test_the_most_worn_tyre_and_the_tread_allowed_make_the_laps_per_set(tread, life):
    assert figures.tyre_life((0.7, 0.47, 0.69, 0.66), tread) == life
    assert figures.tyre_life(None, tread) is None and figures.tyre_life((0, 0, 0, 0), tread) is None and figures.tyre_life((90.0, 1, 1, 1), tread) == 1


def test_what_the_driver_types_in_beats_the_estimate():
    kept = store.Kept(race=INDY, wear=(0.7, 0.47, 0.69, 0.66), tank=110.0)
    auto = figures.choose(store.Rules(), kept)
    assert auto.tyres.life == 114 and auto.sources["life"] == figures.LAST_RACE and not auto.life_typed
    assert texts.tyre_line(auto) == "Tyres: 114 laps per set down to 20 % tread, estimated: front left loses 0.70 % per lap, most of all four."
    typed = figures.choose(store.Rules(tyre_life=95), kept)
    assert typed.tyres.life == 95 and typed.life_typed and typed.sources["life"] == figures.OWN and texts.tyre_line(typed) == "Tyres: 95 laps per set, typed in."
    unknown = figures.choose(store.Rules(), store.Kept(race=INDY, tank=110.0))
    assert unknown.tyres.life is None and "not known" in texts.tyre_line(unknown)
    assert figures.choose(store.Rules(tread=60.0), kept).tyres.life == 57, "a new threshold is a new plan"


def test_the_wear_of_now_counts_for_the_set_on_the_car():
    tracker = driven(change=0)
    for tread, called in ((20.0, False), (95.0, True)):
        rules = store.Rules(minutes=60.0, tread=tread)
        found = figures.choose(rules, store.Kept(tank=110.0), tracker)
        advice = figures.advice(found, tracker)
        assert advice.tyres_end is called and (advice.last <= 3) is called, (tread, advice)


# ---------------------------------------------------------------------- the files

def test_the_history_of_1_2_0_is_still_read_without_its_wrong_litres(folder):
    entry = {"race": {"lap_time": 97.0, "energy": 4.75, "fuel": 2.78}, "tank": 110.0, "lane": 24.0, "stops": [[22.5, 18.3], [71.8, 41.7]]}
    (folder / store.HISTORY_FILE).write_text(json.dumps({"Monza|499P": entry}), encoding="utf-8")
    kept = store.load_kept("Monza", "499P")
    assert kept.race == Use(97.0, 4.75, 2.78) and kept.lane == 24.0 and kept.stops == () and kept.wear is None
    store.keep("Monza", "499P", True, None, None, [], [store.KeptStop(82.0, 52.4, 98.8, 40.2, 4)], (0.71234, 0.5, 0.6, 0.6))
    kept = store.load_kept("Monza", "499P")
    assert kept.stops == ((82.0, 52.4, 98.8, 40.2, 4),) and kept.wear == (0.712, 0.5, 0.6, 0.6)
    assert store.kept_of({"wear": [1, 2, 3], "stops": [[1, 2, 3, 4, "x"], [1, 2, 3, 4, 9]]}) == store.Kept()


def test_the_rules_of_1_2_0_are_still_read(folder):
    (folder / store.RULES_FILE).write_text(json.dumps({"minutes": 480.0, "least_stop": 54.0, "tyre_life": 95, "tyre_sets": 5}), encoding="utf-8")
    rules = store.load_rules()
    assert (rules.minutes, rules.least_stop, rules.tyre_life, rules.tyre_sets, rules.tread) == (480.0, 54.0, 95, 5, 20.0)
    store.save_rules(replace(rules, tread=35.0))
    assert store.load_rules().tread == 35.0


# ---------------------------------------------------------------------- words

def test_every_stop_shows_its_parts():
    found = figures.choose(store.Rules(minutes=480.0, tyre_sets=5, tyre_life=95, least_stop=54.0), store.Kept(race=INDY, tank=110.0))
    plan = best(figures.plans(found))
    titles, rows = texts.service_table(plan, found)
    assert len(titles) == 9 and all(len(row) == 9 for row in rows)
    second = dict(zip(titles, rows[1]))
    assert (second["Refuelling"], second["Tyres"], second["Waiting"], second["Standing"], second["In total"]) == ("41 s", "new · 12 s", "1 s", "54 s", "79 s")
    assert rows[0][titles.index("Tyres")] == "keep"
    without = replace(found, stop=replace(found.stop, least=0.0))
    assert "Waiting" not in texts.service_table(best(figures.plans(without)), without)[0]
    assert texts.stint_line(figures.plans(found), found) == "Longest stint: 45 laps, limited by energy. 100 % ÷ 2.17 % = 46.08 laps, minus 0.3 in reserve."


@pytest.mark.parametrize("language", ["de", "en"])
def test_the_table_of_the_stops_fits_into_the_window(tmp_path, language):
    from tests.client.test_v106_window import run_window

    run_window(tmp_path, f"""
        i18n.use_language({language!r})
        from client.gui.strategy_window import BAR_WIDTH, StrategyWindow
        from client.strategy import store
        from client.strategy.calc import Use
        from client.strategy.service import StrategyService
        store.keep("Indianapolis Road Course", "BMW M Hybrid V8", True, Use(77.5, 2.17, 1.74), 110.0, [], [], (0.72, 0.47, 0.69, 0.66))
        store.save_rules(store.Rules(minutes=480.0, tyre_sets=5, least_stop=54.0))
        app = make()
        window = StrategyWindow(app, StrategyService()); settle(app, 200)
        window.pick.current(0); window._picked(); settle(app, 300)
        assert len(window.details.winfo_children()) == 9 * 9, "eight stops and the titles"
        assert window.details.winfo_reqwidth() <= window.px(BAR_WIDTH + 14), window.details.winfo_reqwidth()
        assert "111" in window.tyres["text"] and window._fields["tread"].get() == "20" and window._fields["tyre_life"].get() == ""
        window._fields["tyre_life"].set("95"); window._typed(); settle(app, 200)
        assert "95" in window.tyres["text"], "typed in beats the estimate"
        window._fields["tyre_life"].set(""); window._fields["tread"].set("60"); window._typed(); settle(app, 200)
        assert "55" in window.tyres["text"], "worked out again with every change"
        window.dialog.close(); settle(app, 100)
        print("WINDOW-OK")
    """)


def test_the_live_answer_is_not_worked_out_too_often(monkeypatch):
    from client.strategy import live

    clock, asked = SimpleNamespace(now=0.0), []
    monkeypatch.setattr(live.time, "monotonic", lambda: clock.now)

    def slow(found, tracker):
        asked.append(clock.now)
        clock.now += 0.3
        return "advice"
    monkeypatch.setattr(live.figures_module, "advice", slow)
    strategy = live.LiveStrategy()
    monkeypatch.setattr(type(strategy.tracker), "race", property(lambda self: True))
    first = strategy.advice()
    assert first[0] == "advice" and strategy.advice() is first and len(asked) == 1
    clock.now = 6.1
    strategy.advice()
    assert len(asked) == 2, "again after twenty times as long as it took"
