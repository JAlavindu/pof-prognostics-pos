"""Habits of clients and technicians in the fake world: refused quotes, voltage-based swaps,
dead cells logged as "power" (results log 9e, 9f)."""
from dataclasses import replace

import numpy as np
import pytest

from pofp.data.repair_status import not_repaired
from pofp.sim.calibrate import habits, yearly_risk
from pofp.sim.config import DEFAULT_MODELS, WorldConfig, ideal
from pofp.sim.world import run_history
from pofp.prognostics.snapshots import snapshot

CFG = WorldConfig(n_terminals=6000, seed=21)


@pytest.fixture(scope="module")
def log():
    return run_history(CFG).log()


def one_habit(**kw):
    """The default world with the same change in every model."""
    return replace(CFG, n_terminals=3000, models={k: replace(m, **kw) for k, m in DEFAULT_MODELS.items()})


def test_a_refused_terminal_never_comes_back_and_keeps_its_old_cell(log):
    refused = log[log["repair_status"] == "quote_refused"]
    assert len(refused) > 100
    last = log.groupby("serial_hash")["in_date"].max()
    assert (refused["in_date"].to_numpy() == last[refused["serial_hash"]].to_numpy()).all()
    # a cell is quoted, but Bat_V still shows the old cell
    assert refused["coin_cell_replaced"].mean() == pytest.approx(CFG.quoted_cell_share, abs=0.03)
    ok = refused["coin_cell_v"].notna()
    assert np.median(np.abs(refused["coin_cell_v"] - refused["true_v"])[ok]) < 0.05


def test_worn_cells_make_clients_refuse_more_often(log):
    fault = log[(log["true_cause"] == "fault") & (log["model_family"] == "VX520")]
    refused = not_repaired(fault)
    worn, good = fault["true_v"] < 2.85, fault["true_v"] > 3.0
    m = DEFAULT_MODELS["VX520"]
    assert refused[good].mean() == pytest.approx(m.refuse_other, abs=0.04)
    assert refused[worn].mean() == pytest.approx(1 - (1 - m.refuse_other) * (1 - m.refuse_worn_extra), abs=0.10)


def test_technicians_swap_low_cells_and_leave_good_ones(log):
    done = log[(log["true_cause"] == "fault") & (log["repair_status"] == "done")
               & (log["model_family"] == "VX520")]
    assert done.loc[done["true_v"] < 2.8, "coin_cell_replaced"].mean() > 0.9
    assert done.loc[done["true_v"] > 3.04, "coin_cell_replaced"].mean() < 0.25


def test_some_dead_cells_are_logged_as_power(log):
    dead = log[(log["true_cause"] == "coin") & (log["model_family"] == "VX520")]
    assert dead["tamper"].mean() == pytest.approx(DEFAULT_MODELS["VX520"].lockout_tamper_share, abs=0.06)
    assert (dead["tamper"] ^ dead["power"]).all()


def test_habits_can_be_switched_off():
    cfg = replace(one_habit(refuse_tamper=0.0, refuse_other=0.0, refuse_worn_extra=0.0,
                            lockout_tamper_share=1.0), swap_low_share=0.0)
    log = run_history(cfg).log()
    assert (log["repair_status"] == "done").all()
    assert log.loc[log["true_cause"] == "coin", "tamper"].all()
    assert all(m.refuse_tamper == m.refuse_other == m.refuse_worn_extra == 0 for m in ideal().models.values())


def test_comparison_tables_run_on_fake_records(log):
    from pofp.sim.records import to_records
    records = to_records(log)
    h = habits(records)
    assert h.loc["VX520", "low V, refused job"] > 5 * h.loc["VX520", "low V, repaired, cell kept"]
    assert h.loc["X990", "quote refused, other job"] < h.loc["VX520", "quote refused, other job"]
    snaps = snapshot(records, "2022-01-01")
    r = yearly_risk(snaps)
    assert 0 < r.loc["VX520", "coin failure in a year"] < 0.2
    # refused terminals are not at risk
    refused = set(records.loc[not_repaired(records) & (records["in_date"] < "2022-01-01"), "serial_hash"])
    assert not refused & set(snaps["serial_hash"])
