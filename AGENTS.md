# AGENTS.md — MSE 332: UW Microgrid Optimization Project

## Project Overview

This repository implements a two-stage stochastic Mixed-Integer Linear Programming (MILP) model for the University of Waterloo (UW) campus microgrid (MSE 332, Group of 5). The model determines optimal investment capacities for rooftop solar PV and a Battery Energy Storage System (BESS) alongside hourly operations with the Ontario provincial grid.

**Deliverables supported by this repo:**

- Clean, well-commented Python optimization code (submitted to Learn alongside the final report).
- Experiment outputs (CSVs/JSONs) and publication-ready matplotlib charts for the 8-minute presentation and final report (due Dec 8, 2026).

---

## Input Data Files

Inspect these files first before writing `data_loader.py`:

1. `DemandProfile_UW.xlsx` — 1 year of 15-minute electricity consumption for UW campus. Aggregate to 8,760 hourly average kW values (`D_t`).
2. `Solar PV data.xlsx` — 3 hourly solar availability scenarios (`alpha_{t,s}`, kW produced per kW installed, 8,760 hours each).

---

## Known Issues from Progress Report (MS 2) — Fix Before Final Runs

Before finalizing parameters in `config.py` / `data_loader.py`, verify and fix these inconsistencies from our MS 2 draft:

1. **Planning horizon mismatch:** MS 2 states 30 years in Assumptions but 35 years in Sets/Objective. Standardize on a single horizon (confirm 30 vs. 35 years with the user before final runs; default to 30 years per the Proposal).
2. **Missing discount rate (`r`):** Used in the discount factor $A = \sum_{y=1}^{Y} \frac{1}{(1+r)^y}$ but omitted from the MS 2 parameter table. Define explicitly (e.g., 4%–6% real discount rate) and justify.
3. **Battery cost unit errors in MS 2:**
   - `c_E` (energy cost): listed as `$1,350/kW` -> should be `$/kWh`.
   - `c_P` (power cost): listed as `$1,412 for a 4 kW pack` -> convert cleanly to `$/kW`.
   - `F_B` (fixed installation cost multiplied by binary `b`): listed as `$16,500/kWh` -> must be a flat `$` amount.
4. **Items not yet in MS 2 that MUST be added:**
   - Ontario provincial grid carbon emission intensity (constant or hourly weighted average).
   - Annual campus demand growth across the planning horizon.
   - Two mandatory Group-of-5 additions (see below).

---

## Mathematical Model Specification

### Base Model (Two-Stage Stochastic MILP)

- **Sets:**
  - $t \in \{0, \dots, 8759\}$: hours in representative year ($\Delta t = 1\text{ hr}$)
  - $s \in \{1, 2, 3\}$: solar availability scenarios (equal probability $\pi_s = 1/3$)
  - $y \in \{1, \dots, Y\}$: financial planning years
- **Stage 1 Decision Variables (Design):**
  - $K^{PV} \ge 0$: installed solar PV capacity (kW), capped at $P^{PV,\max} \approx 6977\text{ kW}$
  - $K^{E} \ge 0$: installed BESS energy capacity (kWh), capped at $E^{\max} = 40,000\text{ kWh}$
  - $K^{P} \ge 0$: installed BESS power rating (kW), capped at $P^{\max} = 10,000\text{ kW}$
  - $b \in \{0, 1\}$: 1 if BESS is installed, 0 otherwise
- **Stage 2 Decision Variables (Operations, per hour $t$ and scenario $s$):**
  - $g_{t,s} \ge 0$: grid electricity imported (kW)
  - $p_{t,s} \ge 0$: solar PV electricity generated and used (kW; surplus curtailed at zero cost/revenue)
  - $q_{t,s}^c, q_{t,s}^d \ge 0$: battery charging / discharging power (kW)
  - $e_{t,s} \ge 0$: battery state of charge (kWh)
  - $u_{t,s} \in \{0, 1\}$: 1 if battery is charging, 0 if discharging/idle
- **Base Objective (Minimize Total Discounted Cost):**
  $$\min Z = c^{PV} K^{PV} + c^{E} K^{E} + c^{P} K^{P} + F^{B} b + A \sum_{s \in S} \pi_s \sum_{t \in T} \left( c_t^G g_{t,s} + c^{\text{deg}} q_{t,s}^d \right) \Delta t$$
  _(Include annual O&M / battery replacement costs if added to parameters.)_
- **Base Constraints:**
  1. Hourly power balance: $g_{t,s} + p_{t,s} + q_{t,s}^d - q_{t,s}^c = D_t$
  2. Solar generation limit: $p_{t,s} \le \alpha_{t,s} K^{PV}$
  3. Grid capacity limit: $g_{t,s} \le G^{\max}$ ($G^{\max} = 16,600\text{ kW}$)
  4. Cyclic state of charge: $e_{t,s} = e_{t-1,s} + \eta^c q_{t,s}^c \Delta t - \frac{q_{t,s}^d}{\eta^d} \Delta t$, with $e_{0,s} = e_{8760,s}$ ($\eta^c = \eta^d = 0.94$)
  5. Energy capacity: $e_{t,s} \le K^E$
  6. Power capacity: $q_{t,s}^c \le K^P$, $q_{t,s}^d \le K^P$
  7. No simultaneous charge/discharge: $q_{t,s}^c \le P^{\max} u_{t,s}$, $q_{t,s}^d \le P^{\max}(1 - u_{t,s})$
  8. Design limits: $K^{PV} \le P^{PV,\max}$, $K^E \le E^{\max} b$, $K^P \le P^{\max} b$

---

## Mandatory Final Project Requirements (Group of 5)

All of these must be supported via configuration flags in `model.py` and executed in `experiments.py`:

1. **Two Mandatory Group-of-5 Additions (defaulting to Proposal choices):**
   - **Demand Flexibility:** Allow a justified fraction of hourly campus load (e.g., HVAC, EV charging, lighting) to shift within hourly deviation bounds while keeping total daily demand strictly unchanged ($\sum_{t \in \text{day}} D^{\text{flex}}_{t,s} = \sum_{t \in \text{day}} D_t$).
   - **Resilience Analysis:** Model constrained Provincial grid supply (e.g., reduced $G^{\max}$ or scheduled/unscheduled grid outage windows) and evaluate microgrid performance.
2. **Annual Demand Growth:** Model increasing campus demand over the planning horizon. To keep the MILP tractable, do **not** create $8760 \times 30$ hourly variables—use 3–4 representative milestone years (e.g., Year 1, 10, 20, 30) with escalated demand $D_{t,y} = D_t(1+g)^y$ and appropriately weighted discount factors.
3. **Carbon Emissions:** Track total and annual $\text{CO}_2\text{e}$ emissions from Ontario grid imports across all runs, and support an emissions-minimizing or carbon-priced objective.
4. **Alternative Objectives:**
   - Minimize total discounted cost (primary)
   - Minimize total Ontario grid power draw
   - Minimize peak draw from the Provincial grid ($\min G_{\text{peak}}$ where $g_{t,s} \le G_{\text{peak}}$)
   - Minimize carbon emissions (or multi-objective cost + carbon)
5. **Non-Zero BESS Test:** Force $b = 1$ and $K^E \ge K^{E,\min} > 0$ to inspect BESS dispatch behavior even if unconstrained cost minimization sets $K^E = 0$.
6. **Baseline System Comparison:** Evaluate the existing UW system ($K^{PV}=0, K^E=0, K^P=0$) to calculate annual cost and emission savings.
7. **Comparison of Optimization Approaches & Tractability:**
   - Note: With 26,280 binary variables ($u_{t,s}$), the full MILP can be slow. Compare the **full binary MILP** against a **relaxed formulation** (dropping $u_{t,s}$ while keeping Stage-1 binary $b$, then verifying post-solve that $q_{t,s}^c \cdot q_{t,s}^d = 0$ due to $\eta < 1$ and $c^{\text{deg}} > 0$) — OR compare against a simple heuristic/reference policy. Log solve time, MIP gap, and objective value for both.
8. **Model Validation:** Automated assertions verifying power balance, SOC continuity, capacity limits, non-simultaneous charge/discharge, and daily demand conservation (for flexible loads) across all hours and scenarios.
9. **Sensitivity Analysis (2 Parameters):** Sweep at least 2 key parameters (e.g., BESS capital cost and TOU electricity price, or discount rate and demand growth) and record how optimal capacities, costs, and binding constraints shift.
10. **Stress Cases:** Evaluate the optimal design under constrained grid supply + future high-demand years, logging binding constraints and operational trade-offs.

---

## Software Architecture & Conventions

### Preferred Stack

- **Python 3.10+**, `pandas`, `openpyxl`, `numpy`, `matplotlib`
- **Optimization:** `pulp` with `highspy` (`pulp.HiGHS()`) OR `gurobipy` (if Gurobi academic license is installed). **Do NOT use PuLP's default CBC solver**—it is too slow for 8,760-hour MILPs.

### 4-File Modular Structure

```text
.
├── config.py          # Centralized parameters, costs, TOU rates, carbon intensity
├── data_loader.py     # Parses Excel files, resamples 15-min demand to hourly, builds arrays
├── model.py           # Single parameterized `solve_microgrid(data, params, config)` + validation checks
├── experiments.py     # Runs baseline, optimal, alt objectives, BESS test, sensitivity, stress cases -> saves CSVs
├── plots.py           # Reads saved CSVs in `results/` and generates charts in `figures/`
├── results/           # Generated CSV/JSON outputs
└── figures/           # Generated PNG charts for slides & report
```

Coding Standards
Comment every constraint in model.py with its equation name/number matching the final report (required for Learn code submission).Never couple plotting to solving: experiments.py saves all raw results to results/, and plots.py reads from results/.Log solver status, solve time (seconds), MIP gap, and validation pass/fail for every run.

Agent Workflow Instructions
When starting work in this repository:Check the local Python environment for pulp, highspy, gurobipy, pandas, openpyxl, and matplotlib.Inspect the exact sheet names, columns, and row counts of DemandProfile*UW.xlsx and Solar PV data.xlsx.Build and test data_loader.py first; print summary statistics (min/mean/max demand, average PV capacity factors) to confirm they match MS 2 (avg ~11,065 kW demand, 17.6% / 17.7% / 20.1% PV availability).Build model.py with the base MILP first, run a quick sanity test (e.g., 1-week slice or relaxed $u*{t,s}$), and confirm all validation assertions pass before running the full 8,760-hour experiments.
