"""Prediction snapshots, also called landmarking (PROJECT_PLAN.md 6, prognostics step 1).

A snapshot freezes the records at a cut-off date t0 and asks, for every terminal known
at t0, "how long until its next job, and was that job a coin-cell failure?"

    features : built ONLY from jobs with in_date < t0       (what Epic knew that day)
    label    : the first job on or after t0, within the horizon (what happened next)

The strict split by date prevents data leakage: if anything from after t0 leaked into
the features, the model would look good in testing and fail in use. The test
tests/test_snapshots.py checks it by scrambling every job after t0.

Label (competing risks, eq 13):
    event 0 = no job before the window ends (censored at time_days)
    event 1 = next job is a coin-cell failure (definition C, prognostics/lifetimes.py)
    event 2 = next job is something else (it censors the coin-cell clock: the terminal
              was opened and serviced)

Who is in a snapshot (the risk set): terminals with at least one job before t0 that
were repaired and had left the workshop by t0. If the client refused the quote (or the
terminal was dismantled) it is not in the field: about 3 % of those ever come back, and
counting them as survivors makes the fleet look healthier than it is. Terminals never
repaired before t0 are invisible in the job records, and taking them from later jobs would
only add terminals BECAUSE they came back (survivor bias). Terminals retired without a job
cannot be removed and look like survivors; the fake fleet measures how much that matters.

Works on Epic's jobs.parquet and on the fake fleet's records (same columns).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from pofp.data.repair_status import not_repaired
from pofp.prognostics.lifetimes import coin_failure

EVENT_NONE, EVENT_COIN, EVENT_OTHER = 0, 1, 2
COUNT_FLAGS = ["tamper", "printer", "keypad", "housing_damage", "power"]

FEATURES = [
    "model_family", "district",
    "n_jobs", "n_coin_failures", *[f"n_{f}" for f in COUNT_FLAGS],
    "years_known", "days_since_last_job",
    "last_v", "last_replaced", "last_was_coin_failure",
    "cell_age_years", "install_age_years", "storage_days_last",
    "mean_failed_cell_age_years",
]
LABELS = ["time_days", "event", "horizon_days"]


def snapshot(records: pd.DataFrame, t0, horizon_days: int = 365, definition: str = "C",
             records_end=None) -> pd.DataFrame:
    """One row per terminal known at t0: features from before t0, label from after.

    horizon_days: how far ahead the label looks. records_end: the last date the records
    are trusted to be complete; the window is cut there (fewer days, still censored).
    """
    t0 = pd.Timestamp(t0)
    end = t0 + pd.Timedelta(days=horizon_days)
    if records_end is not None:
        end = min(end, pd.Timestamp(records_end))
    if end <= t0:
        raise ValueError(f"no days to observe: window ends {end.date()} <= t0 {t0.date()}")

    df = records.assign(_coin=coin_failure(records, definition))
    past = df[df["in_date"] < t0].sort_values(["serial_hash", "in_date"], kind="stable")
    future = df[df["in_date"] >= t0]
    if past.empty:
        return pd.DataFrame(columns=["serial_hash", "t0", *FEATURES, *LABELS])

    sid = past["serial_hash"]
    g = past.groupby(sid, sort=True)
    last = g.tail(1).set_index("serial_hash")
    days_to_t0 = lambda dates: (t0 - dates).dt.days

    x = pd.DataFrame(index=last.index)
    x["model_family"] = last["model_family"]
    x["district"] = last["district"]
    x["n_jobs"] = g.size()
    x["n_coin_failures"] = g["_coin"].sum().astype(int)
    for f in COUNT_FLAGS:
        x[f"n_{f}"] = past[f].fillna(False).astype(int).groupby(sid).sum()
    first_seen = pd.concat([g["first_seen_date"].min(), g["in_date"].min()], axis=1).min(axis=1)
    x["years_known"] = days_to_t0(first_seen) / 365.25
    x["days_since_last_job"] = days_to_t0(last["in_date"])
    x["last_v"] = last["coin_cell_v"].astype(float)
    x["last_replaced"] = last["coin_cell_replaced"].fillna(False).astype(bool)
    x["last_was_coin_failure"] = last["_coin"].astype(bool)

    # date the cell in the terminal at t0 was fitted: the latest replacement we know of
    # (a refused quote also lists a coin cell, but it was never fitted)
    replaced = past["coin_cell_replaced"].fillna(False).astype(bool) & ~not_repaired(past)
    fit = pd.concat([past["in_date"].where(replaced).groupby(sid).max(),
                     g["prev_coin_replaced_date"].max()], axis=1).max(axis=1)
    x["cell_age_years"] = days_to_t0(fit) / 365.25
    x["install_age_years"] = days_to_t0(g["install_date"].max()) / 365.25
    x["storage_days_last"] = last["storage_days"].astype(float)
    # how fast this terminal killed its earlier cells: a clue to its merchant's unplugged time u
    failed_age = past["cell_age_days"].astype(float).where(past["_coin"]) / 365.25
    x["mean_failed_cell_age_years"] = failed_age.groupby(sid).mean()

    # label: the first job in [t0, end)
    nxt = (future[future["in_date"] < end].sort_values("in_date", kind="stable")
           .groupby("serial_hash").head(1).set_index("serial_hash"))
    nxt = nxt.reindex(x.index)
    seen = nxt["in_date"].notna()
    x["time_days"] = np.where(seen, (nxt["in_date"] - t0).dt.days, (end - t0).days)
    x["event"] = np.where(~seen, EVENT_NONE,
                          np.where(nxt["_coin"].eq(True), EVENT_COIN, EVENT_OTHER))
    x["horizon_days"] = (end - t0).days

    # not at risk: still in the workshop at t0, or sent away without a repair
    in_field = (last["released"].isna() | (last["released"] <= t0)) & ~not_repaired(last)
    if "status_date" in last.columns:
        in_field &= last["status_date"].isna() | (last["status_date"] <= t0)
    out = x[in_field].reset_index()
    out.insert(1, "t0", t0)
    return out


def snapshots(records: pd.DataFrame, dates, **kw) -> pd.DataFrame:
    """Snapshots at several cut-off dates, stacked. A terminal appears once per date."""
    return pd.concat([snapshot(records, d, **kw) for d in dates], ignore_index=True)


def split_by_terminal(snaps: pd.DataFrame, test_share: float = 0.2, seed: int = 0):
    """Train/test split that keeps every row of a terminal on one side.

    Stacked snapshots repeat terminals; splitting rows at random would put the same
    terminal (and its merchant) in both sets and flatter the test score.
    """
    serials = np.sort(snaps["serial_hash"].unique())
    rng = np.random.default_rng(seed)
    test = set(rng.choice(serials, size=int(round(test_share * len(serials))), replace=False))
    is_test = snaps["serial_hash"].isin(test)
    return snaps[~is_test].reset_index(drop=True), snaps[is_test].reset_index(drop=True)
