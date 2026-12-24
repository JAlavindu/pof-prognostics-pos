"""Tests for prognostics/baselines.py on made-up snapshots whose true risks are known."""
import numpy as np
import pandas as pd
import pytest

from pofp.prognostics import baselines as bl
from pofp.prognostics import metrics as me
from pofp.prognostics.snapshots import FEATURES


def fake_snaps(n=6000, seed=0, risk="steady"):
    """Snapshot rows with every feature filled at random; only some of them drive the risk.
    steady : each sd of log(1 + years_known) multiplies the risk by 2
    u_shape: the risk is 6 times higher when last_v is far from 3.0 V, on either side"""
    rng = np.random.default_rng(seed)
    s = pd.DataFrame({f: rng.poisson(1.0, n).astype(float) for f in FEATURES})
    s["model_family"] = rng.choice(["VX520", "VX675"], n)
    s["district"] = rng.choice(["Colombo", "Kandy", None], n)
    s["years_known"] = rng.uniform(0, 8, n)
    s["last_v"] = rng.uniform(2.8, 3.2, n)
    s["last_replaced"] = rng.random(n) < 0.5
    s["last_was_coin_failure"] = rng.random(n) < 0.1
    if risk == "steady":
        z = np.log1p(s["years_known"])
        rate = 0.08 * 2 ** ((z - z.mean()) / z.std())
    else:
        rate = np.where((s["last_v"] - 3.0).abs() > 0.1, 0.18, 0.03)
    s.loc[rng.random(n) < 0.3, "cell_age_years"] = np.nan
    fail, other = rng.exponential(365 / rate), rng.exponential(365 / 0.2, n)
    seen = np.minimum(other, 365)
    s["time_days"] = np.minimum(fail, seen)
    s["event"] = np.where(fail <= seen, 1, np.where(other < 365, 2, 0))
    s["t0"] = pd.Timestamp("2021-01-01")
    s["serial_hash"] = [f"T{i // 2}" for i in range(n)]            # two rows per terminal
    return s, np.exp(-np.outer(rate, me.GRID / 365))


MODELS = {"cox": bl.CoxModel, "forest": lambda: bl.ForestModel(n_trees=100)}


def test_preparer_learns_from_the_training_rows_only():
    train, _ = fake_snaps(1000)
    prep = bl.Preparer().fit(train)
    odd = train.head(3).assign(district="Mars", years_known=1000.0, last_v=np.nan)
    x = prep.transform(odd)
    assert list(x) == list(prep.transform(train))                  # same columns, any input
    assert np.isfinite(x.to_numpy(float)).all()                    # no gaps left
    assert (x.filter(like="district=") == 0).all().all()           # unknown place: no column
    # a row is prepared the same way whatever other rows come with it
    alone, together = prep.transform(train.iloc[[0]]), prep.transform(train).iloc[[0]]
    pd.testing.assert_frame_equal(alone, together)


@pytest.mark.parametrize("name", MODELS)
def test_model_finds_the_pattern_and_is_calibrated(name):
    train, _ = fake_snaps(seed=1)
    test, truth = fake_snaps(seed=2)
    S = me.check_curves(MODELS[name]().fit(train).predict(test))
    t, e = test["time_days"], test["event"] == 1
    assert me.compare_nll(S, me.reference_curves(train, len(test)), test)["high"] < 0
    assert me.c_index(S, t, e) > me.c_index(truth, t, e) - 0.04    # close to the best possible
    assert me.ece(S, t, e) < 0.025


def test_cox_recovers_a_known_hazard_ratio():
    train, _ = fake_snaps(20000, seed=3)
    hr = bl.CoxModel(penalizer=0.0).fit(train).hazard_ratios()
    assert hr["years_known"] == pytest.approx(2.0, rel=0.10)
    assert hr["n_printer"] == pytest.approx(1.0, abs=0.10)         # plays no part in the risk


def test_forest_sees_a_u_shape_that_cox_cannot():
    train, _ = fake_snaps(seed=4, risk="u_shape")
    test, _ = fake_snaps(seed=5, risk="u_shape")
    S = {k: make().fit(train).predict(test) for k, make in MODELS.items()}
    assert me.compare_nll(S["forest"], S["cox"], test)["high"] < 0


def test_cv_never_splits_a_terminal():
    train, _ = fake_snaps(600)

    class Spy:
        def fit(self, rows):
            self.known = set(rows["serial_hash"])
            return self

        def predict(self, rows):
            assert not self.known & set(rows["serial_hash"])
            return me.reference_curves(train, len(rows))

    assert bl.cv_nll(Spy, train) > 0


def test_importance_points_at_the_feature_that_matters():
    train, _ = fake_snaps(seed=6)
    test, _ = fake_snaps(seed=7)
    imp = bl.importance(bl.CoxModel().fit(train), test, ["years_known", "n_printer", "last_v"])
    assert imp.index[0] == "years_known"
    assert abs(imp.loc["n_printer", "NLL increase"]) < imp.loc["years_known", "NLL increase"] / 5
