"""V1.0.5 WP-H: the circuit page asks for all its cards in ONE request (outline + my best per layout)
instead of two requests per layout."""

from __future__ import annotations

from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

URL = "/api/v1/circuits/cards"


def test_one_request_answers_outline_and_my_best_for_several_layouts(client):
    me, rival = _register(client, "Me"), _register(client, "Rival")
    mine = _upload(client, me, lap_time=90.0, seed=19)["lap_id"]
    _upload(client, me, lap_time=93.0, seed=21, lap_number=2)
    _upload(client, rival, lap_time=85.0, seed=20, track="Monza")
    res = client.get(URL, params=[("track_name", "Le Mans"), ("track_name", "Monza"), ("track_name", "Nowhere")], headers=_headers(me))
    assert res.status_code == 200, res.text
    tracks = res.json()["tracks"]
    assert set(tracks) == {"Le Mans", "Monza", "Nowhere"}
    le_mans = tracks["Le Mans"]
    assert le_mans["my_best"]["id"] == mine and le_mans["my_best"]["lap_time"] == 90.0
    assert le_mans["outline"]["length_m"] > 0 and len(le_mans["outline"]["x"]) == len(le_mans["outline"]["y"])
    assert len(le_mans["outline"]["x"]) <= 260, "a small outline for a card"
    assert tracks["Monza"]["my_best"] is None and tracks["Monza"]["outline"] is not None, "only MY laps count for my_best"
    assert tracks["Nowhere"] == {"outline": None, "error": "No valid lap on this track yet.", "status": 404, "my_best": None, "my_class_bests": {}}


def test_my_best_matches_the_drivers_lap_list(client):
    me = _register(client, "Me")
    _upload(client, me, lap_time=91.0, seed=22)
    _upload(client, me, lap_time=89.0, seed=23, lap_number=2)
    listed = client.get(f"/api/v1/drivers/{me['driver_id']}/laps", params={"track_name": "Le Mans"}, headers=_headers(me)).json()["laps"]
    best = next(lap for lap in listed if lap["is_valid"])
    got = client.get(URL, params={"track_name": "Le Mans"}, headers=_headers(me)).json()["tracks"]["Le Mans"]["my_best"]
    assert got == {k: best[k] for k in got}


def test_cards_need_a_signed_in_driver_and_a_track(client):
    assert client.get(URL, params={"track_name": "Le Mans"}).status_code == 401
    me = _register(client, "Me")
    assert client.get(URL, headers=_headers(me)).status_code == 422
    too_many = [("track_name", f"T{i}") for i in range(31)]
    assert client.get(URL, params=too_many, headers=_headers(me)).status_code == 422


def test_the_full_outline_endpoint_is_unchanged(client):
    me = _register(client, "Me")
    _upload(client, me, lap_time=90.0, seed=24)
    body = client.get("/api/v1/circuits/outline", params={"track_name": "Le Mans"}, headers=_headers(me)).json()
    assert 100 < len(body["x"]) <= 700
