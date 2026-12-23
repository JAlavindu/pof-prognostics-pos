"""Weekly air temperature per district (PROJECT_PLAN.md 4.4, step 5; synthetic fleet piece 4).

One interface, three sources, so the simulator never changes when ERA5 arrives:
    weekly_temperature(week_starts, source) -> array (n_weeks, n_districts) in K,
    columns in the order of data/reference/lk_district_centres.csv.

    "constant"     T_REF (25 °C) everywhere: for tests where temperature must not matter
    "placeholder"  each district's annual mean (ERA5 2017-2023, in the centres file) + a 1 K
                   seasonal cycle: no download needed, so tests and quick runs use it
    "era5"         ERA5 2 m temperature at the grid point nearest each district centre
                   (nearest land point once era5_lk_lsm.nc is downloaded), daily means in
                   local time; weeks outside the downloaded years use the day-of-year average
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from pofp.physics.coincell import REF_DIR, T_REF

CENTRES_CSV = REF_DIR / "lk_district_centres.csv"
CLIMATE_DIR = REF_DIR.parent / "climate"
KELVIN = 273.15
LOCAL_OFFSET = pd.Timedelta(hours=5, minutes=30)   # Sri Lanka time; ERA5 is UTC


def load_centres(path=CENTRES_CSV) -> pd.DataFrame:
    """District centres: district, province, lat, lon, annual_temp_C, job_share."""
    return pd.read_csv(path)


def placeholder_weekly(week_starts, centres, amplitude_K=1.0, peak_doy=110) -> np.ndarray:
    """Annual mean per district plus a cosine season peaking in late April."""
    doy = pd.DatetimeIndex(week_starts).dayofyear.to_numpy() + 3.5     # middle of the week
    season = amplitude_K * np.cos(2 * np.pi * (doy - peak_doy) / 365.25)
    base = centres["annual_temp_C"].to_numpy() + KELVIN
    return base[None, :] + season[:, None]


def _nearest_points(lat_grid, lon_grid, centres, land=None):
    """Grid indices nearest each centre; only land points if a land mask is given."""
    la, lo = np.meshgrid(lat_grid, lon_grid, indexing="ij")
    ok = np.ones_like(la, bool) if land is None else land
    ilat, ilon = [], []
    for lat, lon in zip(centres["lat"], centres["lon"]):
        d2 = (la - lat) ** 2 + ((lo - lon) * np.cos(np.radians(lat))) ** 2
        d2 = np.where(ok, d2, np.inf)
        i, j = np.unravel_index(np.argmin(d2), d2.shape)
        ilat.append(i)
        ilon.append(j)
    return np.array(ilat), np.array(ilon)

def relative_humidity(T_C, Td_C):
    """Relative humidity (%) from air temperature and dew point in °C.

    Magnus formula (Alduchov & Eskridge 1996): RH = 100 * e_s(Td) / e_s(T),
    where e_s is the saturation vapour pressure. Td = T means saturated air (100 %).
    """
    a, b = 17.625, 243.04
    return 100 * np.exp(a * Td_C / (b + Td_C) - a * T_C / (b + T_C))



def era5_daily(climate_dir=CLIMATE_DIR, centres=None, cache=True, variable="t2m", stat="mean") -> pd.DataFrame:
    """Daily means per district: index local date, one column per district.

    variable="t2m": 2 m temperature (K).  variable="rh": relative humidity (%), computed
    for every hour from t2m and the dew point d2m, then averaged (RH swings day to night,
    so averaging temperatures first would be wrong).
    Reads every data/climate/era5_lk_<year>.nc. With cache=True the result is saved as
    data/climate/era5_daily_districts[_rh].parquet and rebuilt when a newer file appears.
    """
    import xarray as xr

    climate_dir = Path(climate_dir)
    centres = load_centres() if centres is None else centres
    files = sorted(f for f in climate_dir.glob("era5_lk_*.nc") if f.stem[-4:].isdigit())
    if not files:
        raise FileNotFoundError(f"no era5_lk_<year>.nc files in {climate_dir}")

    lsm_file = climate_dir / "era5_lk_lsm.nc"
    suffix = ("" if variable == "t2m" else f"_{variable}") + ("" if stat == "mean" else f"_{stat}")
    cache_file = climate_dir / f"era5_daily_districts{suffix}.parquet"
    newest = max(f.stat().st_mtime for f in files + [lsm_file] if f.exists())
    if cache and cache_file.exists() and cache_file.stat().st_mtime > newest:
        return pd.read_parquet(cache_file)
    land = None
    if lsm_file.exists():
        with xr.open_dataset(lsm_file) as m:
            land = m["lsm"].squeeze().to_numpy() > 0.5
    with xr.open_dataset(files[0]) as ds:
        ilat, ilon = _nearest_points(ds["latitude"].to_numpy(), ds["longitude"].to_numpy(),
                                     centres, land)
    parts = []
    for f in files:
        with xr.open_dataset(f) as ds:
            pick = dict(latitude=xr.DataArray(ilat, dims="district"),
                        longitude=xr.DataArray(ilon, dims="district"))
            t = ds["t2m"].isel(**pick).to_numpy()
            if variable == "rh":
                td = ds["d2m"].isel(**pick).to_numpy()
                t = relative_humidity(t - KELVIN, td - KELVIN)
            times = pd.DatetimeIndex(ds["valid_time"].to_numpy()) + LOCAL_OFFSET
        parts.append(pd.DataFrame(t, index=times, columns=centres["district"]))
    hourly = pd.concat(parts).sort_index()
    by_day = hourly.resample("1D")
    daily = by_day.agg(stat)[by_day.count().min(axis=1) >= 20]
    if cache:
        daily.to_parquet(cache_file)
    return daily


def era5_weekly(week_starts, daily: pd.DataFrame) -> np.ndarray:
    """Mean of the 7 days from each week start; weeks with no data get the day-of-year average."""
    week_starts = pd.DatetimeIndex(week_starts)
    clim = daily.groupby(daily.index.dayofyear).mean()
    clim = clim.reindex(range(1, 367)).interpolate(limit_direction="both")
    days = pd.date_range(week_starts[0], periods=(week_starts[-1] - week_starts[0]).days + 7, freq="1D")
    filled = daily.reindex(days)
    gap = filled.isna()
    filled = filled.where(~gap, clim.loc[days.dayofyear].set_axis(days))
    week_of_day = np.searchsorted(week_starts.to_numpy(), days.to_numpy(), side="right") - 1
    return filled.groupby(week_of_day).mean().to_numpy()


def weekly_temperature(week_starts, source="placeholder", centres=None,
                       climate_dir=CLIMATE_DIR) -> np.ndarray:
    """Temperature (K) for each week and district: array (n_weeks, n_districts)."""
    centres = load_centres() if centres is None else centres
    n = (len(week_starts), len(centres))
    if source == "constant":
        return np.full(n, T_REF)
    if source == "placeholder":
        return placeholder_weekly(week_starts, centres)
    if source == "era5":
        return era5_weekly(week_starts, era5_daily(climate_dir, centres))
    raise ValueError(f"source must be 'constant', 'placeholder' or 'era5', not {source!r}")
