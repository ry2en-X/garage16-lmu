"""V1.0.9: the driver profile says how many laps were uploaded, valid, invalid and in review — for everyone,
and the three add up to the first. A lap in review is not also valid; quarantine is not named."""

from __future__ import annotations

from server.core.database import SessionLocal
from server.core.models import Lap
from tests.analysis.test_analysis_end_to_end import _register, _upload

# (is_valid, review_status)
STATES = [(True, None), (True, "cleared"), (True, "held"), (True, "pending"), (False, "held"),
          (False, None), (False, "invalidated"), (True, "quarantined"), (False, "quarantined")]


def test_the_figures_add_up_and_a_lap_in_review_counts_once(client):
    me = _register(client, "Me")
    ids = [_upload(client, me, lap_time=90.0 + n, seed=10 + n, lap_number=n + 1)["lap_id"] for n in range(len(STATES))]
    with SessionLocal() as db:
        for lap_id, (valid, review) in zip(ids, STATES):
            lap = db.get(Lap, lap_id)
            lap.is_valid, lap.review_status = valid, review
        db.commit()
    response = client.get(f"/api/v1/public/drivers/{me['driver_id']}")   # no sign-in
    body = response.json()
    assert (body["laps_all"], body["laps_accepted"], body["laps_invalid"], body["laps_review"]) == (9, 2, 4, 3)
    assert body["laps_valid"] == 5, "the figure of V1.0.5 keeps its meaning (is_valid)"
    assert body["total_laps"] == 3, "leaderboards: the pending lap still counts"
    assert "quarantin" not in response.text.lower()


def test_a_driver_without_laps_has_zeros(client):
    me = _register(client, "Nobody")
    body = client.get(f"/api/v1/public/drivers/{me['driver_id']}").json()
    assert (body["laps_all"], body["laps_accepted"], body["laps_invalid"], body["laps_review"]) == (0, 0, 0, 0)
