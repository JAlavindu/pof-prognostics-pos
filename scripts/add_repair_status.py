"""Add how each repair ended to data/processed/jobs.parquet (from the repo root, and
again whenever clean.py has rebuilt that file):

    python scripts/add_repair_status.py

Only two columns are added; everything else stays as it was. The previous file is kept as
data/processed/jobs_before_status.parquet. Prints totals only.
"""
import shutil
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pofp.data.repair_status import add_repair_status, read_status  # noqa: E402

DUMP = ROOT / "data/raw/hardwarelive_bkp.sql"
JOBS = ROOT / "data/processed/jobs.parquet"
BACKUP = JOBS.with_name("jobs_before_status.parquet")

if __name__ == "__main__":
    jobs = pd.read_parquet(JOBS)
    out = add_repair_status(jobs, read_status(DUMP))
    assert len(out) == len(jobs) and (out["serial_hash"].to_numpy() == jobs["serial_hash"].to_numpy()).all()
    if not BACKUP.exists():
        shutil.copy2(JOBS, BACKUP)
    out.to_parquet(JOBS, index=False)
    print(f"{len(out)} jobs; status known for {out['repair_status'].notna().mean():.0%}")
    print(out["repair_status"].value_counts(normalize=True).round(3).to_string())
