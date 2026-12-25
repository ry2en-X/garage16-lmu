"""V1.1 (E): a stint session names its car class, which the reference times are chosen by."""
from __future__ import annotations

from server.core.database import SessionLocal
from server.core.models import Lap
from tests.helpers.v093 import headers, register


def test_the_session_names_its_class(client):
    me = register(client, "Class Driver")
    with SessionLocal() as db:
        lap = Lap(driver_id=me["driver_id"], track_name="Monza", car_name="#1", car_model="499P", car_class="Hypercar",
                  session_type=10, lap_number=1, lap_time=96.0, sector_times=[30.0, 33.0, 33.0], is_valid=True,
                  client_claimed_valid=True, started_at=0.0, recorded_at=1_700_000_000, telemetry_hash="h",
                  telemetry_path="x")
        db.add(lap)
        db.commit()
        lap_id = lap.id
    resp = client.get("/api/v1/stints/session", params={"lap_id": lap_id}, headers=headers(me))
    assert resp.status_code == 200, resp.text
    assert resp.json()["car_class"] == "Hypercar"
