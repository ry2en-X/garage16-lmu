"""V1.0.5 WP-C: /analysis/compare?include=health,events,corner_history returns the three
follow-up answers in one response; the single endpoints stay and answer the same."""
from __future__ import annotations

import json

from tests.helpers.v093 import clean_lap, headers, register, upload_df

COMPARE = "/telemetry/analysis/compare"


def _laps(client, name):
    me = register(client, name)
    ids = [upload_df(client, me, clean_lap(seed=40 + i), lap_number=i + 1, recorded_at=1_700_000_000 + 100 * i)["lap_id"]
           for i in range(3)]
    return me, ids


def test_include_embeds_health_events_and_corner_history(client):
    me, ids = _laps(client, "Include")
    a, b = ids[2], ids[1]
    plain = client.get(COMPARE, params={"lap_a": a, "lap_b": b}, headers=headers(me))
    assert "included" not in plain.json()
    res = client.get(COMPARE, params={"lap_a": a, "lap_b": b, "include": "health,events,corner_history"}, headers=headers(me))
    assert res.status_code == 200
    included = res.json()["included"]
    assert set(included) == {"health", "events", "corner_history"}
    h = lambda lap: client.get(f"/telemetry/analysis/laps/{lap}/health", headers=headers(me)).json()  # noqa: E731
    assert included["health"]["a"] == h(a) and included["health"]["b"] == h(b)
    assert included["events"] == client.get("/telemetry/analysis/events", params={"lap_a": a, "lap_b": b}, headers=headers(me)).json()
    single = client.get("/telemetry/analysis/corner-history", params={"lap_id": a}, headers=headers(me)).json()
    assert included["corner_history"] == single
    assert all("session_type" in lap for lap in single["laps"])


def test_include_single_lap_and_unknown_part(client):
    me, ids = _laps(client, "IncludeOne")
    res = client.get(COMPARE, params={"lap_a": ids[2], "include": "health"}, headers=headers(me)).json()
    assert res["included"]["health"]["b"] is None
    bad = client.get(COMPARE, params={"lap_a": ids[2], "include": "nonsense"}, headers=headers(me))
    assert bad.status_code == 400


def test_include_changes_the_etag_and_304_still_works(client):
    me, ids = _laps(client, "IncludeEtag")
    params = {"lap_a": ids[2], "lap_b": ids[1]}
    plain = client.get(COMPARE, params=params, headers=headers(me))
    with_inc = client.get(COMPARE, params={**params, "include": "events"}, headers=headers(me))
    assert plain.headers["etag"] != with_inc.headers["etag"]
    again = client.get(COMPARE, params={**params, "include": "events"},
                       headers={**headers(me), "If-None-Match": with_inc.headers["etag"]})
    assert again.status_code == 304
    assert json.loads(with_inc.content)["laps"]["a"]["id"] == ids[2]
