"""Humidity corrosion: the Peck model (PROJECT_PLAN.md 5.3, eqs 10-11).

Peck (1986), from 61 data sets of aluminium corrosion in epoxy-packaged chips:
    time to failure  TTF = A0 * RH^(-n) * exp(Ea / kT)                     (eq 10)
with n = 2.66, Ea = 0.79 eV. JEP122H also quotes n = 3.0, Ea = 0.9 eV; both are kept,
because the plan reports how stable the district ranking is, not single lives.

Units: temperature K, RH in %, time in years, Ea in eV.
"""
from __future__ import annotations

import numpy as np

K_B_EV = 8.617333262e-5          # Boltzmann constant, eV/K
T_85 = 358.15                    # 85 °C, the standard 85/85 test
RH_85 = 85.0

PARAMS = {                       # name: (n, Ea in eV)
    "peck1986": (2.66, 0.79),
    "jep122": (3.0, 0.90),
}


def acceleration_factor(T_use_K, RH_use, T_test_K, RH_test, n=2.66, Ea_eV=0.79):
    """How many times longer a part lives at (T_use, RH_use) than at (T_test, RH_test) (eq 10)."""
    rh = (np.asarray(RH_test, float) / np.asarray(RH_use, float)) ** n
    arrhenius = np.exp(Ea_eV / K_B_EV * (1 / np.asarray(T_use_K, float) - 1 / np.asarray(T_test_K, float)))
    return rh * arrhenius


def time_to_failure(T_K, RH, life_85_years, n=2.66, Ea_eV=0.79):
    """Median life (years) at constant T and RH, given the median life at 85 °C / 85 % RH (eq 10)."""
    return life_85_years * acceleration_factor(T_K, RH, T_85, RH_85, n, Ea_eV)


def damage_rate(T_K, RH, life_85_years, n=2.66, Ea_eV=0.79, RH_crit=60.0, g_cl=1.0):
    """Damage per year (eq 11); damage 1 = the median part has failed.

    No damage below RH_crit (no water film on the board); above it the rate is
    1 / TTF(T, RH) times a contamination factor g_cl (1 = clean; salt air > 1).
    RH_crit and g_cl are assumed, not fitted (PROJECT_PLAN.md 13).
    """
    rate = g_cl / time_to_failure(T_K, RH, life_85_years, n, Ea_eV)
    return np.where(np.asarray(RH, float) > RH_crit, rate, 0.0)


def accumulated_damage(T_K, RH, dt_years, life_85_years, **kw):
    """Damage summed over a climate series (e.g. ERA5 daily means with dt = 1/365.25)."""
    return float(np.sum(damage_rate(T_K, RH, life_85_years, **kw) * dt_years))