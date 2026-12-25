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
| Fake fleet | Done, recalibrated 25 Dec (§9f), repeat offenders added (§9h) | Recovers the true drain (average of 3 worlds within 10 %); matches Epic's yearly risks, refused repairs, swap habits, repeat tampers and VX520 lifetime curve |
| Climate / temperature | Done | No temperature effect detectable in the field data |
| Humidity, solder, Li-ion, shocks | Done (light versions) | District rankings stable across published parameter sets; **not visible in Epic's fault mix** (§9.6) |
| Bench experiment | January 2027 | Hardware received 19 Dec |
| Prediction model | Steps 1–4 of 6 done (snapshots, scoring rules, data-only baselines, physics model) | Physics wins on the fake fleet; on Epic it is about level with a constant rate, and Cox and forest are better (§9g); Gate 2 on 18–24 Jan |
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
- **Superseded 25 Dec 2026:** the calibrated values above were replaced after clients' refusals and
  voltage-based swaps were added (§9f).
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

**Corrected 25 Dec 2026:** terminals that were not repaired are now left out (§9e).

**Task definition:** at a cut-off date t0, for every terminal repaired before t0 and out of the
workshop: features from jobs before t0 only; label = first job in the next 365 days
(coin failure / other job / none). Leakage test: scrambling every job after t0 leaves the
features unchanged.

**Epic's data, cut-offs 2021-01-01, 2021-07-01 and 2022-01-01, records trusted to 2023-01-01:**
17,661 snapshot rows, 7,636 terminals (VX520, VX675, X990).

| Model | Next job is a coin failure (within a year) | Next job is something else | No job |
|---|---|---|---|
| VX520 | 5.2–5.7 % | 19–20 % | 74–76 % |
| VX675 | 6.1–7.7 % | 11–27 % | 66–83 % |
| X990 | 0–7 % (17–71 rows only) | 0–20 % | 73–100 % |

- **Pattern: coin failure is a rare event**, about 1 terminal in 17 per year. A model that says
  "nobody fails" is about 94 % accurate, so **accuracy is useless here**. Use ranking (C-index) and
  calibration instead (step 2).
- **Features are often missing:** district 33 %, cell age 61 %, install age 55 %, storage 82 %,
  earlier failed-cell age 96 %. Missing is informative (for example, no known cell age means no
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

**Reference on Epic's data** (every terminal gets the training average, 6.0 % risk in a year;
corrected 25 Dec 2026, §9e):

| Cut-off | Test rows | Coin failures | NLL to beat |
|---|---|---|---|
| 2021-01-01 | 894 | 55 | 0.379 |
| 2021-07-01 | 1,207 | 75 | 0.375 |
| 2022-01-01 | 1,411 | 82 | 0.361 |

- **Knowing only the terminal model does not help:** C-index 0.48–0.51, NLL difference +0.002
  (95 % CI −0.001 to +0.008). The signal has to come from each terminal's own history.
- **Dates are scored separately:** the one-year windows overlap, and 38 % of the terminals with a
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

**Corrected 25 Dec 2026** after the repair-status fix (§9e, which also keeps the first numbers).

**NLL difference (95 % CI; below 0 = the first model is better):**

| Comparison | Epic, test (3,512 rows, 212 failures) | Epic, training rows, 5-fold held out (14,149 rows, 764 failures) | OLD fake fleet, test (4,836 rows, 349 failures) |
|---|---|---|---|
| Cox − reference | −0.0032 (−0.0083 to +0.0017) | −0.0033 (−0.0059 to −0.0009) | −0.0069 (−0.0118 to −0.0019) |
| Forest − reference | −0.0013 (−0.0061 to +0.0035) | −0.0034 (−0.0057 to −0.0011) | −0.0166 (−0.0227 to −0.0106) |
| Forest − Cox | +0.0019 (−0.0013 to +0.0051) | 0.0000 (−0.0019 to +0.0019) | −0.0097 (−0.0145 to −0.0054) |

**Scores per cut-off date (2021-01-01 / 2021-07-01 / 2022-01-01):**

| Data, model | C-index | NLL | ECE p | Coverage |
|---|---|---|---|---|
| Epic, reference | 0.50 / 0.50 / 0.50 | 0.379 / 0.375 / 0.361 | 0.34 / 0.20 / 0.57 | 0.75 / 0.83 / 0.86 |
| Epic, Cox | 0.60 / 0.59 / 0.63 | 0.375 / 0.373 / 0.358 | 0.17 / 0.17 / 0.24 | 1.00 / 1.00 / 0.86 |
| Epic, forest | 0.63 / 0.58 / 0.60 | 0.377 / 0.375 / 0.360 | 0.60 / 0.82 / 0.05 | 1.00 / 1.00 / 1.00 |
| Fake, Cox | 0.59 / 0.63 / 0.63 | 0.468 / 0.408 / 0.408 | 0.56 / 0.26 / 0.20 | 0.83 / 1.00 / 0.90 |
| Fake, forest | 0.59 / 0.65 / 0.68 | 0.458 / 0.400 / 0.396 | **0.02** / 0.43 / **0.007** | 1.00 / 0.75 / 0.70 |

- **The records hold a real but weak signal.** Held out on the larger training set both models beat
  the reference; on the test set alone (212 failures) the intervals include 0.
- **Cox and forest can't be separated on Epic's data.** On the old fake fleet the forest was
  better, but that fleet exaggerated the voltage signal; see §9f for the recalibrated one.
- **The forest is miscalibrated on the fake fleet** at two of three dates and would fail proposed
  Gate 2 rules 2 and 3 there. Recalibration (step 5) must be given to every model alike.
- No feature dominates: shuffling the most useful one (number of earlier tampers) costs 0.0019 NLL.
- **Cell age barely matters** (Cox hazard ratio 0.95 per sd).

---

## 9e. Refused repairs: a hidden exit from the fleet (25 Dec 2026)

Source: `hardwarelive.hw_repair` and `hw_status`, `src/pofp/data/repair_status.py`,
`scripts/add_repair_status.py`, `notebooks/05_prognostics.ipynb`. Thesis: *Data*, *Limitations*.

**How it was found:** the fake fleet disagreed with Epic's records on yearly failure risk and on the
meaning of a low voltage. The cause was largely in how we read Epic's data, not in the fake fleet.

**Finding: 27 % of all jobs ended as "Quotation Not Approved"** (client refused the repair price).
The export did not carry this column. VX520 jobs before 2023:

| Final status | Jobs | Terminal seen again | Cell listed as replaced | Bat_V ≤ 2.95 V |
|---|---|---|---|---|
| Done | 12,130 | 52 % | 25 % | 2 % |
| Quotation not approved | 5,604 | **4 %** | 92 % | **45 %** |
| Waiting for parts | 152 | 1 % | 74 % | 30 % |
| Dismantled | 160 | 1 % | 63 % | 52 % |

- **These terminals leave the fleet**, so they must not count as survivors. They were about a fifth
  of the snapshot rows, with only 1.4 % coin failures in a year.
- **The exit is informative:** terminals with worn cells leave more often. Clients prune old hardware.
- **Reading of the evidence (to be confirmed by Epic):** parts on refused jobs were quoted, not
  fitted; Bat_V is the OLD cell on refused jobs and the final state on finished jobs. This would
  explain the mix of low and fresh readings in §3.2.
- Dead cells are often recorded as a **power** fault: 67–84 % of VX520 jobs at ≤ 2.5 V without a tamper
  flag, against 6 % at 2.95–3.05 V. Definition C does not count these. Either the dead cell is noted
  as "no power", or a terminal without power drains its cell (u = 1); the data can't tell which.
- `Old_Bat_V` exists in Epic's table but is empty in every row.

**Fix:** `repair_status` and `status_date` added to `jobs.parquet` (known for 90 % of jobs; unknown is
treated as repaired). Snapshots leave out terminals whose last job was not repaired or not finished at t0.

| Quantity | Before | After |
|---|---|---|
| Snapshot rows, terminals | 22,669, 9,608 | 17,661, 7,636 |
| One-year coin-failure risk (all / VX520), training rows | 5.0 / 5.1 % | 6.0 / 5.8 % |
| Cox − reference, test | −0.0039 (−0.0075 to −0.0002) | −0.0032 (−0.0083 to +0.0017) |
| Forest − reference, test | −0.0048 (−0.0086 to −0.0010) | −0.0013 (−0.0061 to +0.0035) |
| Cox − reference, held-out training rows | −0.0055 (−0.0077 to −0.0034) | −0.0033 (−0.0059 to −0.0009) |
| Forest − reference, held-out training rows | −0.0059 (−0.0078 to −0.0041) | −0.0034 (−0.0057 to −0.0011) |

- **Lesson: about 40 % of the first "signal" came from recognising withdrawn terminals**, not from
  predicting failures. A better score can come from a data error.
- The lifetime curves of §4 barely move (≤ 0.004): 65 of 4,596 cells were "fitted" at a refused job.
- The test split was redrawn because the set of terminals changed; settings were not retuned.

**Mismatch that remains between the fake fleet and Epic** (training rows, one-year coin-failure risk):

| | Epic | Fake fleet |
|---|---|---|
| All / VX520 / VX675 | 6.0 / 5.8 / 7.8 % | 8.9 / 7.8 / 11.2 % |
| X990 | 5.7 % (97 rows only) | 20.8 % |
| VX520, cell left in, last Bat_V 2.00–2.95 V | 7.5 % (225 rows, 15 failures) | 38.3 % (763 rows, 267 failures) |
| VX520, cell left in, 2.95–3.05 V | 5.7 % | 6.5 % |

- The fake world lacked two habits: clients refusing quotes, and technicians swapping cells because of
  a low reading. **Added in §9f, which closes most of the gap.** The fake-fleet numbers in this section and
  in §9d are from the old version, which flattered any model that uses voltage.

---

## 9f. The fake fleet recalibrated: refused quotes and voltage-based swaps (25 Dec 2026)

Source: `src/pofp/sim/config.py`, `world.py`, `calibrate.py` (`habits`, `yearly_risk`),
`notebooks/03_fake_fleet.ipynb` §2b, `notebooks/05_prognostics.ipynb`. Thesis: *Methods: evaluation design*.

**Added to the fake world, each measured in Epic's records (§9e):**
1. **Refused quotes.** The client may refuse the repair, more often if the cell is worn; the terminal
   leaves the fleet unrepaired, with a coin cell listed but not fitted.
2. **Voltage-based swaps.** At a repair, a cell reading ≤ 2.90 V is almost always swapped (97 %), falling
   to the model's normal share at 3.0 V.
3. **Dead cells logged as "power"** instead of tamper (VX520 55 %, VX675 32 %, X990 20 %).

Also changed: measurement noise 0.03 → 0.05 V, reading taken on the new cell after 95 % of swaps
(was 60 %), silent retirement 12 → 3 % a year, field drain u·I0 6.0 / 3.6 / 4.5 → **7.0 / 2.9 / 4.5 µA**,
leaky X990 cells 40 → 25 %.

**Check on three worlds with new seeds (101–103, 40,000 terminals; not used for tuning), VX520:**

| | Epic | Old fake fleet | New fake fleet |
|---|---|---|---|
| Coin failure within a year | 6.0 % | 7.2–7.8 % | **5.8–6.2 %** |
| Other job within a year | 20 % | 23–24 % | 20–22 % |
| Coin failure after 2.00–2.95 V, cell left in | 7.5 % (few rows) | 38 % | **11–15 %** |
| Quote refused (all jobs) | 31 % | 0 % | 31–32 % |
| Low reading, refused / repaired and kept | 46 / 2 % | – / 10 % | 48 / 2–3 % |
| Dead cells without a tamper flag | 56 % | 10 % | 55–60 % |

VX675 yearly risk 6.9–8.8 % (Epic 7.5 %); X990 6.4–8.2 % (Epic 5.9 %, only 112 rows).

- **Swaps by voltage alone** brought the VX520 yearly risk from 7.2 to 6.0 %, before any retuning.
- **The baselines now behave as on Epic's data** (75,000 terminals; NLL difference from the reference):

  | | Epic, test | Fake, seed 1 (4,889 rows) | Fake, seed 2 (4,982 rows) |
  |---|---|---|---|
  | Cox | −0.0032 (−0.0083 to +0.0017) | −0.0020 (−0.0038 to −0.0002) | −0.0013 (−0.0041 to +0.0012) |
  | Forest | −0.0013 (−0.0061 to +0.0035) | −0.0049 (−0.0079 to −0.0021) | −0.0007 (−0.0036 to +0.0019) |

- **The forest's clear win on the old fake fleet (−0.0166) was an artefact** of worn cells being left in.
- **Consequence for Gate 2: one world with about 4,900 test rows is too small.** The same forest passes
  rule 1 with seed 1 and fails it with seed 2. Decide on several worlds together (to agree with
  Prof. Pitigala).
- **The recovery test had passed partly by luck:** the fitted VX520 drain scatters by about 8 % between
  seeds (8.3–11.3 µA for a true 10, 12 worlds, old and new code alike; mean 9.8). It now averages three.
- In the service year, replacing cells by age also reduced refused repairs (678 → 558 of 15,000 terminals,
  one seed). The cost formula does not yet count a lost terminal; matters for the planner.

**Mismatches that remain:** VX520 lifetime curve 0.05–0.08 too high at 2–4 years (0.04 or less before);
risk after a low reading still about 1.5–2× Epic's, within the noise of Epic's 15 failures; exact cell
age known for 10 % of VX520 jobs (Epic 19 %); X990 refused jobs show too many low cells (71 vs 42 %);
refused terminals never return (Epic 4 %). The set of habits fits Epic's records but is not proven;
Epic's answers to the questions in §11 can still change it.

---

## 9g. The physics model per terminal, and how much there is to win (prognostics step 4, 25 Dec 2026)

Source: `src/pofp/prognostics/physics_model.py`, `src/pofp/sim/ceiling.py`, `scripts/run_ceiling.py`,
notebook 05 step 4. Eqs 2–5, 13, 18. Thesis: *Results: physics model*, *Evaluation*. "Difference" = NLL
minus the comparison model's NLL; below 0 is better; 95 % intervals resample terminals.

**The model.** Each cell has an unknown life. Its age, its last voltage (if the cell was left in) and the
district temperature update the belief about that life (Bayes); a random hazard is added (eq 13) that
differs between terminals and is updated from their earlier tampers (gamma–Poisson frailty). Five numbers
per model family are learned, each held near a prior.

**Finding 1: on the fake fleet the physics works.** Five-fold held-out scores on three worlds of about
13,000 rows (one-off run, seeds 101–103; training options were not tuned on them):

| World | Physics − reference | Cox − reference | Forest − reference |
|---|---|---|---|
| 101 | −0.0020 (−0.0037, −0.0004) | +0.0014 | +0.0002 |
| 102 | −0.0021 (−0.0038, −0.0003) | +0.0014 | +0.0006 |
| 103 | −0.0021 (−0.0039, −0.0004) | +0.0004 | +0.0008 |

It is the only model that beats the reference in all three. On the larger notebook world (seed 1, 75,000
terminals): −0.0059 (−0.0092, −0.0029) against the reference, −0.0040 (−0.0067, −0.0012) against Cox, level
with the forest. Learned VX520 drains 7.2–9.2 µA (true 7.0 for a typical merchant, before night-unplug and
leaky cells); VX675 4.5–5.3 (true 2.9), too high; X990 3.3–7.4 (true 4.5), poorly determined.

**Finding 2: Epic's records show almost no wear-out.** VX520 median life comes out at 20 years (3.5 µA),
against about 10 µA from the lifetime fit (§5). The two disagree because §5 is biased upwards (§6), over
half of the dead VX520 cells are logged as "power" (§9e), and clients withdraw worn terminals. **Don't read
20 years as a real cell life**: it says that cell age hardly predicts the next coin-labelled failure.

**Finding 3: repeat offenders.** Epic's one-year risk rises with the number of earlier tampers (training rows):

| Earlier tampers | 0 | 1 | 2 | 3 or more |
|---|---|---|---|---|
| Epic | 5.1 % | 8.6 % | 14.1 % (200 rows) | 22.9 % (68 rows) |
| Fake fleet | 6.3 % | 6.6 % | 5.5 % | (5 rows) |

These terminals also have the newest cells, so without a term for it *new* cells look risky and hide the
wear-out. The frailty term improves Epic's score by −0.0014 (−0.0026, −0.0002); its learned variance is 0.62
for VX520 on Epic and 0.03–0.07 in the fake worlds, where the truth is 0. Something about the terminal or its
merchant (handling, location, a board fault never cured) causes repeated tampers. **The fake fleet lacked this; added in §9h, which
replaces the fake-fleet numbers in this section.**

**Finding 4: on Epic the data-only models are still better.** Held-out training rows: physics against a
constant rate −0.0012 (−0.0025, +0.0001), borderline (another choice of folds gave −0.0014 (−0.0027, −0.0002));
against Cox +0.0035 (+0.0008, +0.0061); against the forest +0.0036 (+0.0010, +0.0062). C-index 0.54 against
0.60 and 0.62. H1 therefore depends on step 5: can a hybrid keep the physics and add what the data-only models see?

**Finding 5: last year's calendar misleads.** Epic's failures come in uneven months (0.03 to 0.10 per year).
The reference, Cox and the forest copy those months. Trained on what was known on 1 Jan 2022 and tested on 2022:

| Model (against a constant rate) | Epic | same model, risk spread evenly |
|---|---|---|
| Reference | +0.0076 (+0.0038, +0.0117) | 0 |
| Physics | +0.0001 (−0.0018, +0.0019) | (already even) |
| Cox | +0.0061 (+0.0016, +0.0107) | −0.0019 (−0.0047, +0.0010) |
| Forest | +0.0122 (+0.0066, +0.0183) | **−0.0033 (−0.0054, −0.0012)** |

The order of the terminals carries over to a new year (C-index 0.60), the months don't. The scores in §9c–§9e
use the same calendar year for training and testing, so they don't show this.

**Finding 6: the ceiling is high.** A model that knew every hidden value of the fake world would score at
least −0.061, −0.063 and −0.080 below the reference (seeds 1–3; C-index 0.75). The physics model reaches
−0.002 to −0.006, a few per cent of that. Most of next year's coin failures are decided by the state of the
cells today, but the records hardly show it: the last voltage is often a year old, is missing for the present
cell, or was read on the new cell. A voltage reading taken *now* should be worth far more than a better model;
not yet tested.

**Correction made on the way.** The first version of the ceiling gave only −0.004 to −0.015. It was wrong:
failures per terminal and month are too rare to estimate from about 100 replayed years without shrinkage. A
unit test caught it. The new value still improves slowly with more years (−0.061 at 200, −0.066 at 400,
seed 1), so it is a lower bound on what can be won.

**Caveats:** the frailty term was added after seeing Epic's training rows, not the test rows; the 2022 forecast
includes terminals from both; the ceiling belongs to the fake world, not to Epic; X990 has under 100 training rows.

**For the next steps:** give every model a constant monthly rate; judge Gate 2 also on a forecast of a later
year; add repeat offenders to the fake fleet before the factorial (done, §9h).

---

## 9h. Repeat offenders: what they are, and adding them to the fake fleet (25 Dec 2026)

Source: `src/pofp/sim/{config,fleet,world,calibrate}.py` (`repeat_tampers`), `tests/test_sim_repeats.py`,
notebook 03 §2c, notebook 05. Thesis: *Results: patterns in the field data*, *Methods: evaluation design*.
All Epic numbers are repaired jobs before 2023.

**What Epic's records say (VX520):**
1. **The trait follows the terminal, not the merchant.** Among terminals that came back, an earlier tamper
   raises the odds that the next job is a tamper by 2.25 (1.84–2.82; 1,680 jobs) when the terminal spent more
   than 30 days in the store in between, and by 1.63 (1.09–2.44; 601 jobs) when it did not. (Assumes that a
   long stay in the store ends at a new merchant.)
2. **It is specific to tampers.** Other faults per year after 0, 1, 2, 3 tampers: 0.23, 0.22, 0.36, 0.24.
3. **Some tamper repairs don't hold.** The tamper rate after a tamper repair falls from 0.31 a year (first
   90 days) to 0.18 (90–365 days) and 0.11 (second year). Unequal terminals alone fade far less in the fake world.
   Together this points to the board or its tamper circuit rather than to handling. Not proven; ask Epic.

**Added to the fake world:** each terminal has its own random-tamper rate (gamma, mean 1, variance 1.5 for
VX520, 0.5 for VX675), and a share of random-tamper repairs doesn't hold (12 % / 4 %; tampers again after 3 months
on average). X990: none, because Epic has only 7 repaired jobs with two or more tampers. The average random
tamper rate went from 0.10 / 0.05 to 0.11 / 0.06 a year.

**Check on three worlds not used for tuning (101–103, 40,000 terminals), VX520:**

| | Epic | Fake fleet |
|---|---|---|
| Coin failure within a year | 6.0 % | 5.6–6.2 % |
| ... with 0 earlier tampers | 5.1 % | 4.3–4.9 % |
| ... with 1 | 8.8 % | 9.5–10.6 % |
| ... with 2 | 15 % | 12–14 % |
| ... with 3 or more | 20 % | 16–18 % (few rows) |
| Tampers a year, 0–90 days after a tamper repair | 0.31 | 0.27–0.33 |
| ... 90–365 days | 0.18 | 0.18–0.20 |
| ... 365–730 days | 0.11 | 0.15–0.16 |
| Cells still working at 2 / 3 / 4 years | 0.73 / 0.59 / 0.47 | 0.70–0.73 / 0.58–0.62 / 0.45–0.50 |

The last row was not a tuning target of this step: it closes the lifetime-curve mismatch left in §9f.

**The models now behave more as they do on Epic.** Held-out NLL minus the reference (five folds, about 12,700 rows a world):

| | Epic | Fake before (§9g) | Fake now |
|---|---|---|---|
| Cox | −0.0033 | +0.0004 to +0.0014 | −0.0023 to −0.0035 |
| Forest | −0.0034 | +0.0002 to +0.0008 | −0.0012 to −0.0040 |
| Physics | +0.0002 | −0.0020 to −0.0021 | −0.0054 to −0.0066 |
| C-index, Cox / forest | 0.60 / 0.62 | 0.52–0.54 / 0.54–0.56 | 0.60–0.62 / 0.60–0.62 |

- Physics beats Cox in all three worlds (−0.0028 to −0.0031) and the forest clearly in two of three.
- The physics model isn't told the hidden values; on the 75,000-terminal world it learned a VX520 variance of 1.7 (truth 1.5).
- New ceiling (seeds 1–3): at least −0.091, −0.099, −0.102, C-index 0.87–0.88; replaces the §9g values.

**Caveat: partly circular.** The physics model and the fake fleet now use the same formula (a gamma) for
unequal terminals, which favours the physics model in the fake world. On Epic it still loses to Cox and the
forest. A win on the fake fleet alone is therefore **not** evidence for H1; Epic's result must be reported
next to it, and one factorial world with another form (for example a few very bad terminals) would test this.

**Mismatches that remain:** after three or more tampers Epic's terminals tamper more often (0.53 a year) than
the fake ones (0.21–0.45); VX675 yearly coin risk 8.0–10.2 % (Epic 7.5 %); X990 tamper share too high (0.34 vs 0.22);
cells are swapped slightly too often at other repairs (0.25 vs 0.20).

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
- After "Quotation Not Approved", does the terminal go back unrepaired and leave service? Are the parts
  listed on such a job only quoted, or fitted? Is Bat_V then the old cell? (§9e)
- Are coin-cell swaps ever done without being recorded, for example when a low voltage is read? (§9e)
- Causes of the X990 early failures (§4); coin-cell brand fitted (620 vs 540 mAh CR2450).
- Why do some terminals tamper again and again (risk 5 % with none before, 23 % with three or more)? It follows
  the terminal to its next merchant: is it a board or tamper-circuit fault? What is done at a tamper repair
  besides the coin cell? (§9g, §9h)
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
10. Fake fleet: one consistent explanation of Epic's records, not a unique one; known mismatches (§7, §9f).
11. Climate mechanisms can't be validated on field data: little climate contrast, job shares instead of rates, fault names that don't map to mechanisms (§9.6). They rest on published laboratory data.
12. Repair status is unknown for 10 % of jobs (treated as repaired); clients withdraw worn terminals, so the terminals left in service are a selected group (§9e).
13. Epic's records barely show wear-out in coin-labelled failures; the physics model's 20-year VX520 life is not a real cell life (§9g).
14. Scores within one calendar year flatter models that copy its uneven months (§9g).
15. The fake fleet and the physics model share the gamma form for repeat offenders, which favours the physics model there (§9h).

---

## 13. Thesis map

| Thesis chapter | Sections of this log |
|---|---|
| Introduction / motivation | §3.1 (tamper is the second most common fault), §3.4 |
| Data | §2, §3, §9e |
| Physics of failure (methods) | §5, §9 (equations in PROJECT_PLAN.md §5) |
| Experimental (bench) | §10 |
| Results: coin-cell life | §4, §5, §6 |
| Results: climate and mechanisms | §8, §9 |
| Evaluation design (fake fleet) | §7, §9f, §9h |
| Evaluation of predictions | §9b, §9c |
| Results: data-only baselines | §9d, §9e |
| Results: physics model, best possible score | §9g |
| Hybrid model, rules, planner, factorial | *(to come: Jan–Apr 2027)* |
| Limitations | §12 |
