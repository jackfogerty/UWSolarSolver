# UW Campus Microgrid Optimization — Experiment Results Summary (MSE 332 MS 2)

## Model Assumptions & MS 2 Parameters (`MSE 332 MS 2  (1).pdf` + `Solar data + charts.xlsx`)
- **Planning Horizon:** `30` years (2030–2059) | **Real Discount Rate r:** `4.0%` | **Annuity Factor A:** `17.2920`
- **Representative Years:** `[1, 10, 20, 30]` (`1–5`, `6–15`, `16–25`, `26–30`) | **Demand & Grid Growth gamma:** `2.2%/yr` | **PV Deg omega:** `0.7%/yr` | **BESS Fade delta:** `2.0%/yr` (2050 yr-21 replacement -> age `0, 9, 19, 9`)
- **Future Electricity Price Forecast (`Solar data + charts.xlsx`):** Linear StatCan index trend (`2010–2026`, `2014=100`, `2026 base`) -> multipliers `k={1: 1.083x, 10: 1.286x, 20: 1.512x, 30: 1.737x}`
- **Asset & Grid Limits:** Audited Rooftop PV <= `2,466.5 kW` (`10,640 m^2` JA Solar 720W; expanded-roof benchmark = `6,977 kW`) | 4-hr BESS (`K_E = 4*K_P`) <= `40,000 kWh` / `10,000 kW` | Base Grid <= `16,600 kW` | Max Export <= `10,000 kW`
- **Costs, Tariff & Emissions:** PV `$2,588/kW` + `$27/kW-yr` O&M | 4-hr BESS `$3,051/kW` + `$2,440.80/kW` (2050 replace) + `$76/kW-yr` O&M | 2026 Base OEB TOU+WMS `$0.091/$0.146/$0.189/kWh` | Ontario Grid CO2e `0.059 kg/kWh` | Flex `+/-5%`
- **Model Classification & Binary Variables:** True two-stage stochastic **MILP** — Stage-1 binary `b in {0,1}` (`K^E <= E^max*b`, `K^P <= P^max*b`) is retained in all runs. Stage-2 binary `u_{t,s,k} in {0,1}` is relaxed in multi-year main runs (`use_binary_bess_dispatch=False`), with post-solve verification confirming `max(q^c * q^d) = 0.00e+00` across every run (`Core` max = `0.00e+00`, `Stress` max = `0.00e+00`).
- **Validation Audit:** Core `17` runs (`ALL PASS`), 2D Sensitivity `20` runs (`ALL PASS`), Stress `10` runs (`ALL PASS`)

---

## 1. Core MS 2 Scenarios, Discount-Rate Tests, Group-of-5, Objectives & Tariffs

| Scenario ID | What Was Tested | Solver | Status | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Peak Grid (MW) | 30-Yr Cost ($M) | Savings vs MS2 Base ($M) | CO2 (t/yr) | PV Output (MWh/yr) | 30-Yr PV (GWh) | PV Export (MWh/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline_ms2 | Existing UW Baseline (4-rep-year MS2: r=4%, gamma=2.2%, escalated prices) | highs | Optimal | 11.92 | 0 | 0 | 0 | 31.08 | $360.99M | $-0.00M | 7,946 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_ms2_relaxed | MS2 Base Model (4-rep-year, r=4%, escalated prices, fade=2%, export) | highs | Optimal | 283.44 | 2,466 | 0 | 0 | 30.27 | $356.41M | $+4.58M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| optimal_ms2_constant_price | MS2 Counterfactual at r=4% WITHOUT Price Escalation (constant 2026 TOU) | highs | Optimal | 240.39 | 2,466 | 0 | 0 | 30.27 | $260.49M | $+100.50M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| optimal_ms2_r7pct | MS2 Model at r=7% Real Discount Rate (escalated prices) | highs | Optimal | 273.03 | 2,466 | 0 | 0 | 30.27 | $238.12M | $+122.87M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| optimal_ms2_r10pct | MS2 Model at r=10% Real Discount Rate (escalated prices) | highs | Optimal | 74.32 | 0 | 0 | 0 | 31.08 | $169.79M | $+191.20M | 7,946 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_ms2_demand_flex | MS2 Model + Demand Flexibility (+/-5% hourly, daily conserved) | highs | Optimal | 394.19 | 2,466 | 0 | 0 | 31.20 | $352.48M | $+8.51M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| optimal_ms2_carbon_170 | MS2 Model + Carbon Price $170/tCO2e | highs | Optimal | 296.14 | 2,466 | 0 | 0 | 30.27 | $377.65M | $-16.66M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| obj_ms2_min_grid_energy | Alt Obj (MS2): Minimize Total Grid Energy Draw | highs | Optimal | 32.20 | 2,466 | 40,000 | 10,000 | 30.27 | $411.20M | $-50.21M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| obj_ms2_min_peak_grid | Alt Obj (MS2): Minimize Peak Grid Draw (G_peak) | highs | Optimal | 42.99 | 2,466 | 40,000 | 10,000 | 27.69 | $411.19M | $-50.20M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| obj_ms2_min_carbon | Alt Obj (MS2): Minimize Carbon Emissions | highs | Optimal | 31.92 | 2,466 | 40,000 | 10,000 | 30.27 | $411.20M | $-50.21M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |
| baseline_year1_static | Year-1 Static UW Baseline (r=7%, no growth, no PV/BESS) | highs | Optimal | 2.80 | 0 | 0 | 0 | 16.53 | $201.36M | $+159.63M | 5,719 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_year1_relaxed | Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b) | highs | Optimal | 58.99 | 2,466 | 0 | 0 | 15.99 | $199.01M | $+161.98M | 5,483 | 3,992.1 | 119.8 | 0.0 | PASS |
| optimal_year1_full_milp | Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit) | highs | Optimal | 76.24 | 2,466 | 0 | 0 | 15.99 | $199.01M | $+161.98M | 5,483 | 3,992.1 | 119.8 | 0.0 | PASS |
| forced_bess_5000_relaxed | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u) | highs | Optimal | 25.28 | 2,466 | 5,000 | 1,250 | 16.09 | $203.97M | $+157.01M | 5,495 | 3,992.1 | 119.8 | 0.0 | PASS |
| forced_bess_5000_full_milp | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit) | highs | Optimal | 94.01 | 2,466 | 5,000 | 1,250 | 16.22 | $204.04M | $+156.95M | 5,494 | 3,992.1 | 119.8 | 0.0 | PASS |
| tariff_lmp | Year-1 Hourly Energy Costs LMP (mean $0.0602/kWh, r=4%) | highs | Optimal | 16.90 | 0 | 0 | 0 | 16.53 | $100.94M | $+260.04M | 5,719 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_ms2_expanded_roof | Expanded Un-Audited Roof Benchmark (6,977 kW, r=4%, escalated) | highs | Optimal | 305.06 | 6,977 | 0 | 0 | 29.98 | $348.02M | $+12.96M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |

### 1B. Discount Rate Sensitivity (r = 4%, 7%, 10% vs. Matched Zero-Asset Baseline)

| Discount Rate r | Annuity Factor A | PV (kW) | PV Output (MWh/yr) | BESS (kWh/kW) | PV+BESS CAPEX ($M) | Disc. O&M ($M) | Disc. Grid OPEX ($M) | Matched Baseline ($M) | Optimal Cost ($M) | NPV Savings ($M) | Savings (%) | Annual CO2 (t/yr) | CO2 Cut | Peak Grid (MW) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4.0% | 17.2920 | 2,466 | 3,621.7 | 0/0 | $6.38M | $1.15M | $348.87M | $360.99M | $356.41M | $+4.58M | +1.27% | 7,732 | -2.69% | 30.27 | PASS |
| 7.0% | 12.4090 | 2,466 | 3,621.7 | 0/0 | $6.38M | $0.83M | $230.91M | $239.44M | $238.12M | $+1.32M | +0.55% | 7,732 | -2.69% | 30.27 | PASS |
| 10.0% | 9.4269 | 0 | 0.0 | 0/0 | $0.00M | $0.00M | $169.79M | $169.79M | $169.79M | $+0.00M | +0.00% | 7,946 | 0.00% | 31.08 | PASS |

### 1C. Future Electricity Price Escalation Impact (Matched Baseline at r = 4%)

| Tariff Regime (r=4%) | PV (kW) | BESS E (kWh) | Matched Baseline ($M) | Optimal Cost ($M) | NPV Savings ($M) | Savings (%) | CO2 Cut | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Constant 2026 Tariff (phi_k = 1.00) | 2,466 | 0 | $262.11M | $260.49M | $+1.62M | +0.62% | -2.69% | PASS |
| StatCan Escalated Tariff (phi_k = 1.084..1.737) | 2,466 | 0 | $360.99M | $356.41M | $+4.58M | +1.27% | -2.69% | PASS |

---

## 2. Solver Tractability: Full Binary MILP vs. LP-Relaxed BESS Dispatch

| Run ID | Formulation | Solve Time (s) | MIP Gap | 30-Yr Cost ($M) | Max Simul qc*qd (kW^2) | Valid |
| --- | --- | --- | --- | --- | --- | --- |
| optimal_year1_relaxed | Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b) | 58.99 | 0.0000% | $199.01M | 0.00e+00 | PASS |
| optimal_year1_full_milp | Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit) | 76.24 | 0.0000% | $199.01M | 0.00e+00 | PASS |
| forced_bess_5000_relaxed | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u) | 25.28 | 0.0000% | $203.97M | 0.00e+00 | PASS |
| forced_bess_5000_full_milp | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit) | 94.01 | 0.0309% | $204.04M | 0.00e+00 | PASS |

### 2B. Representative Years vs. Single-Year / Full 30-Year Solve Time

| Scope | Approach | Years Modeled | Stage-2 Steps | Build (s) | Solve (s) | Total (s) | 30-Yr Cost ($M) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Full 8,760h | Full 8,760h — Single Static Year (no rep years) | 1 | 26,280 | 2.84 | 58.99 | 61.83 | $199.01M |
| Full 8,760h | Full 8,760h — 4 Representative Years {1,10,20,30} | 4 | 105,120 | 11.66 | 283.44 | 295.11 | $356.41M |
| 1-Week 168h | 1-Week 168h — Single Static Year (no rep years) | 1 | 504 | 0.04 | 0.13 | 0.17 | $211.20M |
| 1-Week 168h | 1-Week 168h — 4 Representative Years {1,10,20,30} | 4 | 2,016 | 0.18 | 0.51 | 0.69 | $275.96M |
| 1-Week 168h | 1-Week 168h — All 30 Individual Years {1..30} (exact) | 30 | 15,120 | 1.58 | 9.13 | 10.71 | $277.72M |

---

## 3. Two-Parameter Sensitivity Sweep (Year-1 Static: BESS Cost vs. TOU+WMS Price)
### Optimal Solar PV Capacity `K_PV` (kW)
| Electricity Price \ BESS Cost | BESS x0.20 | BESS x0.35 | BESS x0.50 | BESS x0.75 | BESS x1.00 |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW |
| TOU+WMS x1.25 | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW |
| TOU+WMS x1.50 | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW |
| TOU+WMS x2.00 | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW | 2,466 kW |

### Optimal BESS Energy Capacity `K_E` (kWh)
| Electricity Price \ BESS Cost | BESS x0.20 ($610/kW) | BESS x0.35 ($1,068/kW) | BESS x0.50 ($1,526/kW) | BESS x0.75 ($2,288/kW) | BESS x1.00 ($3,051/kW) |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU+WMS x1.25 | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU+WMS x1.50 | 40,000 kWh | 40,000 kWh | 0 kWh | 0 kWh | 0 kWh |
| TOU+WMS x2.00 | 40,000 kWh | 40,000 kWh | 40,000 kWh | 0 kWh | 0 kWh |

### Total 30-Year Discounted System Cost ($M CAD)
| Electricity Price \ BESS Cost | BESS x0.20 | BESS x0.35 | BESS x0.50 | BESS x0.75 | BESS x1.00 |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | $194.95M | $199.01M | $199.01M | $199.01M | $199.01M |
| TOU+WMS x1.25 | $239.07M | $246.87M | $246.87M | $246.87M | $246.87M |
| TOU+WMS x1.50 | $283.18M | $291.40M | $294.74M | $294.74M | $294.74M |
| TOU+WMS x2.00 | $371.41M | $379.63M | $387.85M | $390.48M | $390.48M |

---

## 4. Resilience & Stress Cases (70% Grid Cap, Frozen-Grid Growth & 4-Hr Outage)

| Stress Case ID | What Was Tested | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Unserved (MWh/yr) | Served (%) | 30-Yr Cost ($M) | CO2 (t/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ms2_resilience_rho0 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.00 (Normal Grid) | 12.96 | 2,466 | 0 | 0 | 0.00 | 100.000% | $356.41M | 7,732 | PASS |
| ms2_resilience_rho25 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.25 (Moderate Disruption) | 11.99 | 2,466 | 0 | 0 | 14.44 | 99.989% | $358.60M | 7,731 | PASS |
| ms2_resilience_rho50 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.50 (Severe Disruption) | 11.97 | 2,466 | 0 | 0 | 37.51 | 99.972% | $362.24M | 7,730 | PASS |
| stress_grid70_baseline | Year-1 Baseline UW under 70% Grid Capacity (11,620 kW) | 3.11 | 0 | 0 | 0 | 3,426.55 | 96.465% | $785.08M | 5,517 | PASS |
| stress_grid70_optimal | Year-1 Optimal Microgrid under 70% Grid Capacity (11,620 kW) | 25.47 | 2,466 | 32,814 | 8,204 | 1,021.11 | 98.947% | $412.15M | 5,462 | PASS |
| stress_frozen_grid_growth | MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade (Frozen 16.6 MW cap) | 282.35 | 2,466 | 24,326 | 6,082 | 7,103.01 | 94.726% | $1,131.92M | 7,346 | PASS |
| stress_frozen_grid_growth_flex | MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade + Demand Flex (+/-5%) | 408.58 | 2,466 | 14,669 | 3,667 | 7,086.93 | 94.738% | $1,117.00M | 7,334 | PASS |
| stress_outage4h_baseline | 4-Hr Summer Peak Complete Outage (rho=1.0): Baseline UW | 3.27 | 0 | 0 | 0 | 64.61 | 99.933% | $212.32M | 5,715 | PASS |
| stress_outage4h_optimal | 4-Hr Summer Peak Complete Outage (rho=1.0): Optimal Microgrid | 51.68 | 2,466 | 0 | 0 | 57.85 | 99.940% | $208.82M | 5,480 | PASS |
| stress_outage4h_resilient_bess | 4-Hr Summer Peak Complete Outage (rho=1.0): Forced BESS (K_E>=25 MWh) | 9.04 | 2,466 | 25,000 | 6,250 | 34.35 | 99.965% | $229.67M | 5,539 | PASS |
