"""V1.2: the stint and energy calculator (client/strategy/): arithmetic, measuring while driving, files, website, words."""
from __future__ import annotations

import json
import math
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

from client import config, i18n
from client.strategy import calc, figures, store, texts, website
from client.strategy.calc import Now, Race, Stop, Tyres, Use
from client.strategy.tracker import SessionTracker

RICARD, MONZA, LE_MANS = Use(98.0, 4.32, 2.78), Use(97.0, 4.75, 2.78), Use(238.0, 7.65, 6.63)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "client_config.json")
    i18n.use_language("en")
    return tmp_path


def best(result):
    return next(plan for plan in result.plans if plan.best)


# ---------------------------------------------------------------------- the plans

@pytest.mark.parametrize("use", [RICARD, MONZA])
def test_two_real_one_hour_races_need_the_stop_that_was_made(use):
    """The calculator of the website said 0 stops for both: it knew the fuel (110 l), but not the energy."""
    result = calc.plans(Race(60), use, tank=110)
    assert best(result).stops == 1 and result.limit == "energy"
    assert all(plan.stops >= 1 for plan in result.plans)


def test_le_mans_24_hours_has_a_plan_and_says_what_the_13_lap_stints_need():
    result = calc.plans(Race(24 * 60), LE_MANS, tank=100)
    assert result.stint == 12 and best(result).stops >= 28 and sum(best(result).stints) == best(result).laps
    # the real race was driven in stints of 13 laps
    assert result.saving.stops == best(result).stops - 1 and result.saving.energy == pytest.approx(100 / 13.3) and result.saving.share < 0.02
    assert result.saving.laps == 7 * 13, "only the stints that get longer, not all 355 laps"
    assert not result.saving.pays and result.saving.bare == pytest.approx(100 / 7.65 - 13)
    assert "without saving" in texts.saving_lines(result.saving, LE_MANS, 29)[1]


def drive(race, use, tank, plan):
    """Drives a plan lap by lap. The levels at the finish."""
    energy, fuel, lap = plan.start_energy, plan.start_fuel, 0
    services = {service.lap: service for service in plan.services}
    for lap in range(1, plan.laps + 1):
        energy = None if energy is None else energy - use.energy
        fuel = None if fuel is None else fuel - use.fuel
        assert (energy is None or energy >= -1e-6) and (fuel is None or fuel >= -1e-6), (lap, energy, fuel)
        if lap in services:
            service = services[lap]
            if energy is not None:
                assert energy - 1e-6 <= service.energy <= 100 + 1e-6
                energy = service.energy
            if fuel is not None:
                assert service.litres == pytest.approx(service.fuel - fuel, abs=1e-6) and service.fuel <= tank + 1e-6
                fuel = service.fuel
    return energy, fuel


def test_every_plan_can_be_driven_and_its_windows_hold():
    rng = random.Random(5)
    seen = 0
    for _ in range(400):
        use = Use(rng.uniform(60, 240), rng.choice((None, rng.uniform(2, 9))), rng.uniform(1.5, 7))
        tank = rng.uniform(60, 120)
        race = Race(rng.choice((None, rng.uniform(20, 1440))), None, rng.choice((0, 0, 1, 3)), rng.choice((None, None, rng.uniform(40, 120))),
                    reserve=rng.choice((0.0, 0.3, 1.0)))
        race = race if race.minutes else replace(race, laps=rng.randint(5, 300))
        result = calc.plans(race, use, Stop(), tank, Tyres(rng.choice((0.0, 0.05)), None))
        if result.problem:
            continue
        assert sum(plan.best for plan in result.plans) == 1 and best(result).behind == 0
        for plan in result.plans:
            seen += 1
            assert len(plan.stints) == plan.stops + 1 and sum(plan.stints) == plan.laps and max(plan.stints) <= result.stint
            drive(race, use, tank, plan)
            if race.timed:
                assert plan.time >= race.minutes * 60 - 1e-6, "the finish line is crossed after the clock ran out"
            for index, service in enumerate(plan.services):
                assert service.first <= service.lap <= service.last
                rest = plan.laps - service.first
                assert rest <= (plan.stops - index) * result.stint or service.first == index + 1
                assert service.last <= (index + 1) * result.stint
    assert seen > 500


def test_race_over_laps_with_what_the_rules_prescribe():
    use = Use(100.0, None, 3.0)
    assert best(calc.plans(Race(laps=60), use, tank=90)).stops == 2
    assert best(calc.plans(Race(laps=20), use, tank=90)).stops == 0
    assert best(calc.plans(Race(laps=20, min_stops=2), use, tank=90)).stops == 2
    assert best(calc.plans(Race(laps=20, max_stint_minutes=20), use, tank=90)).stints == (10, 10)
    changed = best(calc.plans(Race(laps=20, tyre_change=True), use, tank=90))
    assert changed.stops == 1 and changed.services[0].change
    dry = calc.plans(Race(laps=60, refuelling=False), use, tank=90)
    assert not dry.plans and dry.problem == "no_fuel"
    assert best(calc.plans(Race(laps=28, refuelling=False, min_stops=1), use, tank=90)).services[0].litres == 0


def test_tyres_are_changed_when_it_pays_off_and_when_they_are_worn():
    use, race = Use(100.0, 5.0, 3.0), Race(laps=76)
    apart = Stop()
    assert not any(service.change for service in best(calc.plans(race, use, apart, 100, Tyres(0.0))).services)
    assert all(service.change for service in best(calc.plans(race, use, apart, 100, Tyres(0.2))).services)
    worn = best(calc.plans(race, use, apart, 100, Tyres(0.0, 40)))
    assert [service.change for service in worn.services].count(True) == 1, "two stints on a set"
    assert calc.plans(replace(race, tyre_sets=1), use, apart, 100, Tyres(0.0, 40)).problem == "tyres"


def test_the_standing_time_fits_the_stops_that_were_measured():
    for litres, seconds in ((22.5, 18.3), (23.2, 18.8), (71.3, 40.5), (71.8, 41.7)):
        assert Stop().standing(litres, 0, False) == pytest.approx(seconds, abs=1.2)
    assert Stop().standing(0, 0, False) == 0 and Stop(least=60).standing(10, 0, True) == 60
    assert Stop().standing(22, 0, True) == pytest.approx(18 + 12), "3 s per tyre on top of the refuelling"
    assert Stop().standing(0, 0, True) == 12 and Stop(count=2).standing(22, 0, True) == pytest.approx(18 + 6)


@pytest.mark.parametrize("race, use, tank, problem", [
    (Race(60), Use(0.0, 4.0, 2.0), 100, "lap_time"), (Race(), MONZA, 100, "length"), (Race(60), Use(97.0, None, 2.0), None, "use"),
    (Race(60), Use(97.0, 90.0, 2.0), 100, "short")])
def test_what_is_missing_is_said(race, use, tank, problem):
    result = calc.plans(race, use, tank=tank)
    assert result.problem == problem and not result.plans and problem in texts.PROBLEMS


# ---------------------------------------------------------------------- while driving

def test_enough_to_the_finish_and_not():
    race = Race(60)
    yes = calc.advise(race, MONZA, Now(0.5, 95.0, 57.0, 1780.0), tank=110)
    assert (yes.lines, yes.stops) == (19, 0) and yes.spare == pytest.approx(20 - 18.5) and yes.may_use == pytest.approx(95 / 18.8)
    no = calc.advise(race, MONZA, Now(0.5, 50.0, 30.0, 1780.0), tank=110)
    assert no.stops == 1 and (no.first, no.last) == (1, 10) and no.at == 1
    assert no.energy == pytest.approx((no.lines - 1 + 1.3) * 4.75), "the rest, the reserve and one lap more"
    assert calc.advise(race, MONZA, Now(0.2, 3.0, 30.0, 1780.0), tank=110).empty
    assert calc.advise(race, Use(97.0), Now(0.2, 3.0, 30.0, 1780.0), tank=110) is None


def test_the_window_opens_when_one_filling_is_enough_for_the_rest():
    advice = calc.advise(Race(60), MONZA, Now(0.0, 99.0, 58.0, 3500.0), tank=110)
    assert advice.stops == 1 and advice.lines - advice.first <= 20 and advice.lines - (advice.first - 1) > 20 and advice.last == 20
    assert advice.at > 1 and texts.advice_lines(advice, SimpleNamespace(use=MONZA))[1][0] == f"Pit in {advice.first} to {advice.last} laps"


def test_a_whole_race_driven_by_the_advice_never_runs_dry_and_makes_no_stop_too_many():
    for use, minutes in ((MONZA, 60), (RICARD, 60), (LE_MANS, 360), (Use(78.0, None, 2.7), 360)):
        race, stop, tank = Race(minutes), Stop(), 110
        planned = best(calc.plans(race, use, stop, tank)).stops
        energy, fuel, clock, stops, laps = 100.0 if use.energy else None, 100 * use.fuel / use.energy if use.energy else tank, 0.0, 0, 0
        while clock < minutes * 60:
            advice = calc.advise(race, use, Now(0.0, energy, fuel, minutes * 60 - clock, None, stops), stop, tank)
            assert not advice.empty
            clock += use.lap_time
            laps += 1
            energy = None if energy is None else energy - use.energy
            fuel -= use.fuel
            assert (energy is None or energy > -1e-6) and fuel > -1e-6
            if advice.stops and advice.last == 1:
                clock += stop.lane + stop.standing(advice.litres, 0, False)
                energy, fuel, stops = advice.energy, advice.fuel, stops + 1
        assert stops == planned, (use, minutes)


def test_a_race_over_laps_counts_lines():
    advice = calc.advise(Race(), Use(100.0, None, 3.0), Now(0.5, None, 30.0, None, 5), tank=90)
    assert (advice.lines, advice.stops) == (5, 0) and advice.spare == pytest.approx(5.5)


# ---------------------------------------------------------------------- measured

STATE = dict(et=0.0, dist=0.0, lap_time=0.0, last_lap_time=0.0, speed=50.0, fuel=80.0, virtual_energy=1.0, session_left=3600.0, session=10, max_laps=0,
             lap=1, lap_serial=1, context_serial=1, hidden=0, invalidated=0, count_lap_flag=2, in_pits=0)


def race_with_a_stop(tracker, session=10, lane=24.0, standing=18.3, litres=22.5):
    """Five laps of 100 s, a stop behind the line, two more laps. 0.1 s per frame."""
    from client.overlays.shared import OUT_LAP, PITS

    tracker.track_length = 5000.0
    et, serial, fuel, energy = 0.0, 1, 80.0, 1.0
    tracker.feed(SimpleNamespace(**{**STATE, "session": session}))

    def lap(seconds, visit=False):
        nonlocal et, serial, fuel, energy
        begin, last = et, lap.last
        for step in range(1, int(round(seconds * 10)) + 1):
            now, hidden, speed = step / 10, 0, 50.0
            if visit and 5.0 <= now < 5.0 + lane + standing + 10:
                hidden = PITS
                if 12.0 <= now < 12.0 + standing:
                    speed = 0.0
                    if 14.0 <= now < 14.0 + 10:
                        fuel += litres / 100
                        energy += 0.35 / 100
            elif visit and now >= 5.0:
                hidden = OUT_LAP
            fuel -= 2.78 / (seconds * 10)
            energy -= 0.0475 / (seconds * 10)
            tracker.feed(SimpleNamespace(**{**STATE, "session": session, "et": begin + now, "dist": 5000.0 * now / seconds, "lap_time": now, "last_lap_time": last,
                                            "speed": speed, "fuel": fuel, "virtual_energy": energy, "lap": serial, "lap_serial": serial, "hidden": hidden,
                                            "session_left": 3600.0 - begin - now}))
        et, serial, lap.last = begin + seconds, serial + 1, seconds
    lap.last = 0.0
    for _ in range(5):
        lap(100.0)
    lap(100.0 + lane + standing, visit=True)
    lap(100.0)
    lap(100.0)
    return tracker


def test_consumption_and_the_cost_of_a_stop_are_measured():
    tracker = race_with_a_stop(SessionTracker())
    use = tracker.use()
    assert use.lap_time == pytest.approx(100.0, abs=0.05) and use.energy == pytest.approx(4.75, abs=0.02) and use.fuel == pytest.approx(2.78, abs=0.01)
    (stop,) = tracker.stops
    assert stop.standing == pytest.approx(18.3, abs=0.15) and stop.litres == pytest.approx(22.5, abs=0.4) and stop.energy == pytest.approx(35, abs=1)
    assert stop.lane == pytest.approx(24.0, abs=0.5), "without the standing"
    now = tracker.now()
    assert now.done == pytest.approx(1.0) and now.stops == 1 and now.energy == pytest.approx(tracker.state.virtual_energy * 100) and now.stint_s > 200


def test_outside_a_race_nothing_is_a_stop():
    tracker = race_with_a_stop(SessionTracker(), session=1)
    assert not tracker.stops and len(tracker.laps) >= 5 and not tracker.race


def test_the_start_and_the_garage_are_no_stops():
    from client.overlays.shared import MENU, PITS

    tracker = SessionTracker()
    for step in range(200):                              # waiting for the start in the pit lane
        tracker.feed(SimpleNamespace(**{**STATE, "et": step / 10, "speed": 0.0, "hidden": PITS, "lap": 0}))
    tracker.feed(SimpleNamespace(**{**STATE, "et": 20.0}))
    assert not tracker.stops
    for step in range(100):                              # back to the garage from the track
        tracker.feed(SimpleNamespace(**{**STATE, "et": 21 + step / 10, "speed": 0.0, "hidden": PITS | MENU}))
    tracker.feed(SimpleNamespace(**{**STATE, "et": 40.0}))
    assert not tracker.stops


def test_laps_from_the_live_position_are_counted_like_in_the_stint_overlay():
    from tests.client.overlay_laps import Car, pair

    fast = pair("close")[1]
    car, tracker = Car(session=10), SessionTracker()
    for state in car.run_up(fast):
        tracker.feed(state)
    for _ in range(3):
        for state in car.lap(fast, burn=3.0, drain=0.025):
            tracker.feed(state)
    for state in car.lap(fast):
        tracker.feed(state)
    assert len(tracker.laps) == 3 and tracker.use().fuel == pytest.approx(3.0, abs=0.01) and tracker.use().energy == pytest.approx(2.5, abs=0.01)


# ---------------------------------------------------------------------- which figure counts, and the files

def test_energy_never_comes_from_the_website_and_no_plan_is_made_by_fuel_alone():
    found = figures.choose(store.Rules(), store.Kept(), website=figures.Website(97.0, 2.78, 110.0, 24.0, 5, has_energy=True))
    assert found.use == Use(97.0, None, 2.78) and found.sources["energy"] == figures.MISSING and found.sources["fuel"] == figures.WEBSITE
    assert found.energy_missing and figures.plans(found).problem == "energy"
    lmp3 = figures.choose(store.Rules(), store.Kept(), website=figures.Website(97.0, 2.78, 110.0, 24.0, 5))
    assert not lmp3.energy_missing and figures.plans(lmp3).plans


def test_the_order_of_the_sources():
    kept = store.Kept(race=Use(98.0, 4.75, 2.8), practice=Use(97.0, 3.5, 2.7), lane=22.0)
    practice = SessionTracker()
    practice.laps = [SimpleNamespace(time=96.0, energy=3.4, fuel=2.6)] * 2
    practice.state = SimpleNamespace(**{**STATE, "session": 1})
    found = figures.choose(store.Rules(), kept, practice)
    assert (found.use.lap_time, found.use.fuel) == (96.0, 2.6) and found.use.energy == 4.75, "practice says too little about the energy of a race"
    assert not figures.energy_from_practice(found, practice)
    assert figures.energy_from_practice(figures.choose(store.Rules(), replace(kept, race=None), practice), practice)
    practice.state.session = 10
    assert figures.choose(store.Rules(), kept, practice).use.energy == 3.4, "the race itself counts"
    own = store.Rules(own={"energy": 5.0}, own_for="here")
    assert figures.choose(own, kept, practice, key="here").use.energy == 5.0 and figures.choose(own, kept, practice, key="there").use.energy == 3.4
    assert found.sources["lane"] == figures.LAST_RACE and found.stop.lane == 22.0 and found.sources["tyre"] == figures.STANDARD


def test_the_fixed_part_of_a_stop_is_learned_without_the_repairs():
    assert figures.refuel_base([]) == 8.0
    assert figures.refuel_base([(22.0, 16.0), (44.0, 26.0), (22.0, 90.0), (0.0, 12.0)]) == pytest.approx(6.0)


def test_what_was_measured_is_kept_and_read_again(folder):
    store.keep("Monza", "499P", True, Use(97.0, 4.75, 2.78), 110.0, [24.0], [(22.5, 18.3)])
    store.keep("Monza", "499P", False, Use(96.0, 3.5, 2.7), 110.0, [], [])
    store.keep("Spa", "499P", False, Use(130.0, 5.0, 3.5), 110.0, [], [])
    kept = store.load_kept("Monza", "499P")
    assert kept.race == Use(97.0, 4.75, 2.78) and kept.practice.energy == 3.5 and kept.lane == 24.0 and kept.stops == ((22.5, 18.3),)
    assert store.combinations() == [("Spa", "499P"), ("Monza", "499P")] and store.load_kept("Monza", "?") == store.Kept()
    for index in range(70):
        store.keep(f"Track {index}", "car", False, Use(97.0), None, [], [])
    assert len(store.combinations()) == store.KEEP_COMBINATIONS
    (folder / store.HISTORY_FILE).write_text("[broken", encoding="utf-8")
    assert store.load_kept("Monza", "499P") == store.Kept() and store.combinations() == []


def test_rules_survive_the_file_and_nonsense_does_not(folder):
    rules = store.Rules(None, 40, 2, 65.0, True, 3, False, 0.5, 2, 60.0, 25, {"energy": 4.8}, "Monza|499P")
    store.save_rules(rules)
    assert store.load_rules() == rules
    (folder / store.RULES_FILE).write_text(json.dumps({"minutes": "x", "laps": -3, "min_stops": True, "reserve": 99, "own": {"energy": 0, "other": 1}}), encoding="utf-8")
    assert store.load_rules() == store.Rules()


def test_the_overlay_process_sees_new_files(folder):
    clock = SimpleNamespace(now=0.0)
    files = store.Files(lambda: clock.now)
    assert files.look("Monza", "499P") and files.rules == store.Rules()
    store.save_rules(store.Rules(minutes=90.0))
    assert not files.look("Monza", "499P"), "not with every picture"
    clock.now = store.LOOK_AGAIN_S
    assert files.look("Monza", "499P") and files.rules.minutes == 90.0


def test_the_answer_of_the_website():
    body = {"lap_time": 97.0, "fuel_per_lap_l": 2.78, "fuel_capacity_l": 110, "pit_lane_s": 24.1, "pit_stops": 7, "has_energy": True,
            "rule_sets": [{"id": 1, "name": "6h", "rules": {"race_minutes": 360, "min_pit_stops": 2, "tyre_change_s": 14, "refuelling": True}}, {"rules": 3}]}
    asked = []

    def get(url, **options):
        asked.append((url, options))
        return SimpleNamespace(status_code=200, json=lambda: body)
    account = SimpleNamespace(api_url="https://garage16.de", auth_token="token")
    found = website.fetch(account, {"track_name": "Monza"}, get)
    assert found.lap_time == 97.0 and found.lane == 24.1 and found.has_energy and len(found.rule_sets) == 1
    assert asked[0][0].endswith("/api/v1/stints/averages") and asked[0][1]["headers"] == {"Authorization": "Bearer token"} and not asked[0][1]["allow_redirects"]
    rules = website.apply_rule_set(store.Rules(own={"energy": 4.8}, own_for="k"), found.rule_sets[0])
    assert (rules.minutes, rules.min_stops, rules.own) == (360.0, 2, {"energy": 4.8, "tyre": 3.5})
    assert website.fetch(account, {}, lambda *a, **k: SimpleNamespace(status_code=404)) is None
    assert website.website_of({"lap_time": "x", "rule_sets": 5}) == figures.Website() == website.website_of(None)


# ---------------------------------------------------------------------- the service

def service_after_a_session(asked):
    from client.strategy.service import StrategyService
    from tests.client.overlay_laps import pair

    service = StrategyService(read_config=lambda: "account", fetch=lambda account, names: asked.append(names) or figures.Website(lane=21.0))
    lap = pair("close")[1]
    session = SimpleNamespace(track_name=b"Monza", session=1, lap_dist=lap.length, session_time_remaining=900.0, max_laps=0)
    clock, fuel = 100.0, 80.0
    for round_ in range(4):
        for moment in range(0, int(lap.lap_time * 50), 5):
            share = moment / 50 / lap.lap_time
            clock += 0.1
            fuel -= 0.003
            tele = SimpleNamespace(elapsed_time=clock, vehicle_name=b"AF Corse", vehicle_model=b"Ferrari 499P", fuel_capacity=110.0, fuel=fuel, virtual_energy=0.9 - round_ * 0.05,
                                   local_vel=SimpleNamespace(x=0.0, y=0.0, z=-lap.length / lap.lap_time), pos=SimpleNamespace(x=0, y=0, z=0), engine_rpm=1, gear=4,
                                   unfiltered_throttle=1, unfiltered_brake=0, unfiltered_clutch=0, unfiltered_steering=0, lap_number=round_ + 1)
            scoring = SimpleNamespace(lap_dist=share * lap.length, in_pits=False, last_lap_time=0.0, count_lap_flag=2, veh_filename=b"51.VEH", vehicle_class=b"Hyper")
            service.frame(SimpleNamespace(telemetry=tele, scoring=scoring, session=session))
    return service


def test_the_service_measures_saves_and_asks_once():
    asked = []
    service = service_after_a_session(asked)
    assert service._errors == 0 and (service.track, service.car, service.tank) == ("Monza", "Ferrari 499P", 110.0) and service.connected
    service.work()
    service.work()
    assert len(asked) == 1 and asked[0] == {"track_name": "Monza", "car_name": "AF Corse", "veh_file": "51.VEH", "vehicle_model": "Ferrari 499P"}
    kept = store.load_kept("Monza", "Ferrari 499P")
    assert kept.practice.fuel > 0 and kept.race is None and kept.tank == 110.0
    found = service.figures()
    assert found.stop.lane == 21.0 and found.sources["lane"] == figures.WEBSITE and found.sources["lap_time"] == figures.SESSION
    assert service.advice(found) is None, "practice"
    service.pick("Spa", "x")
    assert service.track == "Monza", "LMU says where the car is"


def test_a_broken_frame_never_reaches_the_recording():
    from client.strategy.service import MAX_ERRORS, StrategyService

    service = StrategyService()
    for _ in range(MAX_ERRORS + 5):
        service.frame(object())
    assert service._errors == MAX_ERRORS


def test_without_the_game_a_track_of_before_can_be_chosen():
    from client.strategy.service import StrategyService

    store.keep("Monza", "499P", True, MONZA, 110.0, [24.0], [])
    service = StrategyService()
    service.pick("Monza", "499P")
    found = service.figures()
    assert found.use == MONZA and found.sources["energy"] == figures.LAST_RACE and best(figures.plans(found)).stops == 1


# ---------------------------------------------------------------------- words

def test_words_of_a_plan():
    result = calc.plans(Race(60), MONZA, tank=110)
    row = texts.plan_row(best(result))
    assert row[:3] == ("1", "37", "19 · 18") and row[3].endswith(" %") and row[4] == "fastest"
    line = texts.service_rows(best(result))[0]
    assert line[:3] == ("1", "19", "17–20") and line[3].startswith("92 % · ") and line[4] == "keep"
    assert texts.stint_list((13,) * 5 + (12,) * 7) == "5 × 13 · 7 × 12" and texts.stint_line(result) == "Longest stint: 20 laps, limited by energy."
    long = best(calc.plans(Race(1440), LE_MANS, tank=100))
    assert len(texts.service_rows(long)) == texts.STOPS_SHOWN and texts.service_rows(long)[-2][0] == "…"
    assert texts.ratio_line(MONZA) == "Fuel ratio in the pit menu: at least 0.59"
    shares = texts.share_of_race(best(result))
    assert shares[0][0] == 0 and shares[-1][1] == pytest.approx(1) and sum(count for _, _, count in shares) == 37


def test_words_while_driving():
    found = SimpleNamespace(use=MONZA)

    def lines(**now):
        return [text for text, _ in texts.advice_lines(calc.advise(Race(60), MONZA, Now(**now), tank=110), found)]
    assert lines(done=0.5, energy=95.0, fuel=57.0, left_s=1780.0)[1:3] == ["Enough to the finish", "1.5 laps spare"]
    window = lines(done=0.5, energy=50.0, fuel=30.0, left_s=1780.0)
    assert window[1] == "Pit window open, at the latest in 10 laps" and window[2].startswith("Now: fill up to 92 % · ")
    assert lines(done=0.5, energy=4.0, fuel=30.0, left_s=1780.0)[1] == "Pit at the end of this lap"
    assert lines(done=0.1, energy=2.0, fuel=30.0, left_s=1780.0)[1] == "Pit now: not enough for this lap"
    i18n.use_language("de")
    assert lines(done=0.5, energy=95.0, fuel=57.0, left_s=1780.0)[0] == "Reicht für 20,0 Runden · noch 19 Runden"


@pytest.mark.parametrize("text, value", [("4,75", 4.75), ("4.75", 4.75), ("1:48.9", 108.9), (" 90 ", 90), ("", None), ("x", None), ("-3", None), ("nan", None)])
def test_what_the_driver_types(text, value):
    assert texts.parse(text) == (None if value is None else pytest.approx(value))


def test_saving_fuel_is_only_recommended_when_it_is_realistic_and_pays_off():
    race = Race(83)
    easy = calc.plans(race, Use(97.0, 3.9, 2.78), tank=110)                    # 25 laps per filling, 26 needed for one stop less
    assert best(easy).stops == 2 and easy.saving.stops == 1 and easy.saving.pays and easy.saving.net == pytest.approx(easy.saving.gain - easy.saving.price)
    head, text = texts.saving_lines(easy.saving, Use(97.0, 3.9, 2.78), 2)
    assert head == "Saving fuel pays off: one whole stint less, 1 instead of 2 stops" and "instead of 3.90 %" in text and "faster" in text
    hard = calc.plans(race, Use(97.0, 4.3, 2.78), tank=110)
    assert hard.saving.share > calc.REALISTIC and not hard.saving.pays and "not realistic" in texts.saving_lines(hard.saving, Use(97.0, 4.3, 2.78), 2)[0]
    dear = calc.plans(race, Use(97.0, 3.9, 2.78), tank=110, price=2.0)
    assert dear.saving.realistic and not dear.saving.pays and "does not pay off" in texts.saving_lines(dear.saving, Use(97.0, 3.9, 2.78), 2)[0]


def test_the_overlay_speaks_of_saving_only_when_it_pays_off():
    race, use = Race(60), MONZA

    def last(energy, left):
        return texts.advice_lines(calc.advise(race, use, Now(0.0, energy, 110.0, left), tank=110), SimpleNamespace(use=use))[4]
    assert last(92.0, 1900.0)[0].startswith("Save fuel: at most 4.5") and last(92.0, 1900.0)[1] == "good"
    assert last(60.0, 1900.0) == ("", "good") and last(97.0, 1500.0) == ("", "")


def test_the_length_of_a_race():
    assert [texts.parse_minutes(text) for text in ("90", "1:30", "24:00", "6h", "1,5h", "h")] == [90, 90, 1440, 360, 90, None]
    assert texts.shown(60.0, 1) == "60" and texts.shown(0.3, 2) == "0.3" and texts.shown(None, 1) == "" and texts.shown(100.0, 0) == "100"
    assert math.isfinite(texts.parse("1e3"))


# ---------------------------------------------------------------------- the window (needs Tk and Xvfb)

@pytest.mark.parametrize("language", ["de", "en"])
def test_the_window(tmp_path, language):
    from tests.client.test_v106_window import run_window

    run_window(tmp_path, f"""
        i18n.use_language({language!r})
        from client.gui.strategy_window import StrategyWindow
        from client.strategy import store
        from client.strategy.calc import Use
        from client.strategy.service import StrategyService
        store.keep("Monza", "499P", True, Use(97.0, 4.75, 2.78), 110.0, [24.0], [])
        app = make()
        service = StrategyService()
        window = StrategyWindow(app, service); settle(app, 200)
        assert window.problem["text"] and not window.table.winfo_children()
        window.pick.current(0); window._picked(); settle(app, 200)
        assert not window.problem["text"] and window._fields["energy"].get().startswith("4") and len(window.bar.find_all()) >= 2
        window._fields["energy"].set("4.5"); window._typed(); settle(app, 100)
        assert service.rules.own == {{"energy": 4.5}}
        window._measured(); assert service.rules.own == {{}}; settle(app, 200)
        for w in walk(window.dialog.body):
            if isinstance(w, (ttk.Label, ttk.Button, ttk.Checkbutton)) and w.winfo_viewable():
                assert w.winfo_width() >= w.winfo_reqwidth(), w.cget("text")
        window.dialog.close(); settle(app, 100)
        print("WINDOW-OK")
    """)
