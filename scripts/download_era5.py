"""Download ERA5 hourly 2 m temperature and dew point over Sri Lanka (PROJECT_PLAN.md 4.4, Step 5).

One request per year, because the CDS limits the size of a request. Files already downloaded
are skipped, so you can stop the script and run it again. Needs ~/.cdsapirc and the ERA5
licence accepted on the dataset page.

Run from the repo root:  python scripts/download_era5.py
"""
from pathlib import Path

import cdsapi

OUT = Path("data/climate")
DATASET = "reanalysis-era5-single-levels"
AREA = [10, 79.5, 5.75, 82]      # North, West, South, East: a box around Sri Lanka
YEARS = range(2017, 2027)        # earliest coin-cell fitting date is 2017-03 (docs/decisions.md)
LAST_MONTH_2026 = 11             # ERA5 runs about 5 days behind real time
DAYS = [f"{d:02d}" for d in range(1, 32)]     # the CDS ignores dates that don't exist (e.g. 31 Feb)
HOURS = [f"{h:02d}:00" for h in range(24)]


def months(year):
    last = LAST_MONTH_2026 if year == 2026 else 12
    return [f"{m:02d}" for m in range(1, last + 1)]


def requests():
    """(file name, request) pairs: one per year, plus the land-sea mask (constant, one time step)."""
    for y in YEARS:
        yield f"era5_lk_{y}.nc", {"variable": ["2m_temperature", "2m_dewpoint_temperature"],
                                  "year": [str(y)], "month": months(y), "day": DAYS, "time": HOURS}
    yield "era5_lk_lsm.nc", {"variable": ["land_sea_mask"],
                             "year": ["2020"], "month": ["01"], "day": ["01"], "time": ["00:00"]}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    client = cdsapi.Client()
    for name, req in requests():
        target = OUT / name
        if target.exists():
            print(f"{name}: already downloaded, skipped")
            continue
        part = target.with_name(name + ".part")       # partial file until the download finishes
        print(f"{name}: requesting (it may wait in the CDS queue)...")
        client.retrieve(DATASET, {"product_type": ["reanalysis"], **req, "area": AREA,
                                  "data_format": "netcdf", "download_format": "unarchived"}, str(part))
        part.rename(target)
        print(f"{name}: done")


if __name__ == "__main__":
    main()