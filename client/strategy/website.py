"""website.py — GET /stints/averages: lap time, fuel, tank and pit lane of a track and car, and the admins' rule sets.
No virtual energy: per lap it differs too much from one race to the next for an average to be of any use."""

from __future__ import annotations

import logging
from typing import Callable, Optional

from client.api_paths import url_for
from client.strategy.figures import Website
from client.strategy.store import OWN, Rules, number, rules_of

logger = logging.getLogger("garage16.strategy")

PATH = "/api/v1/stints/averages"
TIMEOUT_S = 10


def website_of(body) -> Website:
    if not isinstance(body, dict):
        return Website()

    def value(name: str, limits: str) -> Optional[float]:
        return number(body.get(name), *OWN[limits])
    sets = body.get("rule_sets") if isinstance(body.get("rule_sets"), list) else []
    return Website(value("lap_time", "lap_time"), value("fuel_per_lap_l", "fuel"), value("fuel_capacity_l", "tank"), value("pit_lane_s", "lane"),
                   int(number(body.get("pit_stops"), 0, 1e6) or 0), body.get("has_energy") is True,
                   tuple(entry for entry in sets if isinstance(entry, dict) and isinstance(entry.get("name"), str) and isinstance(entry.get("rules"), dict)))


def fetch(config, context: dict, get: Optional[Callable] = None) -> Optional[Website]:
    """`context`: track_name, car_name, veh_file, vehicle_model as LMU names them. None: no answer, or a server before 1.2. Never raises."""
    import requests

    try:
        answer = (get or requests.get)(url_for(config.api_url, PATH), params=context, timeout=TIMEOUT_S, allow_redirects=False,
                                       headers={"Authorization": f"Bearer {config.auth_token}"})
        return website_of(answer.json()) if answer.status_code == 200 else None
    except (OSError, ValueError, TypeError, AttributeError):       # RequestException is an OSError
        logger.debug("No averages from the website", exc_info=True)
        return None


def apply_rule_set(rules: Rules, entry: dict) -> Rules:
    """An admin's rule set (server/laps/schemas.py RaceRules) as the driver's rules; his own figures for the car stay."""
    given, own = entry["rules"], dict(rules.own)
    lane, tyres = number(given.get("pit_lane_loss_s"), *OWN["lane"]), number(given.get("tyre_change_s"), 0, 600)
    if lane is not None:
        own["lane"] = lane
    if tyres is not None:                                # the rule set says it for the whole change
        own["tyre"] = min(tyres / rules.tyres_changed, OWN["tyre"][1])
    return rules_of({
        "minutes": given.get("race_minutes"), "laps": given.get("race_laps"), "min_stops": given.get("min_pit_stops"),
        "max_stint_minutes": given.get("max_stint_minutes"), "tyre_change": given.get("mandatory_tyre_change"), "tyre_sets": given.get("tyre_sets"),
        "refuelling": given.get("refuelling"), "least_stop": given.get("min_stop_s"), "reserve": rules.reserve, "tyres_changed": rules.tyres_changed,
        "tyre_life": rules.tyre_life, "own": own, "own_for": rules.own_for})
