# UW Campus Microgrid Optimization — Experiment Results Summary (MSE 332 MS 2)

## Model Assumptions & MS 2 Parameters (`MSE 332 MS 2  (1).pdf`)
- **Planning Horizon:** `30` years (2030–2059) | **Real Discount Rate r:** `7.0%` | **Annuity Factor A:** `12.4090`
- **Representative Years:** `[1, 10, 20, 30]` (`1–5`, `6–15`, `16–25`, `26–30`) | **Demand & Grid Growth gamma:** `2.2%/yr` | **PV Deg omega:** `0.7%/yr` | **BESS Fade delta:** `2.0%/yr` (2050 yr-21 replacement -> age `0, 9, 19, 9`)
- **Asset & Grid Limits:** Rooftop PV <= `6,977 kW` | 4-hr BESS (`K_E = 4*K_P`) <= `40,000 kWh` / `10,000 kW` | Base Grid <= `16,600 kW` | Max Export <= `10,000 kW`
- **Costs, Tariff & Emissions:** PV `$2,588/kW` + `$27/kW-yr` O&M | 4-hr BESS `$3,051/kW` + `$2,440.80/kW` (2050 replace) + `$76/kW-yr` O&M | OEB TOU+WMS `$0.091/$0.146/$0.189/kWh` | Ontario Grid CO2e `0.059 kg/kWh` | Flex `+/-5%`
- **Validation Audit:** Core `16` runs (`ALL PASS`), 2D Sensitivity `20` runs (`ALL PASS`), Stress `10` runs (`ALL PASS`)

---

## 1. Core MS 2 Scenarios, Discount-Rate Tests, Group-of-5, Objectives & Tariffs

| Scenario ID | What Was Tested | Solver | Status | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Peak Grid (MW) | 30-Yr Cost ($M) | Savings vs MS2 Base ($M) | CO2 (t/yr) | PV Export (MWh/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline_ms2 | Existing UW Baseline (4-rep-year MS2: r=7%, gamma=2.2%, no PV/BESS) | highs | Optimal | 11.41 | 0 | 0 | 0 | 31.08 | $180.03M | $-0.00M | 7,946 | 0.0 | PASS |
| optimal_ms2_relaxed | MS2 Base Model (4-rep-year, r=7%, fade=2%, export, relaxed u) | highs | Optimal | 60.63 | 0 | 0 | 0 | 31.08 | $180.03M | $-0.00M | 7,946 | 0.0 | PASS |
| optimal_ms2_r4pct | MS2 Model at r=4% Real Discount Rate (MS2 low sensitivity) | highs | Optimal | 71.55 | 6,977 | 0 | 0 | 29.98 | $257.53M | $-77.50M | 7,341 | 0.0 | PASS |
| optimal_ms2_r10pct | MS2 Model at r=10% Real Discount Rate (MS2 high sensitivity) | highs | Optimal | 62.29 | 0 | 0 | 0 | 31.08 | $131.74M | $+48.29M | 7,946 | 0.0 | PASS |
| optimal_ms2_demand_flex | MS2 Model + Demand Flexibility (+/-5% hourly, daily conserved) | highs | Optimal | 69.30 | 0 | 0 | 0 | 31.20 | $178.07M | $+1.96M | 7,946 | 0.0 | PASS |
| optimal_ms2_carbon_170 | MS2 Model + Carbon Price $170/tCO2e | highs | Optimal | 63.96 | 0 | 0 | 0 | 31.08 | $195.06M | $-15.03M | 7,946 | 0.0 | PASS |
| obj_ms2_min_grid_energy | Alt Obj (MS2): Minimize Total Grid Energy Draw | highs | Optimal | 28.93 | 6,977 | 40,000 | 10,000 | 29.98 | $227.84M | $-47.81M | 7,341 | 0.0 | PASS |
| obj_ms2_min_peak_grid | Alt Obj (MS2): Minimize Peak Grid Draw (G_peak) | highs | Optimal | 41.15 | 6,977 | 40,000 | 10,000 | 26.73 | $227.84M | $-47.81M | 7,341 | 0.0 | PASS |
| obj_ms2_min_carbon | Alt Obj (MS2): Minimize Carbon Emissions | highs | Optimal | 27.63 | 6,977 | 40,000 | 10,000 | 29.98 | $227.84M | $-47.81M | 7,341 | 0.0 | PASS |
| baseline_year1_static | Year-1 Static UW Baseline (r=7%, no growth, no PV/BESS) | highs | Optimal | 2.76 | 0 | 0 | 0 | 16.53 | $144.50M | $+35.53M | 5,719 | 0.0 | PASS |
| optimal_year1_relaxed | Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b) | highs | Optimal | 49.99 | 0 | 0 | 0 | 16.53 | $144.50M | $+35.53M | 5,719 | 0.0 | PASS |
| optimal_year1_full_milp | Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit) | highs | Optimal | 63.97 | 0 | 0 | 0 | 16.53 | $144.50M | $+35.53M | 5,719 | 0.0 | PASS |
| forced_bess_5000_relaxed | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u) | highs | Optimal | 18.62 | 0 | 5,000 | 1,250 | 16.36 | $148.93M | $+31.10M | 5,730 | 0.0 | PASS |
| forced_bess_5000_full_milp | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit) | highs | Optimal | 93.51 | 0 | 5,000 | 1,250 | 16.60 | $148.98M | $+31.05M | 5,730 | 0.0 | PASS |
| tariff_lmp | Year-1 Hourly Energy Costs LMP (mean $0.0602/kWh) | highs | Optimal | 11.52 | 0 | 0 | 0 | 16.53 | $72.44M | $+107.59M | 5,719 | 0.0 | PASS |
| optimal_ms2_r4pct_audit_roof | MS2 r=4% with 10,640 m^2 Roof Audit Cap (2,466 kW, JA Solar 720W) | highs | Optimal | 237.28 | 2,466 | 0 | 0 | 30.27 | $260.49M | $-80.46M | 7,732 | 0.0 | PASS |

### 1B. Discount Rate Sensitivity (r = 4%, 7%, 10% vs. Matched Zero-Asset Baseline)

| Discount Rate r | Annuity Factor A | PV (kW) | BESS (kWh/kW) | PV+BESS CAPEX ($M) | Disc. O&M ($M) | Disc. Grid OPEX ($M) | Matched Baseline ($M) | Optimal Cost ($M) | NPV Savings ($M) | Savings (%) | Annual CO2 (t/yr) | CO2 Cut | Peak Grid (MW) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4.0% | 17.2920 | 6,977 | 0/0 | $18.06M | $3.26M | $236.22M | $262.11M | $257.53M | $+4.58M | +1.75% | 7,341 | -7.61% | 29.98 | PASS |
| 7.0% | 12.4090 | 0 | 0/0 | $0.00M | $0.00M | $180.03M | $180.03M | $180.03M | $+0.00M | +0.00% | 7,946 | 0.00% | 31.08 | PASS |
| 10.0% | 9.4269 | 0 | 0/0 | $0.00M | $0.00M | $131.74M | $131.74M | $131.74M | $+0.00M | +0.00% | 7,946 | 0.00% | 31.08 | PASS |

---

## 2. Solver Tractability: Full Binary MILP vs. LP-Relaxed BESS Dispatch

| Run ID | Formulation | Solve Time (s) | MIP Gap | 30-Yr Cost ($M) | Max Simul qc*qd (kW^2) | Valid |
| --- | --- | --- | --- | --- | --- | --- |
| optimal_year1_relaxed | Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b) | 49.99 | 0.0000% | $144.50M | 0.00e+00 | PASS |
| optimal_year1_full_milp | Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit) | 63.97 | 0.0000% | $144.50M | 0.00e+00 | PASS |
| forced_bess_5000_relaxed | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u) | 18.62 | 0.0000% | $148.93M | 0.00e+00 | PASS |
| forced_bess_5000_full_milp | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit) | 93.51 | 0.0337% | $148.98M | 0.00e+00 | PASS |

### 2B. Representative Years vs. Single-Year / Full 30-Year Solve Time

| Scope | Approach | Years Modeled | Stage-2 Steps | Build (s) | Solve (s) | Total (s) | 30-Yr Cost ($M) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Full 8,760h | Full 8,760h — Single Static Year (no rep years) | 1 | 26,280 | 2.82 | 49.99 | 52.81 | $144.50M |
| Full 8,760h | Full 8,760h — 4 Representative Years {1,10,20,30} | 4 | 105,120 | 11.66 | 60.63 | 72.29 | $180.03M |
| 1-Week 168h | 1-Week 168h — Single Static Year (no rep years) | 1 | 504 | 0.05 | 0.13 | 0.18 | $152.46M |
| 1-Week 168h | 1-Week 168h — 4 Representative Years {1,10,20,30} | 4 | 2,016 | 0.18 | 0.55 | 0.73 | $189.95M |
| 1-Week 168h | 1-Week 168h — All 30 Individual Years {1..30} (exact) | 30 | 15,120 | 1.64 | 11.49 | 13.14 | $191.37M |

---

## 3. Two-Parameter Sensitivity Sweep (Year-1 Static: BESS Cost vs. TOU+WMS Price)
### Optimal Solar PV Capacity `K_PV` (kW)
| Electricity Price \ BESS Cost | BESS x0.20 | BESS x0.35 | BESS x0.50 | BESS x0.75 | BESS x1.00 |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | 0 kW | 0 kW | 0 kW | 0 kW | 0 kW |
| TOU+WMS x1.25 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |
| TOU+WMS x1.50 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |
| TOU+WMS x2.00 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |

### Optimal BESS Energy Capacity `K_E` (kWh)
| Electricity Price \ BESS Cost | BESS x0.20 ($610/kW) | BESS x0.35 ($1,068/kW) | BESS x0.50 ($1,526/kW) | BESS x0.75 ($2,288/kW) | BESS x1.00 ($3,051/kW) |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU+WMS x1.25 | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU+WMS x1.50 | 40,000 kWh | 22,062 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU+WMS x2.00 | 40,000 kWh | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh |

### Total 30-Year Discounted System Cost ($M CAD)
| Electricity Price \ BESS Cost | BESS x0.20 | BESS x0.35 | BESS x0.50 | BESS x0.75 | BESS x1.00 |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | $142.98M | $144.50M | $144.50M | $144.50M | $144.50M |
| TOU+WMS x1.25 | $171.83M | $175.93M | $175.93M | $175.93M | $175.93M |
| TOU+WMS x1.50 | $200.27M | $207.03M | $207.04M | $207.04M | $207.04M |
| TOU+WMS x2.00 | $257.14M | $264.08M | $269.26M | $269.26M | $269.26M |

---

## 4. Resilience & Stress Cases (70% Grid Cap, Frozen-Grid Growth & 4-Hr Outage)

| Stress Case ID | What Was Tested | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Unserved (MWh/yr) | Served (%) | 30-Yr Cost ($M) | CO2 (t/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ms2_resilience_rho0 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.00 (Normal Grid) | 12.21 | 0 | 0 | 0 | 0.00 | 100.000% | $180.03M | 7,946 | PASS |
| ms2_resilience_rho25 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.25 (Moderate Disruption) | 11.66 | 0 | 0 | 0 | 20.58 | 99.985% | $182.28M | 7,945 | PASS |
| ms2_resilience_rho50 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.50 (Severe Disruption) | 11.61 | 0 | 0 | 0 | 43.64 | 99.968% | $184.79M | 7,943 | PASS |
| stress_grid70_baseline | Year-1 Baseline UW under 70% Grid Capacity (11,620 kW) | 3.04 | 0 | 0 | 0 | 3,426.55 | 96.465% | $563.39M | 5,517 | PASS |
| stress_grid70_optimal | Year-1 Optimal Microgrid under 70% Grid Capacity (11,620 kW) | 38.97 | 6,977 | 19,708 | 4,927 | 310.09 | 99.680% | $202.08M | 5,073 | PASS |
| stress_frozen_grid_growth | MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade (Frozen 16.6 MW cap) | 283.54 | 6,977 | 17,100 | 4,275 | 5,521.71 | 95.900% | $473.06M | 7,042 | PASS |
| stress_frozen_grid_growth_flex | MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade + Demand Flex (+/-5%) | 389.06 | 6,977 | 7,447 | 1,862 | 5,491.75 | 95.922% | $459.98M | 7,029 | PASS |
| stress_outage4h_baseline | 4-Hr Summer Peak Complete Outage (rho=1.0): Baseline UW | 3.05 | 0 | 0 | 0 | 64.61 | 99.933% | $152.36M | 5,715 | PASS |
| stress_outage4h_optimal | 4-Hr Summer Peak Complete Outage (rho=1.0): Optimal Microgrid | 45.71 | 6,977 | 0 | 0 | 45.49 | 99.953% | $150.36M | 5,050 | PASS |
| stress_outage4h_resilient_bess | 4-Hr Summer Peak Complete Outage (rho=1.0): Forced BESS (K_E>=25 MWh) | 9.08 | 6,977 | 25,000 | 6,250 | 21.99 | 99.977% | $169.66M | 5,109 | PASS |
