"""Tests for physics/humidity.py: Peck's published numbers and basic physics."""
import numpy as np
import pytest

from pofp.physics import humidity as hu

C = lambda c: c + 273.15     # °C -> K

# Peck (1986): acceleration factors published in the paper (p. 4 and the table on p. 5)
PECK_PUBLISHED = [
    ((30, 20), (85, 85), 4900),    # "over 4900"
    ((40, 20), (85, 85), 1877),
    ((85, 85), (121, 100), 16),
    ((85, 85), (135, 94), 30),
    ((85, 85), (140, 94), 40),
    ((85, 85), (150, 100), 77),
]


@pytest.mark.parametrize("use, test, published", PECK_PUBLISHED)
def test_reproduces_pecks_published_acceleration_factors(use, test, published):
    af = hu.acceleration_factor(C(use[0]), use[1], C(test[0]), test[1], *hu.PARAMS["peck1986"])
    assert af == pytest.approx(published, rel=0.025)


def test_same_condition_means_no_acceleration():
    assert hu.acceleration_factor(C(30), 80, C(30), 80) == pytest.approx(1.0)


def test_hotter_and_wetter_both_shorten_life():
    base = hu.time_to_failure(C(27), 80, 1.0)
    assert hu.time_to_failure(C(32), 80, 1.0) < base
    assert hu.time_to_failure(C(27), 90, 1.0) < base


def test_constant_climate_reaches_damage_one_at_the_median_life():
    life = hu.time_to_failure(C(27), 80, 0.5)
    days = int(round(life * 365.25))
    d = hu.accumulated_damage(np.full(days, C(27)), np.full(days, 80.0), 1 / 365.25, 0.5)
    assert d == pytest.approx(1.0, rel=1e-3)


def test_no_damage_below_the_critical_humidity():
    assert hu.damage_rate(C(30), 55.0, 1.0, RH_crit=60) == 0