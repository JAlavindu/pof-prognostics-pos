"""Coin-cell lifetimes for survival analysis (decision 2026-12-02, PROJECT_PLAN.md 3.3, 6)."""
import pandas as pd

V_LOW = 3.0  # placeholder lockout voltage until bench Experiment 2 measures V_th


def coin_failure(df: pd.DataFrame, definition: str = "C") -> pd.Series:
    """True for jobs where the coin cell had failed.

    A: cell replaced. B: voltage <= V_LOW.
    C (main): tamper and (voltage <= V_LOW or cell replaced), or the X990 coin code.
    """
    low = (df["coin_cell_v"] <= V_LOW).fillna(False)
    rep = df["coin_cell_replaced"].fillna(False)
    tam = df["tamper"].fillna(False)
    x990 = df["tamper_coin_x990"].fillna(False)
    if definition == "A":
        ev = rep
    elif definition == "B":
        ev = low
    elif definition == "C":
        ev = (tam & (low | rep)) | x990
    else:
        raise ValueError(f"definition must be 'A', 'B' or 'C', not {definition!r}")
    return ev.astype(bool)


def cell_lifetimes(df: pd.DataFrame, definition: str = "C", window_end=None, keep_cols=()) -> pd.DataFrame:
    """One row per coin cell: cell, model_family, duration_years, event.

    Only jobs with a known fitting date (cell_age_days) are used. A cell is a
    terminal plus its fitting date. A cell that failed is recorded at its first
    failing job; a cell that never failed is recorded, censored, at its last job.
    Definition B uses only jobs with a voltage reading.

    window_end (a date, e.g. the end of the records): also keep cells fitted at a
    terminal's last job, which have no later job and so no row above; they are
    censored at window_end. Without them long-lived cells drop out and the fit is
    biased towards failure (synthetic fleet, docs/decisions.md 2026-12-14). Censoring
    at window_end assumes records are complete up to that date.
    """
    jobs = df[df["cell_age_days"].notna()]
    if definition == "B":
        jobs = jobs[jobs["coin_cell_v"].notna()]
    age = jobs["cell_age_days"].astype(float)
    event = coin_failure(jobs, definition)
    jobs = jobs.assign(
        event=event,
        cell=jobs["serial_hash"] + "|" + jobs["prev_coin_replaced_date"].astype(str),
        duration_years=age / 365.25,
        order=age.where(event, -age),  # failures: earliest first; survivors: latest first
    )
    cell_failed = jobs.groupby("cell")["event"].transform("any")
    keep = jobs[jobs["event"] | ~cell_failed]  # failing jobs of failed cells, all jobs of the others
    out = keep.sort_values(["cell", "order"]).groupby("cell").head(1)
    out = out[["cell", "model_family", "duration_years", "event", *keep_cols]]
    if window_end is not None:
        out = pd.concat([out, _open_cells(df, pd.Timestamp(window_end))])
    return out.reset_index(drop=True)


def _open_cells(df: pd.DataFrame, window_end: pd.Timestamp) -> pd.DataFrame:
    """Cells fitted at each terminal's last job: censored at window_end."""
    last = df.sort_values("in_date").groupby("serial_hash").tail(1)
    last = last[last["coin_cell_replaced"].fillna(False).astype(bool) & (last["in_date"] <= window_end)]
    return pd.DataFrame({
        "cell": last["serial_hash"] + "|" + last["in_date"].astype(str),
        "model_family": last["model_family"],
        "duration_years": (window_end - last["in_date"]).dt.days / 365.25,
        "event": False,
    })