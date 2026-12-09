"""V1.0.5 WP-D: a sector time of 0 is "missing" (null), never stored or shown as 0.000."""
from __future__ import annotations

from tests.helpers.synthetic_lap import make_lap
from tests.helpers.v093 import headers, lap_row, register, upload_df

from server.laps.sector_times import clean_sector_times, usable_sector_times


def test_clean_sector_times():
    assert clean_sector_times([32.46, 0, 0.0]) == [32.46, None, None]
    assert clean_sector_times([0, 0, 0]) == [None, None, None]
    assert clean_sector_times([30.0, 31.5, 29.0]) == [30.0, 31.5, 29.0]
    assert clean_sector_times(None) == []
    assert usable_sector_times([1, None, 2]) is None
    assert usable_sector_times([1, 2, 3]) == [1.0, 2.0, 3.0]


def test_upload_stores_zero_sectors_as_null(client):
    account = register(client, "Sektor Null")
    out = upload_df(client, account, make_lap(lap_time=90.0), sector_times=[32.46, 0.0, 0.0])
    lap = lap_row(out["lap_id"])
    assert lap.sector_times == [32.46, None, None]
    # list, leaderboard and LLM digest give null, not 0.0
    listed = client.get("/telemetry/laps", headers=headers(account)).json()
    assert listed[0]["sector_times"] == [32.46, None, None]
    board = client.get("/leaderboard/class/Le%20Mans/Hyper").json()
    assert board and board[0]["sector_times"] == [32.46, None, None]


def test_digest_text_says_null():
    from server.llm.digest import _sector_text

    assert _sector_text([32.46, None, None]) == "32.46/null/null"
    assert _sector_text([]) is None


def test_missing_sectors_do_not_crash_the_analysis_helpers():
    from server.analysis.telemetry_analysis import sector_distances
    from server.laps.lap_check import sectors_ok
    from types import SimpleNamespace

    from server.laps.validation import validate_dataframe

    assert sectors_ok([32.4, None, None]) is False
    assert sectors_ok([30.0, 30.0, 30.0]) is True
    assert sector_distances(None, [32.4, None, None]) == []   # returns before the series is touched
    # a re-check of a stored lap (None sectors) must not crash and must not fail the sector sum
    meta = SimpleNamespace(lap_time=90.0, sector_times=[32.4, None, None], sample_count=3000, tail_samples=None)
    result = validate_dataframe(make_lap(lap_time=90.0), meta)
    assert not any("sector_times sum" in str(e) for e in getattr(result, "errors", []))
