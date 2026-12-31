"""texts.py — the calculator's answers in words, for the window and the overlay. No tkinter here, so that all of it is tested."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from client.gui.status import format_time
from client.i18n import N_, language, t, tp
from client.strategy import calc

LIMITS = {"energy": N_("energy"), "fuel": N_("fuel"), "time": N_("driving time"), "tyres": N_("tyres")}
PROBLEMS = {
    "lap_time": N_("A lap time is missing. Drive two clean laps here or type one in."),
    "use": N_("The consumption is missing. Drive two clean laps here or type in energy or fuel per lap."),
    "energy": N_("This car uses virtual energy, and how much a lap needs is missing. Drive two clean laps here or type it in."),
    "length": N_("Type in how long the race is."),
    "short": N_("With these figures not a single lap is possible. Check consumption, tank and driving time."),
    "no_fuel": N_("No plan is possible: without refuelling the energy or the fuel does not last."),
    "tyres": N_("No plan is possible with this number of tyre sets and this tyre life."),
    "unsolved": N_("No plan was found that could sensibly be driven. Check the number of tyre sets, the tyre life and the driving time."),
}


def decimal(value: float, digits: int = 1) -> str:
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if language() == "de" else text


def duration(seconds: float) -> str:
    whole = int(round(seconds))
    return f"{whole // 3600}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


def laps(count: int) -> str:
    return tp("{0} lap", "{0} laps", count)


def up(value: float) -> int:
    """A level to fill up to is rounded up to what the pit menu knows: whole per cent and litres."""
    return math.ceil(value - 1e-6)


def fill(energy: Optional[float], fuel: Optional[float]) -> str:
    parts = [f"{up(energy)} %"] if energy is not None else []
    if fuel is not None:
        parts.append(f"{up(fuel)} l")
    return " · ".join(parts)


def used(use_energy: Optional[float], use_fuel: Optional[float]) -> str:
    return f"{decimal(use_energy, 2)} %" if use_energy is not None else f"{decimal(use_fuel, 2)} l" if use_fuel is not None else ""


def stint_list(stints: Tuple[int, ...]) -> str:
    """12 · 12 · 11, and for a long race 22 × 12 · 7 × 11."""
    groups: List[List[int]] = []
    for count in stints:
        if groups and groups[-1][0] == count:
            groups[-1][1] += 1
        else:
            groups.append([count, 1])
    if len(stints) <= 5:
        return " · ".join(str(count) for count in stints)
    return " · ".join(f"{times} × {count}" if times > 1 else str(count) for count, times in groups)


def plan_row(plan: calc.Plan, sure: bool = True) -> Tuple[str, ...]:
    """Stops, laps, stints, at the stops, seconds behind. `sure`: calc.Result.sure."""
    if not plan.services:
        what = "–"
    else:
        levels = [service.energy if service.energy is not None else service.fuel for service in plan.services]
        unit = "%" if plan.services[0].energy is not None else "l"
        numbers = [up(level) for level in levels if level is not None]
        what = "–" if not numbers else f"{numbers[0]} {unit}" if len(set(numbers)) == 1 else \
            " · ".join(map(str, numbers)) + f" {unit}" if len(numbers) <= 4 else f"{min(numbers)}–{max(numbers)} {unit}"
    return (str(plan.stops), str(plan.laps), stint_list(plan.stints), what, (t("fastest") if sure else t("probably fastest")) if plan.best else f"+{plan.behind:.0f} s")


SERVICE_TITLES = (N_("Stop"), N_("Lap"), N_("Window"), N_("Fill up to"), N_("Refuelling"), N_("Tyres"), N_("Waiting"), N_("Standing"), N_("In total"))
WAITING = 6                     # until the rules' minimum is over: that column is only there when they have one


def service_row(service: calc.Service, number: int) -> Tuple[str, ...]:
    """One stop, see SERVICE_TITLES. When nobody knows how fast the car refuels, its time is not in the sums."""
    window = f"{service.first}–{service.last}" if service.first != service.last else str(service.lap)
    parts, more = service.parts, "" if service.parts.known else " + ?"
    return (str(number), str(service.lap), window, fill(service.energy, service.fuel) or "–", seconds(parts.refuelling) if parts.known else "?",
            t("new · {0}", seconds(parts.tyres)) if service.change else t("keep"), seconds(parts.waiting) if parts.known or not parts.waiting else "?", f"{service.standing:.0f} s{more}", f"{service.total:.0f} s{more}")


def seconds(value: float) -> str:
    return f"{value:.0f} s" if value > 0.05 else "–"


def standing_line(parts: calc.Standing) -> str:
    """53 s = refuelling 41 + tyres 12: a stop and what it is made of."""
    names = [t("refuelling {0}", f"{parts.refuelling:.0f}" if parts.known else "?")] if parts.refuelling > 0.05 or not parts.known else []
    if parts.tyres > 0.05:
        names.append(t("tyres {0}", f"{parts.tyres:.0f}"))
    if parts.waiting > 0.05:
        names.append(t("minimum {0}", f"{parts.waiting:.0f}" if parts.known else "?"))
    if not names:
        return t("Standing 0 s")
    whole = f"{parts.total:.0f} s" + ("" if parts.known else " + ?")
    return t("Standing {0} = {1}", whole, " + ".join(names))


def tyre_line(figures) -> str:
    """Where the laps per set come from."""
    life = figures.tyres.life
    if life is None:
        return t("Tyres: their wear is not known yet, so they limit nothing. Drive three clean laps here or type in the laps per set.")
    if figures.life_typed:
        return t("Tyres: {0} per set, typed in.", laps(life))
    from client.strategy.figures import WHEELS
    worst = max(range(4), key=lambda index: figures.wear[index])
    return t("Tyres: {0} per set down to {1} % tread, estimated: {2} loses {3} % per lap, most of all four.", laps(life), decimal(figures.tread, 0),
             t(WHEELS[worst]), decimal(figures.wear[worst], 2))


def refuel_line(figures) -> str:
    return t("How fast this car refuels is not known yet: the standing times and the comparison of the plans are without it. Another plan may be faster, and it can be "
             "a lap less. Type it in, or make a stop in a race.") if figures.refuelling_missing else ""


def proof_line(result: calc.Result) -> str:
    """Only when the search ended before it was certain (solver.py)."""
    return t("This race is hard to work out: another plan could be up to {0} s faster.", decimal(max(result.gap, 0.1))) if result.gap else ""


def saving_lines(saving: calc.Saving, use: calc.Use, stops: int, rate_missing: bool = False) -> Tuple[str, str]:
    """(headline, explanation) of the box "Saving fuel" under the plans."""
    now, target = used(use.energy, use.fuel), used(saving.energy, saving.fuel)
    need = t("Target: at most {0} per lap instead of {1} ({2} % less), only in the longer stints: {3}.", target, now, decimal(saving.share * 100), laps(saving.laps))
    if not saving.realistic:
        return t("Saving fuel is not realistic here"), t("One stop less would take {0} % less per lap. More than about {1} % is hardly possible over a stint.",
                                                       decimal(saving.share * 100), f"{calc.REALISTIC * 100:.0f}")
    if rate_missing:
        return t("One stop less is possible by saving fuel"), " ".join((need, t("Whether it pays off cannot be said before it is known how fast this car refuels.")))
    sums = t("The stop costs {0} s, saving costs about {1} s.", f"{saving.gain:.0f}", f"{saving.price:.0f}")
    if saving.bare is not None:
        sums += " " + t("It also works without saving, but then only {0} laps are left as a reserve.", decimal(saving.bare, 2))
    if saving.pays:
        return t("Saving fuel pays off: one whole stint less, {0} instead of {1} stops", saving.stops, stops), \
            " ".join((need, sums, t("In the end about {0} s faster.", f"{saving.net:.0f}")))
    return t("One stop less is possible, but saving fuel does not pay off"), " ".join((need, sums))


def stint_line(result: calc.Result, figures=None) -> str:
    """The longest stint, what ends it and, for energy and fuel, the sum behind it."""
    if not result.stint or not result.limit:
        return ""
    line = t("Longest stint: {0}, limited by {1}.", laps(result.stint), t(LIMITS[result.limit]))
    if figures is None or result.limit not in ("energy", "fuel"):
        return line
    use, unit = (figures.use.energy, "%") if result.limit == "energy" else (figures.use.fuel, "l")
    full = calc.FULL if result.limit == "energy" else figures.tank
    return line + " " + t("{0} ÷ {1} = {2} laps, minus {3} in reserve.", f"{decimal(full, 0)} {unit}", f"{decimal(use, 2)} {unit}", decimal(full / use, 2),
                          decimal(figures.race.reserve, 1))


# ---------------------------------------------------------------------- while driving

def advice_lines(advice: calc.Advice, figures) -> Tuple[Tuple[str, str], ...]:
    """Six lines of the overlay: (text, colour: "", "good", "warn", "bad"). The last one only speaks when saving fuel pays off."""
    use = figures.use
    reach = t("Enough for {0} laps", decimal(max(math.floor(advice.range * 10) / 10, 0.0)))
    if advice.empty:
        return ((reach, "bad"), (t("Pit now: not enough for this lap"), "bad"), ("", ""), ("", ""), (_per_lap(use), ""), ("", ""))
    left = t("{0} to go", laps(advice.lines))
    if advice.stops == 0:
        enough = advice.spare >= 0
        end = t("Enough to the finish") if enough else t("Not enough to the finish")
        rest = t("{0} laps spare", decimal(advice.spare)) if enough else t("{0} laps short", decimal(-advice.spare))
        most = t("at most {0}", used(advice.may_use, None) if advice.limit == "energy" else used(None, advice.may_use)) if advice.may_use else ""
        return ((f"{reach} · {left}", ""), (end, "good" if enough else "bad"), (rest, ""), ("", ""), (" · ".join(filter(None, (_per_lap(use, advice.limit), most))), ""), ("", ""))
    if advice.last == 1:
        when, color = t("Pit at the end of this lap"), "bad"
    elif advice.first == 1:
        when, color = t("Pit window open, at the latest in {0}", laps(advice.last)), "warn"
    else:
        when, color = t("Pit in {0} to {1} laps", advice.first, advice.last), ""
    filling = fill(advice.energy, advice.fuel)
    filling = (t("Now: fill up to {0}", filling) if advice.at == 1 else t("Then: fill up to {0}", filling)) if filling else ""
    filling = " · ".join(filter(None, (filling, t("new tyres") if advice.change else "")))
    standing = standing_line(advice.parts) if advice.parts is not None else ""
    after = t("then {0} laps", stint_list(advice.stints[1:])) if len(advice.stints) > 1 else ""
    save = ""
    if advice.saving is not None and advice.saving.pays:
        save = t("Save fuel: at most {0} per lap = 1 stop less, about {1} s", used(advice.saving.energy, advice.saving.fuel), f"{advice.saving.net:.0f}")
    return ((f"{reach} · {left}", ""), (when, color), (filling, ""), (standing, ""), (" · ".join(filter(None, (_per_lap(use), after))), ""), (save, "good"))


def _per_lap(use: calc.Use, limit: str = "energy") -> str:
    """The consumption, in the unit of what runs out first."""
    text = used(use.energy, use.fuel) if limit == "energy" or use.fuel is None else used(None, use.fuel)
    return t("{0} per lap", text) if text else ""


def ratio_line(use: calc.Use) -> str:
    ratio = calc.ratio(use)
    return "" if ratio is None else t("Fuel ratio in the pit menu: at least {0}", decimal(ratio, 2))


def lap_time(value: Optional[float]) -> str:
    return format_time(value) if value else "–"


# ---------------------------------------------------------------------- the window

STOPS_SHOWN = 8


def service_rows(plan: calc.Plan) -> List[Tuple[str, ...]]:
    """The stops of a plan; of a long race the first ones and the last one, with a line of dots between."""
    services = plan.services
    rows = [service_row(service, number) for number, service in enumerate(services, 1)]
    return rows if len(rows) <= STOPS_SHOWN else [*rows[:STOPS_SHOWN - 2], ("…",) * len(SERVICE_TITLES), rows[-1]]


def service_table(plan: calc.Plan, figures) -> Tuple[Tuple[str, ...], List[Tuple[str, ...]]]:
    """(titles, rows) of the stops, without the column of the minimum when the rules have none."""
    columns = [index for index in range(len(SERVICE_TITLES)) if index != WAITING or figures.stop.least]
    return tuple(SERVICE_TITLES[index] for index in columns), [tuple(row[index] for index in columns) for row in service_rows(plan)]


def shown(value: Optional[float], digits: int) -> str:
    """A figure for an input field: without needless zeros."""
    if value is None:
        return ""
    text = decimal(value, digits)
    mark = "," if language() == "de" else "."
    return text.rstrip("0").rstrip(mark) if mark in text else text


def parse(text: str) -> Optional[float]:
    """What the driver typed: "4,75", "4.75", "1:48.9" (a lap time or hours:minutes, see parse_minutes). None: nothing usable."""
    text = text.strip().replace(",", ".")
    minutes, colon, rest = text.rpartition(":")
    try:
        value = float(rest) + (60 * int(minutes) if colon else 0)
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def parse_minutes(text: str) -> Optional[float]:
    """The length of a race: "90" minutes, "1:30" and "24:00" hours, "6h"."""
    text = text.strip().lower()
    if text.endswith("h"):
        hours = parse(text[:-1])
        return None if hours is None else hours * 60
    return parse(text)


def share_of_race(plan: calc.Plan) -> List[Tuple[float, float, int]]:
    """(from, to, laps) per stint as shares of the race, for the bar."""
    out, driven = [], 0
    for count in plan.stints:
        out.append((driven / plan.laps, (driven + count) / plan.laps, count))
        driven += count
    return out
