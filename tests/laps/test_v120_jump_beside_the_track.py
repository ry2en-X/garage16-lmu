"""V1.2: LMU's lap distance jumps back while a car is far beside the track — the lap is no implausible file for that."""
from __future__ import annotations

import numpy as np

from server.laps.validation import validate_dataframe
from tests.helpers.v093 import clean_lap
from tests.laps.test_validation import _meta


def lap(jump=7.4, lateral=25.0, moved=0.16):
    df = clean_lap(seed=4)
    n, at = len(df), 1500
    df["pos_x"], df["pos_z"] = np.cumsum(np.full(n, moved)), np.zeros(n)
    df["path_lateral"], df["track_edge"] = np.zeros(n), np.full(n, 6.0)
    df.loc[at - 20:at + 20, "path_lateral"] = lateral
    dist = df["lap_dist"].to_numpy(dtype=float).copy()
    dist[at:at + 10] = dist[at - 1] - jump
    df["lap_dist"] = dist
    return df


def jumps(df):
    return [reason for reason in validate_dataframe(df, _meta(sample_count=len(df))).reasons if "backward jumps" in reason]


def test_only_a_jump_of_lmus_own_is_excused():
    assert not jumps(lap())
    assert jumps(lap(lateral=1.0)), "on the track"
    assert jumps(lap(jump=80.0)), "too far"
    assert jumps(lap(moved=9.0)), "the car itself was put somewhere else"
    assert jumps(lap().drop(columns=["pos_x"])), "nothing to check it with"
