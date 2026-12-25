"""Scoring rules for the prediction models, fixed before any model is built
(PROJECT_PLAN.md 6 "Calibration gate" and 10; prognostics step 2).

Every model hands in the same thing: survival curves, one row per snapshot row,
    S[i, j] = P(no coin-cell failure by day GRID[j])   with S[i, 0] = 1, never rising.
The four scores ask different questions:
    C-index   does it put the risky terminals above the safe ones?      (order only)
    ECE       when it says 5 %, do 5 % fail?                            (honesty)
    NLL       how surprised is it by what happened?                     (order + honesty)
    coverage  do its 90 % ranges for failure counts hold 90 % of the time?

Only coin-cell failures (event 1) count as events. Rows with no job (0) or another job
(2) are censored at time_days: the coin cell had survived that long and we saw no more.
This treats the other faults as independent of the coin cell, as eq 13 does.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lifelines.utils import concordance_index

from pofp.prognostics.snapshots import EVENT_COIN

GRID = np.append(np.arange(0, 360, 30), 365).astype(float)   # days: 0, 30, ..., 330, 365
EPS = 1e-6          # smallest probability a model is charged for (keeps log finite)


# ---------- survival curves ----------

def check_curves(S) -> np.ndarray:
    """S as a float array; raises if it is not a set of survival curves on GRID."""
    S = np.asarray(S, float)
    if S.shape[-1] != len(GRID):
        raise ValueError(f"expected {len(GRID)} grid days, got {S.shape[-1]}")
    if not np.isfinite(S).all() or S.min() < 0 or S.max() > 1:
        raise ValueError("survival must lie between 0 and 1")
    if not np.allclose(S[..., 0], 1):
        raise ValueError("survival must start at 1 on day 0")
    if (np.diff(S, axis=-1) > 1e-9).any():
        raise ValueError("survival curves must never rise")
    return S


def cum_hazard(S, days) -> np.ndarray:
    """H = -log S at each row's own day; the hazard is constant between grid days."""
    H = -np.log(np.clip(S, EPS, 1))
    t = np.clip(np.asarray(days, float), 0, GRID[-1])
    j = np.clip(np.searchsorted(GRID, t), 1, len(GRID) - 1)      # t lies in (GRID[j-1], GRID[j]]
    w = (t - GRID[j - 1]) / (GRID[j] - GRID[j - 1])
    row = np.arange(len(t))
    return (1 - w) * H[row, j - 1] + w * H[row, j]


def km_curve(time, event, days=GRID) -> np.ndarray:
    """Kaplan-Meier survival at the given days (event: True = coin failure).
    A job on the cut-off day itself (day 0) counts as day 1, so curves start at 1."""
    time, event = np.maximum(np.asarray(time, float), 1), np.asarray(event, bool)
    t = np.unique(time[event])
    if len(t) == 0:
        return np.ones(len(days))
    failed = np.bincount(np.searchsorted(t, time[event]), minlength=len(t))
    at_risk = len(time) - np.searchsorted(np.sort(time), t)       # rows with time >= t
    s = np.append(1.0, np.cumprod(1 - failed / at_risk))
    return s[np.searchsorted(t, days, side="right")]


def reference_curves(train: pd.DataFrame, n: int) -> np.ndarray:
    """The model to beat: every terminal gets the training set's average curve."""
    return np.tile(km_curve(train["time_days"], train["event"] == EVENT_COIN), (n, 1))


def constant_rate(S) -> np.ndarray:
    """The same one-year risk, spread evenly over the year. Epic's failures come in uneven
    months; a curve that copies last year's months is punished when next year's differ."""
    H = -np.log(np.clip(np.asarray(S, float)[:, [-1]], EPS, 1))
    return np.exp(-H * GRID / GRID[-1])


# ---------- the four scores ----------

def c_index(S, time, event) -> float:
    """Share of comparable pairs in which the one that failed first had the higher risk.
    0.5 = coin toss, 1 = perfect order."""
    return float(concordance_index(time, np.asarray(S)[:, -1], event))


def nll_rows(S, time, event) -> np.ndarray:
    """Censored negative log-likelihood, one value per row.

    Failed:   -log P(fail in the grid interval where it failed) = -log(S[j-1] - S[j])
    Survived: -log S(time)
    """
    S, time, event = np.asarray(S, float), np.asarray(time, float), np.asarray(event, bool)
    j = np.clip(np.searchsorted(GRID, time), 1, len(GRID) - 1)
    row = np.arange(len(time))
    p_interval = S[row, j - 1] - S[row, j]
    return np.where(event, -np.log(np.maximum(p_interval, EPS)), cum_hazard(S, time))


def brier(S, time, event) -> np.ndarray:
    """Brier score at each day GRID[1:]: mean (predicted survival - what happened)^2.

    Rows censored before that day have no known outcome. The others stand in for them:
    each is weighted by 1 / P(still being watched), from the Kaplan-Meier curve of the
    censoring. Days after the last observation give nan.
    """
    S, time, event = np.asarray(S, float), np.asarray(time, float), np.asarray(event, bool)
    days, out = GRID[1:], np.full(len(GRID) - 1, np.nan)
    watched = lambda d: km_curve(time, ~event, np.asarray(d, float) - 0.5)   # just before day d
    w_failed = 1 / np.maximum(watched(np.maximum(time, 1)), EPS)
    for j, d in enumerate(days):
        if d > time.max():
            break
        failed, alive = event & (time <= d), time >= d
        alive &= ~failed
        s = S[:, j + 1]
        out[j] = (w_failed[failed] * s[failed] ** 2).sum() + ((1 - s[alive]) ** 2).sum() / watched([d])[0]
    return out / len(time)


def integrated_brier(S, time, event) -> float:
    """Brier score averaged over the year. 0 = perfect. With 5 % failures even the
    reference is small, so compare models with each other, not with 0."""
    b = brier(S, time, event)
    ok = np.isfinite(b)
    d, b = np.append(0.0, GRID[1:][ok]), np.append(0.0, b[ok])
    return float(np.trapezoid(b, d) / d[-1])


def reliability(S, time, event, n_bins=10) -> pd.DataFrame:
    """Predicted against observed one-year risk in bins of similar predicted risk.
    Observed = 1 - Kaplan-Meier, so terminals censored early are handled correctly."""
    risk = 1 - np.asarray(S)[:, -1]
    time, event = np.asarray(time, float), np.asarray(event, bool)
    edges = np.unique(np.quantile(risk, np.linspace(0, 1, n_bins + 1)))
    b = np.searchsorted(edges[1:-1], risk, side="right")
    rows = [(int((b == k).sum()), risk[b == k].mean(),
             1 - km_curve(time[b == k], event[b == k], GRID[-1:])[0]) for k in np.unique(b)]
    return pd.DataFrame(rows, columns=["rows", "predicted", "observed"])


def ece(S, time, event, n_bins=10) -> float:
    """Expected calibration error: average gap |predicted - observed| over the bins."""
    r = reliability(S, time, event, n_bins)
    return float(np.average((r["predicted"] - r["observed"]).abs(), weights=r["rows"]))


def draw_failure_days(S, rng) -> np.ndarray:
    """One random failure day per row from its curve; inf = survives the year."""
    S = np.asarray(S, float)
    H = -np.log(np.clip(S, EPS, 1))
    e = rng.exponential(size=len(S))                              # failure when H reaches e
    j = np.clip((H < e[:, None]).sum(axis=1), 1, len(GRID) - 1)
    row = np.arange(len(S))
    step = np.maximum(H[row, j] - H[row, j - 1], 1e-300)
    t = GRID[j - 1] + (e - H[row, j - 1]) / step * (GRID[j] - GRID[j - 1])
    return np.where(e > H[:, -1], np.inf, t)


def ece_test(S, time, event, n_bins=10, n_sim=300, seed=0) -> dict:
    """Is the ECE larger than chance alone would give?

    Even a perfect model has ECE > 0, because each bin holds few failures. We replay the
    year n_sim times in a world where the model is exactly right and compare.
    p < 0.05: the model is miscalibrated. noise: ECE a perfect model typically gets.
    """
    rng = np.random.default_rng(seed)
    time, event = np.asarray(time, float), np.asarray(event, bool)
    seen_until = np.where(event, GRID[-1], time)     # a failed row's own censoring day is unknown
    got, sims = ece(S, time, event, n_bins), []
    for _ in range(n_sim):
        t = draw_failure_days(S, rng)
        sims.append(ece(S, np.minimum(t, seen_until), t <= seen_until, n_bins))
    sims = np.array(sims)
    return {"ece": got, "noise": float(np.median(sims)),
            "p": float((1 + (sims >= got).sum()) / (1 + n_sim))}


def count_coverage(S, time, event, group_size=200, level=0.90, n_draw=4000, seed=0):
    """Do the model's 90 % ranges for the NUMBER of failures hold?

    Terminals are sorted by predicted risk and cut into groups. Failures expected in a
    group = sum of the cumulative hazards over the days each terminal was watched; the
    count scatters around it like a Poisson variable. S may be (rows, days) or an
    ensemble (members, rows, days): then the members' disagreement widens the range.
    Returns (share of groups inside their range, table of groups).
    """
    S = np.asarray(S, float)
    members = S[None] if S.ndim == 2 else S
    event = np.asarray(event, bool)
    order = np.argsort(-members.mean(axis=0)[:, -1], kind="stable")          # riskiest first
    groups = np.array_split(order, max(1, round(len(order) / group_size)))
    H = np.array([cum_hazard(m, time) for m in members])          # (members, rows)
    rng, tail, rows = np.random.default_rng(seed), (1 - level) / 2, []
    for g in groups:
        expected = H[:, g].sum(axis=1)
        draws = rng.poisson(rng.choice(expected, n_draw))
        lo, hi = np.quantile(draws, [tail, 1 - tail])
        rows.append((len(g), expected.mean(), lo, hi, int(event[g].sum())))
    t = pd.DataFrame(rows, columns=["rows", "expected", "low", "high", "failed"])
    t["inside"] = t["failed"].between(t["low"], t["high"])
    return float(t["inside"].mean()), t


# ---------- putting them together ----------

def scorecard(S, snaps: pd.DataFrame) -> pd.DataFrame:
    """All scores, one line per cut-off date.

    Dates are scored separately: with stacked snapshots the same failure can appear under
    two dates, and counting it twice would make the noise look smaller than it is.
    S may be an ensemble (members, rows, days): its average curve is scored, and the
    members' spread is used for the coverage.
    """
    S, out = check_curves(S), {}
    mean = S if S.ndim == 2 else S.mean(axis=0)
    for t0, pos in snaps.reset_index(drop=True).groupby("t0").groups.items():
        time = snaps["time_days"].to_numpy()[pos]
        event = snaps["event"].to_numpy()[pos] == EVENT_COIN
        s, cal = mean[pos], ece_test(mean[pos], time, event)
        out[pd.Timestamp(t0).date()] = {
            "rows": len(pos), "failures": int(event.sum()),
            "C-index": c_index(s, time, event), "NLL": nll_rows(s, time, event).mean(),
            "IBS": integrated_brier(s, time, event),
            "ECE": cal["ece"], "ECE noise": cal["noise"], "ECE p": cal["p"],
            "coverage": count_coverage(S[..., pos, :], time, event)[0]}
    return pd.DataFrame(out).T.rename_axis("cut-off")


def compare_nll(S_a, S_b, snaps: pd.DataFrame, n_boot=2000, seed=0) -> dict:
    """NLL of model A minus model B on the same rows, with a 95 % bootstrap interval.

    Negative = A is better; the difference is real if the interval excludes 0 (H1).
    Whole terminals are resampled, because the rows of one terminal are not independent.
    """
    time, event = snaps["time_days"], snaps["event"] == EVENT_COIN
    d = pd.Series(nll_rows(S_a, time, event) - nll_rows(S_b, time, event))
    per = d.groupby(snaps["serial_hash"].to_numpy()).agg(["sum", "size"]).to_numpy(float)
    rng = np.random.default_rng(seed)
    boot = [np.divide(*per[rng.integers(0, len(per), len(per))].sum(axis=0)) for _ in range(n_boot)]
    lo, hi = np.quantile(boot, [0.025, 0.975])
    return {"difference": float(d.mean()), "low": float(lo), "high": float(hi)}
