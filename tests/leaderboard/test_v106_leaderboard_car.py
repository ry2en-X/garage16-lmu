"""V1.0.6 WP-4: every leaderboard row names the car of the ranked lap (model, and the livery of that lap)."""

from __future__ import annotations

from tests.leaderboard.test_driver_progress import _register
from tests.leaderboard.test_v105_leaderboard import PUB, _add


def test_class_and_car_rows_carry_the_car_of_the_ranked_lap(client):
    a, b = _register(client, "CarCol1"), _register(client, "CarCol2")
    _add(a, 90.0, track="Fuji", car_model="Porsche 963")
    _add(b, 91.0, track="Fuji", car_model="Ferrari 499P")
    rows = client.get(f"{PUB}/class/Fuji/Hypercar").json()
    assert [(r["car_model"], r["car_name"]) for r in rows] == [("Porsche 963", "Livery"), ("Ferrari 499P", "Livery")]
    rows = client.get(f"{PUB}/car/Fuji/Ferrari 499P").json()
    assert rows[0]["car_model"] == "Ferrari 499P"
