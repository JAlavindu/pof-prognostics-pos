"""End-to-end honesty check (synthetic fleet piece 7).

Ideal world -> fake records -> cell_lifetimes -> BackgroundPlusLogNormal must give back the
true drain u * I0 and the true random-tamper rate. Takes ~40 s (20,000 terminals).

It also pins down a bias found while building this (docs/decisions.md 2026-12-14): without
window_end, cells that never come back for a later job drop out and the fit leans towards
failure (here the background rate roughly doubles).
"""
import numpy as np
import pytest

from pofp.physics.coincell import MAH_PER_UA_YEAR
from pofp.prognostics.competing import BackgroundPlusLogNormal
from pofp.prognostics.lifetimes import cell_lifetimes
from pofp.sim.config import ideal
from pofp.sim.fleet import cell_capacity
from pofp.sim.world import run_history

CFG = ideal(seed=1, n_terminals=20000)   # 10,000 leaves VX520 within noise of the 10 % bound


@pytest.fixture(scope="module")
def records():
    return run_history(CFG).records()


def _fit(lt, fam):
    g = lt[lt["model_family"] == fam]
    f = BackgroundPlusLogNormal().fit(g["duration_years"].clip(lower=1 / 365.25), g["event"],
                                      initial_point=np.array([0.05, np.log(3.0), 0.5]))
    drain = cell_capacity(CFG.model(fam).cell) / (np.exp(f.mu_) * MAH_PER_UA_YEAR)
    return drain, f.lambda_


@pytest.mark.parametrize("fam", ["VX520", "VX675", "X990"])
def test_chain_recovers_the_true_drain_and_tamper_rate(records, fam):
    truth = CFG.model(fam)
    drain, lam = _fit(cell_lifetimes(records, "C", window_end=CFG.obs_end), fam)
    assert drain == pytest.approx(truth.field_drain_uA, rel=0.10)
    assert lam == pytest.approx(truth.random_tamper_per_year, rel=0.25)


def test_dropping_cells_without_a_later_job_biases_towards_failure(records):
    truth = CFG.model("VX520")
    _, lam = _fit(cell_lifetimes(records, "C"), "VX520")
    assert lam > 1.5 * truth.random_tamper_per_year
