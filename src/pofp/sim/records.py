"""Fake repair records in the jobs.parquet format (PROJECT_PLAN.md 10, synthetic fleet: piece 6).

The world logs every job with hidden columns (true_*). to_records() drops them and gives
every column the same type as data/processed/jobs.parquet (built by pofp.data.clean), so
cell_lifetimes(), the fitters and later the prediction models run on fake data unchanged.
"""
from __future__ import annotations

import pandas as pd

from pofp.data.clean import FLAGS

# column -> dtype, in the order of jobs.parquet
SCHEMA = {
    "serial_hash": "object", "tid_hash": "object", "jobcard_no": "Int64",
    "in_date": "datetime64[ns]", "released": "datetime64[ns]", "bank": "object",
    "location_source": "object", "zone_id": "Int64", "install_date": "datetime64[ns]",
    "first_seen_date": "datetime64[ns]", "prev_coin_replaced_date": "datetime64[ns]",
    "prev_repair_date": "datetime64[ns]", "prev_repairs": "Int64", "coin_cell_v": "Float64",
    "coin_cell_replaced": "boolean", "faults": "object", "release_before_install": "datetime64[ns]",
    "storage_days": "Int64", "town": "object", "district": "object", "province": "object",
    "cell_age_days": "Int64", "age_lower_bound_days": "Int64", "model_family": "object",
    "model_variant": "object", "coin_cell": "object",
    **{f: "boolean" for f in FLAGS},
    "tamper_code": "string", "exclude_climate": "bool", "is_internal": "bool",
    "tamper_coin_x990": "boolean",
    "repair_status": "object", "status_date": "datetime64[ns]",
}
TRUTH_PREFIX = "true_"


def to_records(log: pd.DataFrame) -> pd.DataFrame:
    """Public repair records: jobs.parquet columns and types, sorted by date, no true_ columns."""
    out = pd.DataFrame(index=log.index)
    for col, dtype in SCHEMA.items():
        out[col] = log[col] if col in log.columns else pd.Series(pd.NA, index=log.index)
        out[col] = out[col].astype(dtype)
    return out.sort_values(["in_date", "serial_hash"], kind="stable").reset_index(drop=True)


def truth_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if c.startswith(TRUTH_PREFIX)]
