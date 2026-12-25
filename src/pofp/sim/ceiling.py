"""The best score any model could get (prognostics step 4).

Failures are partly luck, so even a model that knew every hidden value would not be perfect.
In the fake world we can measure that limit: stop the world at the cut-off date t0, copy it
many times, let each copy live through the next year with fresh random numbers, and count how
often each terminal's next job is a coin-cell failure.

    known : charge, drain, lockout voltage, store or merchant ... of every terminal at t0
    luck  : random tampers, other faults, new merchants, how a dead cell is logged

No real model can reach this "ceiling": Epic's records show only a hint of the hidden values.
It answers one question: how much is there to win over the reference at most?
"""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from pofp.prognostics.metrics import GRID, c_index, nll_rows
from pofp.prognostics.snapshots import EVENT_COIN, snapshot
from pofp.sim.config import WorldConfig, preset
from pofp.sim.world import World


def world_at(cfg: WorldConfig, t0) -> World:
    """The world just before the first week that starts on or after t0."""
    world = World(cfg)
    stop = int(np.searchsorted(world.dates.to_numpy(), pd.Timestamp(t0).to_datetime64()))
    for _ in range(stop):
        world.step()
    return world


def next_years(world: World, copies: int, seed: int) -> list[pd.DataFrame]:
    """`copies` possible next years: the snapshot rows (same terminals, same features, same
    order) with a different outcome each time.

    The copies run side by side as one large world: every terminal appears `copies` times with
    the same state and gets its own random numbers from now on. That is much faster than
    running the years one after the other. The world itself is not changed."""
    n = world.n
    tile = lambda x: np.tile(x, copies) if isinstance(x, np.ndarray) and x.shape == (n,) else x
    w = copy.copy(world)
    for name, value in vars(world).items():
        if isinstance(value, dict):
            setattr(w, name, {k: tile(v) for k, v in value.items()})
        else:
            setattr(w, name, tile(value))
    prefix = [f"{k:04d}|" for k in range(copies)]           # sorts by copy, then by terminal
    w.n = n * copies
    w.serial = np.concatenate([p + world.serial.astype(object) for p in prefix])
    past = pd.concat(world._log, ignore_index=True)
    w._log = [past.assign(serial_hash=p + past["serial_hash"]) for p in prefix]
    w._records, w._records_rows = None, 0
    w.rng = np.random.default_rng([seed, 987])
    t0 = w.dates[w.week]
    for _ in range(int(np.ceil(GRID[-1] / 7)) + 1):
        w.step()
    s = snapshot(w.records(), t0)
    s["serial_hash"] = s["serial_hash"].str.slice(5)
    return [part.reset_index(drop=True) for _, part in s.groupby(np.arange(len(s)) // (len(s) // copies))]


def ceiling_curves(world: World, n_years: int, seed: int = 0, batch: int = 20):
    """(snapshot rows, failed, at_risk): out of n_years possible years, in how many each
    terminal was still running at the start of each grid interval, and in how many a coin-cell
    failure ended that interval. Jobs of another kind censor, as everywhere."""
    at_risk = failed = rows = None
    for k in range(0, n_years, batch):
        for s in next_years(world, min(batch, n_years - k), seed + k):
            if rows is None:
                rows = s
                at_risk, failed = np.zeros((len(s), len(GRID))), np.zeros((len(s), len(GRID)))
            day = np.maximum(s["time_days"].to_numpy(float), 1)
            j = np.searchsorted(GRID, day)                       # interval of the first job
            at_risk += np.arange(len(GRID)) <= j[:, None]
            coin = (s["event"] == EVENT_COIN).to_numpy()
            failed[np.flatnonzero(coin), j[coin]] += 1
    return rows, failed, at_risk


def curves_from_counts(failed, at_risk, shape: float = 100, level: float = 3) -> np.ndarray:
    """One survival curve per terminal from the counts of ceiling_curves.

    A terminal fails in a given month in well under 1 % of the years, so its own counts are
    mostly noise. They are therefore mixed with what is typical (shrinkage):
      level : the terminal's overall risk relative to the fleet, (failures + level) / (expected
              failures + level): a few failures more or less mean little;
      shape : its hazard per interval = own counts plus `shape` extra years of the fleet's
              monthly hazard at that overall risk."""
    average = failed.sum(axis=0) / np.maximum(at_risk.sum(axis=0), 1)
    relative = (failed.sum(axis=1) + level) / ((at_risk * average).sum(axis=1) + level)
    hazard = (failed + shape * relative[:, None] * average) / (at_risk + shape)
    hazard[:, 0] = 0
    return np.cumprod(1 - np.clip(hazard, 0, 1), axis=1)


def best_nll(world: World, n_years: int = 200, n_score: int = 20) -> dict:
    """NLL and C-index of the ceiling and of the reference (same curve for everybody),
    averaged over n_score further years that were not used to build the curves.

    With a limited number of years the curves are still a little noisy, so the true limit is
    slightly better than this: read `difference` as "at least this much can be won"."""
    rows, failed, at_risk = ceiling_curves(world, n_years, seed=0)
    ceiling = curves_from_counts(failed, at_risk)
    average = failed.sum(axis=0) / np.maximum(at_risk.sum(axis=0), 1)
    reference = np.tile(np.cumprod(1 - average), (len(rows), 1))
    out = []
    for s in next_years(world, n_score, seed=900_000):
        t, e = s["time_days"], s["event"] == EVENT_COIN
        out.append({"failures": e.sum(), "reference": nll_rows(reference, t, e).mean(),
                    "ceiling": nll_rows(ceiling, t, e).mean(), "C-index": c_index(ceiling, t, e)})
    m = pd.DataFrame(out).mean()
    return {"rows": len(rows), **m.to_dict(), "difference": m["ceiling"] - m["reference"]}


def ceiling_of_seed(seed: int, n_terminals: int = 10_000, t0="2022-01-01") -> dict:
    """The ceiling in one fake world of the calibrated ("medium") kind."""
    return {"seed": seed, **best_nll(world_at(preset("medium", seed=seed, n_terminals=n_terminals), t0))}
