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

from pofp.data.repair_status import not_repaired
from pofp.physics.coincell import MAH_PER_UA_YEAR
from pofp.prognostics.competing import BackgroundPlusLogNormal
from pofp.prognostics.lifetimes import cell_lifetimes
from pofp.prognostics.metrics import km_curve
from pofp.prognostics.snapshots import EVENT_COIN, EVENT_OTHER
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


def habits(records: pd.DataFrame, end="2023-01-01") -> pd.DataFrame:
    """Per model: how repairs end, what gets swapped, what Bat_V reads (results log 9e, 9f).
    Only jobs before `end`, while Epic's records are complete."""
    d = records[records["model_family"].isin(CELL_OF) & (records["in_date"] < pd.Timestamp(end))]
    v = d["coin_cell_v"].astype(float)
    known = v.notna()
    refused, tamper = not_repaired(d), d["tamper"].fillna(False).astype(bool)
    swapped = d["coin_cell_replaced"].fillna(False).astype(bool)
    low, dead = (v <= 2.95).where(known), (v <= 2.5).where(known)
    rows = {}
    for fam in CELL_OF:
        m = d["model_family"] == fam
        share = lambda what, where: what[m & where].astype(float).mean()
        rows[fam] = {
            "quote refused, tamper job": share(refused, tamper),
            "quote refused, other job": share(refused, ~tamper),
            "low V, refused job": share(low, refused),
            "low V, repaired, cell kept": share(low, ~refused & ~swapped),
            "low V, repaired, cell swapped": share(low, ~refused & swapped),
            "cell swapped, repaired tamper job": share(swapped, ~refused & tamper),
            "cell swapped, repaired other job": share(swapped, ~refused & ~tamper),
            "tamper share, repaired": share(tamper, ~refused),
            "dead cell without tamper flag": 1 - share(tamper, dead == 1),
            "jobs per terminal": m.sum() / d.loc[m, "serial_hash"].nunique(),
        }
    return pd.DataFrame(rows).T


def yearly_risk(snaps: pd.DataFrame) -> pd.DataFrame:
    """Per model: one-year risk of a coin-cell failure and of another job, from prediction
    snapshots; and the coin risk after a low or normal reading with the cell left in."""
    risk = lambda g, event: (1 - km_curve(g["time_days"], g["event"] == event)[-1]) if len(g) else np.nan
    rows = {}
    for fam in CELL_OF:
        g = snaps[snaps["model_family"] == fam]
        kept = g[~g["last_replaced"].astype(bool)]
        low = kept[(kept["last_v"] > 2.0) & (kept["last_v"] <= 2.95)]
        normal = kept[(kept["last_v"] > 2.95) & (kept["last_v"] <= 3.05)]
        rows[fam] = {"coin failure in a year": risk(g, EVENT_COIN),
                     "other job in a year": risk(g, EVENT_OTHER),
                     "coin failure after low V, cell kept": risk(low, EVENT_COIN),
                     "coin failure after 2.95-3.05 V, cell kept": risk(normal, EVENT_COIN),
                     "rows": len(g), "rows with low V, cell kept": len(low)}
    return pd.DataFrame(rows).T


def repeat_tampers(records: pd.DataFrame, end="2023-01-01") -> pd.DataFrame:
    """Per model: tampers per year after a repaired job, by how often the terminal had tampered
    by then (this job included) and by the time since a tamper repair (results log 9h).
    Each repaired job is followed to the terminal's next job or to `end`, at most two years."""
    d = records[records["model_family"].isin(CELL_OF) & (records["in_date"] < pd.Timestamp(end))]
    d = d.sort_values(["serial_hash", "in_date"], kind="stable")
    d = d.assign(tamper=d["tamper"].fillna(False).astype(bool))
    g = d.groupby("serial_hash")
    days = (g["in_date"].shift(-1).fillna(pd.Timestamp(end)) - d["in_date"]).dt.days.clip(lower=1)
    again = g["tamper"].shift(-1).eq(True)
    so_far = g["tamper"].cumsum()
    repaired = ~not_repaired(d)

    def rate(m, start=0, stop=730):
        years = (days[m].clip(start, stop) - start).sum() / 365.25
        return (again[m] & (days[m] > start) & (days[m] <= stop)).sum() / years if years > 0 else np.nan

    rows = {}
    for fam in CELL_OF:
        m = repaired & (d["model_family"] == fam)
        t = m & d["tamper"]
        rows[fam] = {"after 0 tampers": rate(m & (so_far == 0)), "after 1": rate(m & (so_far == 1)),
                     "after 2": rate(m & (so_far == 2)), "after 3 or more": rate(m & (so_far >= 3)),
                     "0-90 days after a tamper": rate(t, 0, 90), "90-365 days": rate(t, 90, 365),
                     "365-730 days": rate(t, 365, 730), "tamper repairs": t.sum(),
                     "with 2 or more": (m & (so_far >= 2)).sum()}
    return pd.DataFrame(rows).T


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
