"""Tests for physics/liion.py: Keil et al. (2016) calendar-ageing statements."""
import numpy as np
import pytest

from pofp.physics import liion as li

C = lambda c: c + 273.15


@pytest.mark.parametrize("T_C, rate", [(25, 0.2), (50, 0.5)])
def test_reproduces_keils_fade_rates_after_nine_months(T_C, rate):
    """LFP: about 0.2 %-points per month at 25 °C and 0.5 at 50 °C, after 9 months."""
    t, dt = 9 / 12, 1e-4
    slope = (li.calendar_loss(t + dt, C(T_C)) - li.calendar_loss(t - dt, C(T_C))) / (2 * dt)
    assert slope / 12 == pytest.approx(rate, rel=1e-3)


def test_activation_energy_from_keil():
    assert li.EA_CAL == pytest.approx(29.4e3, rel=0.01)


def test_square_root_of_time():
    """Four times the storage time gives twice the fade (Keil: 'square-root-of-time behavior')."""
    assert li.calendar_loss(4.0, C(30)) == pytest.approx(2 * li.calendar_loss(1.0, C(30)))


def test_series_equals_constant_formula_at_constant_temperature():
    days = 3 * 365
    got = li.calendar_loss_series(np.full(days, C(28)), 1 / 365.25)
    assert got == pytest.approx(li.calendar_loss(days / 365.25, C(28)), rel=1e-9)


def test_series_order_of_hot_and_cool_spells_does_not_matter():
    T = np.r_[np.full(200, C(24)), np.full(200, C(34))]
    assert li.calendar_loss_series(T, 1 / 365.25) == pytest.approx(
        li.calendar_loss_series(T[::-1], 1 / 365.25))


def test_hotter_and_fuller_age_faster():
    assert li.calendar_loss(2, C(35)) > li.calendar_loss(2, C(25))
    assert li.calendar_loss(2, C(25), h=li.soc_factor(1.0)) > li.calendar_loss(
        2, C(25), h=li.soc_factor(0.3))


def test_end_of_life_inverts_the_loss():
    t = li.years_to_end_of_life(C(30), loss_eol=20)
    assert li.calendar_loss(t, C(30)) == pytest.approx(20)


def test_no_cycle_fade_until_parameters_are_verified():
    assert li.cycle_loss(500, C(30)) == 0.0
    assert li.capacity_loss(1, C(30), n_efc=300) == pytest.approx(li.calendar_loss(1, C(30)))