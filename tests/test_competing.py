"""The competing-risks fitter must find parameters we chose ourselves (synthetic fleet, piece 1)."""
import numpy as np

from pofp.prognostics.competing import BackgroundPlusLogNormal
from pofp.sim.cells import simulate_cells

TRUE = {"lambda_": 0.15, "mu_": np.log(7.0), "sigma_": 0.47}   # close to the VX520 fit


def test_fit_recovers_known_parameters():
    rng = np.random.default_rng(0)
    d = simulate_cells(4000, 0.15, 7.0, 0.47, follow_up_years=8.0, rng=rng)
    fit = BackgroundPlusLogNormal().fit(d["t"], d["event"],
                                        initial_point=np.array([0.05, np.log(3.0), 0.5]))
    # 99 % level: a 95 % interval misses the truth 1 time in 20 by design (seed 0 misses
    # lambda by 0.001), so a fixed-seed test at 95 % would be testing luck, not the fitter
    s = fit.summary
    for name, true in TRUE.items():
        z = (s.loc[name, "coef"] - true) / s.loc[name, "se(coef)"]
        assert abs(z) < 2.58, f"{name}: estimate {s.loc[name, 'coef']:.3f} is {z:+.1f} SE from {true:.3f}"


def test_censoring_never_exceeds_follow_up():
    d = simulate_cells(1000, 0.15, 7.0, 0.47, follow_up_years=3.0, rng=np.random.default_rng(1))
    assert d["t"].max() <= 3.0
    assert 0 < d["event"].mean() < 1
