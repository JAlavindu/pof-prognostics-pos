"""Baseline policies for the service year (synthetic fleet piece 10).

A policy is any function policy(date, records, fleet) -> serial_hash list in priority order.
It sees only the public records and fleet, like Epic would. The rules A-D and the Potts
planner (later stages) will be policies too.
"""
from __future__ import annotations

import pandas as pd


def reactive(date, records, fleet):
    """Epic today: no planned visits; terminals are fixed only after they fail."""
    return []


def known_cell_fit_date(records: pd.DataFrame, fleet: pd.DataFrame) -> pd.Series:
    """Best public guess of when each terminal's coin cell was fitted: its last recorded
    replacement, else its install date."""
    rep = records[records["coin_cell_replaced"].fillna(False)]
    last_rep = rep.groupby("serial_hash")["in_date"].max()
    fit = fleet.set_index("serial_hash")["install_date"]
    return last_rep.reindex(fit.index).fillna(fit)


def replace_by_age(max_age_years: float):
    """Visit terminals whose coin cell is older than max_age_years, oldest first."""
    def policy(date, records, fleet):
        age = (pd.Timestamp(date) - known_cell_fit_date(records, fleet)).dt.days / 365.25
        due = age[age > max_age_years].sort_values(ascending=False)
        return list(due.index)
    policy.__name__ = f"replace_by_age_{max_age_years:g}y"
    return policy
