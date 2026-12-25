"""Tests for prognostics/snapshots.py: no leakage, correct labels, correct risk set."""
import numpy as np
import pandas as pd
import pytest

from pofp.prognostics import snapshots as sn
from pofp.sim.config import WorldConfig
from pofp.sim.records import to_records
from pofp.sim.world import run_history

T0 = pd.Timestamp("2022-01-01")


def job(serial, date, coin=False, replaced=False, v=3.05, released=None, **extra):
    """One hand-made job; coin=True makes it a definition-C coin failure (tamper + replaced)."""
    return {"serial_hash": serial, "in_date": pd.Timestamp(date), "model_family": "VX520",
            "coin_cell": "CR2450", "district": "Colombo", "coin_cell_v": v,
            "tamper": coin, "coin_cell_replaced": replaced or coin,
            "released": pd.Timestamp(released) if released else pd.NaT,
            "exclude_climate": False, "is_internal": False, **extra}


def toy():
    return to_records(pd.DataFrame([
        job("A", "2020-03-01", coin=True),               # A: cell failed and replaced
        job("A", "2022-05-01", coin=True),               #    fails again 120 days after t0
        job("B", "2021-06-01", printer=True),            # B: printer job ...
        job("B", "2022-02-01", keypad=True),             #    ... next job is not coin: event 2
        job("C", "2021-12-01"),                          # C: nothing after t0: censored
        job("D", "2021-12-20", released="2022-01-10"),   # D: still in the workshop at t0
        job("E", "2022-03-01", coin=True),               # E: first seen after t0: not at risk
        job("F", "2021-01-01"), job("F", "2023-06-01", coin=True),  # F: next job after horizon
    ]))


@pytest.fixture(scope="module")
def fake_records():
    return run_history(WorldConfig(n_terminals=1500, seed=3)).records()


def test_labels_on_hand_made_records():
    s = sn.snapshot(toy(), T0, horizon_days=365).set_index("serial_hash")
    assert set(s.index) == {"A", "B", "C", "F"}          # D in workshop, E unknown at t0
    assert (s.loc["A", "event"], s.loc["A", "time_days"]) == (sn.EVENT_COIN, 120)
    assert (s.loc["B", "event"], s.loc["B", "time_days"]) == (sn.EVENT_OTHER, 31)
    assert (s.loc["C", "event"], s.loc["C", "time_days"]) == (sn.EVENT_NONE, 365)
    assert (s.loc["F", "event"], s.loc["F", "time_days"]) == (sn.EVENT_NONE, 365)


def test_features_on_hand_made_records():
    s = sn.snapshot(toy(), T0).set_index("serial_hash")
    assert s.loc["A", "n_coin_failures"] == 1 and s.loc["A", "last_was_coin_failure"]
    assert s.loc["A", "cell_age_years"] == pytest.approx((T0 - pd.Timestamp("2020-03-01")).days / 365.25)
    assert s.loc["B", "n_printer"] == 1 and s.loc["B", "n_keypad"] == 0   # keypad job is after t0
    assert s.loc["C", "days_since_last_job"] == 31
    assert np.isnan(s.loc["C", "cell_age_years"])        # no replacement known


def test_records_end_cuts_the_window():
    s = sn.snapshot(toy(), T0, horizon_days=365, records_end="2022-03-01").set_index("serial_hash")
    assert s.loc["A", "event"] == sn.EVENT_NONE and s.loc["A", "time_days"] == 59
    assert (s["horizon_days"] == 59).all()


def test_no_leakage_scrambling_the_future_leaves_features_unchanged(fake_records):
    """The key test: change every job on or after t0; the features must not move."""
    t0 = pd.Timestamp("2023-01-01")
    before = sn.snapshot(fake_records, t0)
    rec = fake_records.copy()
    after = rec["in_date"] >= t0
    rng = np.random.default_rng(0)
    rec.loc[after, "coin_cell_v"] = rng.uniform(0, 4, after.sum())
    for col in ["coin_cell_replaced", "tamper", "printer", "keypad", "housing_damage", "power"]:
        rec.loc[after, col] = rng.random(after.sum()) < 0.5
    rec.loc[after, "first_seen_date"] = pd.Timestamp("2000-01-01")
    rec.loc[after, "install_date"] = pd.Timestamp("2000-01-01")
    scrambled = sn.snapshot(rec, t0)
    pd.testing.assert_frame_equal(before[["serial_hash", *sn.FEATURES]],
                                  scrambled[["serial_hash", *sn.FEATURES]])


def test_only_repaired_terminals_seen_before_t0_are_at_risk(fake_records):
    t0 = pd.Timestamp("2023-01-01")
    s = sn.snapshot(fake_records, t0)
    past = fake_records[fake_records["in_date"] < t0]          # sorted by date
    last = past.groupby("serial_hash").tail(1)
    repaired = set(last.loc[last["repair_status"] == "done", "serial_hash"])
    assert set(s["serial_hash"]) == repaired
    assert len(repaired) < past["serial_hash"].nunique()       # some clients refused the repair
    assert s["serial_hash"].is_unique


def test_fake_fleet_labels_are_sane(fake_records):
    s = sn.snapshot(fake_records, "2021-01-01", horizon_days=365)
    assert set(s["event"]) == {0, 1, 2}
    assert s["time_days"].between(0, 365).all()
    assert (s.loc[s["event"] == 0, "time_days"] == 365).all()


def test_split_keeps_each_terminal_on_one_side(fake_records):
    snaps = sn.snapshots(fake_records, ["2021-01-01", "2022-01-01"])
    train, test = sn.split_by_terminal(snaps, test_share=0.2, seed=0)
    assert not set(train["serial_hash"]) & set(test["serial_hash"])
    assert len(train) + len(test) == len(snaps)
    assert test["serial_hash"].nunique() == pytest.approx(0.2 * snaps["serial_hash"].nunique(), abs=1)


def with_status(rows):
    """Hand-made jobs plus how each one ended (to_records drops columns it doesn't know)."""
    jobs = pd.DataFrame(rows)
    out = to_records(jobs)                                # sorted by date, then serial
    jobs = jobs.sort_values(["in_date", "serial_hash"], kind="stable").reset_index(drop=True)
    return out.assign(repair_status=jobs["repair_status"], status_date=pd.to_datetime(jobs["status_date"]))


def test_terminals_that_were_not_repaired_are_not_at_risk():
    s = sn.snapshot(with_status([
        job("A", "2021-05-01", repair_status="done", status_date="2021-05-03"),
        job("B", "2021-05-01", repair_status="quote_refused", status_date="2021-05-03"),
        job("C", "2021-05-01", repair_status=None, status_date=None),             # unknown: keep
        job("D", "2021-12-30", repair_status="done", status_date="2022-01-09"),   # not ready at t0
        job("E", "2020-05-01", repair_status="quote_refused", status_date="2020-05-03"),
        job("E", "2021-05-01", repair_status="done", status_date="2021-05-03"),   # repaired later
    ]), T0)
    assert set(s["serial_hash"]) == {"A", "C", "E"}


def test_a_quoted_cell_was_never_fitted():
    s = sn.snapshot(with_status([
        job("A", "2020-01-01", replaced=True, repair_status="done", status_date="2020-01-02"),
        job("A", "2021-01-01", replaced=True, repair_status="quote_refused", status_date="2021-01-02"),
        job("A", "2021-07-01", repair_status="done", status_date="2021-07-02"),
    ]), T0).iloc[0]
    assert s["cell_age_years"] == pytest.approx(2.0, abs=0.01)    # counted from 2020, not 2021
