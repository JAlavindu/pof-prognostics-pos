"""Li-ion capacity fade of the portable terminals' main battery (X990, VX675)
(PROJECT_PLAN.md 5.3, eq 6).

    Q_loss = A e^{-Ea/R (1/T - 1/Tref)} h(SOC) t^z  +  B e^{-Ea_c/R (1/T - 1/Tref)} N_EFC^w   (eq 6)
             [calendar: ageing in storage]          [cycling: charge and discharge]

Calendar ageing: a film (the SEI) keeps growing on the graphite anode and traps lithium.
The film slows its own growth, so the loss grows like the square root of time (z = 0.5).
Keil et al. (2016), J. Electrochem. Soc. 163, A1872, stored cells for 9-10 months at
25, 40 and 50 °C and 16 states of charge (SOC):
  - "the overall trend exhibits a square-root-of-time behavior";
  - fade jumps above the SOC where the graphite is half lithiated (about 60 % SOC for
    NCA/NMC cells, above 70 % for LFP), so h(SOC) is a step;
  - the only rates stated in the text (LFP, after 9 months): about 0.2 percentage points
    per month at 25 °C and 0.5 at 50 °C. A and Ea below come from these two numbers.
Terminals sit on their charging base, i.e. at high SOC, so h = 1 is the default.
The cycle term has no verified parameters yet (Wang et al. 2011 to be checked), so B = 0.

Units: loss in % of rated capacity, time in years, T in K, Ea in J/mol.
"""
from __future__ import annotations

import numpy as np

R_GAS = 8.314
T_REF = 298.15
Z_CAL = 0.5

# Keil et al. 2016, LFP: fade rate (percentage points per month) after 9 months of storage
KEIL_T_K = (298.15, 323.15)
KEIL_RATE_PP_PER_MONTH = (0.2, 0.5)
KEIL_T_MONTHS = 9.0


def calendar_params_from_rates(rates_pp_per_month=KEIL_RATE_PP_PER_MONTH, T_K=KEIL_T_K,
                               t_months=KEIL_T_MONTHS, z=Z_CAL):
    """A (% per year^z at T_REF) and Ea (J/mol) from fade rates at two temperatures.

    With Q = A t^z the rate is dQ/dt = z A t^(z-1), so A = rate / (z t^(z-1)) at each
    temperature; the ratio of the two A values is the Arrhenius factor.
    """
    t = t_months / 12
    A1, A2 = (12 * np.asarray(rates_pp_per_month, float)) / (z * t ** (z - 1))
    T1, T2 = T_K
    Ea = R_GAS * np.log(A2 / A1) / (1 / T1 - 1 / T2)
    A_ref = A1 * np.exp(Ea / R_GAS * (1 / T1 - 1 / T_REF))
    return float(A_ref), float(Ea)


A_CAL, EA_CAL = calendar_params_from_rates()     # about 4.16 %/yr^0.5 and 29 kJ/mol


def arrhenius(T_K, Ea_J):
    return np.exp(-Ea_J / R_GAS * (1 / np.asarray(T_K, float) - 1 / T_REF))


def soc_factor(soc, step_soc=0.6, low=0.5):
    """h(SOC): 1 above the graphite half-lithiation step, `low` below it.
    The size of the step (`low`) is assumed, not read from Keil (only figures give it)."""
    return np.where(np.asarray(soc, float) >= step_soc, 1.0, low)


def calendar_loss(t_years, T_K, A=A_CAL, Ea_J=EA_CAL, h=1.0, z=Z_CAL):
    """Calendar fade (%) after t years at a constant temperature (first term of eq 6)."""
    return A * arrhenius(T_K, Ea_J) * h * np.asarray(t_years, float) ** z


def calendar_loss_series(T_K, dt_years, A=A_CAL, Ea_J=EA_CAL, h=1.0, z=Z_CAL):
    """Calendar fade (%) at the end of a temperature series (e.g. ERA5 daily, dt = 1/365.25).

    Q = A t^z means Q^(1/z) grows by (A h)^(1/z) per unit time, so a varying temperature
    adds up as Q = [sum (A(T_i) h)^(1/z) dt]^z ("equivalent time").
    """
    k = (A * arrhenius(T_K, Ea_J) * h) ** (1 / z)
    return float(np.sum(k * dt_years) ** z)


def cycle_loss(n_efc, T_K, B=0.0, Ea_J=EA_CAL, w=0.55):
    """Cycling fade (%) after n equivalent full cycles (second term of eq 6). B = 0 until verified."""
    return B * arrhenius(T_K, Ea_J) * np.asarray(n_efc, float) ** w


def capacity_loss(t_years, T_K, n_efc=0.0, h=1.0, B=0.0, Ea_c_J=EA_CAL, w=0.55):
    """eq 6: calendar + cycling fade (%)."""
    return calendar_loss(t_years, T_K, h=h) + cycle_loss(n_efc, T_K, B, Ea_c_J, w)


def years_to_end_of_life(T_K, loss_eol=20.0, A=A_CAL, Ea_J=EA_CAL, h=1.0, z=Z_CAL):
    """Calendar life: years until the fade reaches loss_eol % (80 % capacity left by default)."""
    return (loss_eol / (A * arrhenius(T_K, Ea_J) * h)) ** (1 / z)