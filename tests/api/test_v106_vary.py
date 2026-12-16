"""V1.0.6 WP-1: `Vary` names every needed value exactly once — also on a 304, with CORS in play."""
from __future__ import annotations

from tests.helpers.synthetic_lap import make_lap
from tests.helpers.v093 import headers, register, upload_df


def _values(resp):
    raw = resp.headers.get_list("vary") if hasattr(resp.headers, "get_list") else [resp.headers["vary"]]
    return [v.strip().lower() for line in raw for v in line.split(",") if v.strip()]


def test_vary_has_each_value_once_on_200_and_304(client):
    me = register(client, "Vary Reader")
    lap_id = upload_df(client, me, make_lap(seed=11))["lap_id"]
    origin = {"Origin": "http://localhost:5173"}
    for path in (f"/api/v1/laps/{lap_id}/analysis", f"/api/v1/laps/{lap_id}/health",
                 f"/api/v1/drivers/{me['driver_id']}/laps", "/api/v1/stints/sessions"):
        first = client.get(path, headers={**headers(me), **origin})
        assert first.status_code == 200, (path, first.text[:200])
        again = client.get(path, headers={**headers(me), **origin, "If-None-Match": first.headers["etag"]})
        assert again.status_code == 304, path
        for resp in (first, again):
            values = _values(resp)
            assert len(values) == len(set(values)), (path, resp.status_code, values)
            assert {"authorization", "cookie", "origin"} <= set(values), (path, resp.status_code, values)
