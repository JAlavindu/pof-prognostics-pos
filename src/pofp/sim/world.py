"""The fake world: a weekly loop over the whole fleet (PROJECT_PLAN.md 10; pieces 5, 6 and 10).

Every week, for every installed terminal:
  1. temperature of its district (or of the store) -> backup current I_b(T) and
     self-discharge k_sd(T) (eq 3) -> one week of the charge balance (eq 2, coincell.charge);
  2. coin-cell lockout when Q falls to the lockout charge (V < V_th, eq 4) -> tamper job;
     a lockout while the terminal sits in the store is found when it is next deployed;
  3. random tamper (shocks; the background hazard of eq 13), other faults and retirement,
     each a constant weekly hazard. Some terminals tamper more than others for good, and some
     tamper repairs don't hold: the terminal soon tampers again (repeat offenders). The
     client may refuse the repair quote: the terminal leaves the fleet unrepaired. Repaired
     terminals with a low cell usually get a new one;
  4. planned visits chosen by a policy (service year only): the coin cell is replaced.
After a repair the terminal goes to the store (unpowered: u = 1) for a lognormal time, then
to a new merchant (new district, new u). Jobs are logged with hidden columns (true_*);
records() returns only what Epic would see.

Two ways to run it:
  run_history(cfg)                  reactive service from fleet_start to obs_end; jobs inside
                                    [obs_start, obs_end] become records (Epic's export window)
  run_service_year(world, policy)   52 more weeks; each week policy(date, records, fleet) names
                                    terminals to visit; returns failures, lockouts, cost, km
"""
from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np
import pandas as pd

from pofp.climate.temperature import load_centres, weekly_temperature
from pofp.data.clean import FLAGS
from pofp.physics import coincell as cc
from pofp.sim import fleet as fl
from pofp.sim.config import WorldConfig
from pofp.sim.metrics import tour_km
from pofp.sim.records import to_records

DT = 7 / 365.25     # one week in years
NaT = np.datetime64("NaT", "ns")

# uniform and normal random numbers drawn for every terminal every week (fixed block)
U_ROWS = ["tamper", "fault", "fault_type", "retire", "lag", "swap", "to_store", "brand", "defect",
          "night", "district", "v_recorded", "typo", "typo_value", "install_recorded",
          "coverage", "quick", "quick_len", "v_after", "refuse", "as_tamper", "uncured"]
Z_ROWS = ["store_len", "u", "lat", "lon", "meas"]


class World:
    def __init__(self, cfg: WorldConfig, centres: pd.DataFrame | None = None):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.centres = load_centres() if centres is None else centres
        self.fleet = fl.make_fleet(cfg, self.rng, self.centres)
        self.dates = cfg.week_dates
        self.temp = weekly_temperature(self.dates, cfg.temperature, self.centres)
        self.district_w = fl.district_weights(cfg, self.centres)
        self.store_d = int(np.flatnonzero(self.centres["district"] == cfg.store_district)[0])
        self.obs = (pd.Timestamp(cfg.obs_start).to_datetime64(),
                    (pd.Timestamp(cfg.obs_end) + pd.Timedelta(days=1)).to_datetime64())
        self.record_all = False        # True in the service year: every job is a record

        f = self.fleet
        n = self.n = len(f)
        self.serial = f["serial_hash"].to_numpy()
        self.fam = f["model_family"].to_numpy()
        self.cell = f["coin_cell"].to_numpy()
        self.install_week = np.searchsorted(self.dates.to_numpy(), f["install_date"].to_numpy())
        self.I0 = f["true_I0_uA"].to_numpy()
        self.soc_lock = f["true_soc_lockout"].to_numpy()
        rate = lambda attr: np.array([getattr(cfg.model(m), attr) for m in self.fam])
        self.tamper_rate = rate("random_tamper_per_year") * f["true_tamper_mult"].to_numpy()
        self.uncured_share = rate("uncured_share")
        fault_rate = np.array([cfg.other_fault_per_year if cfg.model(m).other_fault_per_year is None
                               else cfg.model(m).other_fault_per_year for m in self.fam])
        self.p_fault = 1 - np.exp(-fault_rate * DT)
        self.p_retire = 1 - np.exp(-cfg.retire_per_year * DT)
        self.tamper_swap = rate("tamper_swap_share")
        self.swap = rate("swap_share")
        self.refuse = {"coin": rate("refuse_tamper"), "tamper": rate("refuse_tamper"),
                       "fault": rate("refuse_other")}
        self.refuse_worn = rate("refuse_worn_extra")
        self.lockout_tamper = rate("lockout_tamper_share")
        self.fault_names = np.array(list(cfg.fault_mix))
        p = np.array(list(cfg.fault_mix.values()))
        self.fault_cum = np.cumsum(p / p.sum())

        # state
        self.week = 0
        self.active = np.zeros(n, bool)
        self.in_store = np.zeros(n, bool)
        self.store_from = np.zeros(n, int)
        self.store_until = np.zeros(n, int)
        self.uncured = np.zeros(n, bool)                 # last tamper repair did not hold
        self.pending = np.zeros(n, bool)                 # locked out while in the store
        self.district = f["district_idx"].to_numpy().copy()
        self.lat = f["lat"].to_numpy().copy()
        self.lon = f["lon"].to_numpy().copy()
        self.u = f["true_u"].to_numpy().copy()
        self.night = f["true_night_unplug"].to_numpy().copy()
        self.Q = np.zeros(n)
        self.Q0 = np.ones(n)
        self.cell_mult = np.ones(n)
        self.cell_fit_recorded = np.full(n, NaT)       # fitting date, if it was a recorded job
        self.deploy_date = f["install_date"].to_numpy().copy()
        self.storage_days = np.full(n, -1)
        self.first_seen = np.full(n, NaT)
        self.last_job = np.full(n, NaT)
        self.n_jobs = np.zeros(n, int)
        self.jobcard = 0
        self._log: list[pd.DataFrame] = []
        self._records: pd.DataFrame | None = None
        self._records_rows = 0

    # ---------- the weekly step ----------

    def step(self, visits: np.ndarray | None = None) -> dict:
        """Advance one week. visits: boolean mask of terminals to visit (service year).
        Returns counts of this week's events."""
        cfg, w, n = self.cfg, self.week, self.n
        date = self.dates[w].to_datetime64()
        U = dict(zip(U_ROWS, self.rng.random((len(U_ROWS), n))))
        Z = dict(zip(Z_ROWS, self.rng.standard_normal((len(Z_ROWS), n))))

        # 1. installs: a new terminal with a new cell
        new = self.install_week == w
        if new.any():
            self.active |= new
            self._new_cells(new, U, None)

        # 2. physics: one week of eq 2 at this week's temperature
        act = self.active
        where = np.where(self.in_store, self.store_d, self.district)
        T = self.temp[w, where]
        u_eff = np.where(self.in_store, 1.0, self.u)
        Ib = cc.backup_current(T, self.I0, cfg.Eb_J) * self.cell_mult
        ksd = cc.self_discharge_rate(T, cfg.ksd0_per_year, cfg.Esd_J)
        self.Q = np.where(act, cc.charge(DT, self.Q, u_eff, Ib, ksd), self.Q)
        depleted = act & (self.Q <= self.soc_lock * self.Q0)

        # 3. store: lockouts are found when the terminal is next deployed
        self.pending |= depleted & self.in_store
        redeploy = act & self.in_store & (self.store_until <= w)
        if redeploy.any():
            self._redeploy(redeploy, U, Z, date)
        field = act & ~self.in_store & ~redeploy

        # 4. events at merchants
        coin = field & depleted
        p_tamper = 1 - np.exp(-(self.tamper_rate + self.uncured * cfg.uncured_per_year) * DT)
        tamper = field & ~coin & (U["tamper"] < p_tamper)
        fault = field & ~coin & ~tamper & (U["fault"] < self.p_fault)
        busy = coin | tamper | fault
        visit = field & ~busy & (visits if visits is not None else False)
        coin_store = redeploy & self.pending
        events = {"coin": coin, "coin_store": coin_store, "tamper": tamper, "fault": fault,
                  "visit": visit}
        for kind, mask in events.items():
            if mask.any():
                self._jobs(kind, mask, date, U, Z)

        retire = field & ~busy & ~visit & (U["retire"] < self.p_retire)
        self.active &= ~retire
        self.week += 1
        return {k: int(m.sum()) for k, m in events.items()}

    # ---------- helpers ----------

    def _new_cells(self, mask, U, date):
        q0, mult = fl.draw_cells(self.cfg, self.fam[mask], U["brand"][mask], U["defect"][mask])
        self.Q0[mask] = q0
        self.Q[mask] = q0
        self.cell_mult[mask] = mult
        self.cell_fit_recorded[mask] = NaT if date is None else date

    def _redeploy(self, mask, U, Z, date):
        """Out of the store to a new merchant: new district, location and unpowered share."""
        d = fl.pick_district(self.district_w, U["district"][mask])
        self.district[mask] = d
        self.lat[mask], self.lon[mask] = fl.locate(d, self.centres, self.cfg.location_jitter_deg,
                                                   Z["lat"][mask], Z["lon"][mask])
        self.u[mask], self.night[mask] = fl.draw_u(self.cfg, self.fam[mask], Z["u"][mask],
                                                   U["night"][mask])
        self.storage_days[mask] = (self.week - self.store_from[mask]) * 7
        self.deploy_date[mask] = date
        self.in_store[mask] = False

    def _voltage(self, idx) -> np.ndarray:
        """True coin-cell voltage now (eq 4 with the light-load offset)."""
        v = np.empty(len(idx))
        soc = self.Q[idx] / self.Q0[idx]
        for cell in np.unique(self.cell[idx]):
            m = self.cell[idx] == cell
            v[m] = cc.voltage(soc[m], fl.cell_curve(cell), self.cfg.v_offset[cell])
        return v

    def _jobs(self, kind, mask, date, U, Z):
        cfg = self.cfg
        idx = np.flatnonzero(mask)
        k = len(idx)
        in_date = date + (np.floor(U["lag"][idx] * 7) * 86400e9).astype("timedelta64[ns]")
        if self.record_all:
            recorded = np.ones(k, bool)
        else:
            year = pd.DatetimeIndex(in_date).year
            cover = np.array([cfg.record_coverage.get(y, 1.0) for y in year])
            recorded = ((in_date >= self.obs[0]) & (in_date < self.obs[1])
                        & (U["coverage"][idx] < cover))

        # measured voltage before any replacement (hidden effect e: offset, noise, typos)
        v_true = self._voltage(idx)
        v = np.round(v_true + cfg.meas_noise_V * Z["meas"][idx], 2)
        reading = v                                       # what the technician sees
        typo = U["typo"][idx] < cfg.typo_share
        v = np.where(typo, np.round(4 * U["typo_value"][idx], 2), v)
        v = np.where(U["v_recorded"][idx] < cfg.voltage_recorded_share, v, np.nan)

        flags = {f: np.zeros(k, bool) for f in FLAGS}
        if kind in ("coin", "coin_store", "tamper"):
            flags["tamper"][:] = True
        if kind in ("coin", "coin_store"):                # some dead cells are logged as "no power"
            flags["tamper"] = U["as_tamper"][idx] < self.lockout_tamper[idx]
            flags["power"] = ~flags["tamper"]
        if kind == "fault":
            names = self.fault_names[np.minimum(np.searchsorted(self.fault_cum, U["fault_type"][idx]),
                                                len(self.fault_names) - 1)]
            for f in np.unique(names):
                flags[f] = names == f
        # the client may refuse the quote, more often if the cell is worn: nothing is repaired
        # and the terminal leaves the fleet. Epic's own terminals (store) and visits need no quote
        if kind in self.refuse:
            p = self.refuse[kind][idx]
            worn = (reading <= cfg.worn_V) | (kind == "coin")
            refused = U["refuse"][idx] < np.where(worn, 1 - (1 - p) * (1 - self.refuse_worn[idx]), p)
        else:
            refused = np.zeros(k, bool)
        # a repaired terminal gets a new cell more often the lower the old one reads
        share = {"tamper": self.tamper_swap, "fault": self.swap}.get(kind)
        if share is None:
            replaced = np.ones(k, bool)
        else:
            lowness = np.clip((cfg.swap_ok_V - reading) / (cfg.swap_ok_V - cfg.swap_low_V), 0, 1)
            replaced = U["swap"][idx] < share[idx] + np.maximum(cfg.swap_low_share - share[idx], 0) * lowness
        replaced &= ~refused
        listed = np.where(refused, U["swap"][idx] < cfg.quoted_cell_share, replaced)
        # some technicians read Bat_V after fitting the new cell
        after = replaced & (U["v_after"][idx] < cfg.v_after_swap_share)
        v = np.where(after & ~np.isnan(v) & ~typo,
                     np.round(cfg.fresh_cell_V + cfg.fresh_cell_sd_V * Z["meas"][idx], 2), v)

        fit = self.cell_fit_recorded[idx]
        first_seen = np.where(np.isnat(self.first_seen[idx]), in_date, self.first_seen[idx])
        install = np.where(U["install_recorded"][idx] < cfg.install_recorded_share,
                           self.deploy_date[idx], NaT)
        sd = self.storage_days[idx]
        days = lambda a, b: (pd.Series(a) - pd.Series(b)).dt.days.astype("Int64").to_numpy()
        prov = self.centres["province"].to_numpy()
        log = pd.DataFrame({
            "serial_hash": self.serial[idx],
            "jobcard_no": np.arange(self.jobcard, self.jobcard + k),
            "in_date": in_date,
            "bank": "SIM",
            "install_date": install,
            "first_seen_date": first_seen,
            "prev_coin_replaced_date": fit,
            "prev_repair_date": self.last_job[idx],
            "prev_repairs": self.n_jobs[idx],
            "coin_cell_v": v,
            "coin_cell_replaced": listed,
            "storage_days": pd.Series(sd).where(sd >= 0).astype("Int64").to_numpy(),
            "district": self.centres["district"].to_numpy()[self.district[idx]],
            "province": prov[self.district[idx]],
            "cell_age_days": days(in_date, fit),
            "age_lower_bound_days": days(in_date, first_seen),
            "model_family": self.fam[idx],
            "model_variant": self.fam[idx],
            "coin_cell": self.cell[idx],
            **flags,
            "exclude_climate": False,
            "is_internal": False,
            "tamper_coin_x990": (kind in ("coin", "coin_store")) & flags["tamper"] & (self.fam[idx] == "X990"),
            "repair_status": np.where(refused, "quote_refused", "done"),
            "status_date": in_date,
            "true_cause": kind,
            "true_v": v_true,
            "true_soc": self.Q[idx] / self.Q0[idx],
            "true_Q0": self.Q0[idx],
            "true_u": self.u[idx],
            "true_I0_uA": self.I0[idx],
            "true_week": self.week,
        })
        self.jobcard += k
        self._log.append(log[recorded])

        # state after the job
        rec_idx = idx[recorded]
        self.last_job[rec_idx] = in_date[recorded]
        self.n_jobs[rec_idx] += 1
        self.first_seen[rec_idx] = first_seen[recorded]
        self.pending[idx] = False
        if kind == "tamper":                      # did this repair remove the cause?
            self.uncured[idx] = U["uncured"][idx] < self.uncured_share[idx]
        rep = np.zeros(self.n, bool)
        rep[idx[replaced]] = True
        if rep.any():
            q0, mult = fl.draw_cells(cfg, self.fam[rep], U["brand"][rep], U["defect"][rep])
            self.Q0[rep], self.Q[rep], self.cell_mult[rep] = q0, q0, mult
            fit_dates = np.where(recorded[replaced], in_date[replaced], NaT)
            self.cell_fit_recorded[idx[replaced]] = fit_dates
        if kind in ("coin", "tamper", "fault"):              # repaired -> to the store, or back
            self.active[idx[refused]] = False
            go = idx[(U["to_store"][idx] < cfg.storage_share) & ~refused]
            if len(go):
                length = cfg.storage_median_days * np.exp(cfg.storage_sigma * Z["store_len"][go])
                quick = U["quick"][go] < cfg.storage_quick_share
                length = np.where(quick, 14 * U["quick_len"][go], length)
                self.in_store[go] = True
                self.store_from[go] = self.week
                self.store_until[go] = self.week + np.ceil(length / 7).astype(int)

    # ---------- what the outside world may see ----------

    def log(self) -> pd.DataFrame:
        """Every recorded job, with the hidden true_* columns (for evaluation only)."""
        if not self._log:
            return pd.DataFrame()
        if len(self._log) > 1:          # join the weekly pieces once, not every time
            self._log = [pd.concat(self._log, ignore_index=True)]
        return self._log[0]

    def records(self) -> pd.DataFrame:
        """Repair records as Epic would have them: jobs.parquet columns, no hidden truth.
        Cached: only jobs logged since the last call are converted."""
        log = self.log()
        done = self._records_rows
        if self._records is None or len(log) > done:
            new = to_records(log.iloc[done:])
            parts = [new] if self._records is None else [self._records, new]
            self._records = (pd.concat(parts, ignore_index=True)
                             .sort_values(["in_date", "serial_hash"], kind="stable")
                             .reset_index(drop=True))
            self._records_rows = len(log)
        return self._records.copy()

    def public_fleet(self) -> pd.DataFrame:
        """Installed terminals with what Epic knows: model, first install date, current location."""
        act = self.active & ~self.in_store
        return pd.DataFrame({
            "serial_hash": self.serial[act],
            "model_family": self.fam[act],
            "coin_cell": self.cell[act],
            "install_date": self.fleet["install_date"].to_numpy()[act],
            "district": self.centres["district"].to_numpy()[self.district[act]],
            "lat": self.lat[act],
            "lon": self.lon[act],
        })

    @property
    def depot(self) -> tuple[float, float]:
        c = self.centres.iloc[self.store_d]
        return float(c["lat"]), float(c["lon"])


def run_history(cfg: WorldConfig) -> World:
    """Reactive service from the first install to obs_end."""
    world = World(cfg)
    for _ in range(cfg.n_history_weeks):
        world.step()
    world.records()     # join the log and build the records once, so copies start warm
    return world


@dataclass
class ServiceResult:
    weekly: pd.DataFrame        # one row per week: events, km
    totals: dict                # sums and cost over the year
    world: World                # the world at the end (log, records)


def run_service_year(history: World, policy, weeks: int | None = None,
                     keep_history: bool = True) -> ServiceResult:
    """Run the service year with a policy: policy(date, records, fleet) -> serial_hash list,
    in priority order; at most cfg.visits_per_week are visited. The policy only ever gets
    records() and public_fleet(), never the hidden truth.

    keep_history=True works on a copy, so the same history can be reused for every policy
    (paired comparison with common random numbers)."""
    world = copy.deepcopy(history) if keep_history else history
    cfg = world.cfg
    weeks = cfg.service_weeks if weeks is None else weeks
    if world.week + weeks > len(world.dates):
        raise ValueError("not enough simulated weeks left: raise cfg.service_weeks")
    world.record_all = True
    rows = []
    for _ in range(weeks):
        date = world.dates[world.week]
        fleet = world.public_fleet()
        chosen = list(policy(date, world.records(), fleet))[: cfg.visits_per_week]
        visits = np.isin(world.serial, chosen)
        pos = fleet.set_index("serial_hash").loc[[s for s in chosen if s in set(fleet["serial_hash"])]]
        km = tour_km(pos["lat"].to_numpy(), pos["lon"].to_numpy(), world.depot)
        rows.append({"date": date, **world.step(visits), "km": km})
    weekly = pd.DataFrame(rows)
    unplanned = weekly[["coin", "tamper", "fault"]].sum(axis=1)
    log = world.log()
    year = log[log["true_week"] >= world.week - weeks]
    cells = int(year["coin_cell_replaced"].sum())
    totals = {
        "lockouts": int(weekly["coin"].sum()),
        "lockouts_in_store": int(weekly["coin_store"].sum()),
        "random_tamper": int(weekly["tamper"].sum()),
        "other_faults": int(weekly["fault"].sum()),
        "unplanned": int(unplanned.sum()),
        "withdrawn": int((year["repair_status"] == "quote_refused").sum()),
        "visits": int(weekly["visit"].sum()),
        "cells_used": cells,
        "downtime_days": float(unplanned.sum() * cfg.response_days),
        "km": float(weekly["km"].sum()),
        "worst_week_unplanned": int(unplanned.max()),
    }
    totals["cost"] = (totals["visits"] * cfg.cost_visit + totals["unplanned"] * cfg.cost_failure
                      + cells * cfg.cost_cell + totals["downtime_days"] * cfg.cost_downtime_day)
    return ServiceResult(weekly=weekly, totals=totals, world=world)
