"""V1.0.7: the circuit page shows the record of EVERY class on every layout — always the lap that leads the class's
leaderboard — and the signed-in driver's best per class."""

from __future__ import annotations

from server.core.database import SessionLocal
from server.core.models import Lap
from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

CIRCUITS, CARDS = "/api/v1/public/circuits", "/api/v1/circuits/cards"


def _layout(client, track="Le Mans"):
    return next(l for v in client.get(CIRCUITS).json()["venues"] for l in v["layouts"] if l["track_name"] == track)


def _change(lap_id, **values):
    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        for key, value in values.items():
            setattr(lap, key, value)
        db.commit()


def _laps(client):
    """me and a rival in four classes: {name: lap id}"""
    me, rival = _register(client, "Me"), _register(client, "Rival")
    plan = [("hyper_me", me, 90.0, "Hypercar"), ("hyper_rival", rival, 88.0, "Hypercar"), ("gt3_me", me, 99.0, "GT3"),
            ("wec_rival", rival, 95.0, "LMP2 WEC"), ("elms_rival", rival, 96.0, "LMP2 ELMS")]
    ids = {}
    for n, (name, driver, seconds, car_class) in enumerate(plan):
        ids[name] = _upload(client, driver, lap_time=seconds, seed=40 + n, lap_number=n + 1)["lap_id"]
        _change(ids[name], car_class=car_class, is_valid=True, review_status=None)
    return me, rival, ids


def test_every_class_has_its_record_in_the_leaderboards_order(client):
    _me, _rival, ids = _laps(client)
    layout = _layout(client)
    assert [(r["car_class"], r["lap_id"], r["driver_name"]) for r in layout["records"]] == [
        ("Hypercar", ids["hyper_rival"], "Rival"), ("LMP2 WEC", ids["wec_rival"], "Rival"),
        ("LMP2 ELMS", ids["elms_rival"], "Rival"), ("GT3", ids["gt3_me"], "Me")]
    assert layout["fastest"]["lap_id"] == ids["hyper_rival"] and layout["classes"] == ["GT3", "Hypercar", "LMP2 ELMS", "LMP2 WEC"]
    assert client.get(CIRCUITS).json()["classes"] == ["Hypercar", "LMP2 WEC", "LMP2 ELMS", "LMP3", "GTE", "GT3", "NASCAR"]


def test_every_record_is_the_first_place_of_its_leaderboard(client):
    _laps(client)
    for record in _layout(client)["records"]:
        board = client.get(f"/api/v1/public/leaderboards/class/Le Mans/{record['car_class']}")
        assert board.status_code == 200, board.text
        assert board.json()[0]["lap_id"] == record["lap_id"] and board.json()[0]["lap_time"] == record["lap_time"]


def test_a_lap_that_does_not_count_holds_no_record(client):
    _me, _rival, ids = _laps(client)
    _change(ids["hyper_rival"], review_status="held")
    records = {r["car_class"]: r["lap_id"] for r in _layout(client)["records"]}
    assert records["Hypercar"] == ids["hyper_me"], "waits for the admin: the next one leads"
    _change(ids["gt3_me"], is_valid=False)
    assert "GT3" not in {r["car_class"] for r in _layout(client)["records"]}


def test_a_lap_without_a_class_is_fastest_but_no_class_record(client):
    _me, _rival, ids = _laps(client)
    _change(ids["hyper_rival"], car_class=None)
    layout = _layout(client)
    assert layout["fastest"]["lap_id"] == ids["hyper_rival"] and layout["fastest"]["car_class"] is None
    assert {r["car_class"]: r["lap_id"] for r in layout["records"]}["Hypercar"] == ids["hyper_me"]


def test_two_spellings_are_one_class_and_the_earlier_lap_wins_a_tie(client):
    _me, _rival, ids = _laps(client)
    _change(ids["hyper_me"], car_class="Hyper", lap_time=88.0)
    hyper = [r for r in _layout(client)["records"] if r["car_class"] == "Hypercar"]
    assert [r["lap_id"] for r in hyper] == [ids["hyper_me"]]


def test_my_best_per_class_counts_only_what_a_record_counts(client):
    me, _rival, ids = _laps(client)
    slower = _upload(client, me, lap_time=92.0, seed=60, lap_number=9)["lap_id"]
    _change(slower, car_class="Hypercar", is_valid=True, review_status=None)

    def mine():
        card = client.get(CARDS, params={"track_name": "Le Mans"}, headers=_headers(me)).json()["tracks"]["Le Mans"]
        return {name: lap["id"] for name, lap in card["my_class_bests"].items()}, card["my_best"]["id"]
    assert mine() == ({"Hypercar": ids["hyper_me"], "GT3": ids["gt3_me"]}, ids["hyper_me"])
    _change(ids["hyper_me"], review_status="held")
    assert mine()[0]["Hypercar"] == slower, "a lap under review would show a gap below the record"
