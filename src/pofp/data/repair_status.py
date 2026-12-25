"""How each repair job ended (PROJECT_PLAN.md 12.4, step 1; found missing on 2026-12-25).

Epic quotes a price for a repair and the client may refuse it. Those jobs look normal in
the export (they even list the parts that WOULD have been fitted), but the terminal was not
repaired and hardly ever comes back. Without this column such terminals look like healthy
survivors.

The status is in hardwarelive.hw_repair, which holds one or more rows per job; the last row
is the final state. Serial numbers and officer IDs are in the same rows and are skipped.
"""
from __future__ import annotations

import re

import pandas as pd

# hardwarelive.hw_status, in Epic's own words; the short names are ours
STATUS = {1: "awaiting", 2: "rejected", 3: "waiting_investigation", 4: "quote_refused",
          5: "quote_approved", 6: "dismantled", 7: "unrepairable", 8: "waiting_parts",
          9: "testing", 10: "done", 11: "released", 12: "issuing"}
REPAIRED = ("testing", "done", "released", "issuing")     # the repair itself was carried out

# (hw_jobno, jobcard_no, 'serial', officer, Old_Bat_V, Bat_V, status, 'Saved_Date')
ROW = re.compile(r"\((\d+),(\d+),(?:NULL|'(?:[^'\\]|\\.)*'),-?\d+,[^,]*,[^,]*,(-?\d+),'([^']*)'\)")


def read_status(dump_path) -> pd.DataFrame:
    """Final status of every job in the MySQL dump: jobcard_no, repair_status, status_date."""
    rows = []
    with open(dump_path, encoding="latin1") as f:
        for line in f:
            if line.startswith("INSERT INTO `hw_repair` "):
                rows += ROW.findall(line)
    if not rows:
        raise ValueError(f"no hw_repair rows found in {dump_path}")
    r = pd.DataFrame(rows, columns=["row", "jobcard_no", "status", "status_date"])
    r[["row", "jobcard_no", "status"]] = r[["row", "jobcard_no", "status"]].astype(int)
    last = r.sort_values("row").groupby("jobcard_no").tail(1)
    return pd.DataFrame({
        "jobcard_no": last["jobcard_no"].astype("Int64"),
        "repair_status": last["status"].map(STATUS),
        "status_date": pd.to_datetime(last["status_date"], errors="coerce"),
    }).reset_index(drop=True)


def add_repair_status(jobs: pd.DataFrame, status: pd.DataFrame) -> pd.DataFrame:
    """jobs with repair_status and status_date added (missing if the job has no repair row)."""
    old = [c for c in ("repair_status", "status_date") if c in jobs.columns]
    return jobs.drop(columns=old).merge(status, on="jobcard_no", how="left", validate="m:1")


def not_repaired(jobs: pd.DataFrame) -> pd.Series:
    """True where the job is known to have ended (or stalled) without a repair. Unknown
    status counts as repaired, and so do records without the column (the fake fleet)."""
    if "repair_status" not in jobs.columns:
        return pd.Series(False, index=jobs.index)
    s = jobs["repair_status"]
    return s.notna() & ~s.isin(REPAIRED)
