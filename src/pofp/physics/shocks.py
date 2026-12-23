"""External shocks: drops, power faults, spills (PROJECT_PLAN.md 5.3, eq 12).

A shock does not wear anything out: it strikes at random, so its hazard is constant
(a Poisson process). The shock hazard is the sum of one rate per kind of shock:
    h_shock = lambda_physical + lambda_power + lambda_liquid                (eq 12)
A constant hazard has no memory: a terminal that survived 3 years is as likely to be
dropped next week as a new one. That is why shocks cannot be prevented by visiting
early, unlike coin-cell depletion.

Epic's fault names give two kinds (data/reference/fault_map.csv):
    physical: flag housing_damage (housing, display, SIM/USB ports damaged: drops, rough use)
    power:    flag power (no power, adapter port, restarts: surges and adapter faults mixed)
There is no liquid-spill fault name in Epic's records, so lambda_liquid is not estimated.

Units: rates per terminal-year, time in years.
"""
from __future__ import annotations

import numpy as np
from scipy import stats

SHOCK_FLAGS = {"physical": "housing_damage", "power": "power"}


def total_hazard(rates: dict) -> float:
    """eq 12: the hazards of independent shocks add up."""
    return float(sum(rates.values()))


def survival(t_years, rates: dict):
    """Probability of no shock of any kind by time t: exp(-h t)."""
    return np.exp(-total_hazard(rates) * np.asarray(t_years, float))


def prob_within(dt_years, rates: dict):
    """Probability of at least one shock in an interval dt (e.g. one week = 1/52)."""
    return -np.expm1(-total_hazard(rates) * np.asarray(dt_years, float))


def rates_from_mix(total_per_year: float, mix: dict, flags: dict = SHOCK_FLAGS) -> dict:
    """Split a total non-coin fault rate into shock rates, using each flag's share of jobs.

    Example: other faults 0.40 /yr, housing_damage 14.8 % of them -> physical 0.059 /yr.
    """
    return {kind: total_per_year * mix.get(flag, 0.0) for kind, flag in flags.items()}


def rate_ci(events: int, exposure_years: float, level: float = 0.95) -> tuple[float, float]:
    """Exact (Garwood 1936) confidence interval for a Poisson rate = events / exposure.

    Uses the link between the Poisson and chi-square distributions. With 0 events the
    lower limit is 0 and the 95 % upper limit is 3.689 / exposure.
    """
    a = 1 - level
    lo = 0.0 if events == 0 else stats.chi2.ppf(a / 2, 2 * events) / 2
    hi = stats.chi2.ppf(1 - a / 2, 2 * events + 2) / 2
    return lo / exposure_years, hi / exposure_years


def sample_first(rates: dict, size: int, rng: np.random.Generator):
    """Time to the first shock and which kind it was, for `size` terminals.

    Competing exponential clocks: the first time is exponential with the total rate,
    and kind k wins with probability lambda_k / sum(lambda).
    """
    kinds = list(rates)
    lam = np.array([rates[k] for k in kinds], float)
    times = rng.exponential(1 / lam.sum(), size)
    which = rng.choice(len(kinds), size=size, p=lam / lam.sum())
    return times, np.array(kinds)[which]