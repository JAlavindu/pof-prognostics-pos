import pandas as pd
import pytest

from pofp.prognostics.lifetimes import cell_lifetimes, coin_failure


def jobs(rows):
    """Build a tiny made-up jobs table with the same column types as jobs.parquet."""
    cols = ["serial_hash", "prev_coin_replaced_date", "cell_age_days", "model_family",
            "coin_cell_v", "coin_cell_replaced", "tamper", "tamper_coin_x990"]
    df = pd.DataFrame(rows, columns=cols)
    df["prev_coin_replaced_date"] = pd.to_datetime(df["prev_coin_replaced_date"])
    df["cell_age_days"] = df["cell_age_days"].astype("Int64")
    df["coin_cell_v"] = df["coin_cell_v"].astype("Float64")
    for c in ["coin_cell_replaced", "tamper", "tamper_coin_x990"]:
        df[c] = df[c].astype("boolean")
    return df


def test_definitions_on_one_job_each():
    df = jobs([
        ["t1", "2022-01-01", 400, "VX520", 3.1, True, False, False],   # preventive swap
        ["t2", "2022-01-01", 500, "VX520", 2.5, True, True, False],    # tamper + low V
        ["t3", "2022-01-01", 300, "X990", 3.2, False, True, True],     # X990 coin code
        ["t4", "2022-01-01", 600, "VX675", 2.8, False, False, False],  # low V only
    ])
    assert coin_failure(df, "A").tolist() == [True, True, False, False]
    assert coin_failure(df, "B").tolist() == [False, True, False, True]
    assert coin_failure(df, "C").tolist() == [False, True, True, False]


def test_unknown_definition():
    with pytest.raises(ValueError):
        coin_failure(jobs([]), "D")


def test_healthy_cell_seen_twice_is_one_censored_record():
    df = jobs([["t1", "2022-01-01", 200, "VX520", 3.1, False, False, False],
               ["t1", "2022-01-01", 700, "VX520", 3.0, False, False, False]])
    out = cell_lifetimes(df, "C")
    assert len(out) == 1
    assert out.loc[0, "duration_years"] == pytest.approx(700 / 365.25)   # last check
    assert not out.loc[0, "event"]


def test_cell_uses_first_failure():
    df = jobs([["t1", "2022-01-01", 300, "VX520", 2.5, False, True, False],
               ["t1", "2022-01-01", 900, "VX520", 2.4, True, True, False]])
    out = cell_lifetimes(df, "C")
    assert len(out) == 1 and out.loc[0, "event"]
    assert out.loc[0, "duration_years"] == pytest.approx(300 / 365.25)   # first failure


def test_new_cell_is_a_new_record_and_unknown_age_is_skipped():
    df = jobs([["t1", "2022-01-01", 300, "VX520", 2.5, True, True, False],
               ["t1", "2023-01-01", 100, "VX520", 3.2, False, False, False],  # replacement cell
               ["t2", None, None, "VX520", 2.0, True, True, False]])           # age unknown
    out = cell_lifetimes(df, "C")
    assert len(out) == 2
    assert out["event"].tolist() == [True, False]


def test_definition_b_drops_jobs_without_voltage():
    df = jobs([["t1", "2022-01-01", 300, "VX520", None, True, True, False]])
    assert len(cell_lifetimes(df, "B")) == 0
    assert len(cell_lifetimes(df, "C")) == 1