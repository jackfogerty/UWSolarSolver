# UW Campus Microgrid Optimization (MSE 332)

Two-stage stochastic Mixed-Integer Linear Programming (MILP) optimization model for sizing and operating rooftop solar PV and a Battery Energy Storage System (BESS) at the University of Waterloo (UW) campus alongside the Ontario provincial grid.

---

## Directory Structure

```text
.
├── README.md                          # Usage guide & output interpretation
├── AGENTS.md                          # Project spec & MS 2 formulation notes
├── requirements.txt                   # Python dependencies (PuLP, HiGHS, Gurobi, pandas, matplotlib)
├── .gitignore                         # Excludes .venv/, __pycache__/, gurobi.lic, and logs
├── data/                              # Raw Excel inputs (kept separate from Python source)
│   ├── DemandProfile_UW .xlsx         # 15-min UW campus electricity demand (Oct 2025 - Sep 2026)
│   ├── Solar PV data.xlsx             # 3 hourly solar PV capacity factor scenarios (8,760 hrs each)
│   └── Solar data + charts.xlsx       # Consolidated profiles, Hourly Energy Costs (LMP), & 10,640 m2 roof audit
├── src/                               # Modular Python optimization & visualization code
│   ├── __init__.py
│   ├── config.py                      # Economic/technical parameters, TOU rates, & ModelConfig flags
│   ├── data_loader.py                 # 15-min->hourly resampling, solar interpolation, calendar & LMP alignment
│   ├── model.py                       # Parameterized MILP (`solve_microgrid`) & constraint validation
│   ├── experiments.py                 # Full 46-run suite + rep-year scaling benchmark & report builder
│   └── plots.py                       # Generates 300-DPI charts in `figures/` strictly from `results/`
├── results/                           # Saved solver outputs & readable summaries
│   ├── RESULTS_SUMMARY.md             # Clean Markdown tables of all experiments & validation checks
│   ├── experiment_summary.txt         # Fixed-width plain-text summary tables
│   ├── core_experiments.csv           # Core MS 2, discount sensitivity, Group-of-5, tractability, alt objectives & tariffs
│   ├── discount_rate_comparison.csv   # r = 4%, 7%, 10% compared against each rate's matched zero-asset baseline
│   ├── price_escalation_comparison.csv # Constant 2026 tariff vs. StatCan escalated forecast at r = 4%
│   ├── sensitivity_2d.csv             # 20-run 4-hr BESS Cost x TOU+WMS Price sweep
│   ├── stress_cases.csv               # MS 2 rho=0/25/50% disruptions, 70% grid cap, frozen-grid growth & 4-hr outage
│   ├── rep_year_benchmark.csv         # Build & solve timing: single static year vs. 4 rep years vs. all 30 years
│   ├── experiment_manifest.json       # Run metadata & validation pass/fail summary
│   ├── inputs/                        # Exported hourly/monthly demand, PV, & LMP summary CSVs
│   └── dispatch/                      # Representative hourly dispatch windows for plotting
└── figures/                           # Publication-ready PNG charts (300 DPI)
    ├── 01_input_profiles.png
    ├── 02_core_comparison.png
    ├── 03_dispatch_and_bess_soc.png
    ├── 04_sensitivity_2d_heatmaps.png
    ├── 05_resilience_stress_and_growth.png
    └── 06_tractability_and_tariffs.png
```

---

## Setup & Solver Configuration

### 1. Environment Setup

```powershell
uv venv .venv --python 3.11 --seed
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Gurobi (Primary) + HiGHS Fallback

By default (`solver_name="auto"` in `src/config.py`), `src/model.py` uses **Gurobi** as the primary solver whenever an unrestricted/academic license is available (or the model fits within Gurobi's 2,000-variable restricted license), and automatically falls back to **HiGHS** (`pulp.HiGHS`) otherwise.

To run full 8,760-hour experiments with Gurobi:
1. Drop your academic `gurobi.lic` into the project root (`./gurobi.lic`, automatically ignored by `.gitignore`) or `C:\Users\<your-user>\gurobi.lic` (or set `GRB_LICENSE_FILE`).
2. Run any script normally — `solver_used` in `results/` will automatically report `gurobi`.

---

## How to Use the Solver

### Option A: Run via Command Line

```powershell
# 1. Inspect aligned input data statistics (demand, 3 solar scenarios, TOU & HOEP tariffs)
python src/data_loader.py

# 2. Run fast 1-week sanity tests & automated constraint assertions
python src/model.py

# 3. Run the full 47-run experiment suite (+ rep-year & discount benchmarks) & generate reports
python src/experiments.py

#    Or regenerate RESULTS_SUMMARY.md and experiment_summary.txt from existing CSVs:
python src/experiments.py --report-only

# 4. Generate all 6 PNG charts in figures/ from results/
python src/plots.py
```

### Option B: Call `solve_microgrid()` from Python

```python
from src.data_loader import load_microgrid_data
from src.config import MicrogridParams, ModelConfig
from src.model import solve_microgrid

data = load_microgrid_data()

params = MicrogridParams(
    years=30,
    discount_rate=0.04,             # r = 4%/yr real (sensitivity tests: 7% and 10%)
    demand_growth_rate=0.022,       # gamma = 2.2%/yr demand & grid connection growth
    carbon_price_per_tonne=170.0,   # Optional carbon price ($/tCO2e)
)

cfg = ModelConfig(
    objective="min_cost",              # 'min_cost', 'min_grid_energy', 'min_peak_grid', 'min_carbon', 'min_unserved'
    solver_name="auto",                # 'auto' (Gurobi if licensed, else HiGHS), 'gurobi', or 'highs'
    use_binary_bess_dispatch=False,    # True = full binary u_{t,s,k} MILP; False = LP-relaxed BESS dispatch
    enable_demand_growth=True,         # True = 4 rep years {1,10,20,30} with (1+gamma)^(k-1) scaling
    enable_price_escalation=True,      # True = escalates grid tariffs via StatCan price index trend (2030-2059)
    enable_battery_fade=True,          # True = (1-delta)^(a_k)*K_E with 2050 year-21 replacement reset
    enable_battery_replacement=True,   # True = includes c^R*K_P*(1+r)^(-20) and resets age a_30=9
    enable_pv_degradation=True,        # True = (1-omega)^(k-1)*alpha_{t,s}*K_PV (omega=0.7%/yr)
    enforce_bess_4h_ratio=True,        # True = K_E = 4 * K_P (4-hr LFP system)
    enable_grid_export=True,           # True = x_{t,s,k} <= min(p_{t,s,k}, X_max=10,000 kW)
    enable_demand_flexibility=False,   # Group-of-5: +/-5% hourly load shift, daily energy conserved
    enable_carbon_pricing=False,       # True = prices grid CO2e at params.carbon_price_per_tonne
    force_bess_installed=False,        # True = forces b=1 and K_E >= min_bess_energy_kwh
    min_bess_energy_kwh=0.0,
    force_zero_assets=False,           # True = existing UW baseline (PV=0, BESS=0)
    fixed_k_pv_kw=None,                # Optional fixed K_PV for resilience stress tests
    fixed_k_p_kw=None,                 # Optional fixed K_P for resilience stress tests
    grid_capacity_scale=1.0,           # e.g., 0.70 for 70% constrained provincial grid cap
    outage_hours=None,                 # Hour indices t in 0..8759 in disruption set T^out
    disruption_loss_frac=1.0,          # rho in Eq. (5): 0.25/0.50 partial or 1.0 full outage in T^out
    allow_load_shedding=False,         # True = allows unserved load slack v_{t,s,k}
    tariff_mode="tou",                 # 'tou' (OEB TOU+WMS) or 'lmp' (Hourly Energy Costs sheet)
    price_multiplier=1.0,              # Multiplies active electricity price
)

sol = solve_microgrid(data, params=params, cfg=cfg, strict_validation=True)
print(sol.solver_used, sol.status, sol.k_pv_kw, sol.k_e_kwh, sol.total_discounted_cost_cad)
```

---

## How to Interpret the Output

### 1. Start Here for Human-Readable Tables
- **[results/RESULTS_SUMMARY.md](results/RESULTS_SUMMARY.md)** (best viewed in VS Code / GitHub Markdown preview) and **[results/experiment_summary.txt](results/experiment_summary.txt)** summarize all experiments in plain-English tables:
  1. **Core MS 2 Scenarios, Discount-Rate Sensitivity (`4%`, `7%`, `10%`), Group-of-5, Alternative Objectives & Tariffs**
  2. **Solver Tractability** (Full Binary MILP vs. LP-Relaxed Dispatch) & **Representative-Year Solve-Time Benchmark** (`1` vs. `4` vs. `30` years)
  3. **2-Parameter Sensitivity Matrices** (4-hr BESS Cost × TOU+WMS Price)
  4. **Resilience & Stress Cases** (MS 2 `rho=0/25/50%` disruptions, `70%` grid cap, frozen-grid growth & `4-hr` outage)

### 2. Column Guide (CSVs & Summary Tables)

| Column / Metric | Units | Meaning |
| :--- | :--- | :--- |
| `k_pv_kw` | **kW** | Optimal installed rooftop solar PV nameplate capacity (capped by the `10,640 m^2` roof audit at `2,466.5 kW` = `2.47 MW`; expanded-roof counterfactual = `6,977 kW`). |
| `k_e_kwh` | **kWh** | Optimal installed 4-hr LFP BESS energy storage capacity (`K_E = 4*K_P`, capped at `40,000 kWh` = `40 MWh`). |
| `k_p_kw` | **kW** | Optimal BESS inverter power rating (capped at `10,000 kW` = `10 MW`). |
| `b_bess` | `0` or `1` | Binary indicator linking stage-1 BESS capacities (`K_E <= E_max*b`, `K_P <= P_max*b`). |
| `g_peak_kw` | **kW** | Maximum hourly power drawn from the Ontario provincial grid (`16,600 kW` in Year 1, scaling by `(1+0.022)^(k-1)` to `31,196 kW` in Year 30). |
| `capex_total_cad` | **$ CAD** | Upfront PV CAPEX (`$2,588/kW`) + BESS CAPEX (`$3,051/kW`) + discounted 2050 BESS replacement (`$2,440.80/kW * (1+r)^(-20)`). |
| `opex_grid_discounted_cad` | **$ CAD** | 30-year present value (`A = 17.2920` at `r=4%`) of expected escalated grid electricity purchases across representative years `{1, 10, 20, 30}`. |
| `total_discounted_cost_cad` | **$ CAD** | Total 30-year net present cost (`CAPEX + discounted 2050 replacement + O&M + grid OPEX + carbon/unserved penalties if enabled`). |
| `savings_vs_baseline_cad` | **$ CAD** | Net 30-year savings relative to the MS 2 Existing UW Baseline (`$360.99M`; `+$` = cheaper than baseline). |
| `expected_annual_co2_tonnes` | **t CO2e/yr** | Undiscounted 30-yr average annual grid emissions (`0.059 kg CO2e/kWh` Ontario intensity, Eq. 3–4). |
| `expected_annual_unserved_mwh` / `pct_demand_served` | **MWh/yr** / **%** | Unserved campus demand and percentage of demand served during grid disruptions or feeder limits. |
| `mip_gap` | fraction | Solver optimality gap (`0.0` = proven global optimum). |
| `max_simul_qc_qd_kw2` | **kW^2** | Post-solve check of $\max(q^c_{t,s,k} \cdot q^d_{t,s,k})$. **`0.00e+00`** proves the LP relaxation never simultaneously charges and discharges. |
| `validation_passed` | `True`/`False` | Automated assertion verifying power balance, PV degradation, SOC continuity, capacity fade, 4-hr ratio, export bounds, and daily demand conservation. |

### 3. Key Analytical Takeaways from Latest Results
- **Base MS 2 Economics (`r = 4%`, `2,466.5 kW` Audited Roof + StatCan Price Escalation, [price_escalation_comparison.csv](results/price_escalation_comparison.csv)):** Using the `10,640 m^2` JA Solar 720W roof audit cap (`2,466.5 kW`) and the electricity price trend from `'Hourly Energy Costs'` in [Solar data + charts.xlsx](data/Solar%20data%20+%20charts.xlsx) ($\phi_k = 1.084\text{–}1.737$ from 2030 to 2059 vs. 2026) at `r = 4%` (`A = 17.2920`), the base optimal design builds the **full `2,466 kW` (`2.47 MW`) audited PV array** (`$6.38M` CAPEX + `$1.15M` discounted O&M), generating **`3,621.7 MWh/yr` (`108.7 GWh` over 30 years, `2.69%` of average load)** after `0.7%/yr` panel degradation, lowering total 30-yr discounted cost from `$360.99M` to **`$356.41M`** — saving **`$4.58M` (`+1.27%`)**, cutting annual grid emissions by **`2.69%`** (`7,946` $\rightarrow$ `7,732 t CO2e/yr`), and shaving 30-yr peak grid draw from `31.08 MW` to **`30.27 MW`**. Even **without** price escalation (`Constant 2026 Tariff`, $\phi_k = 1.00$), building `2,466 kW` PV saves **`$1.62M` (`+0.62%`)** vs. its matched `4%` baseline (`$262.11M` $\rightarrow$ `$260.49M`). In the **`6,977 kW` Expanded Roof counterfactual (`optimal_ms2_expanded_roof`)**, total savings reach **`$12.96M` (`+3.59%`, `$348.02M`, `10,244.9 MWh/yr` / `307.3 GWh`, `-7.61%` CO2e)**.
- **MILP Formulation & Exact Charge/Discharge Relaxation:** Every run retains the Stage-1 binary variable `b in {0, 1}` (`K^E <= E^max*b`, `K^P <= P^max*b`), making all models true two-stage stochastic MILPs. In multi-year main runs, the operational charge/discharge binary `u_{t,s,k}` is relaxed for tractability (`use_binary_bess_dispatch=False`), and automated post-solve assertions verify `max(q^c * q^d) = 0.00e+00` across all 47 runs (matching the Year-1 full binary MILP identically).
- **Discount Rate Sensitivity ([discount_rate_comparison.csv](results/discount_rate_comparison.csv)):** With future electricity price escalation included, full **`2,466 kW` PV** remains cost-optimal at both **`r = 4%`** (saving **`$4.58M` / `+1.27%`** vs. `$360.99M` matched baseline) and **`r = 7%`** (`$238.12M` vs. `$239.44M` matched baseline, saving **`$1.32M` / `+0.55%`**), and drops to `0 kW` PV at **`r = 10%`** (`$169.79M`).
- **When BESS Becomes Economically Optimal:**
  1. **Lower BESS Costs / Higher Tariffs (`04_sensitivity_2d_heatmaps.png`):** Under `r = 4%` Year-1 static, **`2,466 kW` PV** is already optimal across the entire grid (`1.00x–2.00x` TOU+WMS). BESS becomes cost-optimal once 4-hr BESS capital/replacement costs fall to **`0.20x`** (`$610/kW` $\rightarrow$ full **`40,000 kWh / 10,000 kW`** BESS at `1.00x` TOU+WMS), **`0.35x`** at `>=1.50x` TOU+WMS, or **`0.50x`** at `2.00x` TOU+WMS.
  2. **Grid Supply Constraints (`stress_cases.csv`):** Under a **`70%` constrained grid cap (`11,620 kW`)**, the optimal design installs **`2,466 kW` PV + `32,814 kWh / 8,204 kW` BESS**, cutting unserved load by **`70.2%`** (from `3,426.55 MWh/yr` down to `1,021.11 MWh/yr`, `98.947%` served) and VOLL-adjusted cost from `$785.08M` to `$412.15M`. Under un-upgraded `16.6 MW` frozen grid + `2.2%/yr` demand growth, the solver deploys **`2,466 kW` PV + `24,326 kWh` BESS** (shrinking to **`14,669 kWh`** when paired with `±5%` demand flexibility).
  3. **Alternative Grid / Emissions Objectives:** Minimizing total grid energy, peak grid draw, or carbon emissions builds maximum **`2,466 kW` PV + `40,000 kWh / 10,000 kW` BESS** (`$411.19–$411.20M`, cutting peak 30-yr grid draw from `31.08 MW` to **`27.69 MW`**).
- **Demand Flexibility (`±5%` daily-conserved):** Reduces 30-year MS 2 cost by another **`$3.93M`** (`$356.41M` $\rightarrow$ `$352.48M`; total savings `+$8.51M` vs. baseline) by shifting daytime load into off-peak hours without new hardware.
- **MS 2 Resilience Stress Test (`rho = 0, 0.25, 0.50`) & 4-Hr Outage:** With fixed base `r = 4%` assets (`2,466 kW` PV, `0 kW` BESS), losing `25%` or `50%` of grid capacity during a 4-hr summer peak disruption results in **`14.44 MWh/yr`** (`99.989%` served) and **`37.51 MWh/yr`** (`99.972%` served) unserved energy; adding `25,000 kWh / 6,250 kW` BESS during a full `4-hr` outage (`rho = 1.0`) cuts unserved energy by **`47%`** (`64.61` $\rightarrow$ `34.35 MWh/yr`, `99.965%` served).
- **Representative-Year Tractability (`rep_year_benchmark.csv`):** Modeling `4` representative years (`{1, 10, 20, 30}`, `105,120` Stage-2 steps) solves the full 8,760-hour stochastic model in **`295.11s`** total (`11.66s` build + `283.44s` solve) vs. **`61.83s`** for a single static year (`26,280` steps). On a 1-week (`168h`) scaling test, modeling all `30` individual years takes **`10.71s`** vs. **`0.69s`** (`15.5x` slower, within `0.63%` of the 4-rep-year cost estimate `$275.96M` vs. `$277.72M`). Across all Year-1 LP-relaxed runs, `max(q^c * q^d) = 0.00e+00`, proving exact dispatch equivalence with the 26,280-binary MILP while solving up to `3.7x` faster (`25.28s` vs. `94.01s` on Forced BESS).

### 4. Interpreting the Figures (`figures/`)
1. **[01_input_profiles.png](figures/01_input_profiles.png):** Hourly and monthly UW demand distributions (5th/75th/95th percentiles), 3-scenario solar PV capacity factor profiles, and `Hourly Energy Costs` (LMP mean `$0.0602/kWh`) vs. 2026 OEB TOU+WMS (`$0.1173/kWh`).
2. **[02_core_comparison.png](figures/02_core_comparison.png):** 30-year cost breakdown (PV CAPEX, BESS CAPEX + 2050 replacement, OPEX, carbon), annual $\text{CO}_2\text{e}$ reductions, and peak grid draw across the No PV/BESS Baseline, Base Optimal (`2.47 MW` PV), and `$170/tCO2e` Carbon Price scenarios.
3. **[03_dispatch_and_bess_soc.png](figures/03_dispatch_and_bess_soc.png):** Peak summer week operations showing PV+Grid stacking (`2,466 kW` audited PV), active BESS (`32.8 MWh` under `70%` grid cap) dispatch & state-of-charge cycling, and `±5%` flexible load shifting.
4. **[04_sensitivity_2d_heatmaps.png](figures/04_sensitivity_2d_heatmaps.png):** 2D sweep showing optimal PV (`2.47 MW`), 4-hr BESS capacity (`MWh`), and total discounted cost (`$M`) across BESS cost (`0.20x–1.00x`) and electricity price (`1.00x–2.00x`).
5. **[05_resilience_stress_and_growth.png](figures/05_resilience_stress_and_growth.png):** Unserved load vs. optimal BESS across MS 2 `rho=0/25/50%` tests, `70%` grid cap, frozen-grid growth, and 4-hr summer peak outage dispatch.
6. **[06_tractability_and_tariffs.png](figures/06_tractability_and_tariffs.png):** Solve time & MIP gap comparison (Full Binary MILP vs. LP relaxation) and audited base (`2.47 MW`), expanded roof (`6.98 MW`), constant 2026 TOU, and Year-1 Hourly LMP (`$0.060/kWh`).
7. **[07_alternative_objectives.png](figures/07_alternative_objectives.png):** 30-year cost, emissions, and peak grid draw comparison across Min Cost (Base Optimal), Min Grid Energy, Min Peak Power, and Min Carbon Emissions objectives.
