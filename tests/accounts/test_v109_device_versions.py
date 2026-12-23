"""V1.0.9: Account -> My PCs shows each PC's client version and last upload (stored since 1.0.6,
until now only visible to the admin and in the data export)."""

from __future__ import annotations

from datetime import datetime

from server.core.database import SessionLocal
from server.core.models import DeviceToken, Driver
from server.core.security import hash_token


def test_the_device_list_names_client_version_and_last_upload(client):
    account = client.post("/accounts/register", params={"display_name": "Mika"}).json()
    db = SessionLocal()
    try:
        driver = db.query(Driver).filter(Driver.id == account["driver_id"]).one()
        db.add(DeviceToken(driver_id=driver.id, token_hash=hash_token("rig"), name="SIM-RIG",
                           client_version="1.0.9", last_upload_at=datetime(2026, 12, 20, 18, 30)))
        db.add(DeviceToken(driver_id=driver.id, token_hash=hash_token("new"), name="Laptop"))
        db.commit()
    finally:
        db.close()
    rows = client.get("/accounts/devices", headers={"Authorization": f"Bearer {account['auth_token']}"}).json()
    by_name = {d["name"]: d for d in rows}
    assert by_name["SIM-RIG"]["client_version"] == "1.0.9"
    assert by_name["SIM-RIG"]["last_upload_at"].startswith("2026-12-20T18:30")
    assert by_name["Laptop"]["client_version"] is None and by_name["Laptop"]["last_upload_at"] is None
