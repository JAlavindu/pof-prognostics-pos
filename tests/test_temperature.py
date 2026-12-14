"""Weekly temperature per district (synthetic fleet piece 4; step 5)."""
import numpy as np
import pandas as pd
import pytest

from pofp.climate import temperature as tp
from pofp.physics.coincell import T_REF

WEEKS = pd.date_range("2012-01-01", periods=800, freq="7D")


def test_centres_file_has_all_25_districts_matching_the_town_lookup():
    c = tp.load_centres()
    towns = pd.read_csv(tp.REF_DIR / "lk_town_district.csv")
    assert len(c) == 25 and set(c["district"]) == set(towns["district"])
    assert c["job_share"].sum() == pytest.approx(1.0, abs=0.01)
    assert c["lat"].between(5.8, 9.9).all() and c["lon"].between(79.6, 81.9).all()


@pytest.mark.parametrize("source", ["constant", "placeholder"])
def test_shape_and_plausible_range(source):
    T = tp.weekly_temperature(WEEKS, source)
    assert T.shape == (len(WEEKS), 25)
    assert np.all((T > 285) & (T < 310))


def test_constant_is_reference_temperature():
    assert np.all(tp.weekly_temperature(WEEKS, "constant") == T_REF)


def test_hill_country_is_cooler_than_colombo():
    T = tp.weekly_temperature(WEEKS, "placeholder")
    names = list(tp.load_centres()["district"])
    assert T[:, names.index("Nuwara Eliya")].mean() < T[:, names.index("Colombo")].mean() - 5


def test_era5_weekly_fills_missing_weeks_with_the_day_of_year_average():
    days = pd.date_range("2020-01-01", "2021-12-31", freq="1D")
    daily = pd.DataFrame({"A": 300 + np.sin(2 * np.pi * days.dayofyear / 365)}, index=days)
    weeks = pd.date_range("2019-06-03", "2022-06-27", freq="7D")   # half outside the data
    T = tp.era5_weekly(weeks, daily)
    assert T.shape == (len(weeks), 1) and not np.isnan(T).any()
    assert T.min() > 298.9 and T.max() < 301.1


@pytest.mark.skipif(not list(tp.CLIMATE_DIR.glob("era5_lk_20*.nc")), reason="ERA5 not downloaded")
def test_era5_has_same_shape_and_plausible_values():
    T = tp.weekly_temperature(WEEKS, "era5")
    assert T.shape == (len(WEEKS), 25) and not np.isnan(T).any()
    assert np.all((T > 285) & (T < 310))
