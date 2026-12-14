"""Fake terminals (synthetic fleet piece 3) and hidden effects (piece 8)."""
import numpy as np
import pandas as pd
import pytest

from pofp.climate.temperature import load_centres
from pofp.physics import coincell as cc
from pofp.sim import fleet as fl
from pofp.sim.config import WorldConfig, preset

N = 20000


@pytest.fixture(scope="module")
def fleet():
    return fl.make_fleet(WorldConfig(n_terminals=N), np.random.default_rng(0))


def test_model_mix_matches_the_targets(fleet):
    cfg = WorldConfig()
    share = fleet["model_family"].value_counts(normalize=True)
    for fam, m in cfg.models.items():
        assert share[fam] == pytest.approx(m.share, abs=0.02)


def test_district_mix_matches_epic_job_shares(fleet):
    share = fleet["district"].value_counts(normalize=True)
    c = load_centres().set_index("district")["job_share"]
    for d in ["Colombo", "Gampaha", "Kalutara", "Galle"]:
        assert share[d] == pytest.approx(c[d] / c.sum(), abs=0.02)


@pytest.mark.parametrize("geo, allowed", [("colombo", {"Colombo"}),
                                          ("western", {"Colombo", "Gampaha", "Kalutara"})])
def test_geography_limits_the_districts(geo, allowed):
    f = fl.make_fleet(preset("medium", geo, n_terminals=2000), np.random.default_rng(1))
    assert set(f["district"]) <= allowed


def test_hidden_values_are_in_range(fleet):
    assert fleet["true_u"].between(1e-3, 1).all()
    assert (fleet["true_I0_uA"] > 0).all()
    assert fleet["true_soc_lockout"].between(0, 1).all()
    x990 = fleet["model_family"] == "X990"
    assert (fleet.loc[x990, "install_date"] >= pd.Timestamp("2020-04-01")).all()
    assert fleet["install_date"].max() <= pd.Timestamp(WorldConfig().obs_end)


def test_serials_follow_install_order(fleet):
    assert fleet["install_date"].is_monotonic_increasing


def test_public_columns_hide_the_truth(fleet):
    pub = fl.public_columns(fleet)
    assert not [c for c in pub.columns if c.startswith("true_")]


# ---------- hidden effects: each switch changes only what it should ----------

def test_night_unplug_doubles_u_for_its_share():
    cfg = WorldConfig(night_unplug_share=0.3, sigma_u=0.0)
    fam = np.array(["VX520"] * N)
    u, night = fl.draw_u(cfg, fam, np.zeros(N), np.random.default_rng(2).random(N))
    assert night.mean() == pytest.approx(0.3, abs=0.02)
    base = cfg.model("VX520").u_median
    assert np.allclose(u[~night], base) and np.allclose(u[night], min(1, 2 * base))


def test_bad_batch_is_the_oldest_installs_with_higher_current():
    cfg = WorldConfig(n_terminals=5000, bad_batch_share=0.1, sigma_I0=0.0)
    f = fl.make_fleet(cfg, np.random.default_rng(3))
    bad = f["true_bad_batch"]
    assert bad.mean() == pytest.approx(0.1, abs=0.001)
    assert f.loc[bad, "install_date"].max() <= f.loc[~bad, "install_date"].min()
    for fam, g in f.groupby("model_family"):
        base = cfg.model(fam).I0_uA
        assert np.allclose(g.loc[g["true_bad_batch"], "true_I0_uA"], 1.5 * base)
        assert np.allclose(g.loc[~g["true_bad_batch"], "true_I0_uA"], base)


def test_cell_brand_mix_only_affects_cr2450():
    cfg = WorldConfig(cr2450_gp_share=0.4)
    rng = np.random.default_rng(4)
    for fam, cell in [("VX520", "CR2450"), ("VX675", "CR2032")]:
        q0, _ = fl.draw_cells(cfg, np.array([fam] * N), rng.random(N), np.ones(N))
        if cell == "CR2450":
            assert (q0 == fl.cell_capacity("CR2450", "GP")).mean() == pytest.approx(0.4, abs=0.02)
        else:
            assert np.all(q0 == fl.cell_capacity("CR2032"))


def test_leaky_cells_drain_faster_at_their_share():
    cfg = WorldConfig()
    m = cfg.model("X990")
    _, mult = fl.draw_cells(cfg, np.array(["X990"] * N), np.ones(N),
                            np.random.default_rng(5).random(N))
    assert (mult > 1).mean() == pytest.approx(m.defect_share, abs=0.02)
    assert set(np.unique(mult)) == {1.0, m.defect_drain_mult}


def test_true_activation_energy_sets_the_heat_effect():
    hot = 273.15 + 35
    ratio = lambda Eb: cc.backup_current(hot, 1.0, Eb) / cc.backup_current(cc.T_REF, 1.0, Eb)
    assert ratio(preset("high").Eb_J) > ratio(preset("medium").Eb_J) > ratio(preset("low").Eb_J) > 1
