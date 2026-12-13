# Decision log

Record every important choice: date, what was decided, why, and what it affects.

| Date | Decision | Reason | Affects |
|---|---|---|---|
| 2026-11-02 | Primary mechanism changed from Li-ion fade to coin-cell depletion | Epic repair log: low coin-cell voltage goes with tamper lockouts (56 % vs 11 %) | Physics module, RQ1, H5 |
| 2026-11-24 | Use the 4 June 2026 database backup as the main dataset | Has dates, voltages, faults, install dates and locations; live re-run optional | Data pipeline |
| 2026-11-24 | Location from merchant address text → town → district; merchant text deleted after | No district field exists; data-protection commitment | Climate link, privacy |
| 2026-11-24 | GP and NTB jobs kept but excluded from climate analysis | No merchant locations for these clients | RQ1 limitation |
| 2026-11-26 | Export query uses normal tables in scratch DB `pofp_work` (dropped after export) instead of TEMPORARY tables | MySQL can't reopen a TEMPORARY table in one query (error 1137); local server is MySQL 8.4 | `sql/terminal_location_export.sql`; live re-run needs a writable scratch schema |
| 2026-11-29 | Export widened from 2024-01-01 to full history (2019-12-01): 31,523 jobs | ~20 % of jobs have an exact coin-cell age (vs 125 cases before) | Coin-cell fit, RQ1, H5 |
| 2026-11-29 | Export via `mysql --batch` → `scripts/tsv_to_csv.py` | Workbench row limit and unquoted line breaks broke rows; mysql leaves `\r` unescaped | Data pipeline |
| 2026-11-30 | Town lookup checked against OpenStreetMap and web sources; 35 towns added, Pallewela → Gampaha | 87 % of located jobs confirmed; ambiguous names (Kochchikade, Pelawatta, Koswatta) kept as a known limitation; Miriswatta resolved by neighbouring name (Kahaduwa → Galle, else Gampaha) | District coverage ≈ 62 % of jobs |
| 2026-12-02 | Coin-cell failure = tamper AND (coin V ≤ 3.0 or cell replaced), or X990 code 2000000 (definition C); A (replaced) and B (V ≤ 3.0) kept as sensitivity checks; non-failures censored at their age | C follows the real failure (lockout) and is the only one consistent for X990; A counts 906 preventive swaps as failures; B misses X990 failures (Bat_V rarely low) | Coin-cell lifetimes, RQ1, H5; 3.0 V placeholder until bench measures V_th |
| 2026-12-08 | Coin-cell parameters from datasheets: CR2450 620 mAh (Panasonic, default) or 540 (GP), CR2032 225, CR2430 320; self-discharge 1 %/yr | Brand fitted by Epic unknown; range kept as prior for Q0 | physics/coincell.py, uncertainty layer 2 |
| 2026-12-08 | V(Q) from digitised datasheet curve, time→SOC at constant load; light-load voltage via offset_V (0 until eq 18 fits it) | Datasheet loads 190–420 µA vs ~10 µA backup; R_int model not identifiable yet | eq 4, eq 18 |
| 2026-12-08 | Q_min = 0 in first drain estimates | Knee is steep; V_th unknown until bench Exp. 2 | Step 4 fit |
| 2026-12-12 | Preliminary X990 median (0.9 y) superseded: full history + definition C + Kaplan–Meier gives 2.21 y (CI 1.13–∞); drain ≈ VX520's | 0.9 y came from 125 cases without proper censoring; X990 short life consistent with half the capacity, not higher drain | §3.3, RQ1, H5, bench priority |
| 2026-12-13 | Coin-cell life model = constant background hazard + lognormal wear-out (eq 13 structure) | Beats lognormal and Weibull by ≥19 AIC for VX520/VX675 under definitions A, B, C; plain lognormal misfits (σ≈1.9) | Step 4 fit, drain estimates (VX520 ≈ 10 µA), eq 13 |
| 2026-12-13 | X990 not fitted by the mixture (64 failures; ~30 % fail in year 1) | Background and wear-out not separable; early failures need investigation | X990 drain, bench priority |