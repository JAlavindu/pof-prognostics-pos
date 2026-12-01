"""Clean the district-tagged export into the analysis dataset.

PROJECT_PLAN.md section 12.4, step 1: pseudonymise IDs, model families,
voltages, fault flags, types -> data/processed/jobs.parquet.
"""
from __future__ import annotations

import hashlib

import pandas as pd

MISSING = ["NULL", ""]


def load_export(path) -> pd.DataFrame:
    """Read export_district.csv with every column as text; 'NULL' and '' become missing."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=MISSING)


def pseudonymise(values: pd.Series, salt: str) -> pd.Series:
    """Replace each value by the first 12 hex characters of SHA-256(salt + value).

    The same value always gets the same code, so one terminal can be followed
    across its repair jobs, but the original cannot be recovered without the
    salt. Missing values stay missing.
    """
    if not salt:
        raise ValueError("salt is empty: set POFP_SALT in .env")

    def _hash(v: str) -> str:
        return hashlib.sha256((salt + v).encode("utf-8")).hexdigest()[:12]

    return values.map(_hash, na_action="ignore")


FAMILIES = ["VX520", "VX675", "VX680", "X990"]  # matched as name prefixes
COIN_CELL = {"VX520": "CR2450", "VX680": "CR2450", "VX675": "CR2032", "X990": "CR2430"}


def model_family(model: pd.Series) -> pd.DataFrame:
    """Map raw model names to family, variant and coin-cell type (PROJECT_PLAN.md 3.2).

    Returns columns model_family (VX520/VX675/VX680/X990/other),
    model_variant (cleaned full name) and coin_cell (missing for 'other').
    """
    variant = model.str.strip().str.upper()
    family = pd.Series("other", index=model.index)
    for fam in FAMILIES:
        family[variant.str.startswith(fam, na=False)] = fam
    return pd.DataFrame({
        "model_family": family,
        "model_variant": variant,
        "coin_cell": family.map(COIN_CELL),
    })