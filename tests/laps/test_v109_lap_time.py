"""V1.0.9 (A1): the reported lap time must be the time the telemetry takes.

Until V1.0.8 a lap with 90.0 s of telemetry could be reported as 87.5 s: only a difference of 3 % (at Le Mans
about 7 s) was noticed. Now such a lap waits for an admin. The first half uploads through the real endpoint, the
second half checks what honest recordings look like (tests/helpers/driven_laps.py records like the client does)."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from server.core.config import Settings, settings
from server.core.database import SessionLocal
from server.core.models import Lap, RecordEvent
from server.laps import lap_decision as ld
from server.laps import lap_trace, review, track_limits as tl
from tests.helpers.driven_laps import GT3, HYPERCAR, LAYOUTS, drive
from tests.helpers.v093 import clean_lap, headers, lap_row, register, upload_df

ADMIN = {"X-Admin-Token": "test-admin-token"}


def _codes(lap):
    return [f["code"] for f in lap.validation["findings"] if f["severity"] != "info"]


def _records():
    with SessionLocal() as db:
        return [(e.lap_id, e.record_type) for e in db.query(RecordEvent)]


def _columns(df):
    return {name: df[name].to_numpy(dtype=float) for name in df if df[name].dtype != object}


def _difference(df, lap_time, tail=0, **kw):
    return ld.time_difference(lap_trace.lap_clock(_columns(df), tail), lap_time, **kw)


# ---------------------------------------------------------------- the attack, end to end

def test_90_seconds_of_telemetry_are_not_a_lap_of_87_5(client):
    me = register(client, "Forger")
    answer = upload_df(client, me, clean_lap(lap_time=90.0), lap_time=87.5, driven=False)
    lap = lap_row(answer["lap_id"])
    assert (lap.is_valid, lap.review_status, lap.validation["status"]) == (True, "held", "review")
    assert answer["garage16_best"] is False and answer["personal_best"] is False and answer["in_review"] is True
    [finding] = [f for f in lap.validation["findings"] if f["code"] == "lap_time_mismatch"]
    assert finding["tier"] == "quality" and finding["severity"] == "review"
    assert finding["detail"] == {"lap_time": 87.5, "telemetry_s": 90.0, "difference_s": 2.5, "limit_s": 0.5}
    # no record event exists: they are what the leaderboard's gold and the Discord message are made from
    assert _records() == []
    assert client.get("/leaderboard/car/Le%20Mans/499P (2025)").json() == []


def test_an_admin_can_still_let_it_count(client):
    me = register(client, "Explained")
    lap_id = upload_df(client, me, clean_lap(lap_time=90.0), lap_time=89.0, driven=False)["lap_id"]
    assert lap_row(lap_id).review_status == "held"
    assert client.post(f"/admin/laps/{lap_id}/review", json={"decision": "clear"}, headers=ADMIN).json()["records"] == ["PR", "WR"]


def test_the_3_percent_limit_still_rejects(client):
    me = register(client, "Far Off")
    lap = lap_row(upload_df(client, me, clean_lap(lap_time=90.0), lap_time=86.0, driven=False)["lap_id"])
    assert lap.is_valid is False and any("duration" in r for r in lap.invalid_reason)


@pytest.mark.parametrize("reported,held", [(89.55, False), (89.4, True), (90.45, False), (90.6, True)])
def test_the_limit_is_half_a_second_in_both_directions(client, reported, held):
    me = register(client, "Limit")
    lap = lap_row(upload_df(client, me, clean_lap(lap_time=90.0), lap_time=reported, driven=False)["lap_id"])
    assert lap.is_valid is True and (lap.review_status == "held") is held, lap.validation["findings"]


def test_the_limit_comes_from_the_environment(client, monkeypatch):
    me = register(client, "Tolerant")
    monkeypatch.setattr(settings, "lap_time_tolerance_s", 1.0)
    assert lap_row(upload_df(client, me, clean_lap(lap_time=90.0), lap_time=89.2, driven=False)["lap_id"]).review_status is None
    monkeypatch.setattr(settings, "lap_time_tolerance_s", 0.0)              # switched off
    lap = lap_row(upload_df(client, me, clean_lap(lap_time=90.0, seed=3), lap_time=88.0, lap_number=2, track="Spa", driven=False)["lap_id"])
    assert "lap_time_mismatch" not in _codes(lap)


@pytest.mark.parametrize("raw,value", [(None, 0.5), ("", 0.5), ("0.8", 0.8), ("0,8", 0.8), ("0", 0.0), ("-1", 0.5), ("abc", 0.5), ("nan", 0.5)])
def test_a_wrong_setting_means_the_default(monkeypatch, raw, value):
    monkeypatch.delenv("GARAGE16_LAP_TIME_TOLERANCE_S", raising=False)
    if raw is not None:
        monkeypatch.setenv("GARAGE16_LAP_TIME_TOLERANCE_S", raw)
    default = {f.name: f for f in dataclasses.fields(Settings)}["lap_time_tolerance_s"].default_factory
    assert default() == value


def test_the_automatic_release_never_lets_it_through(client):
    me = register(client, "Waiting")
    lap = lap_row(upload_df(client, me, clean_lap(lap_time=90.0), lap_time=88.0, driven=False)["lap_id"])
    assert review.auto_release_reason(lap) == "other_reason"
    # nor together with the one finding that may be released by itself
    lap.validation = {**lap.validation, "findings": lap.validation["findings"] + [{"code": "four_wheels_off", "severity": "review", "tier": "heuristic"}]}
    assert review.auto_release_reason(lap) == "other_reason"


NEW_CODES = ("lap_time_mismatch", "sector_times_mismatch", "track_length_mismatch", "track_path_mismatch",
             "car_signals_mismatch", "telemetry_near_copy")


@pytest.mark.parametrize("code", NEW_CODES)
def test_new_rules_only_ever_ask_for_a_review(code):
    rule = tl.RULES[code]
    assert (rule.tier, rule.severity) == ("quality", "review") and code in tl.MESSAGES
    assert code not in tl.PROMOTABLE and tl.severity_of(code, promote={code}) == "review"
    lap = Lap(is_valid=True, review_status="held", client_claimed_valid=True,
              validation={"findings": [{"code": code, "severity": "review", "tier": "quality"},
                                       {"code": "four_wheels_off", "severity": "review", "tier": "heuristic"}]})
    assert review.auto_release_reason(lap) == "other_reason"


# ---------------------------------------------------------------- what honest recordings look like

@pytest.mark.parametrize("track", sorted(LAYOUTS))
@pytest.mark.parametrize("car", [HYPERCAR, GT3], ids=lambda c: c.key)
def test_honest_laps_stay_far_below_the_limit(track, car):
    """Frames, polls, the lap distance of the scoring block and the tail as the client records them."""
    for lap in range(8):
        for poll_hz in (60.0, 20.0):
            driven = drive(track, car, driver=lap % 3, lap=lap, poll_hz=poll_hz)
            assert abs(_difference(driven.df, driven.lap_time, driven.tail_samples)) < 0.1
            # an older client that does not name its tail
            assert abs(_difference(driven.df, driven.lap_time, 0)) < 0.25


def test_the_time_before_the_first_sample_counts():
    df = drive().df
    late = df[df["lap_dist"] >= 100.0].reset_index(drop=True)            # the client joined 100 m after the line
    late["t"] -= late["t"].iloc[0]
    driven = drive()
    raw = float(late["t"].iloc[-1 - driven.tail_samples])
    assert driven.lap_time - raw > 1.0 and abs(_difference(late, driven.lap_time, driven.tail_samples)) < 0.15


def test_cutting_the_start_off_does_not_make_a_lap_faster():
    """The first 1.5 s are removed and the time is reported 1.5 s shorter: raw duration and time agree."""
    driven = drive("Long GP")
    cut = driven.df[driven.df["t"] >= 1.5].reset_index(drop=True)
    cut["t"] -= cut["t"].iloc[0]
    assert _difference(cut, driven.lap_time - 1.5, driven.tail_samples) > 1.0


def test_a_long_tail_cannot_hide_seconds():
    """The number of samples after the line comes from the client: only 0.6 s of them are believed."""
    driven = drive("Long GP")
    hidden = driven.tail_samples + int(2.5 * 60)
    assert _difference(driven.df, driven.lap_time - 2.5, hidden) > 1.8
    assert abs(_difference(driven.df, driven.lap_time, driven.tail_samples)) < 0.1
    # LMU never reset the lap distance: the client waits 30 polls (0.5 s), which is a believable tail
    more = driven.df.iloc[-1:].loc[[driven.df.index[-1]] * 30].reset_index(drop=True)
    more["t"] = driven.df["t"].iloc[-1] + np.arange(1, 31) / 60.0
    assert abs(_difference(pd.concat([driven.df, more], ignore_index=True), driven.lap_time, driven.tail_samples + 30)) < 0.2


def test_the_first_samples_of_the_next_lap_are_never_part_of_the_time():
    """Clients up to 0.9.3.1: up to 3 s of the next lap at the end of the file (validation.trailing_reset)."""
    df = clean_lap(lap_time=90.0)
    after = df.iloc[:60].copy()
    after["t"] = 90.0 + 0.03 * np.arange(1, 61)
    assert _difference(pd.concat([df, after], ignore_index=True), 90.0, 60) == pytest.approx(0.0, abs=0.05)


def test_standing_on_the_grid_does_not_count_against_the_lap():
    df = clean_lap(lap_time=90.0)
    grid = df.iloc[[0]].loc[[0] * 100].reset_index(drop=True)
    grid["t"], grid["speed"] = 0.02 * np.arange(100), 0.0
    df["t"] += 2.0
    standing = pd.concat([grid, df], ignore_index=True)
    assert _difference(standing, 90.0) == 0.0 and _difference(standing, 92.0) == 0.0
    assert _difference(standing, 88.0) == pytest.approx(2.0, abs=0.05)          # still no way to save time


def test_a_missed_poll_at_the_line_is_not_held():
    driven = drive()
    body = len(driven.df) - driven.tail_samples
    gap = driven.df.drop(index=range(body - 40, body)).reset_index(drop=True)     # 0.7 s without samples before the line
    assert abs(_difference(gap, driven.lap_time, driven.tail_samples)) < 0.1


def test_lmu_times_on_whole_seconds_get_the_rounding_on_top():
    """Le Mans 3:27.000: the time is LMU's fallback value, up to half a second off by itself."""
    assert ld.time_limit(207.0, 0.5) == 0.7 and ld.time_limit(207.371, 0.5) == 0.5 and ld.time_limit(207.0, 1.0) == 1.0
    df = clean_lap(lap_time=207.45, n=5000)
    findings = ld._lap_time(lap_trace.lap_clock(_columns(df)), 207.0, 0.5, 0.0)
    assert findings == []
    assert [f.code for f in ld._lap_time(lap_trace.lap_clock(_columns(df)), 206.0, 0.5, 0.0)] == ["lap_time_mismatch"]


def test_a_time_lmu_never_confirmed_is_judged_like_any_other(client):
    """The client could not get this lap's time from LMU and sent the previous lap's (lap_time_unconfirmed). It is
    not the time of this lap: an admin looks at it. When it does fit, the lap counts."""
    me = register(client, "Late LMU")
    report = {"reasons": [], "lap_time_unconfirmed": {"lmu": 88.8, "measured": 90.0}}
    wrong = upload_df(client, me, clean_lap(lap_time=90.0), lap_time=88.8, lap_report=report, driven=False)
    fits = upload_df(client, me, clean_lap(lap_time=90.0, seed=2), lap_time=90.1, lap_number=2, track="Spa",
                     lap_report={"reasons": [], "lap_time_corrected": {"from": 88.8, "to": 90.1, "after_s": 0.4}}, driven=False)
    assert lap_row(wrong["lap_id"]).review_status == "held" and lap_row(fits["lap_id"]).review_status is None


def test_nothing_is_said_when_the_time_cannot_be_measured():
    clock = lap_trace.lap_clock
    df = clean_lap(lap_time=90.0)
    whole = _columns(df)
    assert clock({"t": whole["t"]}) is None and clock({}) is None
    assert clock({k: v[:2] for k, v in whole.items()}) is None
    assert clock({**whole, "t": np.full(len(df), np.nan)}) is None and clock({**whole, "t": np.zeros(len(df))}) is None
    assert clock(whole, tail=len(df)) is None
    assert ld.time_difference(None, 90.0) is None and ld.time_difference(clock(whole), None) is None
    assert ld.time_difference(clock(whole), True) is None and ld.time_difference(clock(whole), 0.0) is None
    without_speed = {k: v for k, v in whole.items() if k != "speed"}
    assert clock(without_speed).measured == pytest.approx(90.0)


def test_removing_the_world_position_is_noticed(client):
    me = register(client, "No Position")
    df = clean_lap(seed=1)
    gone = lap_row(upload_df(client, me, df.drop(columns=["pos_x"]))["lap_id"])
    still = df.copy()
    still["pos_x"], still["pos_z"] = 0.0, 0.0
    fixed = lap_row(upload_df(client, me, still, lap_number=2)["lap_id"])
    assert _codes(gone) == ["signals_missing"] and _codes(fixed) == ["signals_missing"]


def test_the_stored_laps_are_not_judged_again_by_the_background_work(client):
    """The figures refresh fills in the comparison figures; validity, verdict and review stay as they were."""
    from server.ops import figures_refresh
    me = register(client, "Old Lap")
    lap_id = upload_df(client, me, clean_lap(lap_time=90.0), lap_time=88.0, driven=False)["lap_id"]
    before = {"is_valid": True, "review_status": None, "validation": {"version": 3, "status": "valid", "findings": []}}
    with SessionLocal() as db:                                        # as V1.0.8 stored it
        lap = db.get(Lap, lap_id)
        lap.review_status, lap.validation = None, before["validation"]
        lap.lap_stats = {k: v for k, v in lap.lap_stats.items() if k != "trace"} | {"version": 7}
        db.commit()
    assert figures_refresh.run(pause_s=0)["recomputed"] == 1
    lap = lap_row(lap_id)
    assert {k: getattr(lap, k) for k in before} == before
    assert lap.lap_stats["trace"]["seconds"] == 90.0
    assert "trace" not in client.get(f"/telemetry/analysis/laps/{lap_id}", headers=headers(me)).json()["lap"]["stats"]
