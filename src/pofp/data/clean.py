"""Clean the district-tagged export into the analysis dataset.

PROJECT_PLAN.md section 12.4, step 1: pseudonymise IDs, model families,
voltages, fault flags, types -> data/processed/jobs.parquet.
"""
from __future__ import annotations
from pathlib import Path

import hashlib
import re
import warnings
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

V_MIN, V_MAX = 0.0, 4.0  # plausible coin-cell voltage range (PROJECT_PLAN.md 12.4)


def clean_voltage(v: pd.Series) -> pd.Series:
    """Coin-cell voltage as a number; text or values outside 0-4 V become missing."""
    x = pd.to_numeric(v, errors="coerce")
    return x.where(x.between(V_MIN, V_MAX)).astype("Float64")


FLAGS = ["tamper", "printer", "keypad", "power", "li_battery", "housing_damage",
         "display", "card_reader", "comms", "software", "no_fault_found", "other"]
TAMPER_CODE = re.compile(r"^tamper-([0-9a-f]+)$", re.IGNORECASE)


def normalise_name(name: str) -> str:
    """Lower-case; every run of non-letters/digits -> one space ('Port Fail – Restart' -> 'port fail restart')."""
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def load_fault_map(path) -> dict[str, str]:
    """Read data/reference/fault_map.csv into {normalised fault name: flag}."""
    m = pd.read_csv(path, dtype=str)
    unknown = set(m["flag"]) - set(FLAGS)
    if unknown:
        raise ValueError(f"unknown flags in fault map: {sorted(unknown)}")
    keys = m["fault_name"].map(normalise_name)
    if keys.duplicated().any():
        raise ValueError(f"duplicate fault names: {sorted(m.loc[keys.duplicated(), 'fault_name'])}")
    return dict(zip(keys, m["flag"]))


def parse_faults(faults: pd.Series, fault_map: dict[str, str]) -> pd.DataFrame:
    """Turn the '; '-separated fault text into one boolean column per flag, plus tamper_code.

    'Tamper-<hex>' names set tamper=True and their codes are kept (upper case,
    '; '-joined) in tamper_code. Jobs with no fault record get missing flags,
    not False: no record is not the same as no fault. Names not in the map
    raise a warning listing them, so new names can be added to fault_map.csv.
    """
    rows, unknown = [], set()
    for text in faults:
        if pd.isna(text):
            rows.append(dict.fromkeys(FLAGS + ["tamper_code"], pd.NA))
            continue
        flags = dict.fromkeys(FLAGS, False)
        codes = []
        for name in str(text).split(";"):
            name = name.strip()
            if not name:
                continue
            m = TAMPER_CODE.match(name)
            if m:
                flags["tamper"] = True
                codes.append(m.group(1).upper())
                continue
            flag = fault_map.get(normalise_name(name))
            if flag is None:
                unknown.add(name)
            else:
                flags[flag] = True
        rows.append(flags | {"tamper_code": "; ".join(codes) if codes else pd.NA})
    if unknown:
        warnings.warn(f"{len(unknown)} fault names not in fault_map.csv: {sorted(unknown)}")
    out = pd.DataFrame(rows, index=faults.index, columns=FLAGS + ["tamper_code"])
    out[FLAGS] = out[FLAGS].astype("boolean")
    out["tamper_code"] = out["tamper_code"].astype("string")
    return out

CLIMATE_EXCLUDED_BANKS = {"GP", "NTB"}   # no merchant locations (docs/decisions.md 2026-11-24)
INTERNAL_BANKS = {"EPIC", "STORE"}       # Epic's own / stock terminals, not at merchants


def add_scope_flags(bank: pd.Series) -> pd.DataFrame:
    """exclude_climate (GP, NTB) and is_internal (EPIC, STORE) flags from the client code."""
    b = bank.str.strip().str.upper()
    return pd.DataFrame({"exclude_climate": b.isin(CLIMATE_EXCLUDED_BANKS),
                         "is_internal": b.isin(INTERNAL_BANKS)}, index=bank.index)


DATE_COLS = ["in_date", "released", "install_date", "first_seen_date",
             "prev_coin_replaced_date", "prev_repair_date", "release_before_install"]
INT_COLS = ["jobcard_no", "prev_repairs", "storage_days", "zone_id"]


def parse_types(df: pd.DataFrame) -> pd.DataFrame:
    """Dates -> datetime, counts -> nullable Int64, coin_cell_replaced -> boolean, plus ages.

    cell_age_days: in_date - prev_coin_replaced_date (exact age of the coin cell in the job).
    age_lower_bound_days: in_date - first_seen_date (the terminal is at least this old).
    """
    out = df.copy()
    for c in DATE_COLS:
        out[c] = pd.to_datetime(out[c], format="ISO8601", errors="coerce")
    for c in INT_COLS:
        out[c] = pd.to_numeric(out[c], errors="coerce").astype("Int64")
    out["coin_cell_replaced"] = out["coin_cell_replaced"].map({"1": True, "0": False}).astype("boolean")
    out["cell_age_days"] = (out["in_date"] - out["prev_coin_replaced_date"]).dt.days.astype("Int64")
    out["age_lower_bound_days"] = (out["in_date"] - out["first_seen_date"]).dt.days.astype("Int64")
    return out


X990_COIN_CODE = "2000000"  # X990 tamper table: coin cell under 2 V (PROJECT_PLAN.md 4.1)


def build_jobs(src, out, fault_map_path, salt: str) -> pd.DataFrame:
    """export_district.csv -> jobs.parquet: typed, pseudonymised, with families and fault flags."""
    raw = load_export(src)
    if "location_text" in raw.columns:
        raise ValueError("location_text is still in the input: run extract_district.py first")
    df = parse_types(raw)
    df.insert(0, "serial_hash", pseudonymise(raw["serialno"], salt))
    df.insert(1, "tid_hash", pseudonymise(raw["tid"], salt))
    df["coin_cell_v"] = clean_voltage(raw["coin_cell_v"])
    faults = parse_faults(raw["faults"], load_fault_map(fault_map_path))
    df = pd.concat([df.drop(columns=["serialno", "tid", "model"]),
                    model_family(raw["model"]), faults, add_scope_flags(raw["bank"])], axis=1)
    # the coin-cell meaning of code 2000000 is only known for the X990
    has_code = df["tamper_code"].fillna("").str.split("; ").map(lambda c: X990_COIN_CODE in c)
    is_x990 = df["model_family"] == "X990"
    df["tamper_coin_x990"] = (has_code & is_x990).astype("boolean").where(df["tamper"].notna())
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    return df


def main() -> None:
    """Build data/processed/jobs.parquet. Run from the repo root: python -m pofp.data.clean"""
    import os

    from dotenv import load_dotenv

    load_dotenv()
    df = build_jobs("data/interim/export_district.csv", "data/processed/jobs.parquet",
                    "data/reference/fault_map.csv", os.environ.get("POFP_SALT", ""))
    print(f"{len(df)} jobs, {df['serial_hash'].nunique()} terminals, "
          f"{df['in_date'].min():%Y-%m-%d} -> {df['in_date'].max():%Y-%m-%d}")
    print("model families:", df["model_family"].value_counts().to_dict())
    print(f"coin-cell voltage {df['coin_cell_v'].notna().mean():.0%} | "
          f"district {df['district'].notna().mean():.0%} | "
          f"exact cell age: {df['cell_age_days'].notna().sum()} jobs")


if __name__ == "__main__":
    main()


