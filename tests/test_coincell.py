"""Tests for physics/coincell.py. Each test checks a known physical fact or a datasheet number."""
import numpy as np
import pytest
from scipy.integrate import solve_ivp

from pofp.physics import coincell as cc

CELLS = ["CR2450", "CR2032", "CR2430"]


def _cell_and_curve(cell):
    p = cc.cell_params(cell)
    return p, cc.load_curve(cc.REF_DIR / p["curve_file"], p["cutoff_V"])


# ---------- Arrhenius (eqs 1, 3) ----------

def test_current_at_reference_temperature_is_I0():
    assert cc.backup_current(cc.T_REF, 10.0, 50e3) == pytest.approx(10.0)


def test_current_doubles_from_25_to_45C_when_Eb_is_27kJ():
    # worked example, PROJECT_PLAN.md section 9
    ratio = cc.backup_current(318.15, 1.0, 27.33e3) / cc.backup_current(298.15, 1.0, 27.33e3)
    assert ratio == pytest.approx(2.0, rel=1e-3)


def test_hotter_means_faster_self_discharge():
    k = cc.self_discharge_rate(np.array([290.0, 300.0, 310.0]), 0.01, 50e3)
    assert np.all(np.diff(k) > 0)


# ---------- charge balance (eqs 2, 5) ----------

def test_life_scales_as_one_over_u():
    # PROJECT_PLAN.md 12.4 step 3: twice the unpowered time, half the life
    t_half_u = cc.time_to_depletion(620.0, 0.0, 0.5, 10.0, 0.0)
    t_full_u = cc.time_to_depletion(620.0, 0.0, 1.0, 10.0, 0.0)
    assert t_half_u == pytest.approx(2 * t_full_u)


def test_charge_matches_numerical_solution_of_eq2():
    Q0, u, Ib, k = 620.0, 0.4, 15.0, 0.01
    a = cc.drain_mAh_per_year(u, Ib)
    t = np.linspace(0, 5, 11)
    sol = solve_ivp(lambda _t, Q: -a - k * Q, (0, 5), [Q0], t_eval=t, rtol=1e-10, atol=1e-10)
    assert cc.charge(t, Q0, u, Ib, k) == pytest.approx(sol.y[0], rel=1e-6)


def test_charge_reaches_Qmin_at_time_to_depletion():
    Q0, Qmin, u, Ib, k = 620.0, 40.0, 0.3, 12.0, 0.01
    t_f = cc.time_to_depletion(Q0, Qmin, u, Ib, k)
    assert cc.charge(t_f, Q0, u, Ib, k) == pytest.approx(Qmin)


def test_self_discharge_shortens_life_and_vanishes_smoothly():
    args = (620.0, 0.0, 0.3, 10.0)
    no_sd = cc.time_to_depletion(*args, 0.0)
    assert cc.time_to_depletion(*args, 0.01) < no_sd
    assert cc.time_to_depletion(*args, 1e-9) == pytest.approx(no_sd, rel=1e-6)


# ---------- datasheet checks (eq 4 and capacity) ----------

@pytest.mark.parametrize("cell", CELLS)
def test_capacity_matches_datasheet_discharge_time(cell):
    # Q0 / I at the datasheet load should give the hours the datasheet curve shows
    p, curve = _cell_and_curve(cell)
    predicted_h = cc.time_to_depletion(p["capacity_mAh"], 0.0, 1.0, p["curve_current_uA"], 0.0) * cc.HOURS_PER_YEAR
    assert predicted_h == pytest.approx(curve.life_h, rel=0.10)


@pytest.mark.parametrize("cell", CELLS)
def test_curve_is_monotone_and_ends_near_cutoff(cell):
    p, curve = _cell_and_curve(cell)
    assert curve.soc[0] == pytest.approx(0.0) and curve.soc[-1] == pytest.approx(1.0)
    assert np.all(np.diff(curve.volts) >= 0)
    assert curve.volts[0] <= p["cutoff_V"] + 0.2


@pytest.mark.parametrize("cell", CELLS)
def test_soc_at_voltage_inverts_voltage_on_the_knee(cell):
    _, curve = _cell_and_curve(cell)
    for s in [0.01, 0.03, 0.06]:
        assert cc.soc_at_voltage(cc.voltage(s, curve), curve) == pytest.approx(s, abs=0.01)


def test_unknown_cell_raises():
    with pytest.raises(ValueError):
        cc.cell_params("CR9999")