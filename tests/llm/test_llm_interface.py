"""V1.0.4: the LLM interface — who may use it, personal keys, the compact data, MCP.

Real objects throughout: laps go through the real uploader into the real app
(tests/analysis/test_analysis_end_to_end.py), then are read back with an API key."""

from __future__ import annotations

import json

from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

ADMIN = {"X-Admin-Token": "test-admin-token"}


def _enable(client, account, on=True):
    resp = client.put(f"/api/v1/admin/drivers/{account['driver_id']}/llm", json={"enabled": on}, headers=ADMIN)
    assert resp.status_code == 200, resp.text


def _key(client, account, name="Claude"):
    resp = client.post("/api/v1/accounts/llm/keys", json={"name": name}, headers=_headers(account))
    assert resp.status_code == 201, resp.text
    return resp.json()["key"]


def _bearer(key):
    return {"Authorization": f"Bearer {key}"}


def test_nobody_is_in_by_default_and_the_admin_selects_drivers(client):
    me = _register(client, "Me")
    state = client.get("/api/v1/accounts/llm", headers=_headers(me)).json()
    assert state["allowed"] is False and state["mode"] == "selected" and state["keys"] == []
    assert client.post("/api/v1/accounts/llm/keys", json={}, headers=_headers(me)).status_code == 403

    _enable(client, me)
    key = _key(client, me)
    assert key.startswith("g16_")
    listed = client.get("/api/v1/accounts/llm", headers=_headers(me)).json()
    assert listed["allowed"] is True and len(listed["keys"]) == 1
    assert "key" not in listed["keys"][0] and listed["keys"][0]["prefix"] == key[:10]
    assert any(d["driver_id"] == me["driver_id"] for d in client.get("/api/v1/admin/llm", headers=ADMIN).json()["selected"])
    assert any(d["llm_access"] for d in client.get("/api/v1/admin/drivers", headers=ADMIN).json())


def test_a_key_works_until_access_is_taken_away_or_it_is_revoked(client):
    me, other = _register(client, "Me"), _register(client, "Other")
    _enable(client, me)
    key = _key(client, me)
    assert client.get("/api/v1/llm/overview", headers=_bearer(key)).status_code == 200
    assert client.get("/api/v1/llm/overview", headers={"X-API-Key": key}).status_code == 200
    # the driver's own token is not an LLM key, and a made-up key is refused the same way
    assert client.get("/api/v1/llm/overview", headers=_headers(me)).status_code == 401
    assert client.get("/api/v1/llm/overview", headers=_bearer("g16_nope")).status_code == 401

    # mode off: everybody out at once, keys stay
    assert client.put("/api/v1/admin/llm", json={"mode": "off"}, headers=ADMIN).status_code == 200
    assert client.get("/api/v1/llm/overview", headers=_bearer(key)).status_code == 403
    # mode all: drivers without the flag get in too
    client.put("/api/v1/admin/llm", json={"mode": "all"}, headers=ADMIN)
    assert client.get("/api/v1/accounts/llm", headers=_headers(other)).json()["allowed"] is True
    client.put("/api/v1/admin/llm", json={"mode": "selected"}, headers=ADMIN)
    assert client.get("/api/v1/accounts/llm", headers=_headers(other)).json()["allowed"] is False
    # deselected: refused without revoking
    _enable(client, me, on=False)
    assert client.get("/api/v1/llm/overview", headers=_bearer(key)).status_code == 403
    _enable(client, me)
    key_id = client.get("/api/v1/accounts/llm", headers=_headers(me)).json()["keys"][0]["id"]
    assert client.delete(f"/api/v1/accounts/llm/keys/{key_id}", headers=_headers(me)).status_code == 200
    assert client.get("/api/v1/llm/overview", headers=_bearer(key)).status_code == 401
    # another driver cannot revoke my key
    key2 = _key(client, me)
    key2_id = client.get("/api/v1/accounts/llm", headers=_headers(me)).json()["keys"][0]["id"]
    client.put("/api/v1/admin/llm", json={"mode": "all"}, headers=ADMIN)
    assert client.delete(f"/api/v1/accounts/llm/keys/{key2_id}", headers=_headers(other)).status_code == 404
    assert client.get("/api/v1/llm/overview", headers=_bearer(key2)).status_code == 200


def test_at_most_five_keys_and_the_mode_is_validated(client):
    me = _register(client, "Me")
    _enable(client, me)
    for i in range(5):
        _key(client, me, f"k{i}")
    assert client.post("/api/v1/accounts/llm/keys", json={"name": "six"}, headers=_headers(me)).status_code == 409
    assert client.put("/api/v1/admin/llm", json={"mode": "everyone"}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/admin/llm", json={"mode": "all"}).status_code == 403


def test_the_data_is_the_drivers_own_and_compact(client):
    me, rival = _register(client, "Me"), _register(client, "Rival")
    mine = _upload(client, me, lap_time=92.0, seed=31)["lap_id"]
    theirs = _upload(client, rival, lap_time=90.0, seed=32)["lap_id"]
    _enable(client, me)
    key = _key(client, me)

    overview = client.get("/api/v1/llm/overview", headers=_bearer(key)).json()
    assert overview["driver"]["name"] == "Me" and overview["laps"] == {"total": 1, "valid": 1}
    assert overview["driven"]["rows"][0][5] == mine

    laps = client.get("/api/v1/llm/laps", headers=_bearer(key)).json()
    assert [r[0] for r in laps["rows"]] == [mine], "only the key's own laps"
    assert laps["columns"][:3] == ["id", "date", "track"]

    summary = client.get(f"/api/v1/llm/laps/{mine}", headers=_bearer(key)).json()
    assert summary["lap"]["lap_time"] == 92.0 and summary["own"] is True and "speed" in summary["channels_available"]

    tel = client.get(f"/api/v1/llm/laps/{mine}/telemetry", params={"channels": "speed,throttle,gear", "step_m": 20},
                     headers=_bearer(key)).json()
    lines = tel["csv"].strip().splitlines()
    assert lines[0] == "dist_m,time_s,speed,throttle,gear"
    assert len(lines) - 1 == tel["grid"]["rows"] <= 600
    assert all(len(line.split(",")) == 5 for line in lines)
    # a stretch, and the row cap widens the step instead of sending more
    part = client.get(f"/api/v1/llm/laps/{mine}/telemetry", params={"start_m": 500, "end_m": 900, "step_m": 5},
                      headers=_bearer(key)).json()
    assert part["grid"]["start_m"] >= 500 and part["grid"]["rows"] <= 81
    capped = client.get(f"/api/v1/llm/laps/{mine}/telemetry", params={"step_m": 1, "max_rows": 100},
                        headers=_bearer(key)).json()
    assert capped["grid"]["rows"] <= 100
    assert client.get(f"/api/v1/llm/laps/{mine}/telemetry", params={"channels": "nope"},
                      headers=_bearer(key)).status_code == 422

    compared = client.get("/api/v1/llm/compare", params={"lap_a": mine, "reference": "garage16_best"},
                          headers=_bearer(key)).json()
    assert compared["lap_b"]["id"] == theirs and compared["lap_time_delta"] == 2.0
    assert compared["corners"]["columns"][:5] == ["n", "start_m", "apex_m", "end_m", "delta_s"]
    assert compared["delta_by_segment"]["rows"] and compared["sectors"]["rows"]
    assert len(json.dumps(compared)) < 30_000

    board = client.get("/api/v1/llm/leaderboard", params={"track": "le m", "car_class": "Hypercar"},
                       headers=_bearer(key)).json()
    assert board["track"] == "Le Mans" and [r[1] for r in board["rows"]] == ["Rival", "Me"]
    assert client.get("/api/v1/llm/channels", headers=_bearer(key)).json()["default"]
    assert client.get("/api/v1/llm/tracks", headers=_bearer(key)).json()["rows"]


def test_the_cars_position_is_offered_as_channels(client):
    """V1.2: pos_x/pos_y/pos_z next to catalog channels, in the order asked for."""
    me = _register(client, "Me")
    lap = _upload(client, me, lap_time=92.0, seed=31)["lap_id"]
    _enable(client, me)
    h = _bearer(_key(client, me))
    url = f"/api/v1/llm/laps/{lap}/telemetry"

    listed = {r[0]: r for r in client.get("/api/v1/llm/channels", headers=h).json()["rows"]}
    assert all(listed[k][2] == "m" for k in ("pos_x", "pos_y", "pos_z"))
    assert {"pos_x", "pos_y", "pos_z"} <= set(client.get(f"/api/v1/llm/laps/{lap}", headers=h).json()["channels_available"])

    tel = client.get(url, params={"channels": "pos_x,speed,pos_y,pos_z", "step_m": 5}, headers=h).json()
    lines = tel["csv"].strip().splitlines()
    assert lines[0] == "dist_m,time_s,pos_x,speed,pos_y,pos_z" and tel["missing_channels"] == []
    assert tel["units"]["pos_y"] == "m" and set(tel["position"]) == {"mirrored", "mirror_from_data"}
    rows = [[float(v) for v in line.split(",")] for line in lines[1:]]
    # two neighbouring points are as far apart in the world as on the distance axis
    steps = [((b[2] - a[2]) ** 2 + (b[5] - a[5]) ** 2) ** 0.5 for a, b in zip(rows, rows[1:])]
    assert abs(sum(steps) / len(steps) - tel["grid"]["step_m"]) < 0.05 * tel["grid"]["step_m"]

    alone = client.get(url, params={"channels": "pos_x,pos_z", "mode": "minmax"}, headers=h).json()
    assert alone["csv"].startswith("dist_m,time_s,pos_x,pos_z\n")
    assert "position" not in client.get(url, params={"channels": "speed"}, headers=h).json()


def test_a_lap_without_a_height_column_says_so(client, monkeypatch):
    me = _register(client, "Me")
    lap = _upload(client, me, lap_time=92.0, seed=31)["lap_id"]
    _enable(client, me)
    from server.analysis import telemetry_analysis

    read = telemetry_analysis.read_raw
    monkeypatch.setattr(telemetry_analysis, "read_raw",
                        lambda path, wanted, parquet: {k: v for k, v in read(path, wanted, parquet).items() if k != "pos_y"})
    telemetry_analysis.clear_lap_cache()
    tel = client.get(f"/api/v1/llm/laps/{lap}/telemetry", params={"channels": "pos_x,pos_y,pos_z"},
                     headers=_bearer(_key(client, me))).json()
    assert tel["missing_channels"] == ["pos_y"] and tel["csv"].startswith("dist_m,time_s,pos_x,pos_z\n")


def test_another_drivers_invalid_lap_stays_hidden(client):
    me, rival = _register(client, "Me"), _register(client, "Rival")
    hidden = _upload(client, rival, lap_time=90.0, seed=32)["lap_id"]
    client.patch(f"/api/v1/admin/laps/{hidden}/invalidate", json={"reason": "test"}, headers=ADMIN)
    _enable(client, me)
    key = _key(client, me)
    assert client.get(f"/api/v1/llm/laps/{hidden}", headers=_bearer(key)).status_code == 404
    assert client.get(f"/api/v1/llm/laps/{hidden}/telemetry", headers=_bearer(key)).status_code == 404


def test_big_answers_are_gzipped(client):
    me = _register(client, "Me")
    lap = _upload(client, me, lap_time=92.0, seed=31)["lap_id"]
    _enable(client, me)
    key = _key(client, me)
    resp = client.get(f"/api/v1/llm/laps/{lap}/telemetry", headers={**_bearer(key), "Accept-Encoding": "gzip"})
    assert resp.headers.get("content-encoding") == "gzip"
    assert resp.headers["cache-control"] == "no-store"
    assert int(resp.headers["content-length"]) < len(resp.content) / 2


def _rpc(client, path, method, params=None, headers=None, msg_id=1):
    body = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
    if msg_id is not None:
        body["id"] = msg_id
    return client.post(path, json=body, headers={"Accept": "application/json, text/event-stream", **(headers or {})})


def test_mcp_handshake_tools_and_calls(client):
    me = _register(client, "Me")
    lap = _upload(client, me, lap_time=92.0, seed=31)["lap_id"]
    _enable(client, me)
    key = _key(client, me)
    path, h = "/api/v1/llm/mcp", _bearer(key)

    init = _rpc(client, path, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                             "clientInfo": {"name": "test", "version": "1"}}, h).json()
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["capabilities"]["tools"] and "Garage16" in init["result"]["instructions"]
    assert _rpc(client, path, "notifications/initialized", headers=h, msg_id=None).status_code == 202
    assert _rpc(client, path, "ping", headers=h).json()["result"] == {}

    tools = _rpc(client, path, "tools/list", headers=h).json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"garage16_overview", "list_laps", "lap_summary", "lap_telemetry", "compare_laps", "stint_session",
            "leaderboard"} <= names
    assert all(t["annotations"]["readOnlyHint"] and "_handler" not in t for t in tools)

    called = _rpc(client, path, "tools/call", {"name": "lap_summary", "arguments": {"lap_id": lap}}, h).json()["result"]
    assert not called.get("isError") and json.loads(called["content"][0]["text"])["lap"]["id"] == lap
    tel = _rpc(client, path, "tools/call", {"name": "lap_telemetry",
                                            "arguments": {"lap_id": lap, "channels": ["speed"], "step_m": 20}}, h).json()
    assert json.loads(tel["result"]["content"][0]["text"])["csv"].startswith("dist_m,time_s,speed")
    session = _rpc(client, path, "tools/call", {"name": "stint_session", "arguments": {"lap_id": lap}}, h).json()
    assert not session["result"].get("isError"), session

    # a tool error is a result the assistant can read, an unknown tool/method a protocol error
    missing = _rpc(client, path, "tools/call", {"name": "lap_summary", "arguments": {"lap_id": 99999}}, h).json()
    assert missing["result"]["isError"] is True and "not found" in missing["result"]["content"][0]["text"]
    bad_arg = _rpc(client, path, "tools/call", {"name": "lap_summary", "arguments": {"lap": 1}}, h).json()
    assert bad_arg["result"]["isError"] is True
    assert _rpc(client, path, "tools/call", {"name": "drop_table"}, h).json()["error"]["code"] == -32602
    assert _rpc(client, path, "sampling/createMessage", {}, h).json()["error"]["code"] == -32601

    assert client.get(path, headers=h).status_code == 405
    assert _rpc(client, path, "ping", headers={**h, "MCP-Protocol-Version": "1999-01-01"}).status_code == 400
    assert _rpc(client, path, "ping").status_code == 401


def test_mcp_with_the_key_in_the_address(client):
    me = _register(client, "Me")
    _enable(client, me)
    key = _key(client, me)
    ok = _rpc(client, f"/api/v1/llm/mcp/k/{key}", "tools/call", {"name": "garage16_overview"}).json()
    assert json.loads(ok["result"]["content"][0]["text"])["driver"]["name"] == "Me"
    assert _rpc(client, "/api/v1/llm/mcp/k/g16_wrong", "ping").status_code == 401


def test_keys_are_in_the_export_and_go_with_the_account(client):
    from server.core.database import SessionLocal
    from server.core.models import ApiKey

    me = _register(client, "Me")
    _enable(client, me)
    key = _key(client, me)
    export = client.get("/api/v1/accounts/me/export", headers=_headers(me))
    assert export.status_code == 200, export.text
    assert export.json()["api_keys"][0]["prefix"] == key[:10] and key not in export.text
    assert client.delete(f"/api/v1/admin/drivers/{me['driver_id']}", params={"force": True}, headers=ADMIN).status_code == 200
    with SessionLocal() as db:
        assert db.query(ApiKey).count() == 0


def test_uvicorns_access_log_never_shows_a_key_in_the_address():
    import logging

    import server.main  # noqa: F401  (installs the filter)

    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4:5", "POST", "/api/v1/llm/mcp/k/g16_secret?x=1", "1.1", 200), None)
    for f in logging.getLogger("uvicorn.access").filters:
        f.filter(record)
    assert "g16_secret" not in record.getMessage() and "/llm/mcp/k/REDACTED?x=1" in record.getMessage()


def test_setup_data_from_every_sample_of_a_lap_or_stint(client):
    me = _register(client, "Me")
    laps = [_upload(client, me, lap_time=92.0 + i * 0.1, seed=40 + i, lap_number=i + 1)["lap_id"] for i in range(3)]
    other_track = _upload(client, me, lap_time=92.0, seed=60, track="Monza", lap_number=9)["lap_id"]
    _enable(client, me)
    key = _key(client, me)

    data = client.get("/api/v1/llm/setup", params={"laps": ",".join(map(str, laps))}, headers=_bearer(key)).json()
    assert [lap["id"] for lap in data["laps"]] == laps
    for wheel in ("fl", "fr", "rl", "rr"):
        tyre = data["tyres"][wheel]
        assert set(tyre["temp"]) == {"inner", "middle", "outer"} and "pressure_kpa" in tyre and "camber_deg" in tyre
        damper = data["chassis"]["damper"][wheel]
        if damper is not None:
            assert len(damper["histogram_pct"]) == len(data["chassis"]["damper"]["edges_mm_s"]) - 1
    assert data["balance_by_corner"] and all(c["laps"] == 3 for c in data["balance_by_corner"])
    assert "brake_bias_rear" in data["settings_driven"][str(laps[0])]
    assert "LMU does not report the set-up values" in data["notes"]
    assert len(json.dumps(data)) < 30_000

    # through MCP as well, one lap as a plain list
    rpc = _rpc(client, "/api/v1/llm/mcp", "tools/call", {"name": "setup_data", "arguments": {"lap_ids": [laps[0]]}},
               _bearer(key)).json()["result"]
    assert not rpc.get("isError") and json.loads(rpc["content"][0]["text"])["laps"][0]["id"] == laps[0]
    # one track and car only, at most 20 laps, numbers only
    mixed = client.get("/api/v1/llm/setup", params={"laps": f"{laps[0]},{other_track}"}, headers=_bearer(key))
    assert mixed.status_code == 422 and "same track" in mixed.text
    assert client.get("/api/v1/llm/setup", params={"laps": ",".join(["1"] * 3 + [str(i) for i in range(2, 30)])},
                      headers=_bearer(key)).status_code == 422
    assert client.get("/api/v1/llm/setup", params={"laps": "1;2"}, headers=_bearer(key)).status_code == 422


def test_minmax_keeps_the_peaks_between_grid_points(client):
    me = _register(client, "Me")
    lap = _upload(client, me, lap_time=92.0, seed=31)["lap_id"]
    _enable(client, me)
    key = _key(client, me)
    tel = client.get(f"/api/v1/llm/laps/{lap}/telemetry", params={"channels": "speed,throttle", "step_m": 20, "mode": "minmax"},
                     headers=_bearer(key)).json()
    lines = tel["csv"].strip().splitlines()
    assert lines[0] == "dist_m,time_s,speed,speed_min,speed_max,throttle,throttle_min,throttle_max"
    for line in lines[1:]:
        cells = line.split(",")
        speed, low, high = (float(c) if c else None for c in cells[2:5])
        if None not in (speed, low, high):
            assert low - 0.2 <= speed <= high + 0.2 and low <= high
    assert client.get(f"/api/v1/llm/laps/{lap}/telemetry", params={"mode": "max"}, headers=_bearer(key)).status_code == 422
