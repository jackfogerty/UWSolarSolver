# UW Campus Microgrid Optimization — Experiment Results Summary (MSE 332)

## Model Assumptions & Verified Parameters
- **Planning Horizon:** `30` years | **Discount Rate:** `5.0%` | **Annuity Factor A:** `15.3725`
- **Asset Caps:** Rooftop PV <= `6,977 kW` | BESS Energy <= `40,000 kWh` | BESS Power <= `10,000 kW` | Grid <= `16,600 kW`
- **Cost Assumptions (MS 2 Fixed):** PV `$2,000/kW`, BESS Energy `$1,350/kWh`, BESS Power `$353/kW`, BESS Fixed `$16,500`, Degradation `$0.02/kWh`
- **Validation Audit:** Core `16` runs (`ALL PASS`), 2D Sensitivity `20` runs (`ALL PASS`), Stress `7` runs (`ALL PASS`)

---

## 1. Core Scenarios, Group-of-5 Extensions, Alternative Objectives & Tariffs
Shows optimal sizing, 30-year discounted system cost (CAPEX + OPEX), savings vs. existing UW baseline, annual CO2e emissions, and validation.

| Scenario ID | What Was Tested | Solver | Status | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Peak Grid (MW) | 30-Yr Cost ($M) | Savings vs Base ($M) | CO2 (t/yr) | CO2 Red (%) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline_existing_uw | Existing UW System (K_PV=0, K_E=0, K_P=0) | highs | Optimal | 2.21 | 0 | 0 | 0 | 16.53 | $149.56M | $-0.00M | 3,877 | +0.0% | PASS |
| optimal_base_relaxed | Base Cost Min (LP-relaxed u_{t,s}, binary b) | highs | Optimal | 13.67 | 6,977 | 0 | 0 | 15.91 | $142.74M | $+6.82M | 3,425 | +11.7% | PASS |
| optimal_base_full_milp | Base Cost Min (Full binary u_{t,s}, 90s limit) | highs | Optimal | 15.98 | 6,977 | 0 | 0 | 15.91 | $142.74M | $+6.82M | 3,425 | +11.7% | PASS |
| forced_bess_5000_relaxed | Forced BESS (b=1, K_E >= 5,000 kWh, relaxed u) | highs | Optimal | 10.10 | 6,977 | 5,000 | 783 | 15.62 | $148.84M | $+0.72M | 3,432 | +11.5% | PASS |
| forced_bess_5000_full_milp | Forced BESS (b=1, K_E >= 5,000 kWh, full binary u, 90s limit) | highs | Optimal | 92.58 | 6,977 | 5,000 | 0 | 15.91 | $149.51M | $+0.05M | 3,425 | +11.7% | PASS |
| optimal_demand_flex | Base Cost Min + Demand Flexibility (+/-10% daily conserved) | highs | Optimal | 14.91 | 6,977 | 0 | 0 | 16.60 | $139.48M | $+10.08M | 3,425 | +11.7% | PASS |
| baseline_demand_growth | Existing UW Baseline + 1.5%/yr Demand Growth (shedding allowed) | highs | Optimal | 10.63 | 0 | 0 | 0 | 16.60 | $428.99M | $-279.43M | 4,579 | -18.1% | PASS |
| optimal_demand_growth | Optimal Microgrid + 1.5%/yr Demand Growth (years 1,10,20,30) | highs | Optimal | 138.29 | 6,977 | 11,894 | 2,323 | 16.60 | $248.36M | $-98.80M | 4,192 | -8.1% | PASS |
| optimal_growth_and_flex | Optimal Microgrid + 1.5%/yr Growth + Demand Flexibility | highs | Optimal | 284.26 | 6,977 | 1,024 | 506 | 16.60 | $228.44M | $-78.88M | 4,179 | -7.8% | PASS |
| optimal_carbon_80 | Cost Min + Carbon Price $80/tCO2e | highs | Optimal | 14.36 | 6,977 | 0 | 0 | 15.91 | $146.95M | $+2.61M | 3,425 | +11.7% | PASS |
| optimal_carbon_170 | Cost Min + Carbon Price $170/tCO2e | highs | Optimal | 14.31 | 6,977 | 0 | 0 | 15.91 | $151.69M | $-2.13M | 3,425 | +11.7% | PASS |
| obj_min_grid_energy | Alt Objective: Minimize Total Grid Energy Draw | highs | Optimal | 4.92 | 6,977 | 40,000 | 10,000 | 15.91 | $200.29M | $-50.73M | 3,425 | +11.7% | PASS |
| obj_min_peak_grid | Alt Objective: Minimize Peak Grid Draw (G_peak) | highs | Optimal | 128.33 | 6,977 | 40,000 | 10,000 | 14.44 | $200.31M | $-50.74M | 3,426 | +11.6% | PASS |
| obj_min_carbon | Alt Objective: Minimize Carbon Emissions | highs | Optimal | 4.84 | 6,977 | 40,000 | 10,000 | 15.91 | $200.29M | $-50.73M | 3,425 | +11.7% | PASS |
| tariff_hoep_avg | Tariff Comparison: IESO 2020-2025 Monthly Avg HOEP ($0.0322/kWh) | highs | Optimal | 7.83 | 0 | 0 | 0 | 16.53 | $48.38M | $+101.18M | 3,877 | +0.0% | PASS |
| tariff_hoep_latest | Tariff Comparison: IESO 2024-2025 Latest Monthly HOEP ($0.0421/kWh) | highs | Optimal | 13.28 | 0 | 0 | 0 | 16.53 | $62.54M | $+87.02M | 3,877 | +0.0% | PASS |

---

## 2. Solver Tractability: Full Binary MILP vs. LP-Relaxed BESS Dispatch
Compares full MILP (26,280 binary charge/discharge variables `u_{t,s}`) against LP-relaxed dispatch (`u_{t,s}` dropped, Stage-1 binary `b` kept). `Max Simul qc*qd = 0.00e+00` confirms exact zero simultaneous charge/discharge post-solve.

| Run ID | Formulation | Solve Time (s) | MIP Gap | 30-Yr Cost ($M) | Max Simul qc*qd (kW^2) | Valid |
| --- | --- | --- | --- | --- | --- | --- |
| optimal_base_relaxed | Base Cost Min (LP-relaxed u_{t,s}, binary b) | 13.67 | 0.0000% | $142.74M | 0.00e+00 | PASS |
| optimal_base_full_milp | Base Cost Min (Full binary u_{t,s}, 90s limit) | 15.98 | 0.0000% | $142.74M | 0.00e+00 | PASS |
| forced_bess_5000_relaxed | Forced BESS (b=1, K_E >= 5,000 kWh, relaxed u) | 10.10 | 0.0000% | $148.84M | 0.00e+00 | PASS |
| forced_bess_5000_full_milp | Forced BESS (b=1, K_E >= 5,000 kWh, full binary u, 90s limit) | 92.58 | 0.4457% | $149.51M | 0.00e+00 | PASS |

---

## 3. Two-Parameter Sensitivity Sweep (BESS Capital Cost vs. TOU Electricity Price)
### Optimal BESS Energy Capacity `K_E` (kWh) — Adoption Boundary
| Electricity Price \ BESS Cost | BESS x0.20 ($270/kWh) | BESS x0.35 ($472/kWh) | BESS x0.50 ($675/kWh) | BESS x0.75 ($1,012/kWh) | BESS x1.00 ($1,350/kWh) |
| --- | --- | --- | --- | --- | --- |
| TOU x0.75 | 0 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU x1.00 | 0 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU x1.50 | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU x2.00 | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |

### Total 30-Year Discounted System Cost ($M CAD)
| Electricity Price \ BESS Cost | BESS x0.20 | BESS x0.35 | BESS x0.50 | BESS x0.75 | BESS x1.00 |
| --- | --- | --- | --- | --- | --- |
| TOU x0.75 | $110.54M | $110.54M | $110.54M | $110.54M | $110.54M |
| TOU x1.00 | $142.74M | $142.74M | $142.74M | $142.74M | $142.74M |
| TOU x1.50 | $205.58M | $207.13M | $207.13M | $207.13M | $207.13M |
| TOU x2.00 | $264.46M | $271.53M | $271.53M | $271.53M | $271.53M |

---

## 4. Resilience & Stress Cases (70% Constrained Grid, 1.5%/yr Growth & 4-Hr Outage)
Evaluates unserved load (`MWh/yr`, priced at `$10/kWh` VOLL when shedding is required) and microgrid investment under constrained provincial grid supply and peak summer outage.

| Stress Case ID | What Was Tested | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Unserved (MWh/yr) | 30-Yr Cost ($M) | CO2 (t/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stress_grid70_baseline | Baseline UW under 70% Grid Capacity (11,620 kW) | 2.43 | 0 | 0 | 0 | 3,426.55 | $669.77M | 3,740 | PASS |
| stress_grid70_optimal | Optimal Microgrid under 70% Grid Capacity (11,620 kW) | 17.95 | 6,977 | 19,707 | 3,292 | 310.46 | $215.63M | 3,433 | PASS |
| stress_grid70_growth | Optimal Microgrid: 70% Grid Cap + 1.5%/yr Demand Growth | 150.32 | 6,977 | 38,625 | 5,218 | 8,941.23 | $1,586.52M | 3,851 | PASS |
| stress_grid70_growth_flex | Optimal Microgrid: 70% Grid Cap + 1.5%/yr Growth + Demand Flex | 235.97 | 6,977 | 27,438 | 3,843 | 8,880.21 | $1,560.87M | 3,845 | PASS |
| stress_outage4h_baseline | 4-Hr Summer Peak Grid Outage: Baseline UW | 2.64 | 0 | 0 | 0 | 64.61 | $159.34M | 3,875 | PASS |
| stress_outage4h_optimal | 4-Hr Summer Peak Grid Outage: Optimal Microgrid (VOLL=$10/kWh) | 14.51 | 6,977 | 0 | 0 | 45.49 | $149.62M | 3,424 | PASS |
| stress_outage4h_resilient_bess | 4-Hr Summer Peak Grid Outage: Forced Resilient BESS (K_E>=25 MWh) | 14.61 | 6,977 | 25,000 | 5,875 | 21.99 | $177.20M | 3,456 | PASS |
