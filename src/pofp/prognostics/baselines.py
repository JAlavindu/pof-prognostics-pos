"""Data-only baselines: Cox model and random survival forest (PROJECT_PLAN.md 6 and 10,
prognostics step 3). They know no physics. H1 asks whether the physics hybrid beats them.

Both are used the same way and return the curves that metrics.py scores:

    model = CoxModel().fit(train)
    S = model.predict(test)            # S[i, j] = P(no coin failure by day GRID[j])

    Cox     risk of a terminal = common baseline curve x exp(b1 x1 + b2 x2 + ...)
            Each feature multiplies the risk by a fixed factor (the hazard ratio).
    forest  hundreds of decision trees, each grown on a random resample of the terminals'
            rows; every leaf holds a survival curve and the trees' curves are averaged.
            Finds thresholds and combinations that Cox can't express.

Other jobs (event 2) censor the coin-cell clock, as in eq 13 and metrics.py.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from sksurv.ensemble import RandomSurvivalForest
from sksurv.util import Surv

from pofp.prognostics.metrics import GRID, nll_rows
from pofp.prognostics.snapshots import COUNT_FLAGS, EVENT_COIN

CATEGORIES = ["model_family", "district"]
# long right tails: a log makes "1 -> 2 jobs" count more than "11 -> 12 jobs"
LOGGED = ["n_jobs", "n_coin_failures", *[f"n_{f}" for f in COUNT_FLAGS],
          "years_known", "days_since_last_job", "cell_age_years", "install_age_years",
          "storage_days_last", "mean_failed_cell_age_years"]
PLAIN = ["last_v", "last_replaced", "last_was_coin_failure"]


class Preparer:
    """Turns snapshot features into a table of numbers without gaps.

    Everything it learns (medians, means, categories) comes from the training rows only.
    Taking them from all rows would let the test set leak into the model.
    """

    def __init__(self, min_rows: int = 50):
        self.min_rows = min_rows           # rarer categories (and rarer gaps) get no column

    def _numbers(self, snaps: pd.DataFrame) -> pd.DataFrame:
        x = snaps[LOGGED].astype(float).clip(lower=0).transform(np.log1p)
        return x.join(snaps[PLAIN].astype(float))

    def fit(self, snaps: pd.DataFrame) -> "Preparer":
        x = self._numbers(snaps)
        gaps = x.isna().sum()
        self.flagged = [c for c in x if self.min_rows <= gaps[c] <= len(x) - self.min_rows]
        self.median = x.median().fillna(0.0)
        filled = x.fillna(self.median)
        self.mean, self.sd = filled.mean(), filled.std().replace(0, 1.0).fillna(1.0)
        self.levels = {}
        for c in CATEGORIES:
            n = snaps[c].astype(object).fillna("unknown").value_counts()
            # the most common level is the comparison point, so it gets no column
            self.levels[c] = [v for v in n.index[1:] if n[v] >= self.min_rows]
        return self

    def transform(self, snaps: pd.DataFrame) -> pd.DataFrame:
        x = self._numbers(snaps)
        out = (x.fillna(self.median) - self.mean) / self.sd
        for c in self.flagged:             # "not recorded" can itself be a clue
            out[f"{c}_missing"] = x[c].isna().astype(float)
        for c in CATEGORIES:
            v = snaps[c].astype(object).fillna("unknown")
            for level in self.levels[c]:
                out[f"{c}={level}"] = (v == level).astype(float)
        return out


def _outcome(snaps: pd.DataFrame):
    """(day, failed?) per row; a job on day 0 counts as day 1, as in metrics.km_curve."""
    return (np.maximum(snaps["time_days"].to_numpy(float), 1.0),
            (snaps["event"] == EVENT_COIN).to_numpy())


def _tidy(S) -> np.ndarray:
    """Curves that start at 1, stay in [0, 1] and never rise (removes rounding errors)."""
    S = np.clip(np.asarray(S, float), 0, 1)
    S[:, 0] = 1.0
    return np.minimum.accumulate(S, axis=1)


class CoxModel:
    """Cox proportional hazards with a ridge penalty, which shrinks the effects towards
    zero so that a few hundred failures can't produce wild ones."""

    def __init__(self, penalizer: float = 0.01):
        self.penalizer = penalizer

    def fit(self, train: pd.DataFrame) -> "CoxModel":
        self.prep = Preparer().fit(train)
        x = self.prep.transform(train)
        x = x.loc[:, x.std() > 0]
        self.columns = list(x)
        t, e = _outcome(train)
        self.cox = CoxPHFitter(penalizer=self.penalizer)
        self.cox.fit(x.assign(_t=t, _e=e), duration_col="_t", event_col="_e")
        return self

    def predict(self, snaps: pd.DataFrame) -> np.ndarray:
        x = self.prep.transform(snaps)[self.columns]
        return _tidy(self.cox.predict_survival_function(x, times=GRID).to_numpy().T)

    def hazard_ratios(self) -> pd.Series:
        """Factor on the risk per 1 sd of a numeric feature, or yes against no."""
        return np.exp(self.cox.params_).sort_values(ascending=False).rename("hazard ratio")


class ForestModel:
    """Random survival forest. min_leaf is the number of rows every leaf must keep: with
    5 % failures a leaf of 100 rows holds about 5, few enough to be noisy already."""

    def __init__(self, min_leaf: int = 100, n_trees: int = 300, seed: int = 0, n_jobs: int = 4):
        self.min_leaf, self.n_trees, self.seed, self.n_jobs = min_leaf, n_trees, seed, n_jobs

    def fit(self, train: pd.DataFrame) -> "ForestModel":
        self.prep = Preparer().fit(train)
        t, e = _outcome(train)
        t = GRID[np.searchsorted(GRID, t)]      # end of its 30-day interval: 12 times, not 365
        self.forest = RandomSurvivalForest(
            n_estimators=self.n_trees, min_samples_leaf=self.min_leaf, max_features="sqrt",
            random_state=self.seed, n_jobs=self.n_jobs)
        self.forest.fit(self.prep.transform(train).to_numpy(np.float32), Surv.from_arrays(e, t))
        return self

    def predict(self, snaps: pd.DataFrame) -> np.ndarray:
        x = self.prep.transform(snaps).to_numpy(np.float32)
        known = self.forest.unique_times_
        S = np.column_stack([np.ones(len(x)), self.forest.predict_survival_function(x, return_array=True)])
        return _tidy(S[:, np.searchsorted(known, GRID, side="right")])


def cv_nll(make_model, train: pd.DataFrame, n_folds: int = 5, seed: int = 0) -> float:
    """Average NLL on held-out folds of the TRAINING set, used to choose a setting.

    Each fold in turn is hidden, the model is fitted on the rest and scored on the hidden
    fold. Folds are made of whole terminals. The test set must never be used to choose.
    """
    serials = np.sort(train["serial_hash"].unique())
    fold = pd.Series(np.random.default_rng(seed).permutation(len(serials)) % n_folds, serials)
    f = train["serial_hash"].map(fold).to_numpy()
    total = 0.0
    for k in range(n_folds):
        fit, held = train[f != k].reset_index(drop=True), train[f == k].reset_index(drop=True)
        S = make_model().fit(fit).predict(held)
        total += nll_rows(S, held["time_days"], held["event"] == EVENT_COIN).sum()
    return total / len(train)


def importance(model, snaps: pd.DataFrame, features, n_repeat: int = 5, seed: int = 0) -> pd.DataFrame:
    """How much worse does the NLL get when one feature is shuffled between terminals?
    Near 0: the model doesn't use it. Related features share their importance."""
    rng = np.random.default_rng(seed)
    t, e = snaps["time_days"], snaps["event"] == EVENT_COIN
    base, rows = nll_rows(model.predict(snaps), t, e).mean(), {}
    for f in features:
        worse = []
        for _ in range(n_repeat):
            mixed = snaps.assign(**{f: snaps[f].to_numpy()[rng.permutation(len(snaps))]})
            worse.append(nll_rows(model.predict(mixed), t, e).mean() - base)
        rows[f] = (np.mean(worse), np.std(worse))
    return (pd.DataFrame(rows, index=["NLL increase", "spread"]).T
            .sort_values("NLL increase", ascending=False))
