"""Repeat offenders in the fake world: some terminals tamper more than others for good, and
some tamper repairs don't hold (results log 9g, 9h)."""
from dataclasses import replace

import numpy as np
import pytest

from pofp.sim.calibrate import repeat_tampers
from pofp.sim.config import DEFAULT_MODELS, WorldConfig, ideal
from pofp.sim.fleet import make_fleet
from pofp.sim.world import run_history


def config(n=8000, seed=4, **vx520):
    """Only VX520s, and tampers often enough to count."""
    m = replace(DEFAULT_MODELS["VX520"], share=1.0, refuse_tamper=0.0, refuse_worn_extra=0.0,
                random_tamper_per_year=0.2, defect_share=0.0, **vx520)
    return WorldConfig(n_terminals=n, seed=seed, models={"VX520": m})


@pytest.fixture(scope="module")
def table():
    """Tampers per year after a repair, with each ingredient alone and with neither."""
    cases = {"neither": (0.0, 0.0), "unequal": (1.5, 0.0), "uncured": (0.0, 0.3)}
    return {k: repeat_tampers(run_history(config(tamper_unequal=c, uncured_share=u)).records()).loc["VX520"]
            for k, (c, u) in cases.items()}


def test_multipliers_average_one_and_have_the_chosen_variance():
    f = make_fleet(config(n=40000, tamper_unequal=1.5), np.random.default_rng(0))
    assert f["true_tamper_mult"].mean() == pytest.approx(1, abs=0.03)
    assert f["true_tamper_mult"].var() == pytest.approx(1.5, rel=0.08)
    equal = make_fleet(config(n=100, tamper_unequal=0.0), np.random.default_rng(0))
    assert (equal["true_tamper_mult"] == 1).all()
    assert all(m.tamper_unequal == m.uncured_share == 0 for m in ideal().models.values())


def test_without_them_history_says_nothing(table):
    t = table["neither"]
    assert t["after 1"] == pytest.approx(t["after 0 tampers"], rel=0.2)
    assert t["0-90 days after a tamper"] == pytest.approx(t["90-365 days"], rel=0.3)


def test_unequal_terminals_raise_the_risk_with_every_tamper(table):
    t = table["unequal"]
    assert t["after 2"] > 1.2 * t["after 1"] > 1.2 * 1.3 * t["after 0 tampers"]


def test_repairs_that_do_not_hold_come_back_soon(table):
    t = table["uncured"]
    assert t["0-90 days after a tamper"] > 2 * t["365-730 days"]
    assert t["365-730 days"] < 1.5 * table["neither"]["365-730 days"]     # and it fades


def test_the_hidden_trait_stays_hidden_and_follows_the_terminal():
    world = run_history(config(n=1500, tamper_unequal=1.5, uncured_share=0.12))
    assert not [c for c in world.records().columns if c.startswith("true_") or "mult" in c]
    # the rate belongs to the terminal: moving to other merchants never changes it
    assert np.allclose(world.tamper_rate, 0.2 * world.fleet["true_tamper_mult"])
