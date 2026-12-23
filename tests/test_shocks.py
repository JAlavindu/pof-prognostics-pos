"""Tests for physics/shocks.py: exact Poisson limits and competing exponential clocks."""
import numpy as np
import pytest

from pofp.physics import shocks as sh

RATES = {"physical": 0.06, "power": 0.03}


# Garwood (1936) exact 95 % limits for a Poisson count, as tabulated in e.g. Ulm (1990)
@pytest.mark.parametrize("k, lo, hi", [(0, 0.0, 3.689), (1, 0.0253, 5.572), (10, 4.795, 18.39)])
def test_reproduces_published_exact_poisson_limits(k, lo, hi):
    got_lo, got_hi = sh.rate_ci(k, exposure_years=1.0)
    assert got_lo == pytest.approx(lo, abs=1e-3)
    assert got_hi == pytest.approx(hi, rel=1e-3)


def test_rate_ci_scales_with_exposure():
    lo1, hi1 = sh.rate_ci(10, 1.0)
    lo2, hi2 = sh.rate_ci(10, 100.0)
    assert (lo2, hi2) == pytest.approx((lo1 / 100, hi1 / 100))


def test_hazards_add_eq12():
    assert sh.total_hazard(RATES) == pytest.approx(0.09)
    assert sh.survival(1.0, RATES) == pytest.approx(np.exp(-0.09))
    assert sh.prob_within(1 / 52, RATES) == pytest.approx(1 - np.exp(-0.09 / 52))


def test_no_memory():
    """Surviving 5 years does not change the risk of the next year."""
    s = lambda t: sh.survival(t, RATES)
    assert s(6) / s(5) == pytest.approx(s(1))


def test_rates_from_mix():
    r = sh.rates_from_mix(0.40, {"housing_damage": 0.148, "power": 0.086, "printer": 0.272})
    assert r == pytest.approx({"physical": 0.0592, "power": 0.0344})


def test_sampled_kinds_and_times_match_the_rates():
    rng = np.random.default_rng(0)
    t, kind = sh.sample_first(RATES, 200_000, rng)
    assert t.mean() == pytest.approx(1 / 0.09, rel=0.01)
    assert (kind == "physical").mean() == pytest.approx(0.06 / 0.09, abs=0.005)