"""Physics model per terminal: made-up terminals with known answers."""
import numpy as np
import pandas as pd
import pytest

from pofp.physics import coincell as cc
from pofp.prognostics.metrics import GRID, check_curves
from pofp.prognostics.physics_model import PhysicsModel

T0 = pd.Timestamp("2022-01-01")


def rows(n=1, **values):
    """Terminals with sensible defaults; values override columns."""
    base = dict(serial_hash=[f"s{i}" for i in range(n)], t0=T0, model_family="VX520", district="Colombo",
                n_tamper=0, years_known=2.0, days_since_last_job=100.0, last_v=np.nan,
                last_replaced=False, cell_age_years=2.0, time_days=365, event=0, horizon_days=365)
    return pd.DataFrame(base | values, index=range(n))


def made_up_fleet(n=6000, life=4.0, sigma=0.3, random=0.05, unequal=0.0, seed=0):
    """Cells of known median life; each terminal is watched for a year from a known cell age."""
    rng = np.random.default_rng(seed)
    age = rng.uniform(0, 5, n)
    L = life * np.exp(sigma * rng.standard_normal(n))
    keep = L > age                                         # dead cells were found before t0
    age, L = age[keep], L[keep]
    m = len(age)
    rate = np.ones(m) if unequal == 0 else rng.gamma(1 / unequal, unequal, m)
    known = np.full(m, 3.0)
    died = np.minimum(L - age, rng.exponential(1 / (random * rate)))
    s = rows(m, cell_age_years=age, years_known=known, district="Colombo",
             n_tamper=rng.poisson(0.3 * rate * known), days_since_last_job=0.0)
    s["time_days"] = np.clip(np.ceil(died * 365.25), 1, 365)
    s["event"] = (died * 365.25 < 365).astype(int)
    return s


@pytest.fixture(scope="module")
def fitted():
    share = {"VX520": 1.0}
    return PhysicsModel(logged_share=share).fit(made_up_fleet(unequal=0.8))


def test_recovers_the_life_and_the_random_hazard(fitted):
    p = fitted.parameters().loc["VX520"]
    colombo = 1 / cc.arrhenius_factor(fitted.temp_K["Colombo"], 27.3e3, fitted.mean_temp_K)
    assert p["median cell life (years)"] * colombo == pytest.approx(4.0, rel=0.1)
    assert p["random failures per year"] == pytest.approx(0.05, rel=0.35)
    # eq 5 links the life to the drain
    assert p["drain u*I_b (uA)"] * p["median cell life (years)"] * cc.MAH_PER_UA_YEAR == pytest.approx(620)


def test_finds_repeat_offenders_only_if_there_are_any(fitted):
    equal = PhysicsModel(logged_share={"VX520": 1.0}).fit(made_up_fleet(unequal=0.0, random=0.10))
    column = "variance between terminals"
    assert fitted.parameters().loc["VX520", column] > 0.3
    assert equal.parameters().loc["VX520", column] < 0.2
    quiet, rough = fitted.predict(rows(2, n_tamper=[0, 4]))[:, -1]
    assert rough < quiet


def test_curves_are_valid_and_older_cells_are_riskier(fitted):
    s = rows(4, cell_age_years=[0.2, 2.0, 3.5, np.nan])
    S = check_curves(fitted.predict(s))
    assert S.shape == (4, len(GRID))
    assert S[0, -1] > S[1, -1] > S[2, -1]


def test_low_voltage_means_an_emptier_cell(fitted):
    s = rows(3, last_v=[3.05, 2.6, 2.6], last_replaced=[False, False, True])
    S, state = fitted.predict(s)[:, -1], fitted.cell_state(s)
    assert S[1] < S[0]                                     # low reading: riskier
    assert state["charge_left"][1] < state["charge_left"][0]
    assert state["years_left"][1] < state["years_left"][0]
    assert S[2] > S[1]                                     # that cell was taken out: says nothing
    assert state["charge_left"].between(0, 1).all() and (state["years_left"] >= 0).all()


def test_switches_ignore_what_they_should(fitted):
    s = rows(2, last_v=[3.05, 2.6], n_tamper=[0, 4])
    for switch, same in [(dict(use_voltage=False), rows(2, last_v=[3.05, 2.6])),
                         (dict(use_history=False), rows(2, n_tamper=[0, 4]))]:
        model = PhysicsModel(logged_share={"VX520": 1.0}, **switch)
        model.theta, model.volt, model.tampers_per_year = fitted.theta, fitted.volt, fitted.tampers_per_year
        a, b = model.predict(same)
        assert np.allclose(a, b)
    a, b = fitted.predict(s)
    assert not np.allclose(a, b)


def test_a_hotter_district_empties_the_cell_sooner(fitted):
    hot, cold = fitted.temp_K.idxmax(), fitted.temp_K.idxmin()
    state = fitted.cell_state(rows(2, district=[hot, cold]))
    assert state["years_left"][0] < state["years_left"][1]      # eq 3
