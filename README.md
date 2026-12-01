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
│   └── Solar data + charts.xlsx       # Consolidated profiles + IESO Monthly HOEP prices (2020-2025)
├── src/                               # Modular Python optimization & visualization code
│   ├── __init__.py
│   ├── config.py                      # Economic/technical parameters, TOU rates, & ModelConfig flags
│   ├── data_loader.py                 # 15-min->hourly resampling, solar interpolation, calendar & HOEP alignment
│   ├── model.py                       # Parameterized MILP (`solve_microgrid`) & constraint validation
│   ├── experiments.py                 # Full 43-run experiment suite & human-readable report builder
│   └── plots.py                       # Generates 300-DPI charts in `figures/` strictly from `results/`
├── results/                           # Saved solver outputs & readable summaries
│   ├── RESULTS_SUMMARY.md             # Clean Markdown tables of all experiments & validation checks
│   ├── experiment_summary.txt         # Fixed-width plain-text summary tables
│   ├── core_experiments.csv           # Core, Group-of-5, tractability, alt objectives, & tariff runs
│   ├── sensitivity_2d.csv             # 20-run BESS Capital Cost x TOU Price sweep
│   ├── stress_cases.csv               # Constrained grid (70%), demand growth, & 4-hr outage runs
│   ├── experiment_manifest.json       # Run metadata & validation pass/fail summary
│   ├── inputs/                        # Exported hourly/monthly demand, PV, & HOEP summary CSVs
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

# 3. Run the full 43-experiment suite (core, 2D sensitivity, stress cases) & generate reports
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
    discount_rate=0.05,
    demand_growth_rate=0.015,
    carbon_price_per_tonne=80.0,
)

cfg = ModelConfig(
    objective="min_cost",              # 'min_cost', 'min_grid_energy', 'min_peak_grid', 'min_carbon'
    solver_name="auto",                # 'auto' (Gurobi if licensed, else HiGHS), 'gurobi', or 'highs'
    use_binary_bess_dispatch=False,    # True = full binary u_{t,s} MILP; False = LP-relaxed BESS dispatch
    enable_demand_flexibility=True,    # Group-of-5: +/-10% hourly load shift, daily energy conserved
    enable_demand_growth=False,        # True = milestone years (1, 10, 20, 30) with (1+g)^y scaling
    enable_carbon_pricing=False,       # True = prices grid CO2e at params.carbon_price_per_tonne
    force_bess_installed=False,        # True = forces b=1 and K_E >= min_bess_energy_kwh
    min_bess_energy_kwh=0.0,
    force_zero_assets=False,           # True = existing UW baseline (PV=0, BESS=0)
    grid_capacity_scale=1.0,           # e.g., 0.70 for 70% constrained provincial grid cap
    outage_hours=None,                 # List of hour indices t in 0..8759 with zero grid supply
    allow_load_shedding=False,         # True = allows unserved load slack penalized at voll_per_kwh ($10/kWh)
    tariff_mode="tou",                 # 'tou' (OEB TOU), 'hoep_avg' (2020-25), 'hoep_latest' (2024-25)
    price_multiplier=1.0,              # Multiplies active electricity price
)

sol = solve_microgrid(data, params=params, cfg=cfg, strict_validation=True)
print(sol.solver_used, sol.status, sol.k_pv_kw, sol.k_e_kwh, sol.total_discounted_cost_cad)
```

---

## How to Interpret the Output

### 1. Start Here for Human-Readable Tables
- **[results/RESULTS_SUMMARY.md](results/RESULTS_SUMMARY.md)** (best viewed in VS Code / GitHub Markdown preview) and **[results/experiment_summary.txt](results/experiment_summary.txt)** summarize all experiments in four plain-English tables:
  1. **Core Scenarios, Group-of-5 Extensions, Alternative Objectives & Tariffs**
  2. **Solver Tractability** (Full Binary MILP vs. LP-Relaxed Dispatch)
  3. **2-Parameter Sensitivity Matrices** (BESS Cost × TOU Price)
  4. **Resilience & Stress Cases** (70% grid cap, demand growth, & 4-hr summer outage)

### 2. Column Guide (CSVs & Summary Tables)

| Column / Metric | Units | Meaning |
| :--- | :--- | :--- |
| `k_pv_kw` | **kW** | Optimal installed rooftop solar PV nameplate capacity (capped at `6,977 kW` = `6.98 MW`). |
| `k_e_kwh` | **kWh** | Optimal installed BESS energy storage capacity (capped at `40,000 kWh` = `40 MWh`). |
| `k_p_kw` | **kW** | Optimal BESS inverter power rating (capped at `10,000 kW` = `10 MW`). |
| `b_bess` | `0` or `1` | Binary indicator: `1` if a BESS is installed, `0` otherwise. |
| `g_peak_kw` | **kW** | Maximum hourly power drawn from the Ontario provincial grid across all scenarios (`G_max = 16,600 kW`). |
| `capex_total_cad` | **$ CAD** | Upfront capital expenditure (`PV + BESS energy + BESS power + $16,500 BESS fixed`). |
| `opex_grid_discounted_cad` | **$ CAD** | 30-year present value (`A = 15.3725` at `5%` discount rate) of expected grid electricity purchases. |
| `total_discounted_cost_cad` | **$ CAD** | Total 30-year net present cost (`CAPEX + discounted OPEX + carbon/load-shed penalties if enabled`). |
| `savings_vs_baseline_cad` | **$ CAD** | Net 30-year savings relative to the Existing UW Baseline (`+$` = cheaper than baseline; `-$` = more expensive). |
| `expected_annual_co2_tonnes` | **t CO2e/yr** | Expected annual grid greenhouse gas emissions (`0.040 kg CO2e/kWh` Ontario intensity). |
| `expected_annual_unserved_mwh` | **MWh/yr** | Expected unserved campus demand during grid outages or severe feeder limits (should be `0` in normal runs). |
| `mip_gap` | fraction | Solver optimality gap (`0.0` = proven global optimum). |
| `max_simul_qc_qd_kw2` | **kW^2** | Post-solve check of $\max(q^c_{t,s} \cdot q^d_{t,s})$. **`0.00e+00`** proves the LP relaxation never simultaneously charges and discharges. |
| `validation_passed` | `True`/`False` | Automated assertion verifying power balance, SOC continuity, capacity limits, $q^c \cdot q^d = 0$, and daily flexible demand conservation. |

### 3. Key Analytical Takeaways from Current Results
- **Solar PV is strongly cost-effective under OEB TOU:** The base optimal design installs the full **`6,977 kW` (`6.98 MW`)** rooftop PV array (`$13.95M` CAPEX), generating `11,293 MWh/yr` (`11.7%` of campus load), saving **`$6.82M`** over 30 years (`$142.74M` vs. `$149.56M` baseline), and cutting annual emissions by **`11.7%`** (`3,877` → `3,425 t/yr`).
- **Why BESS is `0 kWh` in the unconstrained Year-1 base case:** At `$1,350/kWh` (`$353/kW` power + `$16,500` fixed), TOU arbitrage alone (`$0.076` off-peak to `$0.158/kWh` on-peak) does not recover battery CAPEX. BESS becomes economically optimal when:
  1. **Campus demand grows** (`1.5%/yr` pushes load above `G_max = 16,600 kW` → solver installs **`11,894 kWh`** BESS, cutting total cost from `$428.99M` to `$248.36M`),
  2. **Grid supply is constrained** (`70% G_max` → solver installs **`19,707 kWh`** BESS), or
  3. **BESS cost falls & TOU rises** (see `04_sensitivity_2d_heatmaps.png`: at `0.20x` BESS cost = `$270/kWh` and `>=1.50x` TOU, BESS jumps to `40,000 kWh`).
- **Demand Flexibility (`±10%` daily-conserved):** Cuts Year-1 cost by another **`$3.26M`** (`$139.48M`), and under `1.5%/yr` growth shrinks required BESS capacity from `11,894 kWh` down to **`1,024 kWh`** (`$228.44M`).
- **Wholesale HOEP vs. OEB TOU (`Solar data + charts.xlsx`):** Under raw IESO wholesale HOEP (`$0.0322–$0.0421/kWh`, excluding Global Adjustment & delivery), solar PV is not built (`K_PV = 0`), highlighting the sensitivity to industrial tariff structure.

### 4. Interpreting the Figures (`figures/`)
1. **[01_input_profiles.png](figures/01_input_profiles.png):** Hourly and monthly UW demand distributions (5th/75th/95th percentiles), 3-scenario solar PV capacity factor profiles, and 2020–2025 IESO Monthly HOEP vs. OEB TOU.
2. **[02_core_comparison.png](figures/02_core_comparison.png):** 30-year cost breakdown (PV CAPEX, BESS CAPEX, OPEX, carbon), annual $\text{CO}_2\text{e}$ reductions, and peak grid draw across core models and alternative objectives.
3. **[03_dispatch_and_bess_soc.png](figures/03_dispatch_and_bess_soc.png):** Peak summer week operations showing PV+Grid stacking, forced BESS (`5 MWh`) TOU arbitrage and state-of-charge cycling, and `±10%` flexible load shifting.
4. **[04_sensitivity_2d_heatmaps.png](figures/04_sensitivity_2d_heatmaps.png):** 2D sweep showing optimal BESS capacity (`MWh`) and total discounted cost (`$M`) across BESS cost (`0.20x–1.00x`) and electricity price (`0.75x–2.00x`).
5. **[05_resilience_stress_and_growth.png](figures/05_resilience_stress_and_growth.png):** Unserved load vs. optimal BESS under `70%` grid cap + growth, plus a 48-hour dispatch window around a 4-hour summer peak outage.
6. **[06_tractability_and_tariffs.png](figures/06_tractability_and_tariffs.png):** Solve time & MIP gap comparison (Full Binary MILP vs. LP relaxation) and OEB TOU vs. wholesale IESO HOEP comparison.
