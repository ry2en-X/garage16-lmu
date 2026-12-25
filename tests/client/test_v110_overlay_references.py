"""V1.1, overlays: which laps are compared with — real server, real loader; never a lap that does not count."""
from __future__ import annotations

import pytest
import requests

import client.config as client_config
from client.config import ClientConfig
from client.overlays.reference import AGAIN_AFTER_S, READY, Key, ReferenceLoader
from client.overlays.shared import Area
from tests.helpers.synthetic_lap import make_lap
from tests.helpers.v093 import headers, register, upload_df

URL = "/api/v1/overlays/references"
RAW = {"track_name": "Le Mans", "car_name": "499P Custom Team 2025 #397", "veh_file": "397_25_499P", "vehicle_model": "Ferrari 499P"}


def _lap(client, who, seconds, number=1):
    return upload_df(client, who, make_lap(lap_time=seconds), lap_time=seconds, lap_number=number, vehicle_model="Ferrari 499P")["lap_id"]


def _set(lap_id, **fields):
    from server.core.database import SessionLocal
    from server.core.models import Lap

    with SessionLocal() as db:
        lap = db.get(Lap, lap_id)
        for name, value in fields.items():
            setattr(lap, name, value)
        db.commit()


def _context(serial=1, track=b"Le Mans"):
    area = Area.create()
    try:
        area.context.write(serial, 5, 0.0, track, RAW["car_name"].encode(), b"Ferrari 499P", b"397_25_499P", b"Hyper")
        return area.context.read()
    finally:
        area.close()


@pytest.fixture
def world(client, tmp_path, monkeypatch):
    monkeypatch.setattr(client_config, "CONFIG_PATH", tmp_path / "client_config.json")

    class World:
        online, asked, clock = True, [], 0.0
        me, mate, other = (register(client, name) for name in ("Me", "Mate", "Other"))

        def loader(self, who=None):
            who = who or self.me
            config = ClientConfig("http://testserver", who["auth_token"], "secret")

            def get(url, token, params):
                self.asked.append(url)
                if not self.online:
                    raise requests.ConnectionError("away")
                return client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
            return ReferenceLoader(lambda: config, get, lambda: self.clock)

        def load(self, loader=None, context=None):
            loader = loader or self.loader()
            loader.load(context or _context())
            thread = loader._thread
            if thread is not None:
                thread.join(30)
            assert loader.loaded.state == READY
            return {source: lap.lap_id for source, lap in loader.loaded.references.items()}
    World.asked = []
    return World()


def test_every_source_with_a_device_token_and_only_official_laps(client, world):
    from server.accounts.auth import hash_token
    from server.core.database import SessionLocal
    from server.core.models import DeviceToken

    team = client.post("/teams", json={"name": "Five"}, headers=headers(world.me)).json()
    client.post("/teams/join", json={"invite_code": team["invite_code"]}, headers=headers(world.mate))
    mine, slower = _lap(client, world.me, 91.0), _lap(client, world.me, 93.0, 2)
    mate, best = _lap(client, world.mate, 90.0), _lap(client, world.other, 89.0)
    for lap in (mine, slower, mate, best):
        _set(lap, is_valid=True, review_status=None)
    client.put("/api/v1/reference-laps", json={"lap_id": slower}, headers=headers(world.me))
    with SessionLocal() as db:
        db.add(DeviceToken(driver_id=world.me["driver_id"], token_hash=hash_token("this-pc")))
        db.commit()

    def ask(token="this-pc"):
        answer = client.get(URL, params=RAW, headers={"Authorization": f"Bearer {token}"})
        assert answer.status_code == 200, answer.text
        return {source: entry and entry["lap_id"] for source, entry in answer.json()["references"].items()}

    assert ask() == {"my_best": mine, "my_reference": slower, "team_best": mate, "garage16_best": best}
    assert client.get("/api/v1/analysis/compare", params={"lap_a": best}, headers={"Authorization": "Bearer this-pc"}).status_code == 200
    assert client.get(URL, params=RAW).status_code == 401
    for status in ("held", "not_scored", "quarantined"):
        for lap in (mine, mate, best):
            _set(lap, review_status=status)
        assert ask() == {"my_best": slower, "my_reference": slower, "team_best": slower, "garage16_best": slower}, status
        _set(slower, review_status=status)
        assert set(ask().values()) == {None}, status
        _set(slower, review_status=None)
    _set(slower, is_valid=False)
    assert set(ask().values()) == {None}


def test_the_loader_keeps_the_laps_asks_once_and_works_offline(client, world):
    lap = _lap(client, world.me, 91.0)
    _set(lap, is_valid=True, review_status=None)
    loader = world.loader()
    assert world.load(loader) == {"my_best": lap, "garage16_best": lap}
    assert len(world.asked) == 2, "one question, and the lap itself only once"
    built = loader.loaded.references["my_best"]
    assert built.lap_time == 91.0 and built.channels["brake"] and built.time_at(built.end) == pytest.approx(91.0, abs=0.6)
    for _ in range(50):
        loader.load(_context())                                    # while driving
    world.clock = AGAIN_AFTER_S * 2
    loader.load(_context())
    assert len(world.asked) == 2, "nothing is asked while driving"
    loader.load(_context(), in_the_pits=True)
    loader._thread and loader._thread.join(30)
    assert len(world.asked) == 3, "in the pits once, and the lap is already here"

    world.online = False
    assert world.load() == {"my_best": lap, "garage16_best": lap}, "the ones kept last time"
    assert world.load(context=_context(track=b"Monza")) == {}


def test_a_lap_that_does_not_count_any_more_leaves_this_pc_too(client, world):
    lap = _lap(client, world.me, 91.0)
    _set(lap, is_valid=True, review_status=None)
    assert world.load()["my_best"] == lap
    _set(lap, review_status="held")
    assert world.load() == {}
    world.online = False
    assert world.load() == {}, "not from the copy on this PC either"


def test_another_account_does_not_find_the_laps_of_the_one_before(client, world, tmp_path):
    lap = _lap(client, world.me, 91.0)
    _set(lap, is_valid=True, review_status=None)
    world.load()
    world.load(world.loader(world.other))
    assert len(list((tmp_path / "overlay_references").iterdir())) == 1
    world.online = False
    assert world.load() == {}


def test_track_and_car_are_sent_as_the_recording_sends_them():
    key = Key.of(_context())
    assert (key.track_name, key.car_name, key.veh_file, key.vehicle_model) == tuple(RAW.values())
