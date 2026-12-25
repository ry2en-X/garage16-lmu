"""V1.1.1: web sessions that ended and PCs disconnected more than 30 days ago are deleted by the background task."""
from __future__ import annotations

from datetime import timedelta


def test_only_what_ended_long_ago_goes(client):
    from server.accounts import identities
    from server.core.database import SessionLocal
    from server.core.models import DeviceToken, Session

    driver = client.post("/accounts/register", params={"display_name": "Driver"}).json()["driver_id"]
    now, day = identities.utcnow(), timedelta(days=1)
    sessions = {"expired long ago": (now - 31 * day, None), "expired lately": (now - 29 * day, None),
                "signed out long ago": (now + 5 * day, now - 31 * day), "signed out lately": (now + 5 * day, now - day), "open": (now + 5 * day, None)}
    pcs = {"gone long ago": now - 31 * day, "gone lately": now - 29 * day, "connected": None}
    with SessionLocal() as db:
        db.add_all([Session(session_token_hash=k, driver_id=driver, expires_at=e, revoked_at=r) for k, (e, r) in sessions.items()])
        db.add_all([DeviceToken(token_hash=k, name=k, driver_id=driver, revoked_at=r, created_at=now - 400 * day) for k, r in pcs.items()])
        db.commit()
    identities.sweep_cycle()
    with SessionLocal() as db:
        assert {s.session_token_hash for s in db.query(Session)} == {"expired lately", "signed out lately", "open"}
        assert {d.name for d in db.query(DeviceToken)} == {"gone lately", "connected"}
