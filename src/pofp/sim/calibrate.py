"""Compare fake and real records with the same measures (synthetic fleet: piece 9).

Calibration by indirect inference: the same estimator (cell_lifetimes + the competing-risks
fit, exactly as in notebooks/02_coincell_fit.ipynb) runs on Epic's records and on the fake
records, and the fake world's true parameters are tuned until the outputs agree. The tuned
truth is then an estimate of the real truth that corrects the estimator's own biases.
Only aggregate numbers leave this module.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from pofp.physics.coincell import MAH_PER_UA_YEAR
from pofp.prognostics.competing import BackgroundPlusLogNormal
from pofp.prognostics.lifetimes import cell_lifetimes
from pofp.sim.fleet import cell_capacity

CELL_OF = {"VX520": "CR2450", "VX675": "CR2032", "X990": "CR2430"}
START = np.array([0.05, np.log(3.0), 0.5])


def job_stats(records: pd.DataFrame) -> pd.DataFrame:
    """Per model: share of jobs with tamper / cell replaced / an exact cell age, voltage
    median and knee share (2.0-2.95 V), jobs per terminal, storage-days quartiles."""
    r = records[records["model_family"].isin(CELL_OF)]
    v = r["coin_cell_v"].astype(float)
    r = r.assign(v=v, knee=v.between(2.0, 2.95).where(v.notna()),
                 tamper_=r["tamper"].astype(float), rep_=r["coin_cell_replaced"].astype(float),
                 age_=r["cell_age_days"].notna().astype(float),
                 sd=r["storage_days"].astype(float))
    g = r.groupby("model_family")
    out = pd.DataFrame({
        "jobs": g.size(),
        "tamper": g["tamper_"].mean(),
        "cell_replaced": g["rep_"].mean(),
        "exact_age": g["age_"].mean(),
        "volt_median": g["v"].median(),
        "volt_knee": g["knee"].mean(),
        "jobs_per_terminal": g.size() / g["serial_hash"].nunique(),
        "storage_q25": g["sd"].quantile(0.25),
        "storage_q50": g["sd"].quantile(0.50),
        "storage_q75": g["sd"].quantile(0.75),
    })
    return out


def lifetime_fits(records: pd.DataFrame, definition: str = "C", window_end=None) -> pd.DataFrame:
    """Per model: cells, failures, background + lognormal fit and the drain it implies."""
    lt = cell_lifetimes(records, definition, window_end=window_end)
    rows = []
    for fam, cell in CELL_OF.items():
        g = lt[lt["model_family"] == fam]
        row = {"model": fam, "cells": len(g), "failures": int(g["event"].sum())}
        if row["failures"] >= 20:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                f = BackgroundPlusLogNormal().fit(g["duration_years"].clip(lower=1 / 365.25),
                                                  g["event"], initial_point=START)
            row |= {"background_per_year": f.lambda_, "wearout_median_y": np.exp(f.mu_),
                    "wearout_sigma": f.sigma_,
                    "drain_uA": cell_capacity(cell) / (np.exp(f.mu_) * MAH_PER_UA_YEAR)}
        rows.append(row)
    return pd.DataFrame(rows).set_index("model")


KM_AGES = (0.5, 1, 2, 3, 4, 5)


def km_table(records: pd.DataFrame, definition: str = "C", ages=KM_AGES) -> pd.DataFrame:
    """Kaplan-Meier share of cells still working at fixed ages, per model.

    The main calibration target: the fitted lognormal parameters are fragile (they hang on
    the thin tail beyond ~5 years), the curve itself is not."""
    from lifelines import KaplanMeierFitter

    lt = cell_lifetimes(records, definition)
    rows = {}
    for fam in CELL_OF:
        g = lt[lt["model_family"] == fam]
        km = KaplanMeierFitter().fit(g["duration_years"], g["event"])
        rows[fam] = km.survival_function_at_times(list(ages)).to_numpy()
    return pd.DataFrame(rows, index=[f"S({a:g}y)" for a in ages]).T


def compare(real: pd.DataFrame, fake: pd.DataFrame) -> pd.DataFrame:
    """Side-by-side table: real, fake and fake/real for every shared numeric column."""
    cols = [c for c in real.columns if c in fake.columns]
    parts = {}
    for c in cols:
        parts[(c, "real")] = real[c]
        parts[(c, "fake")] = fake[c]
    return pd.DataFrame(parts).round(3)
