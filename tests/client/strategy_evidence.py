"""strategy_evidence.py — how sure is it that no plan is faster? The numbers, worked out again by whoever wants to know (V1.2.1.1):

    python -m tests.client.strategy_evidence                 a few minutes
    python -m tests.client.strategy_evidence --times 10      ten times as many races

Every check is given a seed and a number of races and says what it found; test_v1211_strategy.py runs the same ones with fewer races."""

from __future__ import annotations

import argparse
import collections
import random
import sys
import time
import tracemalloc
from unittest import mock

from client.strategy import calc, solver as solver_module
from client.strategy.solver import Unsolved, Work
from tests.client import strategy_cases as cases, strategy_reference as reference

SAME = 1e-6                                              # seconds


class Tally:
    def __init__(self, name: str, seed: int):
        self.name, self.seed, self.counts, self.wrong = name, seed, collections.Counter(), []
        self.absolute = self.relative = 0.0

    def compare(self, seconds: float, expected: float) -> bool:
        difference = abs(seconds - expected)
        self.absolute = max(self.absolute, difference)
        self.relative = max(self.relative, difference / max(abs(expected), 1.0))
        return difference <= SAME

    def note(self, right: bool, *what) -> None:
        self.counts["the same" if right else "DIFFERENT"] += 1
        if not right:
            self.wrong.append(what)

    def __str__(self) -> str:
        right, wrong = self.counts["the same"], self.counts["DIFFERENT"]
        more = "".join(f", {count} {what}" for what, count in sorted(self.counts.items()) if what not in ("the same", "DIFFERENT"))
        return f"{self.name} (seed {self.seed}): {right} right, {wrong} WRONG{more}; largest difference {self.absolute:.1e} s, relative {self.relative:.1e}"


def reference_itself(seed: int, number: int) -> Tally:
    """The reference against the list of every single plan."""
    rng, tally = random.Random(seed), Tally("reference against every single plan", seed)
    while tally.counts["the same"] + tally.counts["DIFFERENT"] < number:
        case = cases.running(rng, 6) if rng.random() < 0.5 else cases.whole(rng, 6)
        laps, stops = case.laps or rng.randint(2, 6), rng.randint(0, 2)
        if case.tank > 9 or stops >= laps:
            continue
        found, expected = reference.least_time_lost(case, laps, stops), reference.tried_one_by_one(case, laps, stops)
        if expected is None or found is None:
            tally.counts["no plan possible"] += 1
            tally.note(found is expected, case, laps, stops, found, expected)
        else:
            tally.note(tally.compare(found[0], expected[0]) and tally.compare(found[1], expected[1]), case, laps, stops, found, expected)
    return tally


def one_number_of_stops(seed: int, number: int) -> Tally:
    """The solver: so many laps, so many stops."""
    rng, tally = random.Random(seed), Tally("solver, laps and stops given", seed)
    for _ in range(number):
        case = cases.whole(rng)
        laps = case.laps or rng.randint(2, 9)
        stops = rng.randint(0, min(4, laps - 1))
        solver = cases.as_solver(case, laps, stops)
        found, expected = solver.best(), reference.least_time_lost(case, laps, stops)
        if expected is None or found is None:
            tally.counts["no plan possible"] += 1
            tally.note(found is expected, case, laps, stops, found, expected)
            continue
        there = reference.of_plan(case, found.stints, found.changes)     # can it be driven, and does it take as long as it says?
        right = there is not None and tally.compare(found.rank, expected[0]) and tally.compare(there[0], found.rank) and not found.gap
        tally.note(right and solver.least() <= expected[0] + SAME and expected[0] <= solver.most() + SAME, case, laps, stops, found, expected)
    return tally


def equally_fast(seed: int, number: int) -> Tally:
    """Of equally fast plans always the one the rule names."""
    rng, tally = random.Random(seed), Tally("the preferred one of equally fast plans", seed)
    while sum(tally.counts[key] for key in ("the same", "DIFFERENT")) < number:
        case = cases.whole(rng, 8)
        laps, stops = case.laps or rng.randint(2, 8), rng.randint(1, 3)
        plans = reference.equally_fast(case, laps, stops) if stops < laps else []
        if len(plans) < 2:
            continue
        # what is missing, then the longer next stint, and at every stop the old tyres rather than new ones
        expected = min(plans, key=lambda plan: (plan[2], -plan[0][0], [(-count, change) for count, change in zip(plan[0][1:], plan[1])]))
        found = cases.as_solver(case, laps, stops).best()
        tally.counts["plans to choose from"] += len(plans)
        tally.note((found.stints, found.changes) == expected[:2], case, laps, stops, found, expected)
    return tally


def _the_same(tally: Tally, case, found, expected) -> None:
    """`found`, `expected`: (seconds to compare by, seconds lost, laps, stops) or None."""
    if found is None or expected is None:
        tally.counts["no plan possible"] += 1
        tally.note(found is expected, case, found, expected)
    else:
        tally.note(tally.compare(found[0], expected[0]) and tally.compare(found[1], expected[1]) and found[2:] == expected[2:], case, found, expected)


def whole_races(seed: int, number: int) -> Tally:
    """calc.plans(): laps, stops, tyres and fillings from the grid to the flag."""
    rng, tally = random.Random(seed), Tally("whole races", seed)
    for _ in range(number):
        case = cases.whole(rng)
        result = calc.plans(*cases.as_input(case))
        best = next((plan for plan in result.plans if plan.best), None)
        found = None if best is None else (best.rank, best.cost, best.laps, best.stops)
        expected = reference.fastest(case, 13 if found is None or best.stops > 4 else 5)
        _the_same(tally, case, found, expected)
        if result.gap:
            tally.note(False, case, result, "so small a race has to be proven")
    return tally


def running_races(seed: int, number: int) -> Tally:
    """calc.advise(): the same from the middle of a race."""
    rng, tally, answers, search = random.Random(seed), Tally("races from the middle on", seed), [], calc._next

    def spy(*arguments):
        answers.append(search(*arguments))
        return answers[-1]
    with mock.patch.object(calc, "_next", spy):
        for _ in range(number):
            case = cases.running(rng)
            calc.advise(*cases.as_question(case))
            stops, laps, way = answers.pop() or (0, 0, None)
            _the_same(tally, case, None if way is None else (way.rank, way.cost, laps, stops), reference.fastest(case, 12 if way is None or stops > 4 else 5))
    return tally


def out_of_work(seed: int, number: int) -> Tally:
    """With far too little work allowed: what is said about the plan that comes out has to be true. Only races whose first lower bound is
    not the answer already."""
    rng, tally = random.Random(seed), Tally("work cut short, the plan is as good as it says", seed)
    while tally.counts["the same"] + tally.counts["DIFFERENT"] < number:
        case = cases.whole(rng, 16)
        laps = case.laps or rng.randint(4, 16)
        stops = rng.randint(1, min(6, laps - 1))
        expected = cases.as_solver(case, laps, stops).best()
        if expected is None or cases.as_solver(case, laps, stops).least() > expected.rank - SAME:
            continue
        try:
            found = cases.as_solver(case, laps, stops, Work(rng.randint(0, 100))).best()
        except Unsolved as unsolved:
            tally.counts["no answer"] += 1
            tally.note(unsolved.proven <= expected.rank + SAME, case, laps, stops, unsolved, expected)
            continue
        if found is None:
            tally.note(False, case, laps, stops, found, expected)
            continue
        tally.counts["not proven"] += found.gap > 0
        tally.note(expected.rank - SAME <= found.rank <= expected.rank + found.gap + SAME, case, laps, stops, found, expected)
    return tally


def run_times(seed: int, number: int) -> str:
    """calc.plans() for anything a driver could type in."""
    rng, took, unproven, unsolved, slowest = random.Random(seed), [], [], 0, (0.0, None)
    for _ in range(number):
        question = cases.large(rng)
        begin = time.perf_counter()
        result = calc.plans(*question)
        took.append(time.perf_counter() - begin)
        slowest = max(slowest, (took[-1], question), key=lambda one: one[0])
        unsolved += result.problem == "unsolved"
        if result.gap:
            unproven.append(result.gap)
    took.sort()
    calc._plans.cache_clear()
    tracemalloc.start()
    calc.plans(*slowest[1])
    memory = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    middle, most, worst = took[len(took) // 2], took[int(len(took) * 0.99)], took[-1]
    return (f"run time of {number} large races up to 24 h (seed {seed}): half of them within {1000 * middle:.1f} ms, 99 % within {1000 * most:.0f} ms, the slowest "
            f"{worst:.2f} s and {memory / 1e6:.1f} MB; not proven: {len(unproven)}{f' (at most {max(unproven):.1f} s)' if unproven else ''}, neither a plan nor a proof: {unsolved}")


SCALE = [(f"{hours} h, minimum 54 s, 95 laps per set", hours * 60, 5 if hours <= 8 else 14, calc.Tyres(0.0, 95), 54.0, None) for hours in (1, 2, 4, 8, 12, 24)] + \
        [(f"8 h, {sets} sets, 0.03 s per lap", 480, sets, calc.Tyres(0.03, None), 54.0, None) for sets in (3, 5, 8, None)] + \
        [(f"24 h, 0.05 s per lap, stints of {stint} min at most", 1440, None, calc.Tyres(0.05, None), 0.0, stint) for stint in (None, 65, 45, 30)]


def how_it_grows() -> list:
    """Hypercar at Indianapolis: 77.5 s, 2.17 % per lap."""
    lines = []
    for name, minutes, sets, tyres, least, stint in SCALE:
        works: list = []

        def counted(left: int = solver_module.WORK) -> Work:
            works.append((Work(left), left))
            return works[-1][0]
        question = calc.Race(minutes=minutes, tyre_sets=sets, max_stint_minutes=stint, reserve=0.3), calc.Use(77.5, 2.17), calc.Stop(least=least), None, tyres
        with mock.patch.object(calc, "Work", counted):
            calc._plans.cache_clear()
            begin = time.perf_counter()
            result = calc.plans(*question)
            took = time.perf_counter() - begin
        calc._plans.cache_clear()
        tracemalloc.start()
        calc.plans(*question)
        memory = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        best = next(plan for plan in result.plans if plan.best)
        steps = sum(left - work.left for work, left in works)
        lines.append(f"  {name:46} {best.stops:3} stops {best.laps:5} laps {1000 * took:7.0f} ms {steps:8} steps {memory / 1e3:6.0f} kB  {'proven' if not result.gap else f'{result.gap:.1f} s'}")
    return lines


CHECKS = [(reference_itself, 11, 1500), (one_number_of_stops, 12, 15_000), (equally_fast, 13, 6000), (whole_races, 14, 1500), (running_races, 15, 1500), (out_of_work, 16, 1500)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--times", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=0, help="added to every seed")
    options = parser.parse_args()
    wrong = 0
    for check, seed, number in CHECKS:
        begin = time.perf_counter()
        tally = check(seed + options.seed, max(int(number * options.times), 1))
        wrong += len(tally.wrong)
        print(f"{tally} [{time.perf_counter() - begin:.0f} s]", flush=True)
        for what in tally.wrong[:3]:
            print("   ", *what, sep="\n    ")
    print(run_times(17 + options.seed, max(int(3000 * options.times), 100)), flush=True)
    print("how it grows:", *how_it_grows(), sep="\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
