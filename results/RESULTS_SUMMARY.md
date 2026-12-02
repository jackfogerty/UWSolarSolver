# UW Campus Microgrid Optimization — Experiment Results Summary (MSE 332 MS 2)

## Model Assumptions & MS 2 Parameters (`MSE 332 MS 2  (1).pdf` + `Solar data + charts.xlsx`)
- **Planning Horizon:** `30` years (2030–2059) | **Real Discount Rate r:** `4.0%` | **Annuity Factor A:** `17.2920`
- **Representative Years:** `[1, 10, 20, 30]` (`1–5`, `6–15`, `16–25`, `26–30`) | **Demand & Grid Growth gamma:** `2.2%/yr` | **PV Deg omega:** `0.7%/yr` | **BESS Fade delta:** `2.0%/yr` (2050 yr-21 replacement -> age `0, 9, 19, 9`)
- **Future Electricity Price Forecast (`Solar data + charts.xlsx`):** Linear StatCan index trend (`2010–2026`, `2014=100`, `2026 base`) -> multipliers `k={1: 1.083x, 10: 1.286x, 20: 1.512x, 30: 1.737x}`
- **Asset & Grid Limits:** Rooftop PV <= `6,977 kW` | 4-hr BESS (`K_E = 4*K_P`) <= `40,000 kWh` / `10,000 kW` | Base Grid <= `16,600 kW` | Max Export <= `10,000 kW`
- **Costs, Tariff & Emissions:** PV `$2,588/kW` + `$27/kW-yr` O&M | 4-hr BESS `$3,051/kW` + `$2,440.80/kW` (2050 replace) + `$76/kW-yr` O&M | 2026 Base OEB TOU+WMS `$0.091/$0.146/$0.189/kWh` | Ontario Grid CO2e `0.059 kg/kWh` | Flex `+/-5%`
- **Model Classification & Binary Variables:** True two-stage stochastic **MILP** — Stage-1 binary `b in {0,1}` (`K^E <= E^max*b`, `K^P <= P^max*b`) is retained in all runs. Stage-2 binary `u_{t,s,k} in {0,1}` is relaxed in multi-year main runs (`use_binary_bess_dispatch=False`), with post-solve verification confirming `max(q^c * q^d) = 0.00e+00` across every run (`Core` max = `0.00e+00`, `Stress` max = `0.00e+00`).
- **Validation Audit:** Core `17` runs (`ALL PASS`), 2D Sensitivity `20` runs (`ALL PASS`), Stress `10` runs (`ALL PASS`)

---

## 1. Core MS 2 Scenarios, Discount-Rate Tests, Group-of-5, Objectives & Tariffs

| Scenario ID | What Was Tested | Solver | Status | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Peak Grid (MW) | 30-Yr Cost ($M) | Savings vs MS2 Base ($M) | CO2 (t/yr) | PV Output (MWh/yr) | 30-Yr PV (GWh) | PV Export (MWh/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline_ms2 | Existing UW Baseline (4-rep-year MS2: r=4%, gamma=2.2%, escalated prices) | highs | Optimal | 11.23 | 0 | 0 | 0 | 31.08 | $360.99M | $-0.00M | 7,946 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_ms2_relaxed | MS2 Base Model (4-rep-year, r=4%, escalated prices, fade=2%, export) | highs | Optimal | 301.48 | 6,977 | 0 | 0 | 29.98 | $348.02M | $+12.96M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| optimal_ms2_constant_price | MS2 Counterfactual at r=4% WITHOUT Price Escalation (constant 2026 TOU) | highs | Optimal | 69.92 | 6,977 | 0 | 0 | 29.98 | $257.53M | $+103.46M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| optimal_ms2_r7pct | MS2 Model at r=7% Real Discount Rate (escalated prices) | highs | Optimal | 71.61 | 6,977 | 0 | 0 | 29.98 | $235.70M | $+125.29M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| optimal_ms2_r10pct | MS2 Model at r=10% Real Discount Rate (escalated prices) | highs | Optimal | 61.34 | 0 | 0 | 0 | 31.08 | $169.79M | $+191.20M | 7,946 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_ms2_demand_flex | MS2 Model + Demand Flexibility (+/-5% hourly, daily conserved) | highs | Optimal | 425.15 | 6,977 | 0 | 0 | 30.84 | $344.10M | $+16.89M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| optimal_ms2_carbon_170 | MS2 Model + Carbon Price $170/tCO2e | highs | Optimal | 315.15 | 6,977 | 0 | 0 | 29.98 | $368.09M | $-7.11M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| obj_ms2_min_grid_energy | Alt Obj (MS2): Minimize Total Grid Energy Draw | highs | Optimal | 27.22 | 6,977 | 40,000 | 10,000 | 29.98 | $402.82M | $-41.83M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| obj_ms2_min_peak_grid | Alt Obj (MS2): Minimize Peak Grid Draw (G_peak) | highs | Optimal | 39.55 | 6,977 | 40,000 | 10,000 | 26.73 | $402.82M | $-41.83M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| obj_ms2_min_carbon | Alt Obj (MS2): Minimize Carbon Emissions | highs | Optimal | 27.01 | 6,977 | 40,000 | 10,000 | 29.98 | $402.82M | $-41.83M | 7,341 | 10,244.9 | 307.3 | 0.0 | PASS |
| baseline_year1_static | Year-1 Static UW Baseline (r=7%, no growth, no PV/BESS) | highs | Optimal | 2.86 | 0 | 0 | 0 | 16.53 | $201.36M | $+159.63M | 5,719 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_year1_relaxed | Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b) | highs | Optimal | 57.18 | 6,977 | 0 | 0 | 15.91 | $194.71M | $+166.28M | 5,053 | 11,292.8 | 338.8 | 0.0 | PASS |
| optimal_year1_full_milp | Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit) | highs | Optimal | 73.74 | 6,977 | 0 | 0 | 15.91 | $194.71M | $+166.28M | 5,053 | 11,292.8 | 338.8 | 0.0 | PASS |
| forced_bess_5000_relaxed | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u) | highs | Optimal | 26.11 | 6,977 | 5,000 | 1,250 | 15.91 | $199.68M | $+161.31M | 5,064 | 11,292.8 | 338.8 | 0.0 | PASS |
| forced_bess_5000_full_milp | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit) | highs | Optimal | 93.43 | 6,977 | 5,000 | 1,250 | 16.27 | $199.74M | $+161.25M | 5,064 | 11,292.8 | 338.8 | 0.0 | PASS |
| tariff_lmp | Year-1 Hourly Energy Costs LMP (mean $0.0602/kWh, r=4%) | highs | Optimal | 16.07 | 0 | 0 | 0 | 16.53 | $100.94M | $+260.04M | 5,719 | 0.0 | 0.0 | 0.0 | PASS |
| optimal_ms2_audit_roof | MS2 r=4% + Escalated Prices, 10,640 m^2 Roof Audit (2,466 kW) | highs | Optimal | 290.89 | 2,466 | 0 | 0 | 30.27 | $356.41M | $+4.58M | 7,732 | 3,621.7 | 108.7 | 0.0 | PASS |

### 1B. Discount Rate Sensitivity (r = 4%, 7%, 10% vs. Matched Zero-Asset Baseline)

| Discount Rate r | Annuity Factor A | PV (kW) | PV Output (MWh/yr) | BESS (kWh/kW) | PV+BESS CAPEX ($M) | Disc. O&M ($M) | Disc. Grid OPEX ($M) | Matched Baseline ($M) | Optimal Cost ($M) | NPV Savings ($M) | Savings (%) | Annual CO2 (t/yr) | CO2 Cut | Peak Grid (MW) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4.0% | 17.2920 | 6,977 | 10,244.9 | 0/0 | $18.06M | $3.26M | $326.71M | $360.99M | $348.02M | $+12.96M | +3.59% | 7,341 | -7.61% | 29.98 | PASS |
| 7.0% | 12.4090 | 6,977 | 10,244.9 | 0/0 | $18.06M | $2.34M | $215.31M | $239.44M | $235.70M | $+3.74M | +1.56% | 7,341 | -7.61% | 29.98 | PASS |
| 10.0% | 9.4269 | 0 | 0.0 | 0/0 | $0.00M | $0.00M | $169.79M | $169.79M | $169.79M | $+0.00M | +0.00% | 7,946 | 0.00% | 31.08 | PASS |

### 1C. Future Electricity Price Escalation Impact (Matched Baseline at r = 4%)

| Tariff Regime (r=4%) | PV (kW) | BESS E (kWh) | Matched Baseline ($M) | Optimal Cost ($M) | NPV Savings ($M) | Savings (%) | CO2 Cut | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Constant 2026 Tariff (phi_k = 1.00) | 6,977 | 0 | $262.11M | $257.53M | $+4.58M | +1.75% | -7.61% | PASS |
| StatCan Escalated Tariff (phi_k = 1.084..1.737) | 6,977 | 0 | $360.99M | $348.02M | $+12.96M | +3.59% | -7.61% | PASS |

---

## 2. Solver Tractability: Full Binary MILP vs. LP-Relaxed BESS Dispatch

| Run ID | Formulation | Solve Time (s) | MIP Gap | 30-Yr Cost ($M) | Max Simul qc*qd (kW^2) | Valid |
| --- | --- | --- | --- | --- | --- | --- |
| optimal_year1_relaxed | Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b) | 57.18 | 0.0000% | $194.71M | 0.00e+00 | PASS |
| optimal_year1_full_milp | Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit) | 73.74 | 0.0000% | $194.71M | 0.00e+00 | PASS |
| forced_bess_5000_relaxed | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u) | 26.11 | 0.0000% | $199.68M | 0.00e+00 | PASS |
| forced_bess_5000_full_milp | Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit) | 93.43 | 0.0312% | $199.74M | 0.00e+00 | PASS |

### 2B. Representative Years vs. Single-Year / Full 30-Year Solve Time

| Scope | Approach | Years Modeled | Stage-2 Steps | Build (s) | Solve (s) | Total (s) | 30-Yr Cost ($M) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Full 8,760h | Full 8,760h — Single Static Year (no rep years) | 1 | 26,280 | 2.81 | 57.18 | 59.99 | $194.71M |
| Full 8,760h | Full 8,760h — 4 Representative Years {1,10,20,30} | 4 | 105,120 | 11.61 | 301.48 | 313.10 | $348.02M |
| 1-Week 168h | 1-Week 168h — Single Static Year (no rep years) | 1 | 504 | 0.04 | 0.11 | 0.15 | $208.92M |
| 1-Week 168h | 1-Week 168h — 4 Representative Years {1,10,20,30} | 4 | 2,016 | 0.18 | 0.57 | 0.75 | $274.86M |
| 1-Week 168h | 1-Week 168h — All 30 Individual Years {1..30} (exact) | 30 | 15,120 | 1.59 | 14.31 | 15.90 | $276.67M |

---

## 3. Two-Parameter Sensitivity Sweep (Year-1 Static: BESS Cost vs. TOU+WMS Price)
### Optimal Solar PV Capacity `K_PV` (kW)
| Electricity Price \ BESS Cost | BESS x0.20 | BESS x0.35 | BESS x0.50 | BESS x0.75 | BESS x1.00 |
| --- | --- | --- | --- | --- | --- |
| TOU+WMS x1.00 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |
| TOU+WMS x1.25 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |
| TOU+WMS x1.50 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |
| TOU+WMS x2.00 | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW | 6,977 kW |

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
| TOU+WMS x1.00 | $190.78M | $194.71M | $194.71M | $194.71M | $194.71M |
| TOU+WMS x1.25 | $230.41M | $238.06M | $238.06M | $238.06M | $238.06M |
| TOU+WMS x1.50 | $270.04M | $278.26M | $281.41M | $281.41M | $281.41M |
| TOU+WMS x2.00 | $349.29M | $357.51M | $365.73M | $368.10M | $368.10M |

---

## 4. Resilience & Stress Cases (70% Grid Cap, Frozen-Grid Growth & 4-Hr Outage)

| Stress Case ID | What Was Tested | Solve (s) | PV (kW) | BESS E (kWh) | BESS P (kW) | Unserved (MWh/yr) | Served (%) | 30-Yr Cost ($M) | CO2 (t/yr) | Valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ms2_resilience_rho0 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.00 (Normal Grid) | 13.40 | 6,977 | 0 | 0 | 0.00 | 100.000% | $348.02M | 7,341 | PASS |
| ms2_resilience_rho25 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.25 (Moderate Disruption) | 12.95 | 6,977 | 0 | 0 | 4.47 | 99.997% | $348.58M | 7,341 | PASS |
| ms2_resilience_rho50 | MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.50 (Severe Disruption) | 12.63 | 6,977 | 0 | 0 | 26.30 | 99.981% | $351.93M | 7,340 | PASS |
| stress_grid70_baseline | Year-1 Baseline UW under 70% Grid Capacity (11,620 kW) | 3.20 | 0 | 0 | 0 | 3,426.55 | 96.465% | $785.08M | 5,517 | PASS |
| stress_grid70_optimal | Year-1 Optimal Microgrid under 70% Grid Capacity (11,620 kW) | 38.33 | 6,977 | 22,198 | 5,550 | 290.90 | 99.700% | $269.51M | 5,077 | PASS |
| stress_frozen_grid_growth | MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade (Frozen 16.6 MW cap) | 278.58 | 6,977 | 22,617 | 5,654 | 5,465.67 | 95.942% | $936.99M | 7,053 | PASS |
| stress_frozen_grid_growth_flex | MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade + Demand Flex (+/-5%) | 416.77 | 6,977 | 11,995 | 2,999 | 5,443.91 | 95.958% | $920.37M | 7,038 | PASS |
| stress_outage4h_baseline | 4-Hr Summer Peak Complete Outage (rho=1.0): Baseline UW | 3.28 | 0 | 0 | 0 | 64.61 | 99.933% | $212.32M | 5,715 | PASS |
| stress_outage4h_optimal | 4-Hr Summer Peak Complete Outage (rho=1.0): Optimal Microgrid | 53.45 | 6,977 | 0 | 0 | 45.49 | 99.953% | $202.43M | 5,050 | PASS |
| stress_outage4h_resilient_bess | 4-Hr Summer Peak Complete Outage (rho=1.0): Forced BESS (K_E>=25 MWh) | 9.18 | 6,977 | 25,000 | 6,250 | 21.99 | 99.977% | $223.28M | 5,109 | PASS |
