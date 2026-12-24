"""V1.0.7: /stints/<track>/<day> finds the session however long ago it was (until_day)."""

from __future__ import annotations

from datetime import datetime, timezone

from server.core.database import SessionLocal
from server.core.models import Lap
from tests.analysis.test_analysis_end_to_end import _headers, _register, _upload

URL = "/api/v1/stints/sessions"
DAY = 86400


def test_only_sessions_up_to_the_day_after_are_sent(client):
    me = _register(client, "Me")
    noon = int(datetime(2026, 10, 5, 12, tzinfo=timezone.utc).timestamp())
    for n, at in enumerate((noon, noon + DAY, noon + 2 * DAY, noon + 30 * DAY)):
        lap_id = _upload(client, me, lap_time=90.0 + n, seed=70 + n, lap_number=n + 1)["lap_id"]
        with SessionLocal() as db:
            db.get(Lap, lap_id).recorded_at = at
            db.commit()

    def started(**params):
        res = client.get(URL, params={"track_name": "Le Mans", **params}, headers=_headers(me))
        assert res.status_code == 200, res.text
        return [s["started"] for s in res.json()["sessions"]]
    assert len(started()) == 4
    assert started(until_day="2026-10-05") == [noon + DAY, noon], "the day after comes along: a session past midnight stays whole"
    assert client.get(URL, params={"until_day": "gestern"}, headers=_headers(me)).status_code == 422
