"""The weekly physics loop (piece 5) and the fake repair records (piece 6)."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from pofp.physics import coincell as cc
from pofp.prognostics.lifetimes import cell_lifetimes
from pofp.sim.config import IDEAL_MODELS, WorldConfig, ideal
from pofp.sim.records import SCHEMA, truth_columns
from pofp.sim.world import DT, World, run_history

SMALL = WorldConfig(n_terminals=1500, seed=11)


@pytest.fixture(scope="module")
def history():
    return run_history(SMALL)


def test_charge_never_rises_except_with_a_new_cell_and_never_goes_negative():
    w = World(replace(SMALL, n_terminals=500))
    for _ in range(w.cfg.n_history_weeks):
        q_before = w.Q.copy()
        w.step()
        fresh = (q_before == 0) | np.isclose(w.Q, w.Q0)   # installed / cell replaced this week
        assert np.all((w.Q <= q_before + 1e-9) | fresh)
        assert np.all(w.Q >= 0)


def test_without_backup_current_only_self_discharge_remains():
    models = {k: replace(m, I0_uA=1e-12, field_drain_uA=1e-12, random_tamper_per_year=0.0)
              for k, m in IDEAL_MODELS.items()}
    cfg = ideal(n_terminals=300, models=models, ksd0_per_year=0.01, other_fault_per_year=0.0)
    w = World(cfg)
    weeks = 300
    for _ in range(weeks):
        w.step()
    on = w.active
    assert on.sum() > 50
    steps = weeks - w.install_week[on]       # the install week also drains one week
    expected = w.Q0[on] * np.exp(-0.01 * steps * DT)
    assert w.Q[on] == pytest.approx(expected, rel=1e-6)
    assert w.log().empty                  # no lockouts, no other jobs


def test_lockout_comes_at_the_charge_balance_time():
    """Ideal world: a VX520 cell at u, I0 locks out after Q0 / (u I0) years (eq 5, Q_min = 0)."""
    cfg = ideal(n_terminals=400, other_fault_per_year=0.0, seed=2, obs_start="2012-01-01",
                models={k: replace(m, random_tamper_per_year=0.0) for k, m in IDEAL_MODELS.items()})
    w = World(cfg)
    for _ in range(cfg.n_history_weeks):
        w.step()
    log = w.log()
    f = w.fleet.set_index("serial_hash")
    coin = log[log["true_cause"] == "coin"].groupby("serial_hash").head(1)
    vx = coin[coin["model_family"] == "VX520"]
    vx = vx[vx["prev_repairs"] == 0]                 # first cell of the terminal
    life = (vx["in_date"] - f.loc[vx["serial_hash"], "install_date"].to_numpy()).dt.days / 365.25
    q0 = cc.cell_params("CR2450")["capacity_mAh"]
    expected = q0 / (vx["true_u"] * vx["true_I0_uA"] * cc.MAH_PER_UA_YEAR)
    assert len(vx) > 10
    assert np.abs(life.to_numpy() - expected.to_numpy()).max() < 4 / 52   # within the weekly step + lag


def test_same_seed_gives_identical_records(history):
    again = run_history(SMALL).records()
    pd.testing.assert_frame_equal(history.records(), again)


def test_records_have_the_jobs_parquet_columns_and_types(history):
    r = history.records()
    assert list(r.columns) == list(SCHEMA)
    assert {c: str(t) for c, t in r.dtypes.items()} == {c: str(pd.Series(dtype=t).dtype)
                                                        for c, t in SCHEMA.items()}


def test_records_hide_the_truth_but_the_log_keeps_it(history):
    assert truth_columns(history.records()) == []
    assert "true_cause" in history.log().columns


def test_records_stay_inside_the_export_window(history):
    r = history.records()
    assert r["in_date"].min() >= pd.Timestamp(SMALL.obs_start)
    assert r["in_date"].max() <= pd.Timestamp(SMALL.obs_end) + pd.Timedelta(days=1)


def test_real_analysis_code_runs_on_fake_records(history):
    lt = cell_lifetimes(history.records(), "C")
    assert len(lt) > 50 and lt["event"].any() and (~lt["event"]).any()
    assert (lt["duration_years"] >= 0).all()


def test_cell_age_is_known_only_after_a_recorded_replacement(history):
    r = history.records()
    known = r["cell_age_days"].notna()
    assert (r.loc[known, "prev_coin_replaced_date"] >= pd.Timestamp(SMALL.obs_start)).all()
    assert 0.05 < known.mean() < 0.6


def test_measured_voltages_look_like_bat_v(history):
    v = history.records()["coin_cell_v"].dropna().astype(float)
    assert v.between(0, 4).all()
    assert 2.95 <= v.median() <= 3.2           # Epic: 3.05 V
