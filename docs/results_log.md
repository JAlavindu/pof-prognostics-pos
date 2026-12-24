# Results log

What we found, what patterns we saw, and what we concluded, in the order we found it.
It is the raw material for the thesis: each entry says **where the numbers come from**
(notebook or file), **which thesis section it feeds**, and **its caveats**.

- `docs/decisions.md` records *choices* (what we decided and why).
- This file records *findings* (what the data, physics and simulations showed).
- `PROJECT_PLAN.md` holds the equations; equation numbers here match it.

Rules: no merchant names, serials, TIDs or client bank names in this file. Numbers are
from `data/processed/jobs.parquet` (31,523 jobs, Dec 2019 – May 2026) unless stated.

**How to add an entry:** date · finding in one sentence · key numbers · source · thesis
section · caveats. Add it as soon as a result is in; tidy it later.

---

## Contents

1. [Status at a glance](#1-status-at-a-glance)
2. [The data](#2-the-data)
3. [Patterns in the repair records](#3-patterns-in-the-repair-records)
4. [Coin-cell lifetimes](#4-coin-cell-lifetimes)
5. [Fitting the physics to the data](#5-fitting-the-physics-to-the-data)
6. [Biases in the lifetime data](#6-biases-in-the-lifetime-data)
7. [The fake fleet](#7-the-fake-fleet-synthetic-world)
8. [Climate: temperature effect on coin cells](#8-climate-temperature-effect-on-coin-cells)
9. [Other mechanisms: humidity, solder, Li-ion, shocks](#9-other-mechanisms)
10. [Bench experiment](#10-bench-experiment)
11. [Open questions](#11-open-questions)
12. [Limitations to state in the thesis](#12-limitations-to-state-in-the-thesis)
13. [Thesis map](#13-thesis-map)

---

## 1. Status at a glance

| Stage | Status (25 Dec 2026) | Main result |
|---|---|---|
| Data pipeline | Done | 31,523 jobs, 21,178 terminals, district for 73 % of climate-usable jobs |
| Exploration | Done | Coin cell is the main "battery" failure; voltage plateau 3.05 V |
| Coin-cell physics + fit | Done (bench pending) | Field drain u·I_b ≈ 10 µA (VX520), 6.7 µA (VX675) |
| Fake fleet | Built; **needs recalibration** (§9d) | Recovers true drain within 10 %; matches Epic's KM curves, but not the yearly failure risk or the meaning of a low voltage |
| Climate / temperature | Done | No temperature effect detectable in the field data |
| Humidity, solder, Li-ion, shocks | Done (light versions) | District rankings stable across published parameter sets; **not visible in Epic's fault mix** (§9.6) |
| Bench experiment | January 2027 | Hardware received 19 Dec |
| Prediction model | Steps 1–3 of 6 done (snapshots, scoring rules, data-only baselines) | Cox and forest beat the reference slightly on Epic's data (§9d); Gate 2 on 18–24 Jan |
| Rules, planner, factorial | Not started | |

---

## 2. The data

**Source:** Epic's database backup (4 June 2026), exported with `sql/terminal_location_export.sql`,
cleaned by `src/pofp/data/clean.py`. Thesis: *Data* chapter.

| Item | Value |
|---|---|
| Repair jobs | 31,523 (Dec 2019 – May 2026) |
| Terminals | 21,178; mean 1.49 jobs per terminal |
| Model mix (jobs) | VX520 81.5 %, VX675 9.4 %, X990 8.1 %, VX680 0.4 %, other 0.6 % |
| Coin-cell voltage recorded | 89 % of jobs |
| Exact coin-cell age (previous replacement date known) | 20 % of jobs |
| Install date known | 48 % of jobs |
| District found (climate-usable jobs) | 73 %; Colombo 42 %, Gampaha 15 %, Kalutara 7 %, Galle 5 %, Kandy 4 %, Kurunegala 3 % |

**Coin-cell types** (`hw_parts`): VX520 / VX680 CR2450, VX675 CR2032, X990 CR2430.
`Bat_V` in `hw_repair` is the **coin-cell** voltage, not the main battery.

**Pattern: records thin out after 2022.** Jobs per year: 2020 8,003 · 2021 7,716 · 2022 7,128 ·
2023 5,007 · 2024 1,533 · 2025 1,116. VX520 falls from 6,043 (2022) to 455 (2025), while X990
rises from 33 (2020) to about 500–800 a year. Either VX520s are being phased out or later jobs
are missing from the system. **Asked Epic** (open). This matters for censoring (§6).

**Caveats:** location comes only from merchant address text → town → district (no district
field); ambiguous town names kept as a limitation (`docs/decisions.md` 2026-11-30). Two clients
have no merchant locations and are excluded from climate work.

---

## 3. Patterns in the repair records

Source: `notebooks/01_explore.ipynb`. Thesis: *Data* / *Exploratory analysis*.

### 3.1 Fault mix (share of jobs with a fault record)
Printer 27.2 % · tamper 26.5 % · keypad 19.1 % · housing damage 14.8 % · no fault found 14.8 % ·
comms 8.9 % · power 8.6 % · software 6.0 % · card reader 3.6 % · display 1.7 % · Li-ion battery 0.5 %.

- **Tamper is the second most common fault** and the one the coin cell causes.
- **Li-ion battery faults are rare (0.5 %)**, so the Li-ion model can stay light (§9.3).
- There is **no liquid-spill fault name** in Epic's list; physical damage appears as housing damage.

### 3.2 Coin-cell voltage
- **Plateau at 3.05 V**: the most common readings are 3.05 V (13.4 %), 3.01 (6.6 %), 3.00 (6.1 %),
  3.06 (5.2 %). A lithium coin cell sits on a flat plateau for most of its life, then drops
  steeply at the end (the "knee").
- **Tamper rate by voltage band** (all models):

  | Coin-cell V | Jobs | Cell replaced | Tamper |
  |---|---|---|---|
  | ≤ 3.0 | 7,672 | 65 % | 35 % |
  | 3.0–3.1 | 12,768 | 22 % | 19 % |
  | 3.1–3.2 | 4,335 | 42 % | 21 % |
  | > 3.2 | 3,373 | 78 % | 41 % |

- VX520 tamper rate rises from 19 % (3.0–3.1 V) to 44–53 % (below 2.8 V); VX675 from 25 % to 60–75 %.
- **Pattern: high readings (> 3.2 V) also have a high tamper rate (41 %) and 78 % replacement.**
  These look like readings taken on the **new** cell after the swap (fresh cells read 3.2–3.3 V).
  So `Bat_V` is sometimes measured after replacement. **Asked Epic** how it is measured (open).
  The fake fleet reproduces Epic's records only if about 60 % of replacements are read on the new cell.

### 3.3 Storage time (days between release and next install)
Median 190 days (quartiles 6 / 594), 6,959 jobs. VX520 median 232 d, VX675 146 d, X990 20 d.
A stored terminal has no mains power, so its coin cell drains the whole time (u = 1).
**Long storage is a hidden drain on VX520 cells.**

### 3.4 Earlier first-log findings (2,113 jobs, Nov 2026; PROJECT_PLAN.md §3.1)
Tamper in 56 % of jobs at ≤ 3.0 V against 11 % above 3.0 V (odds ratio ≈ 10). Older VX520 serial
blocks had 20–28 % of cells ≤ 3.0 V against 6–8 % in newer blocks. This is why coin-cell depletion
replaced Li-ion fade as the primary mechanism (`decisions.md` 2026-11-02).

---

## 4. Coin-cell lifetimes

Source: `notebooks/01_explore.ipynb`, `src/pofp/prognostics/lifetimes.py`. Thesis: *Results: coin-cell life*.

**Concept:** a cell's life runs from its fitting date to its failure. Cells that had not
failed at their last job are **censored** (we know they lived at least that long).
Kaplan–Meier uses them properly; taking the median of failures only does not.

**Failure definitions** (`decisions.md` 2026-12-02):
- A = cell replaced
- B = coin V ≤ 3.0
- **C (main)** = tamper AND (V ≤ 3.0 or replaced), or X990 tamper code 2000000

**Kaplan–Meier median life (years, 95 % CI):**

| Model | Cells | Failures (C) | Def. A | Def. B | **Def. C** |
|---|---|---|---|---|---|
| VX520 (CR2450) | 3,702 | 1,076 | 2.23 (2.12–2.34) | 3.03 (2.84–3.20) | **3.83 (3.55–4.13)** |
| VX675 (CR2032) | 998 | 356 | 2.04 (1.88–2.12) | 3.45 (3.11–3.69) | **3.10 (2.88–3.44)** |
| X990 (CR2430) | 169 | 64 | 1.47 (0.89–2.59) | not reached | **2.21 (1.13–∞)** |

- **A is too pessimistic:** it counts about 900 preventive swaps as failures.
- **B misses X990 failures:** X990 Bat_V is rarely low even when the terminal locks.
- The preliminary X990 median of 0.9 y (125 cases, no censoring) was wrong; the full data give 2.2 y.

**Pattern: X990 has early failures.** About 27–30 % of X990 cells fail in the first half year to
year, far more than wear-out would give. In the fake fleet this is reproduced by 40 % of X990
cells being leaky (15× drain). Possible causes: a bad cell batch, or a board current that the
bench will measure. **Open.**

---

## 5. Fitting the physics to the data

Source: `notebooks/02_coincell_fit.ipynb`, `src/pofp/physics/coincell.py`,
`src/pofp/prognostics/competing.py`. Thesis: *Methods: coin-cell physics*, *Results*.

### 5.1 Which lifetime model fits
Plain lognormal fits badly (σ ≈ 1.9) and Weibull has shape k ≈ 1 for VX520, which means a
mix of random failures and wear-out. **Background (constant) hazard + lognormal wear-out**
(eq 13 structure) beats both by ≥ 19 AIC for VX520 and VX675 under definitions A, B and C.

| Model | AIC | Background λ /yr | Wear-out median (y) | σ | **Drain u·I_b (µA), 95 % CI** |
|---|---|---|---|---|---|
| VX520 | 5,912.7 | 0.159 | 7.12 | 0.46 | **9.9 (8.2–12.0)** |
| VX675 | 1,744.7 | 0.082 | 3.82 | 0.57 | **6.7 (6.1–7.4)** |
| X990 | 242.1 | 0.000 | 2.08 | 2.10 | 17.6 (5.8–53.7), not identifiable |

Drain from life: t_f ≈ (Q0 − Q_min) / (u·I_b) (eq 5) with Q0 = 620 mAh (CR2450) or 225 mAh (CR2032).

**Interpretation:**
- About **16 % of VX520 cells per year fail at random** (shocks, handling, other tamper causes); the rest wear out.
- The field data identify only the **product u·I_b**: unplugged share × backup current.
  The bench measures I_b, which splits them (§10).
- X990: 64 failures, and background and wear-out can't be separated (early failures, §4).

### 5.2 Voltage check (eq 4 / eq 18)
Predicted Bat_V against cell age (from the fitted lifetimes and the datasheet discharge
curve) matches the observed plateau after a light-load offset of about **+0.1 V**. The plateau
sits near 3.05 V and the steep knee leaves little early warning: **voltage tells you a cell is
dead, not that it is about to die.** Readings read on new cells after a swap blur the
failure-time voltages (§3.2).

### 5.3 Sensitivity to the low-voltage threshold
V_LOW = 2.8 V instead of 3.0 V gives VX520 drain 10.0 µA (8.3–12.0) and VX675 6.6 µA
(6.0–7.3). **The drain estimates are robust to the threshold.**

---

## 6. Biases in the lifetime data

Source: fake-fleet tests (`tests/test_sim_recovery.py`), `notebooks/03_fake_fleet.ipynb`.
Thesis: *Methods* / *Limitations*. These are important: they explain why the field estimates are
**upper bounds** on drain.

1. **"Needs a later job" selection.** A cell enters the lifetime data only if its terminal comes
   back for a later job. Only 2,961 of 12,778 recorded replacements (23 %) have one. Long-lived
   cells drop out, so the fit leans towards failure. In the fake fleet this **doubles λ and raises
   the drain by 25–55 %**. The fix (`window_end`: censor cells with no later job at the end of the
   records) works in the fake world but **can't be used on real data yet**, because records thin
   after 2022 (§2); it would invent survival (gives 0.8 µA).
2. **Frailty (merchant) selection.** Cells fitted after a depletion belong to merchants who
   unplug a lot (high u). The sampled cells drain 10–30 % faster than the fleet even with
   `window_end`. A per-cell fit can't undo this; the prediction model needs **terminal-level
   terms** (covariates or a frailty).

**Conclusion:** VX520 ≈ 10 µA and VX675 ≈ 6.7 µA are **upper-biased**. The calibrated fake fleet
needs true field drains of only 6.0 / 3.6 / 4.5 µA (VX520 / VX675 / X990) to reproduce Epic's records.

---

## 7. The fake fleet (synthetic world)

Source: `src/pofp/sim/`, `notebooks/03_fake_fleet.ipynb`. Thesis: *Methods: evaluation design*.

**Why:** real data can never show whether a prediction was right, because nobody knows a
terminal's true drain. The fake world sets the truth, hides it, and writes records in Epic's
format, so the same code runs on both.

- **Recovery test (honesty check):** in an ideal world (nothing hidden, 20,000 terminals) the
  whole chain sim → records → `cell_lifetimes` → fit recovers the **true drain within 10 %** and
  the random-tamper rate within 25 %.
- **Calibration by indirect inference** (same estimator on real and fake records):
  - VX520 Kaplan–Meier survival within **0.04** of Epic's at 0.5–5 years.
  - VX675 and X990 are within seed noise (±0.15), except X990 at 5 y.
  - Job shares (tamper, cell replaced, Bat_V median and knee) are within a few points.
- **Calibrated truth:** field drain 6.0 / 3.6 / 4.5 µA; random tamper 0.10 / 0.05 / 0.01 per yr;
  40 % leaky X990 cells; merchant spread σ_u = 0.6; storage at u = 1; I0 = 10 µA placeholder.
- **Known mismatches** (kept as limitations): jobs per terminal 1.8 fake vs 1.46 real;
  X990 storage and exact-age share.
- **Found 25 Dec, to be fixed:** yearly coin-failure risk too high, and a low Bat_V predicts failure far
  more strongly than in Epic's records (§9d).
- **Pattern:** fitted lognormal σ and drain depend on the thin tail beyond 5 y, so the
  calibration targets are the **curves**, not the fitted parameters.

---

## 8. Climate: temperature effect on coin cells

Source: `notebooks/04_climate.ipynb`, `src/pofp/climate/temperature.py` (ERA5 2017–2026,
nearest land grid point per district centre, local time +5:30). Thesis: *Results: climate*, RQ1, H5.

**Question:** does heat shorten coin-cell life (I_b rises with T, eq 3)?

| Test | Result |
|---|---|
| Cells used | 3,060 (definition C, located, climate-usable) |
| Life-mean temperature | IQR only **26.8–27.6 °C**; 207 cool (< 25 °C) VX520 cells |
| Cox PH (strata by model) | HR **1.036 per °C** (95 % CI 0.987–1.088), p = 0.16 |
| Lognormal AFT (VX520) | E_b ≈ **−4 kJ/mol** (95 % CI −57 to +49) |

**Conclusion: no temperature effect can be detected in the field data.** This does *not* mean
there is none: the point estimate (+3.6 %/°C) matches Arrhenius at about 27 kJ/mol, but the
confidence interval includes zero. Most terminals sit in a narrow temperature band, and the
unplugged share u varies far more than temperature between merchants.

**Consequences:**
- **E_b must come from the bench** (Exp. 1).
- For the out-of-distribution test split, the **oldest serial cohorts** are more useful than the
  hottest districts (the temperature range is too narrow to extrapolate across).

**Caveats:** ERA5 is outdoor air temperature at a 25 km grid point; Colombo and Gampaha share one
point; grid points in the hills are cooler than the towns (Kandy 22.8 °C, Ratnapura 23.6 °C).

---

## 9. Other mechanisms

Thesis: *Methods: competing mechanisms (§5.3)*, *Results: district rankings*. Each module has a
test that reproduces a published number.

### 9.1 Humidity corrosion (Peck, eqs 10–11) · `physics/humidity.py`
- **Test:** reproduces Peck's (1986) published acceleration factors (4,900; 1,877; 16; 30; 40; 77)
  within 2.5 %. The 140 °C/100 % case misses by 7 % and is left out.
- **District ranking** (damage rate relative to Colombo): lowest **Nuwara Eliya 0.57**, highest
  **Kalutara 1.05**. Spearman between the Peck and JEP122 parameter sets **0.999**.
- **Pattern:** relative humidity is above 60 % (the assumed critical value) on **89–100 % of days**
  in every district. In Sri Lanka humidity is almost always "on", so temperature decides the ranking.
- Caveats: RH_crit = 60 % and the contamination factor g_cl are assumed; ERA5 RH is outdoor.

### 9.2 Solder thermal fatigue (Norris–Landzberg, eqs 7–9) · `physics/solder.py`
- **Test:** reproduces Norris & Landzberg's (1969) own validation:
  - 0–150 °C / 2 cph against 25–85 °C / 3 cph: model **13.1×** (paper predicted 13×; with fitted n = 1.9, 12.0× against **12.35× observed**).
  - N(110 °C)/N(150 °C): 1.42 (paper predicted 1.45).
- **Parameter sets** (Lall et al. 2012, Table 9): Norris–Landzberg (n 1.9, m 1/3, 1414 K),
  Pan 2005 (2.65, 0.136, 2185 K), Lall 2012 (2.3, 0.3, 4562 K).
- **District ranking** (one cycle per day = ERA5 daily max − min; Miner's rule; relative to Colombo):

  | Lowest | | Highest | |
  |---|---|---|---|
  | Mannar | 0.32 | Monaragala | 1.67 |
  | Kilinochchi | 0.38 | Polonnaruwa | 1.56 |
  | Mullaitivu | 0.42 | Vavuniya | 1.35 |
  | Trincomalee | 0.51 | Badulla | 1.29 |

  (Norris–Landzberg set; Pan gives the widest spread, 0.20–1.92, because its exponent is largest.)
- **Spearman between the three sets: 0.97–0.99.** The sets disagree on lives but **agree on the
  ranking**: the result §5.3 asks for.
- **Pattern: solder damage follows the daily swing, not the heat.** The coast has small swings
  (3.6–4.1 K, sea-moderated); the inland dry zone has the largest (8.3–8.7 K). Nuwara Eliya is the
  coolest district but scores 0.92 because its swing is large (6.7 K).
- Caveats: outdoor swing (indoor is smaller, power-on self-heating adds cycles); coastal grid
  cells are partly sea; N_ref arbitrary, so **relative rankings only**.

### 9.3 Li-ion calendar fade (eq 6) · `physics/liion.py`
- Keil et al. (2016): fade grows as **√time**; a step in fade above ~60 % SOC (graphite half
  lithiated). The only rates in the text (LFP, after 9 months): 0.2 %-points/month at 25 °C and
  0.5 at 50 °C → **A = 4.16 %/yr^0.5, E_a = 29.4 kJ/mol**. The cycle term is off until Wang et al.
  (2011) is checked.
- **District ranking:** small spread, **0.76 (Nuwara Eliya) to 1.03** of Colombo; hill country
  ages slowest; almost everywhere else is within ±5 %.
- Calendar life to 80 % capacity at 28 °C: about 18 years with LFP numbers. Real terminal
  batteries are probably another chemistry and are cycled, so they die sooner. But Li-ion faults
  are only 0.5 % of jobs, so the light model is justified.

### 9.4 External shocks (eq 12) · `physics/shocks.py`
- Constant hazard (no memory): **visiting early can't prevent a shock.**
- Epic's data give physical damage (`housing_damage`, 14.8 % of jobs) and power faults
  (`power`, 8.6 %, surges mixed with adapter faults). No spill category.
- With the calibrated 0.40 non-coin faults per terminal-year: physical ≈ 0.059 /yr, power ≈ 0.034 /yr.
- Test: exact Poisson (Garwood) limits, e.g. 0 events → 95 % upper limit 3.689.

### 9.5 The main pattern across mechanisms
**Each mechanism is worst in a different place:**

| Mechanism | Worst where | Driven by |
|---|---|---|
| Humidity | Wet south-west coast (Kalutara, Galle) | RH + temperature |
| Solder | Inland dry zone (Monaragala, Polonnaruwa) | Daily swing |
| Li-ion | Everywhere except the hills | Mean temperature |
| Coin cell | Merchants who unplug a lot | u × I_b |

So no single label like "hot district" sorts terminals by risk. The **competing-risks model
(eq 13) has to add the hazards per terminal**, which is the case for the hybrid model.

**Important:** the rankings in §9.1–9.4 are **physics predictions from climate data, not
patterns seen in Epic's failures.** §9.6 checks them against the records.

### 9.6 Field check: do climate rankings show up in Epic's fault mix? (23 Dec 2026)
Method: per district, the share of jobs with each fault flag (climate-usable jobs with a fault
record, 17,079 jobs), against mean T, RH, daily swing and the humidity / solder / Li-ion rankings;
Spearman correlation per model (VX520: 13 districts with ≥ 150 jobs; X990: 16 with ≥ 40;
VX675: only 4, too few).

- **VX520: no fault type correlates with any climate measure** (all p > 0.05, 13,098 jobs).
  Keypad share stays 15–20 % and housing damage 10–19 % in every district, wet or dry, coast or hills.
- **X990: three "significant" correlations, all explained by tiny counts.** Housing damage and
  display vs the humidity ranking (ρ ≈ 0.5, p = 0.04), and Li-ion battery faults vs daily swing
  (ρ = −0.75). But X990 has only 34 Li-ion battery faults in total (14 in Colombo; most districts
  have 0), and about 100 correlations were tested, so about 5 would reach p < 0.05 by chance.
- **Conclusion: no climate pattern is detectable in Epic's fault mix.** The same holds for
  temperature and coin-cell life (§8). The patterns that *are* strong in the data are about
  **use and handling**: low coin-cell voltage → tamper (§3.2), long storage (§3.3), the model
  differences and X990 early failures (§4), and physical damage (14.8 % of jobs, §9.4).
- **Why the data can't show it** (each is a limitation and an argument for physics priors):
  1. Little climate contrast where the terminals are: 64 % of located jobs are in Colombo,
     Gampaha and Kalutara; Colombo and Gampaha share one ERA5 point.
  2. Only **shares of jobs** are visible, not failure **rates**: there is no fleet count per district,
     and the shares are compositional (if one fault rises, the others' shares fall).
  3. Fault names don't map to mechanisms: there is no "corrosion" or "cracked joint" fault;
     these would appear as keypad, display, power or comms faults mixed with other causes.
  4. Merchant behaviour (unplugging, handling, paper use) varies far more than climate.
  5. The rarer mechanisms have small counts.
- **What it means for the thesis:** climate mechanisms enter the hybrid model as **physics
  priors with uncertainty**, because the data can't estimate them. The fake fleet can switch them
  on and off, so the factorial can test whether getting them right changes the planning result.
  This is the argument for physics-informed rather than data-only prediction (RQ1).
- **Data quirk:** 60 VX520 jobs carry the `li_battery` flag ("Battery Connector Damaged"),
  although the VX520 is a countertop model with no main Li-ion battery. This is probably the
  **coin-cell** connector. Check with Epic and consider remapping.

---

## 9b. Prediction snapshots (prognostics step 1, 23 Dec 2026)

Source: `src/pofp/prognostics/snapshots.py`, `notebooks/05_prognostics.ipynb`. Thesis: *Methods: prediction task*.

**Task definition:** at a cut-off date t0, for every terminal repaired before t0 and out of the
workshop: features from jobs before t0 only; label = first job in the next 365 days
(coin failure / other job / none). Leakage test: scrambling every job after t0 leaves the
features unchanged.

**Epic's data, cut-offs 2021-01-01, 2021-07-01 and 2022-01-01, records trusted to 2023-01-01:**
22,669 snapshot rows, 9,608 terminals (VX520, VX675, X990).

| Model | Next job is a coin failure (within a year) | Next job is something else | No job |
|---|---|---|---|
| VX520 | 4.3–4.8 % | 15–18 % | 78–81 % |
| VX675 | 4.0–6.8 % | 7–19 % | 74–89 % |
| X990 | 0–5 % (23–96 rows only) | 0–16 % | 79–100 % |

- **Pattern: coin failure is a rare event**, about 1 terminal in 20 per year. A model that says
  "nobody fails" is 95 % accurate, so **accuracy is useless here**. Use ranking (C-index) and
  calibration instead (step 2).
- **Features are often missing:** district 43 %, cell age 50 %, install age 63 %, storage 85 %,
  earlier failed-cell age 95 %. Missing is informative (for example, no known cell age means no
  replacement on record), so the models must handle missing values, not drop the rows.
- Too few X990 rows before 2022 to evaluate X990 on its own with real data.

---

## 9c. Scoring rules and the numbers to beat (prognostics step 2)

Source: `src/pofp/prognostics/metrics.py`, `notebooks/05_prognostics.ipynb`.
Thesis: *Methods: evaluation of predictions*.

**Four scores, fixed before any model was built:** C-index (order), ECE (honesty of the
probabilities), NLL (both), coverage of 90 % ranges for failure counts. Other jobs censor the
coin cell, which assumes the faults are independent of each other (eq 13).

**Why one score is not enough** (4,500 made-up terminals, true risks known, 256 failures):

| Model | C-index | NLL | ECE | ECE p | Coverage |
|---|---|---|---|---|---|
| The truth | 0.725 | **0.334** | 0.007 | 0.73 | 0.96 |
| Same risk for all | 0.500 | 0.354 | 0.004 | 0.36 | 1.00 |
| All risks doubled | 0.725 | 0.353 | 0.058 | 0.003 | 0.32 |
| Overconfident | 0.725 | 0.389 | 0.062 | 0.003 | 0.64 |

- The C-index can't see wrong probabilities; ECE can't see a model that tells no terminals apart.
  Only NLL puts the truth first, so H1 is tested with NLL.
- Even the true model reaches only 0.725 on the C-index here, because failures are partly luck.
- **A perfect model has ECE above 0** when failures are rare. The ECE is therefore compared with
  the ECE a perfect model would get by chance (`ece_test`). In 400 simulated runs of 4,500 rows a
  perfect model was wrongly flagged 4 % of the time, and its 90 % ranges covered 94 % (counts are
  whole numbers, so slightly above 90 %).

**Reference on Epic's data** (every terminal gets the training average, 5.0 % risk in a year):

| Cut-off | Test rows | Coin failures | NLL to beat |
|---|---|---|---|
| 2021-01-01 | 1,170 | 59 | 0.317 |
| 2021-07-01 | 1,563 | 73 | 0.296 |
| 2022-01-01 | 1,808 | 71 | 0.261 |

- **Knowing only the terminal model does not help:** C-index 0.43–0.45, NLL difference +0.002
  (95 % CI −0.001 to +0.007). The signal has to come from each terminal's own history.
- **Dates are scored separately:** the one-year windows overlap, and 39 % of the terminals with a
  coin failure have one under more than one cut-off date.
- Caveat: about 70 failures per date is few, so scores on Epic's data are noisy.

**Gate 2 pass rules: PROPOSED, to be confirmed with Prof. Pitigala.** (Written before any model was
built; not yet confirmed when the baselines of §9d were scored. Open: must a model pass at every
cut-off date, or on average?)
Decided on the fake fleet (≥ 4,500 test rows), reported on Epic's data:
1. NLL beats the reference, with the whole 95 % interval below 0.
2. ECE test p ≥ 0.05, or ECE ≤ 0.01.
3. Coverage ≥ 80 %.

---

## 9d. Data-only baselines (prognostics step 3, 25 Dec 2026)

Source: `src/pofp/prognostics/baselines.py`, `notebooks/05_prognostics.ipynb`.
Thesis: *Results: prediction models* (the opponents in H1).

**Models:** Cox proportional hazards (ridge penalty 0.01) and a random survival forest (300 trees,
at least 100 rows per leaf). Both get the same 18 snapshot features and no physics. Missing values
are filled with the training median plus a "missing" flag. Settings were checked by 5-fold
cross-validation on training terminals only; the test rows were not used to choose them.
The integrated Brier score (IBS) was added to the scorecard (PROJECT_PLAN.md §10).

**NLL difference (95 % CI; below 0 = the first model is better):**

| Comparison | Epic (4,541 test rows, 203 failures) | Fake fleet (4,836 test rows, 349 failures) |
|---|---|---|
| Cox − reference | −0.0039 (−0.0075 to −0.0002) | −0.0069 (−0.0118 to −0.0019) |
| Forest − reference | −0.0048 (−0.0086 to −0.0010) | −0.0166 (−0.0227 to −0.0106) |
| Forest − Cox | −0.0010 (−0.0036 to +0.0015) | −0.0097 (−0.0145 to −0.0054) |

**Scores per cut-off date (2021-01-01 / 2021-07-01 / 2022-01-01):**

| Data, model | C-index | NLL | ECE p | Coverage |
|---|---|---|---|---|
| Epic, Cox | 0.60 / 0.63 / 0.63 | 0.314 / 0.291 / 0.257 | 0.25 / 0.55 / 0.41 | 1.00 / 1.00 / 1.00 |
| Epic, forest | 0.61 / 0.63 / 0.66 | 0.312 / 0.291 / 0.256 | 0.45 / 0.88 / 0.97 | 0.83 / 1.00 / 1.00 |
| Fake, Cox | 0.59 / 0.63 / 0.63 | 0.468 / 0.408 / 0.408 | 0.56 / 0.26 / 0.20 | 0.83 / 1.00 / 0.90 |
| Fake, forest | 0.59 / 0.65 / 0.68 | 0.458 / 0.400 / 0.396 | **0.02** / 0.43 / **0.007** | 1.00 / 0.75 / 0.70 |

- **The records hold a real but weak signal.** Both models beat the reference on Epic's data; the
  10 % of terminals the forest ranks riskiest hold 18 % of the failures (random: 10 %).
- **Cox and forest can't be separated on Epic's data.** On the fake fleet the forest is clearly
  better, also in three further worlds with other seeds. It is the main opponent for the hybrid.
- **The forest is miscalibrated on the fake fleet** at two of three dates, so it fails proposed
  Gate 2 rules 2 and 3 there. Recalibration (step 5) must be given to every model alike.
- No single feature dominates on Epic's data (shuffling any one costs at most 0.0012 NLL). Time
  known, last voltage and last replacement matter most.
- **Cell age barely matters on Epic's data** (hazard ratio 0.95 per sd; one-year VX520 risk
  5.0–5.5 % at every known age up to 3 years).

**Mismatch: a low voltage reading does not predict failure in Epic's records.** VX520 whose cell was
NOT replaced at the last job (training rows; a terminal can count under several dates):

| Last Bat_V | Epic: rows, failures, one-year risk | Fake fleet: rows, failures, one-year risk |
|---|---|---|
| 2.00–2.95 V | 275, 14, **5.8 %** | 763, 267, **38.3 %** |
| 2.95–3.05 V | 4,903, 271, 6.1 % | 4,431, 251, 6.5 % |
| 3.05–3.15 V | 3,257, 170, 5.8 % | 2,729, 138, 5.8 % |

- These terminals still come back for other jobs at the normal rate, so silent retirement doesn't
  explain it. Possible reasons, none confirmed: swaps that were not recorded; Bat_V is not a clean
  reading of the old cell; the lockout physics (V_th, knee) is too strict.
- **The fake fleet also fails too often:** one-year coin-failure risk in the training rows 8.9 %
  against 5.0 % (VX520 7.8 vs 5.1 %, VX675 11.2 vs 4.3 %, X990 20.8 vs 3.1 %, the last from only 139
  Epic rows). Its calibration (§7) matched lifetime curves and job shares, not this yearly risk.
- **Consequence:** as it stands, the fake fleet would flatter any model that uses voltage, including
  the physics hybrid. Settle this before step 4 and before any H1 or Gate 2 decision.

---

## 10. Bench experiment

Plan: `docs/Coin_Cell_Experiment_Plan.pdf`. Thesis: *Experimental* chapter.

- 19 Dec 2026: received one each of X990, VX520 and VX675, a power adapter and about 13 used
  coin cells on leads from Epic. Experiments wait for the lab (January).
- **What the bench decides:**
  - I0 (Exp. 1 at room temperature) splits the field drain: u = drain / I0. An I0 below
    the field drain would mean another drain source (the armed-unit current, a smaller capacity,
    or faster self-discharge), which would itself be a finding.
  - E_b (Exp. 1 at 25–50 °C): the field data can't give it (§8).
  - V_th (Exp. 2) and the current on mains (Exp. 3, expected ≈ 0).
  - Used-cell open-circuit vs loaded voltage (Exp. 4): tests whether Epic's readings are
    open-circuit. A near-empty lithium cell still reads ~3 V with no load, which may explain the
    high Bat_V at failures (§3.2).
- Results: *(to add)*

---

## 11. Open questions

**For Epic:**
- Are 2023+ records complete, or are VX520s being phased out? (§2, §6)
- How is Bat_V measured: before or after the swap, with or without load, which meter? (§3.2)
- Are coin-cell swaps ever done without being recorded, for example when a low voltage is read? (§9d)
- Causes of the X990 early failures (§4); coin-cell brand fitted (620 vs 540 mAh CR2450).
- Fleet size per model; costs, technician bases, visits per day (planner).

**For Prof. Pitigala:** lab equipment for January (oven 25–55 °C, power supply, µA meter); the three geographies and uncertainty levels of the factorial.

**To verify before submission:** Wang et al. (2011) cycle-ageing constants; other items in PROJECT_PLAN.md §13.

---

## 12. Limitations to state in the thesis

1. Field data identify only u·I_b; the split depends on the bench I0.
2. Lifetime selection biases (§6): drains are upper bounds; frailty needs terminal-level terms.
3. Records thin after 2022; cause unknown.
4. Bat_V sometimes read on the new cell; measurement method unknown.
5. Location from address text: about 27 % of climate-usable jobs have no district; ambiguous town names.
6. ERA5 is outdoor, 25 km resolution; Colombo and Gampaha share a grid point; coastal cells are partly sea.
7. Temperature range across the fleet is narrow (IQR < 1 °C), so field data can't estimate E_b.
8. Humidity: RH_crit and g_cl assumed. Solder: field cycle assumed one per day from the outdoor swing; relative rankings only. Li-ion: LFP numbers, cycle term off.
9. No spill category in Epic's fault list; the power flag mixes surges and adapter faults.
10. Fake fleet: one consistent explanation of Epic's records, not a unique one; known mismatches (§7, §9d).
11. Climate mechanisms can't be validated on field data: little climate contrast, job shares instead of rates, fault names that don't map to mechanisms (§9.6). They rest on published laboratory data.

---

## 13. Thesis map

| Thesis chapter | Sections of this log |
|---|---|
| Introduction / motivation | §3.1 (tamper is the second most common fault), §3.4 |
| Data | §2, §3 |
| Physics of failure (methods) | §5, §9 (equations in PROJECT_PLAN.md §5) |
| Experimental (bench) | §10 |
| Results: coin-cell life | §4, §5, §6 |
| Results: climate and mechanisms | §8, §9 |
| Evaluation design (fake fleet) | §7 |
| Evaluation of predictions | §9b, §9c |
| Results: data-only baselines | §9d |
| Hybrid model, rules, planner, factorial | *(to come: Jan–Apr 2027)* |
| Limitations | §12 |
