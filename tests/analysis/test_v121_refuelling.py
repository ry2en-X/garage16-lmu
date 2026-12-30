"""V1.2.1: how much was filled in. LMU raises the level by about 0.04 l per sample; those steps used to count as noise."""

from __future__ import annotations

import numpy as np
import pytest

from server.analysis import lap_insights
from server.analysis.lap_insights import refuelled


def _stop(low, high, step, before=60.0):
    """Driving, standing, filling in steps of `step` litres, driving again."""
    return np.concatenate([np.linspace(before, low, 3000), np.full(200, low), np.arange(low, high, step), np.linspace(high, high - 1.0, 3000)])


@pytest.mark.parametrize("step", [0.02, 0.0402, 0.05, 0.2, 2.0])
def test_the_same_amount_whatever_the_size_of_the_steps(step):
    assert refuelled(_stop(8.07, 90.0, step)) == pytest.approx(81.93, abs=0.05 + step)


def test_noise_and_driving_add_nothing():
    rng = np.random.default_rng(1)
    level = np.linspace(80.0, 76.0, 20_000)
    assert refuelled(level) == 0.0 and refuelled(np.array([5.0, 5.0])) == 0.0
    assert refuelled(level + rng.normal(0, 0.01, level.size)) == 0.0
    noisy = _stop(8.0, 90.0, 0.04)
    assert refuelled(noisy + rng.normal(0, 0.01, noisy.size)) == pytest.approx(82.0, abs=0.2)


def test_two_stops_in_one_lap_and_a_pause_while_filling():
    twice = np.concatenate([_stop(10.0, 30.0, 0.04), _stop(9.0, 50.0, 0.04, before=29.0)])
    assert refuelled(twice) == pytest.approx(20.0 + 41.0, abs=0.2)
    pause = np.concatenate([np.linspace(20, 10, 500), np.arange(10, 30, 0.04), np.full(300, 30.0), np.arange(30, 40, 0.04)])
    assert refuelled(pause) == pytest.approx(30.0, abs=0.1)


def test_the_fuel_used_on_a_lap_with_a_stop_is_right_again():
    from tests.analysis.test_laptime import _columns

    level = _stop(8.0, 90.0, 0.04, before=10.0)
    stats = lap_insights.compute(_columns(level.size, fuel=level), lap_time=150.0)
    assert stats["fuel_added_l"] == pytest.approx(82.0, abs=0.1) and stats["fuel_used_l"] == pytest.approx(3.0, abs=0.1)
