"""World settings (synthetic fleet piece 2)."""
import pytest

from pofp.sim.config import GEOGRAPHIES, UNCERTAINTY, WorldConfig, ideal, preset


def test_medium_preset_is_the_calibrated_default_world():
    assert preset("medium") == WorldConfig()


@pytest.mark.parametrize("level", list(UNCERTAINTY))
@pytest.mark.parametrize("geo", list(GEOGRAPHIES))
def test_every_factorial_cell_loads_and_is_physical(level, geo):
    cfg = preset(level, geo, seed=3)
    assert cfg.seed == 3 and cfg.geography == geo
    for m in cfg.models.values():
        assert 0 < m.u_median <= 1      # u is a share of time
    assert abs(sum(m.share for m in cfg.models.values()) - 1) < 1e-9


def test_uncertainty_levels_are_ordered():
    s = [UNCERTAINTY[k]["sigma_u"] for k in ("low", "medium", "high")]
    assert s == sorted(s)


def test_same_seed_same_world_settings():
    assert preset("high", "western", seed=5) == preset("high", "western", seed=5)


def test_unknown_names_are_refused():
    with pytest.raises(ValueError):
        preset("extreme")
    with pytest.raises(ValueError):
        preset("medium", "mars")


def test_weeks_cover_history_plus_service_year():
    cfg = WorldConfig()
    assert len(cfg.week_dates) == cfg.n_history_weeks + cfg.service_weeks
    assert cfg.week_dates[cfg.n_history_weeks - 1] <= __import__("pandas").Timestamp(cfg.obs_end)


def test_ideal_world_hides_nothing():
    cfg = ideal()
    assert cfg.storage_share == 0 and cfg.night_unplug_share == 0 and cfg.bad_batch_share == 0
    assert all(m.defect_share == 0 for m in cfg.models.values())
