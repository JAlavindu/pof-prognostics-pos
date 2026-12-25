"""Every true number of the fake world in one place (PROJECT_PLAN.md 10, synthetic fleet: piece 2).

The prediction models never see these values: they only see the repair records the world
writes (sim/records.py). Values marked "calibrated" were tuned so the fake history looks
like Epic's (notebooks/03_fake_fleet.ipynb, docs/decisions.md); the others are placeholders
until the bench experiment or Epic supply them.

Units follow physics/coincell.py: µA, mAh, years, K, J/mol.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import pandas as pd

from pofp.physics.coincell import R_GAS  # noqa: F401  (re-exported for notebooks)


@dataclass(frozen=True)
class ModelTruth:
    """True parameters of one model family."""
    share: float                    # share of the fleet
    cell: str                       # coin-cell type (CLAUDE.md)
    first_install: str              # no installs before this date
    I0_uA: float                    # board backup current at 25 °C (bench placeholder)
    field_drain_uA: float           # median u * I0 at a merchant (calibrated)
    random_tamper_per_year: float   # tamper from shocks etc., not depletion (calibrated)
    defect_share: float = 0.0       # share of new cells that are leaky (hidden effect c)
    defect_drain_mult: float = 15.0 # a leaky cell drains this many times faster
    tamper_swap_share: float = 1.0  # good cell replaced at a repaired random-tamper job
    swap_share: float = 0.3         # good cell replaced at a repaired non-tamper job
    other_fault_per_year: float | None = None   # overrides WorldConfig.other_fault_per_year
    refuse_tamper: float = 0.0      # client refuses the repair quote at a tamper job ...
    refuse_other: float = 0.0       # ... and at any other job (refused = leaves the fleet)
    refuse_worn_extra: float = 0.0  # a low cell makes a quote fail more often:
                                    # p = 1 - (1 - p) * (1 - extra)
    # repeat offenders (results log 9g, 9h): terminals differ for good, and some repairs don't hold
    tamper_unequal: float = 0.0     # variance of the random-tamper rate between terminals (mean 1)
    uncured_share: float = 0.0      # repaired random tampers whose cause is still there ...
    lockout_tamper_share: float = 1.0   # a dead cell is logged as tamper, otherwise as "power"

    @property
    def u_median(self) -> float:
        """Median unpowered share at a merchant, u = drain / I0 (eq 2)."""
        return self.field_drain_uA / self.I0_uA


# Calibrated 2026-12-14, and again 2026-12-25 after refused quotes and voltage-based swaps were
# added (docs/results_log.md 9f): the same measures on fake and real records, side by side in
# notebooks/03_fake_fleet.ipynb. Repeat offenders were added the same day (9h); X990 has too few
# repeated tampers to show any. I0 = 10 µA is the coincell.py placeholder until the bench.
DEFAULT_MODELS = {
    "VX520": ModelTruth(share=0.78, cell="CR2450", first_install="2012-01-01", I0_uA=10.0,
                        field_drain_uA=7.0, random_tamper_per_year=0.11, defect_share=0.04,
                        tamper_unequal=1.5, uncured_share=0.12,
                        tamper_swap_share=0.35, swap_share=0.09, other_fault_per_year=0.28,
                        refuse_tamper=0.40, refuse_other=0.16, refuse_worn_extra=0.42,
                        lockout_tamper_share=0.45),
    "VX675": ModelTruth(share=0.10, cell="CR2032", first_install="2014-01-01", I0_uA=10.0,
                        field_drain_uA=2.9, random_tamper_per_year=0.06, defect_share=0.02,
                        tamper_unequal=0.5, uncured_share=0.04,
                        tamper_swap_share=0.50, swap_share=0.30, other_fault_per_year=0.20,
                        refuse_tamper=0.40, refuse_other=0.18, refuse_worn_extra=0.42,
                        lockout_tamper_share=0.68),
    "X990": ModelTruth(share=0.12, cell="CR2430", first_install="2020-04-01", I0_uA=10.0,
                       field_drain_uA=4.5, random_tamper_per_year=0.01, defect_share=0.25,
                       tamper_swap_share=0.81, swap_share=0.01, other_fault_per_year=0.25,
                       refuse_tamper=0.08, refuse_other=0.03, refuse_worn_extra=0.10,
                       lockout_tamper_share=0.80),
}

# Non-coin faults: share of each flag among them (Epic jobs.parquet, all jobs, renormalised)
DEFAULT_FAULT_MIX = {"printer": 0.272, "keypad": 0.191, "no_fault_found": 0.148,
                     "housing_damage": 0.148, "comms": 0.089, "power": 0.086, "software": 0.060,
                     "card_reader": 0.036, "display": 0.017, "li_battery": 0.005}

# Light-load voltage offset per cell (V above the datasheet curve; eq 18 offset_V)
DEFAULT_V_OFFSET = {"CR2450": 0.12, "CR2032": 0.10, "CR2430": 0.20}

GEOGRAPHIES = {
    "colombo": ["Colombo"],
    "western": ["Colombo", "Gampaha", "Kalutara"],
    "island": None,                 # all 25 districts at Epic's job shares
}


@dataclass(frozen=True)
class WorldConfig:
    seed: int = 0
    n_terminals: int = 5000

    # time
    fleet_start: str = "2012-01-01"      # first installs
    obs_start: str = "2019-12-01"        # records exist from here (Epic export)
    obs_end: str = "2026-05-31"          # end of history = start of the service year
    service_weeks: int = 52

    # where
    geography: str = "island"
    store_district: str = "Colombo"      # Epic's stores
    location_jitter_deg: float = 0.05    # terminals scattered around the district centre

    # temperature: "placeholder" | "era5" | "constant" (T_REF everywhere)
    temperature: str = "placeholder"

    # coin-cell physics truth
    models: dict = field(default_factory=lambda: dict(DEFAULT_MODELS))
    sigma_u: float = 0.60                # log-spread of u between merchants (calibrated)
    sigma_I0: float = 0.20               # log-spread of I0 between boards
    Eb_J: float = 35e3                   # true activation energy of I_b (hidden effect d;
                                         # prediction models assume 27.3 kJ/mol)
    ksd0_per_year: float = 0.01          # self-discharge at 25 °C
    Esd_J: float = 40e3                  # activation energy of self-discharge (placeholder)
    cr2450_gp_share: float = 0.2         # CR2450 cells of the 540 mAh brand (hidden)
    Vth_mean_V: float = 2.5              # tamper lockout voltage (bench Exp. 2 placeholder)
    Vth_sd_V: float = 0.1
    v_offset: dict = field(default_factory=lambda: dict(DEFAULT_V_OFFSET))

    # hidden effects (piece 8)
    night_unplug_share: float = 0.15     # (b) merchants who unplug at night ...
    night_unplug_mult: float = 2.0       #     ... have this many times the unpowered share
    bad_batch_share: float = 0.05        # (a) oldest installs get a bad board batch ...
    bad_batch_I0_mult: float = 1.5       #     ... with a higher backup current

    # other failures and service
    other_fault_per_year: float = 0.40   # printer, keypad, ...; the calibrated models set their own
    fault_mix: dict = field(default_factory=lambda: dict(DEFAULT_FAULT_MIX))
    storage_share: float = 0.5           # after a repair the terminal goes to stock ...
    storage_quick_share: float = 0.35    # ... some back out within two weeks ...
    storage_median_days: float = 450.0   # ... the rest for a lognormal time
    storage_sigma: float = 0.8           # (Epic storage_days quartiles 7 / 229 / 633 for VX520)
    retire_per_year: float = 0.03        # leaves without a job (calibrated; most leave by refusal)

    # habits of clients and technicians (results log 9e)
    quoted_cell_share: float = 0.90      # a refused job lists a coin cell that was never fitted
    swap_low_share: float = 0.97         # cell swapped at a repair when it reads <= swap_low_V,
    swap_low_V: float = 2.90             # falling to the model's normal share at swap_ok_V
    swap_ok_V: float = 3.0
    worn_V: float = 2.95                 # "low" for the client's decision
    uncured_per_year: float = 4.0        # ... it then tampers again at this rate (mean 3 months)

    # measurement and record-keeping (hidden effect e)
    meas_noise_V: float = 0.05           # Epic's kept cells spread 0.05 V around 3.05 V
    typo_share: float = 0.003            # voltage typed wrong (uniform 0-4 V)
    voltage_recorded_share: float = 0.90
    v_after_swap_share: float = 0.95     # Bat_V read on the NEW cell when the cell is replaced
    fresh_cell_V: float = 3.19           # (Epic: median 3.20 V after a swap)
    fresh_cell_sd_V: float = 0.08
    install_recorded_share: float = 0.50
    # share of jobs per year that reach the records: Epic's job counts fall sharply after
    # 2022 (VX520 5,755 in 2022 -> 402 in 2025); phase-out or a system change, to confirm
    record_coverage: dict = field(default_factory=lambda: {2023: 0.65, 2024: 0.2, 2025: 0.15,
                                                           2026: 0.15})

    # service year
    visits_per_week: int = 60
    response_days: float = 3.0           # merchant downtime per unplanned failure
    cost_visit: float = 1.0              # cost units; Epic to supply real values
    cost_failure: float = 3.0
    cost_cell: float = 0.1
    cost_downtime_day: float = 0.5

    def model(self, family: str) -> ModelTruth:
        return self.models[family]

    @property
    def week_dates(self) -> pd.DatetimeIndex:
        """Start date of every simulated week: history plus the service year."""
        hist = pd.date_range(self.fleet_start, self.obs_end, freq="7D")
        return pd.date_range(hist[0], periods=len(hist) + self.service_weeks, freq="7D")

    @property
    def n_history_weeks(self) -> int:
        return len(pd.date_range(self.fleet_start, self.obs_end, freq="7D"))


UNCERTAINTY = {
    # spread between units and strength of the hidden effects; Eb_J is the truth,
    # the prediction model assumes 27.3 kJ/mol, so "medium" and "high" are mis-specified
    # "medium" is the calibrated world (= WorldConfig() defaults)
    "low": dict(sigma_u=0.40, sigma_I0=0.10, cr2450_gp_share=0.0, night_unplug_share=0.0,
                bad_batch_share=0.0, Eb_J=27.3e3),
    "medium": dict(sigma_u=0.60, sigma_I0=0.20, cr2450_gp_share=0.2, night_unplug_share=0.15,
                   bad_batch_share=0.05, Eb_J=35e3),
    "high": dict(sigma_u=0.80, sigma_I0=0.30, cr2450_gp_share=0.4, night_unplug_share=0.30,
                 bad_batch_share=0.10, Eb_J=45e3),
}


def preset(uncertainty: str = "medium", geography: str = "island", seed: int = 0,
           **overrides) -> WorldConfig:
    """A world for one cell of the factorial design (PROJECT_PLAN.md 10)."""
    if uncertainty not in UNCERTAINTY:
        raise ValueError(f"uncertainty must be one of {list(UNCERTAINTY)}, not {uncertainty!r}")
    if geography not in GEOGRAPHIES:
        raise ValueError(f"geography must be one of {list(GEOGRAPHIES)}, not {geography!r}")
    return replace(WorldConfig(), seed=seed, geography=geography,
                   **(UNCERTAINTY[uncertainty] | overrides))


IDEAL_MODELS = {   # drains chosen so most cells wear out inside the 6.5-year record window
    "VX520": ModelTruth(share=0.80, cell="CR2450", first_install="2012-01-01", I0_uA=20.0,
                        field_drain_uA=10.0, random_tamper_per_year=0.12),
    "VX675": ModelTruth(share=0.10, cell="CR2032", first_install="2014-01-01", I0_uA=20.0,
                        field_drain_uA=6.0, random_tamper_per_year=0.07),
    "X990": ModelTruth(share=0.10, cell="CR2430", first_install="2020-04-01", I0_uA=20.0,
                       field_drain_uA=10.0, random_tamper_per_year=0.10),
}


def ideal(seed: int = 0, **overrides) -> WorldConfig:
    """A world with nothing hidden: merchants alike (sigma_u = 0.1), constant 25 °C, no storage,
    no self-discharge, lockout at the 2.0 V cut-off (Q_min = 0), no leaky cells, complete
    records. Used by the recovery test (piece 7): the fitted drain must equal the true u * I0."""
    base = dict(models=dict(IDEAL_MODELS), temperature="constant", sigma_u=0.1, sigma_I0=0.0,
                ksd0_per_year=0.0, Eb_J=27.3e3, v_after_swap_share=0.0,
                cr2450_gp_share=0.0, Vth_mean_V=2.0, Vth_sd_V=0.0, night_unplug_share=0.0,
                bad_batch_share=0.0, storage_share=0.0, retire_per_year=0.0, meas_noise_V=0.0,
                typo_share=0.0, record_coverage={}, swap_low_share=0.0)
    return replace(WorldConfig(), seed=seed, **(base | overrides))
