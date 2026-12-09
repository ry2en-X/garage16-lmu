"""V1.0.5: /driver/<name> in one request — by-slug?include=profile brings the public profile (with the
progress overview) along, the same answer GET /public/drivers/{id}?include=progress gives."""
from __future__ import annotations

from tests.helpers.v093 import register


def test_by_slug_with_the_profile_is_the_same_as_the_profile_call(client):
    me = register(client, "Moritz Lachnit")
    found = client.get("/api/v1/public/drivers/by-slug/moritz-lachnit", params={"include": "profile"})
    assert found.status_code == 200
    body = found.json()
    assert body["driver_id"] == me["driver_id"] and body["renamed"] is False
    direct = client.get(f"/api/v1/public/drivers/{me['driver_id']}", params={"include": "progress"}).json()
    assert body["profile"] == direct
    # without include: exactly the old answer
    plain = client.get("/api/v1/public/drivers/by-slug/moritz-lachnit").json()
    assert "profile" not in plain
    assert client.get("/api/v1/public/drivers/by-slug/moritz-lachnit", params={"include": "laps"}).status_code == 400
    assert client.get("/api/v1/public/drivers/by-slug/nobody", params={"include": "profile"}).status_code == 404
