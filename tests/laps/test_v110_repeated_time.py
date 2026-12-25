"""V1.1, final review M2: LMU still showed an earlier lap's time after the whole late window. The lap waits for an admin."""
from __future__ import annotations

import pytest

from server.laps.lap_marks import reasons_of
from tests.helpers.v093 import clean_lap, lap_row, register, upload_df


def _report(lmu=90.0, measured=90.35, complete=True, after=None, **more):
    late = {"seconds": 6.0, "complete": complete, "lap_time_at_line": lmu, "last_lap_time": lmu if after is None else after,
            "steps": [], "penalties": [], "can_see_excursions": True}
    return {"reasons": [], "late": late, "lap_time_unconfirmed": {"lmu": lmu, "measured": measured}, **more}


def test_the_lap_is_held_with_its_own_reason_and_counts_after_an_approval(client):
    me = register(client, "Standing Time")
    answer = upload_df(client, me, clean_lap(lap_time=90.35), lap_time=90.0, lap_report=_report(), driven=False)
    lap = lap_row(answer["lap_id"])
    assert (lap.is_valid, lap.review_status) == (True, "held")
    assert [f["code"] for f in lap.validation["findings"] if f["severity"] == "review"] == ["lap_time_repeated"]
    assert answer["counts"] is False and answer["in_review"] is True and not answer["personal_best"]
    assert [r["code"] for r in reasons_of(lap)] == ["lap_time_repeated"]
    assert client.get("/leaderboard/car/Le%20Mans/499P (2025)").json() == []
    # a slower one waits, too: it is no "only left the track"
    fast = upload_df(client, me, clean_lap(lap_time=85.0, seed=3), lap_time=85.0, lap_number=5, recorded_at=1_700_001_000)
    slow = upload_df(client, me, clean_lap(lap_time=90.3, seed=4), lap_time=90.0, lap_number=9, recorded_at=1_700_002_000, lap_report=_report(), driven=False)
    assert fast["counts"] is True and lap_row(slow["lap_id"]).review_status == "held"


@pytest.mark.parametrize("report", [
    _report(complete=False),                       # the session ended: nobody knows what LMU would have written
    _report(after=90.1),                           # LMU did write another time
    {**_report(), "lap_time_unconfirmed": None},
    {"reasons": [], "lap_time_unconfirmed": {"lmu": 90.0, "measured": 90.35}},
])
def test_nothing_is_said_without_proof(client, report):
    me = register(client, "No Proof")
    answer = upload_df(client, me, clean_lap(lap_time=90.1), lap_time=90.0, lap_report=report, driven=False)
    assert "lap_time_repeated" not in [f["code"] for f in lap_row(answer["lap_id"]).validation["findings"]]
    assert answer["counts"] is True


def test_a_lap_uploaded_twice_says_counts_too(client):
    me = register(client, "Twice")
    first, again = (upload_df(client, me, clean_lap()) for _ in range(2))
    assert again["duplicate"] is True and first["counts"] is again["counts"] is True
