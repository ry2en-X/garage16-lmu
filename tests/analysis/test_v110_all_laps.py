"""V1.1 (B1): the driver picks and analyses ALL his laps, each says what it is worth and why, filters are the same
everywhere, others see nothing new, and unusable telemetry is a reason and not an error 500."""
from __future__ import annotations

import numpy as np
import pytest

from server.core.database import SessionLocal
from server.core.models import Driver, Lap
from server.laps import lap_marks
from tests.analysis.test_v110_only_counting_laps import SPECIAL, T0, add, team_of
from tests.helpers.v093 import clean_lap, headers, register, upload_df

MARKS = {"is_valid", "review_status", "lap_time_source", "counts", "reasons"}
CORNERS = [[300.0, 250.0, 100.0, 330.0, 150.0], [900.0, None, 90.0, 930.0, 140.0], [1500.0, 1400.0, 80.0, 1520.0, 130.0]]
EDGE = {"findings": [{"code": "client_invalid", "severity": "invalid", "source": "client"},
                     {"code": "edge_exceeded", "severity": "invalid", "source": "x", "at": 1520.0, "until": 1580.0},
                     {"code": "wheels_off", "severity": "info", "at": 20.0}], "status": "invalid"}


def _get(client, me, url, expect=200, **params):
    r = client.get(f"/api/v1{url}", params=params, headers=headers(me))
    assert r.status_code == expect, (url, r.text)
    return r.json()


@pytest.fixture()
def driven(client):
    """Session 1: two good laps, an invalid one with a place, one of every other kind. Session 2: good laps only."""
    me = register(client, "All Laps")
    ids = {"good": add(me, 91.0, T0, lap_stats={"corners": CORNERS}), "good2": add(me, 91.5, T0 + 100)}
    # this lap spun: its own corners are numbered differently
    ids["invalid"] = add(me, 80.0, T0 + 200, **{**SPECIAL["invalid"], "validation": EDGE, "lap_stats": {"corners": [[100.0, 90.0, 1, 1, 1], *CORNERS]}})
    for i, kind in enumerate(("held", "not_scored", "measured", "quarantined")):
        ids[kind] = add(me, 81.0 + i, T0 + 300 + 100 * i, **SPECIAL[kind])
    ids["later"] = add(me, 91.2, T0 + 7200)
    return me, ids


INVALID = ("invalid", "measured")

LISTS = {
    "/laps": lambda b: b,
    "/drivers/{id}/laps": lambda b: b["laps"],
    "/stints/sessions": lambda b: [lap for s in b["sessions"] for lap in s["laps"]],
    "/dashboard/sessions": lambda b: [lap for s in b["sessions"] for lap in s["laps"]],
    "/analysis/sessions": lambda b: [lap for s in b["sessions"] for lap in s["laps"]],
}


@pytest.mark.parametrize("url", LISTS)
def test_every_list_has_all_laps_with_their_marks_and_the_same_filter(client, driven, url):
    me, ids = driven
    path, laps_of = url.replace("{id}", str(me["driver_id"])), LISTS[url]
    rows = {lap["id"]: lap for lap in laps_of(_get(client, me, path))}
    assert set(rows) == set(ids.values())
    assert all(MARKS <= set(lap) for lap in rows.values())
    assert {k: rows[i]["counts"] for k, i in ids.items()} == {k: k in ("good", "good2", "later") for k in ids}
    assert rows[ids["measured"]]["lap_time_source"] == "measured" and rows[ids["held"]]["review_status"] == "held"
    assert rows[ids["good"]]["reasons"] == []
    first = rows[ids["invalid"]]["reasons"][0]
    assert first == {"code": "edge_exceeded", "kind": "track_limits", "severity": "invalid", "text": "beyond the track edge",
                     "at": 1520.0, "until": 1580.0, "corner": 3}, "numbered as on a normal lap, not as on the lap that spun"
    assert [r["code"] for r in rows[ids["measured"]]["reasons"]] == ["no_lap_time"]
    wrong = {ids[k] for k in INVALID}
    assert {lap["id"] for lap in laps_of(_get(client, me, path, validity="invalid"))} == wrong
    assert {lap["id"] for lap in laps_of(_get(client, me, path, validity="valid"))} == set(ids.values()) - wrong
    assert {lap["id"] for lap in laps_of(_get(client, me, path, validity="all"))} == set(ids.values())
    _get(client, me, path, 422, validity="broken")


def test_the_filter_keeps_whole_sessions_and_their_figures(client, driven):
    me, ids = driven
    for url in ("/stints/sessions", "/dashboard/sessions"):
        everything, wrong = (_get(client, me, url, **p) for p in ({}, {"validity": "invalid"}))
        assert (everything["total"], wrong["total"]) == (2, 1)
        a, b = everything["sessions"][1], wrong["sessions"][0]
        assert {k: v for k, v in a.items() if k != "laps"} == {k: v for k, v in b.items() if k != "laps"}
        assert (b["lap_count"], b["valid_count"], len(b["laps"])) == (7, 5, 2)
    facets = _get(client, me, "/laps/facets", validity="invalid")["facets"]
    assert [f["laps"] for f in facets] == [2]
    assert _get(client, me, "/stints/sessions", facets="true", validity="valid")["facets"][0]["laps"] == 6


def test_paging_goes_on_through_blocks_without_a_matching_session(client, monkeypatch):
    from server.api.v1 import stints
    monkeypatch.setattr(stints, "MAX_LAPS_READ", 4)
    me = register(client, "Pages")
    old = add(me, 90.0, T0, **SPECIAL["invalid"])
    for s in range(1, 6):
        for k in range(2):
            add(me, 91.0, T0 + 7200 * s + 100 * k)
    seen, before = [], None
    for _ in range(12):
        body = _get(client, me, "/stints/sessions", validity="invalid", **({"before_id": before} if before else {}))
        seen += [lap["id"] for s in body["sessions"] for lap in s["laps"]]
        if not body["has_more"]:
            break
        before = body["next_before_id"]
    assert seen == [old]


def test_the_session_page_marks_every_lap(client, driven):
    me, ids = driven
    body = _get(client, me, "/stints/session", lap_id=ids["invalid"])
    rows = {lap["id"]: lap for lap in body["laps"]}
    assert set(rows) == set(ids.values()) - {ids["later"]} and all(MARKS <= set(lap) for lap in rows.values())
    assert "invalid" in rows[ids["invalid"]]["flags"] and "not_counted" in rows[ids["held"]]["flags"]
    assert rows[ids["invalid"]]["reasons"][0]["corner"] == 3
    sectors = _get(client, me, "/analysis/lap-sectors", lap_id=ids["invalid"])
    assert {lap["id"]: lap["counts"] for lap in sectors["laps"]}[ids["not_scored"]] is False


# ---------------------------------------------------------------- others

def test_others_see_nothing_new(client, driven):
    me, ids = driven
    stranger, mate = register(client, "Stranger"), register(client, "Mate")
    team_of(client, me, mate)
    hidden = {ids[k] for k in ("invalid", "measured", "quarantined")}
    visible = set(ids.values()) - hidden
    listed = f"/drivers/{me['driver_id']}/laps"
    for who in (stranger, mate):
        for params in ({}, {"validity": "all"}, {"validity": "valid"}):
            rows = _get(client, who, listed, **params)["laps"]
            assert {lap["id"] for lap in rows} == visible and not any("reasons" in lap for lap in rows)
        assert _get(client, who, listed, validity="invalid")["laps"] == []
        for lap_id in hidden:
            for url, params in ((f"/laps/{lap_id}/analysis", {}), (f"/laps/{lap_id}/health", {}), ("/analysis/compare", {"lap_a": lap_id}),
                                ("/analysis/events", {"lap_a": lap_id}), ("/analysis/lap-sectors", {"lap_id": lap_id}), ("/stints/session", {"lap_id": lap_id})):
                assert _get(client, who, url, 404, **params)["detail"] == f"Lap {lap_id} not found."
    _get(client, stranger, "/stints/sessions", 404, driver_id=me["driver_id"], validity="invalid")
    for params in ({}, {"validity": "all"}, {"validity": "invalid"}):
        shown = {lap["id"] for s in _get(client, mate, "/stints/sessions", driver_id=me["driver_id"], **params)["sessions"] for lap in s["laps"]}
        assert shown == (set() if params.get("validity") == "invalid" else visible)
    session = _get(client, mate, "/stints/session", lap_id=ids["good"])
    assert {lap["id"] for lap in session["laps"]} == visible - {ids["later"]} and not any("reasons" in lap for lap in session["laps"])
    assert client.get("/api/v1/laps", params={"validity": "invalid"}).status_code == 401


# ---------------------------------------------------------------- one lap and two

def _upload_two(client):
    me = register(client, "Pair")
    good = upload_df(client, me, clean_lap(seed=1), lap_time=91.0)["lap_id"]
    df = clean_lap(seed=2)
    df["lap_invalidated"] = 0.0
    df.loc[len(df) // 2:, "lap_invalidated"] = 1.0
    return me, good, upload_df(client, me, df, lap_time=88.0, lap_number=2, is_valid=False)["lap_id"]


def test_an_invalid_lap_is_lap_1_and_lap_2(client):
    me, good, wrong = _upload_two(client)
    head = _get(client, me, f"/laps/{wrong}/analysis")
    assert head["lap"]["counts"] is False and head["telemetry"]["usable"] is True and head["telemetry"]["to_m"] > 1000
    placed = [r for r in head["lap"]["reasons"] if "at" in r]
    assert placed and placed[0]["code"] == "game_invalidated", head["lap"]["reasons"]
    for a, b in ((wrong, good), (good, wrong)):
        body = _get(client, me, "/analysis/compare", lap_a=a, lap_b=b, include="health,events,corner_history")
        assert body["delta"] and [body["laps"][s]["counts"] for s in "ab"] == [a == good, b == good]
        assert body["laps"]["a" if a == wrong else "b"]["reasons"] == head["lap"]["reasons"]
    found = _get(client, me, "/analysis/reference", kind="my_best", lap_id=wrong)
    assert found["lap"]["id"] == good, "the invalid lap has a reference, and is none"


def test_your_best_against_garage16_best_starts_from_a_lap_that_counts(client):
    me, good, _wrong = _upload_two(client)
    other = register(client, "Other")
    best = upload_df(client, other, clean_lap(seed=5), lap_time=90.0)["lap_id"]
    fast = upload_df(client, me, clean_lap(seed=3), lap_time=89.0, lap_number=5)["lap_id"]
    with SessionLocal() as db:
        db.get(Lap, fast).review_status = "held"
        db.commit()
    pair = _get(client, me, "/analysis/quick", mode="wr", track_name="Le Mans")
    assert (pair["lap_a"]["id"], pair["lap_b"]["id"]) == (good, best)


# ---------------------------------------------------------------- incomplete and unusable telemetry

BROKEN = {
    "five samples": (lambda d: d.iloc[:5], "telemetry_too_few_samples"),
    "none": (lambda d: d.iloc[:0], "telemetry_too_few_samples"),
    "standing": (lambda d: d.assign(lap_dist=10.0), "telemetry_too_short"),
    "no distance": (lambda d: d.drop(columns=["lap_dist"]), "telemetry_no_distance"),
    "no time": (lambda d: d.assign(t=np.nan), "telemetry_no_distance"),
    "restart": (lambda d: d.iloc[[*range(len(d) // 2), *range(len(d) // 2)]], "telemetry_restart"),
    "text": (lambda d: d.assign(speed="x"), "telemetry_unreadable"),
}
VIEWS = (("/analysis/compare", {"lap_a": "?"}), ("/analysis/compare", {"lap_a": "?", "lap_b": "good"}), ("/analysis/compare", {"lap_a": "good", "lap_b": "?"}),
         ("/analysis/line", {"lap_a": "?"}), ("/analysis/track-surface", {"lap_a": "?"}), ("/analysis/distribution", {"lap_a": "?", "channels": "speed"}))


@pytest.mark.parametrize("name", BROKEN)
def test_unusable_telemetry_is_a_reason_and_no_error(client, name):
    make, code = BROKEN[name]
    me = register(client, "Broken")
    good = upload_df(client, me, clean_lap(seed=1))["lap_id"]
    bad = upload_df(client, me, make(clean_lap(seed=2)), lap_number=9, is_valid=False, driven=False)["lap_id"]
    head = _get(client, me, f"/laps/{bad}/analysis")
    assert head["telemetry"]["usable"] is False and head["telemetry"]["code"] == code and head["telemetry"]["message"]
    assert head["lap"]["lap_time"] == 90.0 and head["lap"]["reasons"]
    for url, params in VIEWS:
        body = _get(client, me, url, 422, **{k: {"?": bad, "good": good}.get(v, v) for k, v in params.items()})
        assert (body["code"], body["lap_id"]) == (code, bad) and isinstance(body["detail"], str)
    assert _get(client, me, f"/laps/{bad}/health")["status"] != "good"
    for url in ("/analysis/lap-sectors", "/stints/session", "/analysis/corner-history"):
        _get(client, me, url, lap_id=bad)
    _get(client, me, "/analysis/events", lap_a=good, lap_b=bad)


def test_half_a_lap_is_shown_as_far_as_it_goes(client):
    me = register(client, "Half")
    good = upload_df(client, me, clean_lap(seed=1))["lap_id"]
    df = clean_lap(seed=2)
    half = upload_df(client, me, df.iloc[:len(df) // 2], lap_number=9, is_valid=False, driven=False)["lap_id"]
    head, whole = _get(client, me, f"/laps/{half}/analysis"), _get(client, me, f"/laps/{good}/analysis")
    assert head["telemetry"]["usable"] and head["telemetry"]["to_m"] < 0.7 * whole["telemetry"]["to_m"]
    body = _get(client, me, "/analysis/compare", lap_a=good, lap_b=half)
    grid = body["grid"]
    assert abs(grid["start"] + grid["step"] * (grid["count"] - 1) - head["telemetry"]["to_m"]) <= 2 * grid["step"]


def test_a_missing_or_changed_file_has_a_code_too(client):
    me = register(client, "Gone")
    lap_id = add(me, 90.0, T0)
    body = _get(client, me, f"/laps/{lap_id}/analysis", 404)
    assert body["code"] == "telemetry_missing" and body["lap_id"] == lap_id


# ---------------------------------------------------------------- the reasons

def test_a_place_belongs_to_the_corner_it_was_reached_through():
    at = lambda x: lap_marks.corner_at(CORNERS, x)  # noqa: E731
    assert [at(x) for x in (100, 260, 330, 590, 610, 900, 1399, 1400, 1790, 1810)] == [None, 1, 1, 1, 2, 2, None, 3, 3, None]
    assert lap_marks.corner_at(None, 300) is None and lap_marks.corner_at(CORNERS, None) is None


@pytest.mark.parametrize("text,code,at", [
    ("track limits: beyond the track edge at 500 m", "edge_exceeded", 500.0), ("admin: cut the chicane", "admin", None),
    ("client flagged this lap as invalid (pit lane / track limits / etc.)", "client_invalid", None),
    ("telemetry file could not be parsed: x", "telemetry_unreadable", None), ("speed out of realistic range", "telemetry_implausible", None)])
def test_old_laps_with_only_a_text_get_a_code(text, code, at):
    lap = Lap(is_valid=False, invalid_reason=[text], validation=None, review_status=None)
    (reason,) = lap_marks.reasons_of(lap)
    assert (reason["code"], reason.get("at"), reason["severity"]) == (code, at, "invalid")
    assert "admin:" not in reason["text"]


def test_every_code_of_the_check_has_a_text_and_a_kind():
    from server.laps import track_limits
    kinds = {lap_marks.kind_of(code) for code in track_limits.RULES}
    assert kinds == {"track_limits", "lmu", "no_lap_time", "pit_lane", "data"}


# ---------------------------------------------------------------- the assistant

def test_the_assistant_is_told_that_a_lap_does_not_count(client, driven):
    from server.llm import digest

    me, ids = driven
    pair, good, wrong = _upload_two(client)
    with SessionLocal() as db:
        viewer = db.get(Driver, me["driver_id"])
        table = digest.list_laps(db, viewer)
        rows = {r[0]: dict(zip(table["columns"], r)) for r in table["rows"]}
        assert rows[ids["invalid"]]["why_not_counted"].startswith("beyond the track edge (corner 3, 1520 m)")
        assert rows[ids["not_scored"]]["scoring"].startswith("not scored") and rows[ids["good"]]["why_not_counted"] is None
        assert {r[0] for r in digest.list_laps(db, viewer, validity="invalid")["rows"]} == {ids[k] for k in INVALID}
        session = digest.stint_session(db, viewer, ids["good"])["laps"]
        by_id = {r[0]: dict(zip(session["columns"], r)) for r in session["rows"]}
        assert by_id[ids["held"]]["counts"] is False and by_id[ids["measured"]]["why_not_counted"]
        other = db.get(Driver, pair["driver_id"])
        for answer in (digest.compare_laps(db, other, good, lap_b=wrong), digest.lap_summary(db, other, wrong), digest.lap_telemetry(db, other, wrong)):
            assert f"Lap {wrong}: invalid" in answer["not_counting"]
        assert "not_counting" not in digest.lap_summary(db, other, good)
        assert digest.compare_laps(db, other, good, lap_b=wrong)["lap_b"]["reasons"]
        assert [lap["counts"] for lap in digest.setup_data(db, other, [good, wrong])["laps"]] == [True, False]


# ---------------------------------------------------------------- "Analyse last lap" in the client

@pytest.mark.parametrize("valid", [True, False])
def test_the_client_opens_the_last_lap_whatever_it_is_worth(valid):
    from types import SimpleNamespace

    from client.gui.app import GarageApp, LapResult

    state = SimpleNamespace(lap=LapResult(lap_time=88.0, is_valid=valid, key="lap.json"), lap_ids={}, last_lap_id=40)
    opened = []
    window = SimpleNamespace(_state=state, _on_open_analysis=opened.append)
    window._last_lap_target = lambda: GarageApp._last_lap_target(window)
    GarageApp._open_last_lap(window)
    assert opened == [], "not uploaded yet: never another lap instead"
    state.lap_ids["lap.json"] = 41
    GarageApp._open_last_lap(window)
    assert opened == [41]
