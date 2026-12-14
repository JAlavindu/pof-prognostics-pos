"""Coin-cell depletion: the primary failure mechanism (PROJECT_PLAN.md 5.2, eqs 1-5).

Units everywhere (and in every argument name):
    charge mAh | current µA | time years | temperature K
1 µA flowing for one year removes 8.766 mAh (MAH_PER_UA_YEAR).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

R_GAS = 8.314462618                        # J/(mol K)
T_REF = 298.15                             # K (25 °C), reference temperature of eq 3
HOURS_PER_YEAR = 365.25 * 24               # 8766 h
MAH_PER_UA_YEAR = HOURS_PER_YEAR / 1000    # 1 µA for 1 year = 8.766 mAh

REF_DIR = Path(__file__).resolve().parents[3] / "data" / "reference"
CELLS_CSV = REF_DIR / "coin_cells.csv"

# Placeholders until the bench experiment or literature replace them (docs/decisions.md)
I0_UA_PLACEHOLDER = 10.0   # backup current at 25 °C (PROJECT_PLAN.md 5.2)
KSD_PER_YEAR = 0.01        # self-discharge ~1 %/year at 21 °C (Energizer coin-cell manual, p. 5)


# ---------- eqs 1 and 3: temperature dependence ----------

def arrhenius_factor(T_K, Ea_J_per_mol, T_ref_K=T_REF):
    """How many times faster a process runs at T than at T_ref: exp[-Ea/R (1/T - 1/T_ref)] (eq 1)."""
    T = np.asarray(T_K, dtype=float)
    return np.exp(-Ea_J_per_mol / R_GAS * (1.0 / T - 1.0 / T_ref_K))


def backup_current(T_K, I0_uA, Eb_J_per_mol):
    """Backup current I_b(T) in µA (eq 3). I0_uA is its value at T_REF."""
    return I0_uA * arrhenius_factor(T_K, Eb_J_per_mol)


def self_discharge_rate(T_K, k0_per_year, Esd_J_per_mol):
    """Self-discharge rate constant k_sd(T) in 1/year (eq 3). k0_per_year is its value at T_REF."""
    return k0_per_year * arrhenius_factor(T_K, Esd_J_per_mol)


# ---------- eqs 2 and 5: charge balance ----------

def drain_mAh_per_year(u, Ib_uA):
    """Average backup drain a = u * I_b, converted from µA to mAh per year."""
    return np.asarray(u, dtype=float) * Ib_uA * MAH_PER_UA_YEAR


def charge(t_years, Q0_mAh, u, Ib_uA, ksd_per_year):
    """Charge left after t years at constant u and T: the solution of eq 2.

    Q(t) = Q0 e^(-kt) - (a/k)(1 - e^(-kt)), with a = u I_b;  Q(t) = Q0 - a t when k = 0.
    expm1 keeps this accurate when k t is tiny. Never below 0. Every argument may be an
    array (one value per cell), so a whole fleet can be stepped at once (sim/world.py).
    """
    t = np.asarray(t_years, dtype=float)
    a = drain_mAh_per_year(u, Ib_uA)
    k = np.asarray(ksd_per_year, dtype=float)
    if not np.any(k):
        q = Q0_mAh - a * t
    else:
        k_safe = np.where(k == 0, 1.0, k)   # avoids 0/0; those cells take the k = 0 branch
        q = np.where(k == 0, Q0_mAh - a * t,
                     Q0_mAh * np.exp(-k_safe * t) + a * np.expm1(-k_safe * t) / k_safe)
    return np.maximum(q, 0.0)


def time_to_depletion(Q0_mAh, Qmin_mAh, u, Ib_uA, ksd_per_year):
    """Years until the charge falls from Q0 to Qmin (eq 5).

    t_f = (1/k) ln[(Q0 + a/k) / (Qmin + a/k)] = log1p(k (Q0 - Qmin) / (a + k Qmin)) / k,
    which tends to (Q0 - Qmin) / a as k -> 0.
    """
    a = drain_mAh_per_year(u, Ib_uA)
    if ksd_per_year == 0:
        return (Q0_mAh - Qmin_mAh) / a
    k = ksd_per_year
    return np.log1p(k * (Q0_mAh - Qmin_mAh) / (a + k * Qmin_mAh)) / k


# ---------- eq 4: voltage from the datasheet discharge curve ----------

@dataclass(frozen=True)
class DischargeCurve:
    """Datasheet discharge curve as voltage against state of charge (0 = empty, 1 = full)."""
    soc: np.ndarray    # increasing, 0 ... 1
    volts: np.ndarray  # never decreasing with soc
    life_h: float      # hours to the cut-off voltage at the datasheet load


def load_curve(path, cutoff_V=2.0) -> DischargeCurve:
    """Read a digitised curve (columns hours, volts) and turn time into state of charge.

    At the datasheet's constant load the charge used is proportional to time, so
    soc = 1 - hours / life_h. The curve is cut where it first reaches cutoff_V.
    """
    d = pd.read_csv(path).sort_values("hours")
    h = d["hours"].to_numpy(float)
    v = np.minimum.accumulate(d["volts"].to_numpy(float))  # voltage never rises in discharge: removes digitising wobble
    if h[0] > 0:                     
        h = np.insert(h, 0, 0.0)     
        v = np.insert(v, 0, v[0])    
    below = np.flatnonzero(v <= cutoff_V)
    if below.size and below[0] > 0:
        i = below[0]
        t_cut = float(np.interp(cutoff_V, [v[i], v[i - 1]], [h[i], h[i - 1]]))
        h, v = np.append(h[:i], t_cut), np.append(v[:i], cutoff_V)
    life_h = float(h[-1])
    soc = 1.0 - h / life_h
    return DischargeCurve(soc=soc[::-1].copy(), volts=v[::-1].copy(), life_h=life_h)


def voltage(soc, curve: DischargeCurve, offset_V=0.0):
    """Cell voltage at a state of charge (eq 4), read off the datasheet curve.

    The curve already includes the I*R_int drop at the datasheet load. offset_V shifts it to a
    lighter load (the backup current is much smaller, so the voltage is higher); 0 until eq 18 fits it.
    """
    return np.interp(soc, curve.soc, curve.volts) + offset_V


def soc_at_voltage(v_th, curve: DischargeCurve, offset_V=0.0) -> float:
    """State of charge at which the voltage falls to v_th: the inverse of voltage(). Gives Q_min = Q0 * soc."""
    v = curve.volts + offset_V
    if v_th <= v[0]:
        return 0.0      # the cell never drops that low before the cut-off
    if v_th > v[-1]:
        return 1.0      # even a full cell is below v_th
    i = int(np.argmax(v >= v_th))   # first point, counting up from empty, at or above v_th
    return float(np.interp(v_th, v[i - 1:i + 1], curve.soc[i - 1:i + 1]))


# ---------- cell parameters ----------

def cell_params(cell: str, brand: str | None = None, path=CELLS_CSV) -> pd.Series:
    """One row of data/reference/coin_cells.csv: the default brand unless brand is given."""
    t = pd.read_csv(path)
    rows = t[t["cell"] == cell]
    rows = rows[rows["brand"] == brand] if brand else rows[rows["default"] == 1]
    if len(rows) != 1:
        raise ValueError(f"expected one row for {cell} / {brand or 'default'}, found {len(rows)}")
    return rows.iloc[0]