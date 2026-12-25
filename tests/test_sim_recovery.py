"""End-to-end honesty check (synthetic fleet piece 7).

Ideal world -> fake records -> cell_lifetimes -> BackgroundPlusLogNormal must give back the
true drain u * I0 and the true random-tamper rate. Takes ~1 min (3 worlds, 20,000 terminals).

One world is not enough: the fitted VX520 drain scatters by about 8 % from seed to seed
(8.3-11.3 µA around the true 10 in 12 worlds, 2026-12-25), so a single seed passes or fails a
10 % test by luck. The average of three worlds is tested instead.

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

CFG = ideal(seed=1, n_terminals=20000)
SEEDS = (1, 2, 3)


@pytest.fixture(scope="module")
def worlds():
    return [run_history(ideal(seed=s, n_terminals=CFG.n_terminals)).records() for s in SEEDS]


def _fit(lt, fam):
    g = lt[lt["model_family"] == fam]
    f = BackgroundPlusLogNormal().fit(g["duration_years"].clip(lower=1 / 365.25), g["event"],
                                      initial_point=np.array([0.05, np.log(3.0), 0.5]))
    drain = cell_capacity(CFG.model(fam).cell) / (np.exp(f.mu_) * MAH_PER_UA_YEAR)
    return drain, f.lambda_


@pytest.mark.parametrize("fam", ["VX520", "VX675", "X990"])
def test_chain_recovers_the_true_drain_and_tamper_rate(worlds, fam):
    truth = CFG.model(fam)
    fits = [_fit(cell_lifetimes(r, "C", window_end=CFG.obs_end), fam) for r in worlds]
    drain, lam = np.mean(fits, axis=0)
    assert drain == pytest.approx(truth.field_drain_uA, rel=0.10)
    assert lam == pytest.approx(truth.random_tamper_per_year, rel=0.25)


def test_dropping_cells_without_a_later_job_biases_towards_failure(worlds):
    truth = CFG.model("VX520")
    _, lam = _fit(cell_lifetimes(worlds[0], "C"), "VX520")
    assert lam > 1.5 * truth.random_tamper_per_year
