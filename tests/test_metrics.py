"""Tests for prognostics/metrics.py: hand-worked values, and each score catches its own fault."""
import numpy as np
import pandas as pd
import pytest
from lifelines import KaplanMeierFitter

from pofp.prognostics import metrics as me

CURVES = lambda rate: np.exp(-np.outer(rate, me.GRID / 365))      # constant yearly hazard


def world(n=4500, seed=0):
    """Terminals with known true yearly hazards (about 5 %), some censored by other jobs."""
    rng = np.random.default_rng(seed)
    rate = 0.05 * np.exp(0.8 * rng.standard_normal(n))
    fail, other = rng.exponential(365 / rate), rng.exponential(365 / 0.2, n)
    seen = np.minimum(other, 365)
    return rate, np.minimum(fail, seen), fail <= seen


def test_kaplan_meier_matches_lifelines():
    _, t, e = world(800)
    km = KaplanMeierFitter().fit(t, e)
    assert me.km_curve(t, e) == pytest.approx(km.survival_function_at_times(me.GRID).to_numpy())


def test_nll_by_hand():
    S = np.tile(np.linspace(1, 0.88, len(me.GRID)), (2, 1))       # loses 0.01 per interval
    got = me.nll_rows(S, [45, 365], [True, False])
    assert got == pytest.approx([-np.log(0.01), -np.log(0.88)])


def test_failure_on_day_zero_counts_in_the_first_interval():
    S = np.tile(np.linspace(1, 0.88, len(me.GRID)), (1, 1))
    assert me.nll_rows(S, [0], [True]) == pytest.approx([-np.log(0.01)])
    km = me.km_curve([0, 100, 365, 365], [True, False, False, False])
    assert km[0] == 1 and km[1] == pytest.approx(0.75)


def test_c_index_perfect_reversed_and_constant():
    S = CURVES([0.4, 0.3, 0.2, 0.1])
    t, e = np.array([10, 20, 30, 365]), np.array([True, True, True, False])
    assert me.c_index(S, t, e) == 1
    assert me.c_index(S[::-1], t, e) == 0
    assert me.c_index(CURVES([0.1] * 4), t, e) == 0.5


def test_the_true_model_passes_every_check():
    rate, t, e = world()
    assert me.ece_test(CURVES(rate), t, e)["p"] > 0.05
    assert me.count_coverage(CURVES(rate), t, e)[0] >= 0.8


def test_wrong_level_keeps_the_order_but_fails_calibration():
    """Doubling every risk leaves the C-index untouched: ranking alone is not enough."""
    rate, t, e = world()
    true, high = CURVES(rate), CURVES(2 * rate)
    assert me.c_index(high, t, e) == pytest.approx(me.c_index(true, t, e))
    assert me.ece_test(high, t, e)["p"] < 0.05
    assert me.count_coverage(high, t, e)[0] < 0.6
    assert me.nll_rows(high, t, e).mean() > me.nll_rows(true, t, e).mean()


def test_overconfident_model_fails_calibration():
    """Risks pushed apart (high ones higher, low ones lower) with the same middle."""
    rate, t, e = world()
    extreme = CURVES(0.05 * (rate / 0.05) ** 2)
    assert me.ece_test(extreme, t, e)["p"] < 0.05


def test_calibration_test_is_fair():
    """A perfect model should be flagged about 5 % of the time, not more."""
    p = [me.ece_test(CURVES(r), t, e, n_sim=60, seed=s)["p"]
         for s in range(60) for r, t, e in [world(1500, 100 + s)]]
    assert np.mean(np.array(p) < 0.05) <= 0.15


def test_coverage_of_the_true_model_is_near_90_percent():
    got = [me.count_coverage(CURVES(r), t, e, seed=s)[0]
           for s in range(40) for r, t, e in [world(4000, 200 + s)]]
    assert 0.87 <= np.mean(got) <= 0.97        # counts are whole numbers, so slightly above 0.90


def test_ensemble_disagreement_widens_the_ranges():
    rate, t, e = world()
    one = me.count_coverage(CURVES(rate), t, e)[1]
    many = me.count_coverage(np.array([CURVES(rate * f) for f in (0.6, 1, 1.4)]), t, e)[1]
    assert (many["high"] - many["low"]).sum() > (one["high"] - one["low"]).sum()


def snaps_of(t, e, dates=("2021-01-01",)):
    n = len(t)
    return pd.DataFrame({"serial_hash": [f"s{i}" for i in range(n)], "time_days": t,
                         "event": np.where(e, 1, 0), "t0": np.resize(pd.to_datetime(dates), n)})


def test_compare_nll_finds_the_better_model():
    rate, t, e = world()
    r = me.compare_nll(CURVES(rate), CURVES(np.full(len(rate), rate.mean())), snaps_of(t, e))
    assert r["low"] <= r["difference"] <= r["high"] < 0


def test_scorecard_has_one_line_per_date_and_rejects_bad_curves():
    rate, t, e = world(1000)
    s = snaps_of(t, e, ("2021-01-01", "2022-01-01"))
    card = me.scorecard(CURVES(rate), s)
    assert len(card) == 2 and card["rows"].sum() == 1000
    ensemble = np.array([CURVES(rate * f) for f in (0.8, 1, 1.2)])
    assert me.scorecard(ensemble, s)["rows"].sum() == 1000
    with pytest.raises(ValueError, match="never rise"):
        me.scorecard(CURVES(rate)[:, [0, 2, 1, *range(3, len(me.GRID))]], s)


def test_brier_matches_scikit_survival():
    from sksurv.metrics import brier_score
    from sksurv.util import Surv
    rate, t, e = world()
    t = np.ceil(t)
    y, S = Surv.from_arrays(e, t), CURVES(rate)
    _, expected = brier_score(y, y, S[:, 1:-1], me.GRID[1:-1])     # it can't score the last day
    assert me.brier(S, t, e)[:-1] == pytest.approx(expected, rel=0.005)


def test_integrated_brier_prefers_the_truth():
    rate, t, e = world()
    same = CURVES(np.full(len(rate), rate.mean()))
    assert me.integrated_brier(CURVES(rate), t, e) < me.integrated_brier(same, t, e)


def test_constant_rate_keeps_the_yearly_risk():
    S = np.exp(-np.outer([0.05, 0.3], (me.GRID / 365) ** 3))
    flat = me.check_curves(me.constant_rate(S))
    assert np.allclose(flat[:, -1], S[:, -1])
    hazard = np.diff(-np.log(flat), axis=1) / np.diff(me.GRID)
    assert np.allclose(hazard, hazard[:, :1])
