"""Fake coin cells with a known truth (PROJECT_PLAN.md 10, synthetic fleet: piece 1)."""
import numpy as np
import pandas as pd


def simulate_cells(n, lam_per_year, median_years, sigma, follow_up_years, rng):
    """One row per cell: t (years) and event (True = failed, False = censored).

    Each cell has two competing failure times; whichever comes first wins (eq 13).
    We watch each cell for a random time up to follow_up_years; if it hasn't
    failed by then, it is censored.
    """
    wear = median_years * np.exp(sigma * rng.standard_normal(n))   # runs out of charge (lognormal)
    background = rng.exponential(1 / lam_per_year, n)              # random bad luck (constant hazard)
    fail = np.minimum(wear, background)
    watch = rng.uniform(0, follow_up_years, n)                     # how long we observe each cell
    return pd.DataFrame({"t": np.minimum(fail, watch), "event": fail <= watch})
