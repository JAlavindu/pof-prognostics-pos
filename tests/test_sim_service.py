"""Service-year mode (synthetic fleet piece 10) and its metrics."""
from dataclasses import replace

import numpy as np
import pytest

from pofp.sim.config import WorldConfig
from pofp.sim.metrics import cvar, haversine_km, tour_km
from pofp.sim.policies import reactive, replace_by_age
from pofp.sim.world import run_history, run_service_year

CFG = WorldConfig(n_terminals=3000, seed=21)


@pytest.fixture(scope="module")
def history():
    return run_history(CFG)


@pytest.fixture(scope="module")
def reactive_year(history):
    return run_service_year(history, reactive)


def test_reactive_year_continues_the_history(history, reactive_year):
    """No planned visits: the unplanned-failure rate stays near the final history years'
    (records are complete in the service year, so compare against the true log rate)."""
    log = history.log()
    assert reactive_year.totals["visits"] == 0 and reactive_year.totals["km"] == 0
    weekly = reactive_year.weekly[["coin", "tamper", "fault"]].sum(axis=1).mean()
    assert weekly > 0
    # the same world without record thinning gives the history's true weekly rate
    full = run_history(replace(CFG, record_coverage={}))
    flog = full.log()
    last = flog[flog["in_date"] >= flog["in_date"].max() - np.timedelta64(365, "D")]
    hist_weekly = (last["true_cause"].isin(["coin", "tamper", "fault"])).sum() / 52
    assert weekly == pytest.approx(hist_weekly, rel=0.25)
    assert len(log) > 0


def test_history_is_reused_untouched(history, reactive_year):
    assert history.week == CFG.n_history_weeks
    assert reactive_year.world.week == CFG.n_history_weeks + CFG.service_weeks


def test_replacing_old_cells_cuts_lockouts_but_not_other_failures(history, reactive_year):
    planned = run_service_year(history, replace_by_age(3))
    r, p = reactive_year.totals, planned.totals
    assert p["visits"] > 0 and p["km"] > 0
    assert p["lockouts"] < r["lockouts"]
    # common random numbers: shocks and other faults barely change between policies
    assert p["other_faults"] == pytest.approx(r["other_faults"], rel=0.05)


def test_policy_never_sees_the_truth_and_capacity_is_respected(history):
    seen = []

    def spy(date, records, fleet):
        seen.append(list(records.columns) + list(fleet.columns))
        return list(fleet["serial_hash"])          # asks for everyone

    res = run_service_year(history, spy, weeks=3)
    assert all(not [c for c in cols if c.startswith("true_")] for cols in seen)
    assert (res.weekly["visit"] <= CFG.visits_per_week).all()


def test_tour_distance_basics():
    depot = (6.9271, 79.8612)
    assert tour_km([], [], depot) == 0
    one = tour_km([7.2906], [80.6337], depot)                  # Colombo -> Kandy and back
    assert one == pytest.approx(2 * 1.4 * haversine_km(*depot, 7.2906, 80.6337))
    assert 80 < haversine_km(*depot, 7.2906, 80.6337) < 100     # ~94 km straight line


def test_cvar_is_the_mean_of_the_worst_tail():
    v = np.arange(1, 101)
    assert cvar(v, 0.95) == pytest.approx(np.mean([96, 97, 98, 99, 100]))
    assert cvar(v, 0.95) >= np.percentile(v, 95)
