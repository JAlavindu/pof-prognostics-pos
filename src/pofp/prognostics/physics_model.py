"""Physics model per terminal (PROJECT_PLAN.md 5.2, 5.4 and 6; eqs 2-5, 13, 18; prognostics
step 4). Same interface as the baselines:

    model = PhysicsModel().fit(train)
    S = model.predict(test)            # S[i, j] = P(no coin failure by day GRID[j])
    model.cell_state(test)             # charge left and remaining life of every cell

How it thinks about one terminal:
  1. Its cell has an unknown life L, the time until the charge is gone (eq 5):
     L = (Q0 - Qmin) / (u I_b). Lives differ between merchants (different u), so L starts
     as a lognormal around the model family's median. That is the prior belief.
  2. The cell has already survived to its present age, so shorter lives are ruled out. If no
     replacement was ever recorded, the age itself is uncertain and is averaged over.
  3. If the cell was left in at the last job, the voltage read then says how empty it was
     (eq 18): 2.9 V fits a nearly used-up cell, 3.05 V fits almost any other.
  4. What remains is the updated belief about L (Bayes' rule), and from it the chance that
     the cell runs out within the next days.
A random hazard (shocks and other tampers) is added: competing risks, eq 13. It differs
between terminals: one that has tampered before is probably at a rougher place, so its rate
is raised, and a long quiet record lowers it (gamma-Poisson "frailty"). Without this, new
cells look risky, because the terminals that keep failing are the ones that keep getting them.

Only five numbers per model family are learned (median life, spread, random hazard, how much
it differs between terminals, share of voltage readings that say nothing), each held near a prior from physics or from section 5 of
the results log. The fit uses the outcomes GIVEN the voltage, so it doesn't matter that
technicians swap low cells more often.

Speed: possible lives sit on a fixed list (LIVES), so all physics is computed once per
terminal; a fitting step only reweights the list.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit, ndtr

from pofp.climate.temperature import load_centres
from pofp.data.clean import COIN_CELL
from pofp.physics import coincell as cc
from pofp.prognostics.metrics import GRID
from pofp.prognostics.snapshots import EVENT_COIN

YEAR = 365.25
LIVES = np.geomspace(0.1, 80, 90)               # possible cell lives, years
EXTRA_AGE = (np.arange(6) + 0.5) / 6            # 6 equally likely ages when the age is unknown
LAUNCH = {"VX520": "2012-01-01", "VX675": "2014-01-01", "X990": "2020-04-01"}


@dataclass(frozen=True)
class Prior:
    """Starting beliefs, as (value, spread of its logarithm)."""
    # u * I_b from section 5 of the results log (µA); a wide prior, because it is biased upwards
    drain_uA: dict = field(default_factory=lambda: {"VX520": 10.0, "VX675": 6.7, "X990": 10.0})
    drain_spread: float = 0.5
    sigma: tuple = (0.5, 0.3)          # spread of life between merchants
    hazard: tuple = (0.05, 0.7)        # random coin-type failures per year
    nothing: tuple = (0.2, 0.7)        # share of readings that say nothing about the cell
    unequal: tuple = (0.1, 1.5)        # variance of the random hazard between terminals (mean 1)
    Eb_J: float = 27.3e3               # activation energy of I_b until the bench measures it


class PhysicsModel:
    """use_voltage=False ignores Bat_V (in case Epic says it isn't the fitted cell's voltage).
    logged_share: share of dead cells logged as tamper, per family (results log 9e); the rest
    is logged as "power" and doesn't count as a coin failure. use_history=False: same random hazard for all."""

    def __init__(self, use_voltage: bool = True, prior: Prior = Prior(),
                 logged_share: dict | None = None, cell_scatter: float = 0.10,
                 use_history: bool = True):
        self.use_voltage, self.prior, self.cell_scatter = use_voltage, prior, cell_scatter
        self.use_history = use_history
        self.logged_share = logged_share or {"VX520": 0.45, "VX675": 0.68, "X990": 0.67}
        c = load_centres().set_index("district")
        self.temp_K = c["annual_temp_C"] + 273.15
        self.mean_temp_K = float(np.average(self.temp_K, weights=c["job_share"]))

    # ---------- the physics, once per terminal ----------

    def _alive(self, age, life):
        """P(a cell of nominal life L still works at this age): 1, falling to 0 around L.
        Equal cells at equal merchants still differ a little (cell_scatter)."""
        return ndtr(np.log(life / np.maximum(age, 1e-3)) / self.cell_scatter)

    def _cases(self, s: pd.DataFrame, family: str):
        """The facts about each terminal: (life, ages, match). life (rows, lives): possible lives
        at the terminal's own temperature. For each of the 6 possible ages: the cell's age now
        (rows, 1) and how well the last voltage fits each life (rows, lives)."""
        t0 = pd.to_datetime(s["t0"])
        since_job = s["days_since_last_job"].to_numpy(float) / YEAR
        known = s["cell_age_years"].to_numpy(float)
        oldest = np.maximum((t0 - pd.Timestamp(LAUNCH[family])).dt.days.to_numpy() / YEAR, 0.1)
        youngest = np.minimum(s["years_known"].to_numpy(float), oldest)
        T = s["district"].map(self.temp_K).fillna(self.mean_temp_K).to_numpy(float)
        life = LIVES[None, :] / cc.arrhenius_factor(T, self.prior.Eb_J, self.mean_temp_K)[:, None]   # eq 3
        v = s["last_v"].to_numpy(float)
        # a voltage tells about the present cell only if that cell was left in; 2.0-3.4 V is sane
        read = self.use_voltage & ~s["last_replaced"].to_numpy(bool) & (v >= 2.0) & (v <= 3.4)
        curve, offset, noise = self.volt[family]
        ages, matches = [], []
        for extra in EXTRA_AGE:
            # unknown age: at least as old as our records of the terminal, at most as the model
            age = np.where(np.isnan(known), youngest + extra * (oldest - youngest), known)[:, None]
            soc = np.clip(1 - np.maximum(age - since_job[:, None], 0) / life, 0, 1)    # eqs 2, 5
            z = (v[:, None] - cc.voltage(soc, curve, offset)) / noise                  # eqs 4, 18
            ages.append(age)
            matches.append(np.where(read[:, None], np.exp(-z**2 / 2) / (noise * np.sqrt(2 * np.pi)), 1.0))
        return life, ages, matches

    def _tables(self, s: pd.DataFrame, family: str, years: np.ndarray):
        """For every terminal and possible life: how well that life fits what we know, times
        the chance to survive each horizon. years: (rows, m). Returns (fits, knows):
        fits (rows, lives, 1 + m) with the voltage, knows the same without it."""
        life, ages, matches = self._cases(s, family)
        n, m = years.shape
        fits, knows = np.zeros((n, len(LIVES), 1 + m)), np.zeros((n, len(LIVES), 1 + m))
        for age, match in zip(ages, matches):
            for k in range(1 + m):
                alive = self._alive(age + (years[:, [k - 1]] if k else 0), life)
                knows[:, :, k] += alive / len(EXTRA_AGE)
                fits[:, :, k] += alive * match / len(EXTRA_AGE)
        return fits, knows

    def _weights(self, theta):
        """Prior belief about the life: lognormal weights on the list LIVES."""
        w = np.exp(-0.5 * ((np.log(LIVES) - theta[0]) / np.exp(theta[1])) ** 2)
        return w / w.sum()

    def _history(self, s: pd.DataFrame, family: str):
        """(earlier tampers, how many were expected in the time we have known the terminal)."""
        return s["n_tamper"].to_numpy(float), self.tampers_per_year[family] * s["years_known"].to_numpy(float)

    def _random_hazard(self, history, theta) -> np.ndarray:
        """Random coin-type failures per year of each terminal. If rates differ between
        terminals as a gamma distribution with mean 1 and variance c, and a terminal had n
        tampers where m were expected, its rate is on average (1 + c n) / (1 + c m)."""
        n, expected = history
        c = np.exp(theta[4]) if self.use_history else 0.0
        return np.exp(theta[2]) * (1 + c * n) / (1 + c * expected)

    def _survival(self, tables, history, theta, family: str, years) -> np.ndarray:
        """P(no coin failure within `years`), eq 13: worn-out cells and random failures."""
        fits, knows = tables
        nothing, w = expit(theta[3]), self._weights(theta)
        p = (1 - nothing) * np.tensordot(fits, w, (1, 0)) + nothing * np.tensordot(knows, w, (1, 0))
        alive = p[:, 1:] / np.maximum(p[:, :1], 1e-300)
        # only a share of the dead cells is logged as a coin failure: hazard x share = S ** share
        return np.clip(alive, 0, 1) ** self.logged_share[family] \
            * np.exp(-self._random_hazard(history, theta)[:, None] * years)

    # ---------- learning ----------

    def _prior_theta(self, family: str):
        q0 = cc.cell_params(COIN_CELL[family])["capacity_mAh"]
        life = q0 / cc.drain_mAh_per_year(1.0, self.prior.drain_uA[family])                # eq 5
        p = self.prior
        return (np.array([np.log(life), np.log(p.sigma[0]), np.log(p.hazard[0]), logit(p.nothing[0]),
                          np.log(p.unequal[0])]),
                np.array([p.drain_spread, p.sigma[1], p.hazard[1], p.nothing[1], p.unequal[1]]))

    def _voltage_model(self, s: pd.DataFrame, family: str):
        """Discharge curve, offset (light load) and reading noise, from cells that were left in.
        Uses the upper half of the readings: worn cells only stretch the lower half."""
        c = cc.cell_params(COIN_CELL[family])
        curve = cc.load_curve(cc.REF_DIR / c["curve_file"], c["cutoff_V"])
        v = s.loc[~s["last_replaced"].astype(bool), "last_v"].dropna().astype(float)
        if len(v) < 30:
            return curve, 0.12, 0.05
        middle, high = v.quantile([0.5, 0.84])
        return curve, float(middle - cc.voltage(0.8, curve)), float(max(high - middle, 0.02))

    def fit(self, train: pd.DataFrame) -> "PhysicsModel":
        self.theta, self.volt, self.tampers_per_year = {}, {}, {}
        for family, s in train.groupby("model_family"):
            self.volt[family] = self._voltage_model(s, family)
            self.tampers_per_year[family] = s["n_tamper"].sum() / max(s["years_known"].sum(), 1e-9)
            centre, spread = self._prior_theta(family)
            day = np.clip(s["time_days"].to_numpy(float), 1, GRID[-1])
            failed = (s["event"] == EVENT_COIN).to_numpy()
            j = np.searchsorted(GRID, day)
            years = np.column_stack([np.where(failed, GRID[j - 1], day), np.where(failed, GRID[j], day)]) / YEAR
            tables, history = self._tables(s, family, years), self._history(s, family)

            def loss(theta):
                S = self._survival(tables, history, theta, family, years)
                p = np.where(failed, S[:, 0] - S[:, 1], S[:, 1])          # censored likelihood
                return (-np.log(np.maximum(p, 1e-12)).sum()
                        + 0.5 * (((theta - centre) / spread) ** 2).sum())   # stay near the prior

            self.theta[family] = minimize(loss, centre, method="Nelder-Mead",
                                          options={"maxiter": 900, "xatol": 1e-3, "fatol": 1e-3}).x
        return self

    # ---------- using it ----------

    def predict(self, snaps: pd.DataFrame) -> np.ndarray:
        S, family = np.ones((len(snaps), len(GRID))), snaps["model_family"].to_numpy()
        for f in np.unique(family):
            for rows in np.array_split(np.flatnonzero(family == f), 1 + (family == f).sum() // 4000):
                years = np.tile(GRID[1:] / YEAR, (len(rows), 1))
                part = snaps.iloc[rows]
                S[rows, 1:] = self._survival(self._tables(part, f, years), self._history(part, f),
                                             self.theta[f], f, years)
        return np.minimum.accumulate(S, axis=1)

    def cell_state(self, snaps: pd.DataFrame) -> pd.DataFrame:
        """What the model believes about each cell at t0: expected share of charge left, and
        the median number of years until it runs out (for the rules and the planner)."""
        out = pd.DataFrame(index=snaps.index, columns=["charge_left", "years_left"], dtype=float)
        family = snaps["model_family"].to_numpy()
        for f in np.unique(family):
            rows = np.flatnonzero(family == f)
            life, ages, matches = self._cases(snaps.iloc[rows], f)
            nothing, w = expit(self.theta[f][3]), self._weights(self.theta[f])
            belief = np.hstack([w * self._alive(a, life) * ((1 - nothing) * match + nothing)
                                for a, match in zip(ages, matches)])          # Bayes' rule
            belief /= np.maximum(belief.sum(axis=1, keepdims=True), 1e-300)
            left = np.hstack([np.maximum(life - a, 0) for a in ages])
            charge = np.hstack([np.maximum(1 - a / life, 0) for a in ages])
            order = np.argsort(left, axis=1)
            half = (np.cumsum(np.take_along_axis(belief, order, 1), axis=1) >= 0.5).argmax(axis=1)
            out.iloc[rows, 0] = (belief * charge).sum(axis=1)
            out.iloc[rows, 1] = np.take_along_axis(left, order, 1)[np.arange(len(rows)), half]
        return out

    def parameters(self) -> pd.DataFrame:
        """What was learned, in physical units. drain = u * I_b at the fleet's mean temperature."""
        rows = {}
        for f, (log_life, log_sigma, log_hazard, logit_nothing, log_unequal) in self.theta.items():
            q0 = cc.cell_params(COIN_CELL[f])["capacity_mAh"]
            rows[f] = {"median cell life (years)": np.exp(log_life),
                       "drain u*I_b (uA)": q0 / (np.exp(log_life) * cc.MAH_PER_UA_YEAR),
                       "spread between merchants": np.exp(log_sigma),
                       "random failures per year": np.exp(log_hazard),
                       "variance between terminals": np.exp(log_unequal) if self.use_history else 0.0,
                       "share of readings that say nothing": expit(logit_nothing),
                       "voltage offset (V)": self.volt[f][1], "voltage noise (V)": self.volt[f][2]}
        return pd.DataFrame(rows).T
