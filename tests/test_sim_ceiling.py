"""The best score any model could reach, measured by replaying the fake world."""
import numpy as np
import pandas as pd
import pytest

from pofp.prognostics.metrics import check_curves
from pofp.prognostics.snapshots import FEATURES
from pofp.sim.ceiling import best_nll, ceiling_curves, curves_from_counts, next_years, world_at
from pofp.sim.config import preset


@pytest.fixture(scope="module")
def world():
    return world_at(preset("medium", seed=3, n_terminals=4000), "2022-01-01")


def test_replays_differ_only_in_what_happens_next(world):
    week, charge, jobs = world.week, world.Q.copy(), world.jobcard
    (a, b), (again, _) = next_years(world, 2, seed=1), next_years(world, 2, seed=1)
    pd.testing.assert_frame_equal(a, again)                      # same seed, same year
    known = ["serial_hash", *FEATURES]
    pd.testing.assert_frame_equal(a[known], b[known])            # the past is fixed
    assert not a["time_days"].equals(b["time_days"])             # the future is not
    assert world.week == week and world.jobcard == jobs and np.array_equal(world.Q, charge)


def test_curves_from_counts():
    """Few years: pulled towards the fleet. Many years: the terminal's own frequency."""
    risky, safe = [0, 2, 0], [0, 0, 0]
    failed, at_risk = np.array([risky, safe], float), np.array([[10, 10, 8], [10, 10, 10]], float)
    S = curves_from_counts(failed, at_risk)
    assert S[0, 1] < 1 - 0.1 < S[1, 1] < 1                       # fleet average: 2 of 20 = 0.1
    many = curves_from_counts(failed * 1e5, at_risk * 1e5)
    assert many[0, 1] == pytest.approx(0.8, abs=1e-3) and many[1, 1] == pytest.approx(1, abs=1e-3)


def test_ceiling_beats_the_reference(world):
    rows, failed, at_risk = ceiling_curves(world, 4)
    check_curves(curves_from_counts(failed, at_risk))
    best = best_nll(world, n_years=80, n_score=20)
    assert best["rows"] == len(rows)
    assert best["difference"] < -0.01 and best["C-index"] > 0.6
