"""Solder-joint thermal fatigue (PROJECT_PLAN.md 5.3, eqs 7-9).

Each time a terminal warms and cools, the board and the chips expand by different
amounts, so the solder joints between them are bent a little. After enough cycles a
crack grows through the joint (metal fatigue). Bigger swings (Delta T), slower cycles
(more time for creep) and hotter peaks all shorten the life.

Norris & Landzberg (1969), IBM J. Res. Develop. 13, 266: acceleration factor
    AF = N_field / N_test
       = (dT_test / dT_field)^n * (f_field / f_test)^m
         * exp[ c * (1/Tmax_field - 1/Tmax_test) ]                            (eq 9)
with c = Ea/k in kelvin. Three published parameter sets disagree (Lall et al. 2012,
J. Electron. Packag. 134, 031008, Table 9), so the plan reports how stable the district
ranking is, not single lives.

Engelmaier's version of Coffin-Manson (eq 8) is included for completeness.
Units: temperature swings in K (= °C), peak temperatures in K, frequency in cycles/day.
"""
from __future__ import annotations

import numpy as np

PARAMS = {                         # name: (n, m, c = Ea/k in K)
    "norris1969": (1.9, 1 / 3, 1414.0),   # SnPb; also fits SAC (Vasudevan & Fan 2008)
    "pan2005": (2.65, 0.136, 2185.0),     # SAC; JEP122H prints m = -0.136 (sign, see decisions)
    "lall2012": (2.3, 0.3, 4562.0),       # SAC305, Lall et al. 2012
}


def acceleration_factor(dT_test, f_test, Tmax_test_K, dT_field, f_field, Tmax_field_K,
                        n=1.9, m=1 / 3, c_K=1414.0):
    """How many times more cycles a joint survives in the field than in the test (eq 9)."""
    dT = (np.asarray(dT_test, float) / np.asarray(dT_field, float)) ** n
    freq = (np.asarray(f_field, float) / np.asarray(f_test, float)) ** m
    peak = np.exp(c_K * (1 / np.asarray(Tmax_field_K, float) - 1 / np.asarray(Tmax_test_K, float)))
    return dT * freq * peak


def cycles_to_failure(dT, f, Tmax_K, N_ref, ref=(100.0, 24.0, 373.15), **params):
    """Median cycles to failure at (dT, f, Tmax), given the median N_ref at a reference cycle.

    ref = (dT, cycles/day, Tmax in K) of the reference test; the default is a 0-100 °C
    chamber cycle at 1 cycle per hour (JESD22-A104-style).
    """
    return N_ref * acceleration_factor(*ref, dT, f, Tmax_K, **params)


def daily_damage(dT, Tmax_K, N_ref, cycles_per_day=1.0, ref=(100.0, 24.0, 373.15), **params):
    """Miner's rule: damage added on each day = cycles that day / cycles to failure.

    Feed it one value per day (e.g. ERA5 daily max - min and daily max). Summing gives
    the accumulated damage; damage 1 = the median joint has cracked.
    """
    N = cycles_to_failure(dT, cycles_per_day, Tmax_K, N_ref, ref, **params)
    return cycles_per_day / N


def engelmaier_c(T_sj_C, dwell_min):
    """Fatigue ductility exponent c of eq 8 (T_sj: mean joint temperature, °C;
    dwell_min: half-cycle dwell time, minutes)."""
    return -0.442 - 6e-4 * np.asarray(T_sj_C, float) + 1.74e-2 * np.log1p(360 / np.asarray(dwell_min, float))


def engelmaier_cycles(delta_gamma, T_sj_C, dwell_min, eps_f=0.325):
    """Median cycles to failure from the cyclic shear strain range (eq 8).
    eps_f = 0.325 is the fatigue ductility coefficient of eutectic SnPb."""
    c = engelmaier_c(T_sj_C, dwell_min)
    return 0.5 * (np.asarray(delta_gamma, float) / (2 * eps_f)) ** (1 / c)