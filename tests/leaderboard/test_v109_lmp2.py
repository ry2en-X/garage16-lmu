"""V1.0.9: LMU's bare "LMP2" is LMP2 ELMS — uploads are stored that way, both kinds compete in one class,
and old links lead there."""

from __future__ import annotations

from server.catalog import catalog
from server.core.database import SessionLocal
from server.core.models import Lap
from tests.analysis.test_analysis_end_to_end import _register, _upload


def test_the_bare_name_is_the_elms_class():
    assert catalog.canonical_class("LMP2") == catalog.canonical_class(" lmp2 ") == "LMP2 ELMS"
    assert catalog.class_sort_key("LMP2 ELMS") < catalog.class_sort_key("LMP3") < catalog.class_sort_key("SomethingElse")


def test_an_upload_with_the_bare_name_is_stored_as_elms_and_ranks_with_elms(client):
    me, rival = _register(client, "Me"), _register(client, "Rival")
    first = _upload(client, me, lap_time=96.0, seed=1)["lap_id"]
    second = _upload(client, rival, lap_time=95.0, seed=2)["lap_id"]
    with SessionLocal() as db:
        for lap_id, raw in ((first, "LMP2_ELMS"), (second, "LMP2")):
            lap = db.get(Lap, lap_id)
            lap.car_class, lap.car_class_raw = catalog.canonical_class(raw), raw
            lap.is_valid, lap.review_status = True, None
        db.commit()
    for name in ("LMP2 ELMS", "LMP2", "lmp2"):   # the old address of the class board still answers
        board = client.get(f"/api/v1/public/leaderboards/class/Le Mans/{name}").json()
        assert [e["lap_id"] for e in board] == [second, first], name
    layout = client.get("/api/v1/public/circuits").json()["venues"]
    records = [r for v in layout for lay in v["layouts"] for r in lay["records"]]
    assert [(r["car_class"], r["lap_id"]) for r in records] == [("LMP2 ELMS", second)]


def test_the_old_leaderboard_address_has_the_elms_title_and_canonical(client):
    me = _register(client, "Me")
    _upload(client, me, lap_time=96.0, seed=3)
    meta = client.get("/api/v1/public/page-meta", params={"path": "/leaderboard/le-mans/lmp2"}).json()
    assert "LMP2 ELMS" in meta["title"] and meta["canonical"] == "/leaderboard/le-mans/lmp2-elms"
