"""Fake terminals (PROJECT_PLAN.md 10, synthetic fleet: piece 3).

make_fleet() returns one row per terminal. Columns starting with "true_" are the hidden
truth; public_columns() keeps only what a planner may see. draw_u() and draw_cells() take
random numbers drawn by the caller, so the world can draw a fixed block of numbers every
week: two copies of a world that differ only in the policy then see the same random
failures (common random numbers, which make the paired comparison of rules sharper).
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.special import gammaincinv

from pofp.climate.temperature import load_centres
from pofp.physics import coincell as cc
from pofp.sim.config import GEOGRAPHIES, WorldConfig

PUBLIC = ["serial_hash", "model_family", "coin_cell", "install_date", "district", "lat", "lon"]


@lru_cache(maxsize=None)
def cell_capacity(cell: str, brand: str | None = None) -> float:
    """Q0 in mAh from data/reference/coin_cells.csv (cached: the world asks every week)."""
    return float(cc.cell_params(cell, brand)["capacity_mAh"])


@lru_cache(maxsize=None)
def cell_curve(cell: str) -> cc.DischargeCurve:
    p = cc.cell_params(cell)
    return cc.load_curve(cc.REF_DIR / p["curve_file"], p["cutoff_V"])


def district_weights(cfg: WorldConfig, centres: pd.DataFrame) -> np.ndarray:
    """Probability of each district (centres order): Epic's job shares, limited to the geography."""
    keep = GEOGRAPHIES[cfg.geography]
    w = centres["job_share"].to_numpy(float).copy()
    if keep is not None:
        w = np.where(centres["district"].isin(keep), w, 0.0)
    return w / w.sum()


def draw_u(cfg: WorldConfig, families: np.ndarray, z: np.ndarray, r_night: np.ndarray):
    """Unpowered share at a new merchant: lognormal around the model's median (z standard
    normal), x night_unplug_mult for night-unplug merchants (hidden effect b).
    Returns (u, night_unplug flag)."""
    med = np.array([cfg.model(f).u_median for f in families])
    u = med * np.exp(cfg.sigma_u * z)
    night = r_night < cfg.night_unplug_share
    u = np.where(night, u * cfg.night_unplug_mult, u)
    return np.clip(u, 1e-3, 1.0), night


def draw_cells(cfg: WorldConfig, families: np.ndarray, r_brand: np.ndarray, r_defect: np.ndarray):
    """New coin cells: capacity Q0 (mAh; the CR2450 brand mix is hidden) and drain multiplier
    (> 1 for leaky cells, hidden effect c). r_brand, r_defect are uniform(0, 1)."""
    q0 = np.empty(len(families))
    mult = np.ones(len(families))
    for fam in np.unique(families):
        m = families == fam
        truth = cfg.model(fam)
        q0[m] = cell_capacity(truth.cell)
        if truth.cell == "CR2450" and cfg.cr2450_gp_share > 0:
            q0[m & (r_brand < cfg.cr2450_gp_share)] = cell_capacity("CR2450", "GP")
        mult[m & (r_defect < truth.defect_share)] = truth.defect_drain_mult
    return q0, mult


def lockout_soc(cell: str, v_th: np.ndarray, v_offset: float) -> np.ndarray:
    """State of charge at which the cell's voltage falls to V_th (eq 4 inverted)."""
    curve = cell_curve(cell)
    return np.array([cc.soc_at_voltage(v, curve, v_offset) for v in v_th])


def locate(district_idx: np.ndarray, centres: pd.DataFrame, jitter_deg: float,
           z_lat: np.ndarray, z_lon: np.ndarray):
    """Latitude and longitude scattered around each district centre."""
    lat = centres["lat"].to_numpy()[district_idx] + jitter_deg * z_lat
    lon = centres["lon"].to_numpy()[district_idx] + jitter_deg * z_lon
    return lat, lon


def pick_district(weights: np.ndarray, r: np.ndarray) -> np.ndarray:
    """District index for each uniform r (inverse of the cumulative weights)."""
    return np.minimum(np.searchsorted(np.cumsum(weights), r, side="right"), len(weights) - 1)


def make_fleet(cfg: WorldConfig, rng, centres: pd.DataFrame | None = None) -> pd.DataFrame:
    """N terminals with public facts and hidden truth (true_* columns), in install order."""
    centres = load_centres() if centres is None else centres
    n = cfg.n_terminals
    names = list(cfg.models)
    shares = np.array([cfg.model(f).share for f in names])
    fam = rng.choice(names, size=n, p=shares / shares.sum())

    # install dates: uniform from the model's launch until 90 days before history ends
    end = (pd.Timestamp(cfg.obs_end) - pd.Timedelta(days=90)).to_datetime64()
    start = np.array([max(pd.Timestamp(cfg.fleet_start), pd.Timestamp(cfg.model(f).first_install))
                      for f in fam], dtype="datetime64[ns]")
    span = (end - start).astype("int64")
    install = start + (rng.random(n) * span).astype("int64").astype("timedelta64[ns]")
    install = pd.DatetimeIndex(install).normalize()

    d_idx = pick_district(district_weights(cfg, centres), rng.random(n))
    lat, lon = locate(d_idx, centres, cfg.location_jitter_deg, rng.standard_normal(n),
                      rng.standard_normal(n))
    u, night = draw_u(cfg, fam, rng.standard_normal(n), rng.random(n))

    I0 = np.array([cfg.model(f).I0_uA for f in fam]) * np.exp(cfg.sigma_I0 * rng.standard_normal(n))
    # bad batch (hidden effect a): the oldest installs, like Epic's old VX520 serial blocks
    rank = pd.Series(install).rank(method="first").to_numpy() / n
    bad = rank <= cfg.bad_batch_share
    I0 = np.where(bad, I0 * cfg.bad_batch_I0_mult, I0)

    v_th = cfg.Vth_mean_V + cfg.Vth_sd_V * rng.standard_normal(n)
    cells = np.array([cfg.model(f).cell for f in fam])
    soc_lock = np.empty(n)
    for cell in np.unique(cells):
        m = cells == cell
        soc_lock[m] = lockout_soc(cell, v_th[m], cfg.v_offset[cell])

    # repeat offenders: each terminal's own tamper rate, relative to its model's average.
    # Gamma with mean 1; it belongs to the terminal and stays with it at every merchant
    c = np.array([cfg.model(f).tamper_unequal for f in fam])
    some = np.maximum(c, 1e-9)
    tamper_mult = np.where(c > 0, some * gammaincinv(1 / some, rng.random(n)), 1.0)

    o = np.argsort(install.to_numpy(), kind="stable")   # serial numbers follow install order
    return pd.DataFrame({
        "serial_hash": [f"SIM{i:06d}" for i in range(n)],
        "model_family": fam[o],
        "coin_cell": cells[o],
        "install_date": install[o],
        "district": centres["district"].to_numpy()[d_idx][o],
        "district_idx": d_idx[o],
        "lat": lat[o],
        "lon": lon[o],
        "true_u": u[o],
        "true_night_unplug": night[o],
        "true_I0_uA": I0[o],
        "true_bad_batch": bad[o],
        "true_Vth_V": v_th[o],
        "true_soc_lockout": soc_lock[o],
        "true_tamper_mult": tamper_mult[o],
    })


def public_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Only what Epic would know about a terminal: no true_ columns."""
    return df[[c for c in PUBLIC if c in df.columns]].copy()
