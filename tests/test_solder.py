"""Tests for physics/solder.py: Norris & Landzberg's own validation (IBM J. 1969, pp. 269-270)."""
import numpy as np
import pytest

from pofp.physics import solder as so

C = lambda c: c + 273.15     # °C -> K
CPH = 24                     # cycles per hour -> cycles per day


def af_0_150_vs_25_85(n):
    """Test 0-150 °C at 2 cph against the 'machine' 25-85 °C at 3 cph."""
    return so.acceleration_factor(dT_test=150, f_test=2 * CPH, Tmax_test_K=C(150),
                                  dT_field=60, f_field=3 * CPH, Tmax_field_K=C(85),
                                  n=n, m=1 / 3, c_K=1414.0)


def test_reproduces_the_predicted_thirteen_times():
    """The paper's model (strain exponent 2) predicted 13x."""
    assert af_0_150_vs_25_85(n=2.0) == pytest.approx(13, rel=0.02)


def test_fitted_exponent_matches_the_observed_12_35_times():
    """With their fitted n = 1.9 the model lands within 5 % of the observed 12.35x."""
    assert af_0_150_vs_25_85(n=1.9) == pytest.approx(12.35, rel=0.05)


def test_reproduces_the_predicted_peak_temperature_ratio():
    """N(110 °C) / N(150 °C) at the same swing and frequency: predicted 1.45 (observed 1.3)."""
    af = so.acceleration_factor(150, 240, C(150), 150, 240, C(110))
    assert af == pytest.approx(1.45, rel=0.03)


def test_same_cycle_means_no_acceleration():
    for n, m, c in so.PARAMS.values():
        assert so.acceleration_factor(60, 1, C(40), 60, 1, C(40), n, m, c) == pytest.approx(1.0)


@pytest.mark.parametrize("name", list(so.PARAMS))
def test_bigger_swings_and_hotter_peaks_shorten_life(name):
    p = dict(zip(["n", "m", "c_K"], so.PARAMS[name]))
    base = so.cycles_to_failure(10, 1, C(32), 1000, **p)
    assert so.cycles_to_failure(15, 1, C(32), 1000, **p) < base
    assert so.cycles_to_failure(10, 1, C(36), 1000, **p) < base


def test_constant_daily_cycles_reach_damage_one_at_the_median_life():
    N = so.cycles_to_failure(8.0, 1.0, C(33), 2000)
    days = int(round(N))
    d = so.daily_damage(np.full(days, 8.0), np.full(days, C(33)), 2000).sum()
    assert d == pytest.approx(1.0, rel=1e-3)


def test_engelmaier_half_cycle_at_the_fracture_strain():
    """Coffin-Manson definition: shear strain range 2*eps_f breaks the joint in half a cycle."""
    assert so.engelmaier_cycles(2 * 0.325, 25, 30) == pytest.approx(0.5)
    assert so.engelmaier_cycles(0.01, 25, 30) > so.engelmaier_cycles(0.02, 25, 30)