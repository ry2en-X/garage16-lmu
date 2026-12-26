"""V1.2: GET /stints/averages (figures for the client's calculator), and a race start is no pit stop."""
from __future__ import annotations

import pytest

from server.analysis.stints import analyse_session
from tests.analysis.test_v105_stints import START, TRACK, _add_laps
from tests.helpers.v093 import headers, register

DRY = {"starts_in_pits": False, "ends_in_pits": False, "lane_s": 0.0, "stationary_s": 0.0}


def lap(lap_time, energy=4.75, fuel=2.78, **pit):
    return {"lap_time": lap_time, "lap_stats": {"fuel_used_l": fuel, "energy_used_pct": energy, "pit": {**DRY, **pit}}, "lap_context": {"fuel_capacity_l": 110.0}}


def race(lane=24.0, standing=18.0):
    """The start from the pit lane, 4 laps, in lap, out lap, 2 laps."""
    laps = [lap(160.0, starts_in_pits=True, lane_s=62.0, stationary_s=55.0)] + [lap(97.0)] * 4 + [
        lap(97.0 + lane / 2, ends_in_pits=True, lane_s=12.0), lap(97.0 + lane / 2 + standing, starts_in_pits=True, lane_s=40.0, stationary_s=standing)] + [lap(97.0)] * 2
    return [(number, entry["lap_time"], START + 110 * number, entry) for number, entry in enumerate(laps)]


def ask(client, me, **params):
    return client.get("/api/v1/stints/averages", params={"track_name": TRACK, "car_name": "499P", **params}, headers=headers(me)).json()


def test_your_own_laps_go_first_and_the_pit_lane_comes_from_all_races(client):
    me, other = register(client, "Own"), register(client, "Else")
    _add_laps(other["driver_id"], race())
    body = ask(client, me)
    assert body["own"] is False and body["lap_time"] == 97.0 and body["fuel_per_lap_l"] == 2.78 and body["fuel_capacity_l"] == 110.0
    assert body["pit_stops"] == 1 and body["pit_lane_s"] == pytest.approx(24.0, abs=0.1), "without standing, and the start is none"
    assert body["has_energy"] is True and not any("energy" in key and key != "has_energy" for key in body), "no average of the virtual energy"
    _add_laps(me["driver_id"], [(n, 99.0, START + 9000 + 100 * n, {"lap_stats": {"fuel_used_l": 3.0}}) for n in range(3)])
    body = ask(client, me)
    assert body["own"] is True and (body["laps"], body["lap_time"], body["fuel_per_lap_l"], body["pit_stops"]) == (3, 99.0, 3.0, 1)
    assert "Else" not in str(body)


def test_an_unknown_track_has_no_figures_and_nobody_asks_without_an_account(client):
    me = register(client, "Nothing")
    body = client.get("/api/v1/stints/averages", params={"track_name": "Nowhere"}, headers=headers(me)).json()
    assert body["lap_time"] is None and body["pit_lane_s"] is None and body["laps"] == 0 and body["has_energy"] is False
    assert client.get("/api/v1/stints/averages", params={"track_name": TRACK}).status_code == 401


def test_waiting_for_the_start_is_no_pit_stop():
    laps = [{"id": number, "lap_number": number, "lap_time": seconds, "is_valid": True, "recorded_at": at, "session_type": 10, "stats": entry["lap_stats"],
             "context": entry["lap_context"]} for number, seconds, at, entry in race()]
    stops = analyse_session(laps, session_type=10)["pit_stops"]
    assert len(stops) == 1 and stops[0]["lap_number"] == 5 and stops[0]["loss_s"] == pytest.approx(42.0, abs=0.1)
