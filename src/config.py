"""
Centralized configuration and parameter definitions for the UW Campus Microgrid
Two-Stage Stochastic MILP Optimization Model (MSE 332).

Notes on MS 2 Fixes Applied Here:
1. Planning horizon standardized to Y = 30 years (was 30 in Assumptions vs. 35 in Sets).
2. Explicit real discount rate r = 0.05 (5%/yr) defined for present-value factor A.
3. Battery cost unit errors corrected:
   - c_E: $1,350 / kWh (was $/kW)
   - c_P: $1,412 / 4 kW = $353 / kW (converted from 4 kW pack)
   - F_B: $16,500 flat installation cost (was $/kWh)
4. Added Ontario grid carbon intensity, annual campus demand growth, demand
   flexibility, and grid resilience parameters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Project Paths
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = BASE_DIR / "data"
DEMAND_FILE: Path = DATA_DIR / "DemandProfile_UW .xlsx"  # Note trailing space in filename
SOLAR_FILE: Path = DATA_DIR / "Solar PV data.xlsx"
SOLAR_CHARTS_FILE: Path = DATA_DIR / "Solar data + charts.xlsx"
RESULTS_DIR: Path = BASE_DIR / "results"
RESULTS_INPUTS_DIR: Path = RESULTS_DIR / "inputs"
RESULTS_DISPATCH_DIR: Path = RESULTS_DIR / "dispatch"
FIGURES_DIR: Path = BASE_DIR / "figures"

DEMAND_SHEET: str = "DemandProfile_UW - Total"
SOLAR_SHEET: str = "PV Capacity Factors"
HOEP_SHEET: str = "Monthly KWH Prices"


# ---------------------------------------------------------------------------
# Time & Stochastic Scenario Sets
# ---------------------------------------------------------------------------
HOURS_PER_YEAR: int = 8760
HOURS_PER_DAY: int = 24
DAYS_PER_YEAR: int = 365
DELTA_T: float = 1.0  # 1-hour time step

SCENARIOS: List[int] = [1, 2, 3]
SCENARIO_PROBS: Dict[int, float] = {1: 1.0 / 3.0, 2: 1.0 / 3.0, 3: 1.0 / 3.0}


# ---------------------------------------------------------------------------
# Financial & Horizon Parameters
# ---------------------------------------------------------------------------
PLANNING_HORIZON_YEARS: int = 30  # Standardized to 30 years per Proposal
DISCOUNT_RATE: float = 0.05       # 5.0% real annual discount rate (within 4-6% range)


def discount_factor(years: int = PLANNING_HORIZON_YEARS, rate: float = DISCOUNT_RATE) -> float:
    """Compute cumulative present-value annuity factor A = sum_{y=1}^Y 1/(1+r)^y."""
    if rate == 0.0:
        return float(years)
    return sum(1.0 / ((1.0 + rate) ** y) for y in range(1, years + 1))


def milestone_year_weights(
    milestone_years: Tuple[int, ...] = (1, 10, 20, 30),
    years: int = PLANNING_HORIZON_YEARS,
    rate: float = DISCOUNT_RATE,
) -> Dict[int, float]:
    """
    Partition the 1..Y planning horizon into representative milestone years
    (e.g., years 1, 10, 20, 30) and return the discounted weight for each
    milestone year such that the sum of weights equals discount_factor(Y, r).

    Each year y in 1..Y is assigned to its nearest milestone year.
    """
    weights: Dict[int, float] = {m: 0.0 for m in milestone_years}
    for y in range(1, years + 1):
        nearest = min(milestone_years, key=lambda m: (abs(m - y), m))
        weights[nearest] += 1.0 / ((1.0 + rate) ** y)
    return weights


# ---------------------------------------------------------------------------
# Technical Capacities & Efficiencies
# ---------------------------------------------------------------------------
P_PV_MAX_KW: float = 6977.0   # Rooftop solar PV upper bound (kW)
E_MAX_KWH: float = 40000.0    # BESS energy capacity upper bound (kWh)
P_MAX_KW: float = 10000.0     # BESS power rating upper bound (kW)
G_MAX_KW: float = 16600.0     # Provincial grid import capacity (kW)

ETA_C: float = 0.94           # BESS charging efficiency
ETA_D: float = 0.94           # BESS discharging efficiency


# ---------------------------------------------------------------------------
# Capital & Operating Costs (CAD)
# ---------------------------------------------------------------------------
# TODO: Verify C_PV and C_DEG against final MS 2 / report assumptions.
C_PV_PER_KW: float = 2000.0    # Solar PV capital cost ($/kW)
C_E_PER_KWH: float = 1350.0    # BESS energy capacity cost ($/kWh) [MS 2 unit fixed]
C_P_PER_KW: float = 353.0      # BESS power rating cost ($/kW = $1,412 / 4 kW) [MS 2 fixed]
F_B_FIXED: float = 16500.0     # BESS fixed installation cost ($) [MS 2 unit fixed]
C_DEG_PER_KWH: float = 0.02    # BESS degradation cost per kWh discharged ($/kWh)

# Optional annual O&M ($/kW-yr); defaults to 0.0 to match Base Objective in AGENTS.md
PV_OM_PER_KW_YR: float = 0.0
BESS_OM_PER_KW_YR: float = 0.0


# ---------------------------------------------------------------------------
# Ontario Time-of-Use (TOU) Electricity Tariff ($/kWh)
# ---------------------------------------------------------------------------
# Standard Ontario OEB TOU structure (Winter: Nov 1 - Apr 30; Summer: May 1 - Oct 31).
# TODO: Verify exact TOU rates against MS 2 table if custom commercial rates were used.
TOU_RATES_CAD_PER_KWH: Dict[str, float] = {
    "off_peak": 0.076,
    "mid_peak": 0.122,
    "on_peak": 0.158,
}


# ---------------------------------------------------------------------------
# Carbon Emissions, Demand Growth, & Group-of-5 Extensions
# ---------------------------------------------------------------------------
# Ontario provincial grid average emission intensity (~30-50 g CO2e/kWh; 0.040 kg/kWh)
GRID_CO2_KG_PER_KWH: float = 0.040
CARBON_PRICE_CAD_PER_TONNE: float = 0.0  # $/tCO2e (0 for base cost minimization)

# Annual campus electricity demand growth rate (e.g., 1.5%/yr)
DEMAND_GROWTH_RATE: float = 0.015
DEFAULT_MILESTONE_YEARS: Tuple[int, ...] = (1, 10, 20, 30)

# Demand flexibility: allowed hourly +/- fractional deviation from baseline demand
# while conserving total daily energy.
DEMAND_FLEX_FRAC: float = 0.10


@dataclass
class MicrogridParams:
    """Economic and technical parameters passed into the optimization model."""

    years: int = PLANNING_HORIZON_YEARS
    discount_rate: float = DISCOUNT_RATE

    p_pv_max: float = P_PV_MAX_KW
    e_max: float = E_MAX_KWH
    p_max: float = P_MAX_KW
    g_max: float = G_MAX_KW

    eta_c: float = ETA_C
    eta_d: float = ETA_D

    c_pv: float = C_PV_PER_KW
    c_e: float = C_E_PER_KWH
    c_p: float = C_P_PER_KW
    f_b: float = F_B_FIXED
    c_deg: float = C_DEG_PER_KWH

    pv_om_annual: float = PV_OM_PER_KW_YR
    bess_om_annual: float = BESS_OM_PER_KW_YR

    tou_rates: Dict[str, float] = field(default_factory=lambda: dict(TOU_RATES_CAD_PER_KWH))
    grid_co2_kg_per_kwh: float = GRID_CO2_KG_PER_KWH
    carbon_price_per_tonne: float = CARBON_PRICE_CAD_PER_TONNE

    demand_growth_rate: float = DEMAND_GROWTH_RATE
    milestone_years: Tuple[int, ...] = DEFAULT_MILESTONE_YEARS
    demand_flex_frac: float = DEMAND_FLEX_FRAC

    scenario_probs: Dict[int, float] = field(default_factory=lambda: dict(SCENARIO_PROBS))


@dataclass
class ModelConfig:
    """Feature flags and solver settings controlling model formulation."""

    objective: str = "min_cost"  # 'min_cost', 'min_grid_energy', 'min_peak_grid', 'min_carbon'
    use_binary_bess_dispatch: bool = True  # u_{t,s} binary vs. LP relaxation
    enable_demand_growth: bool = False
    enable_demand_flexibility: bool = False
    enable_carbon_pricing: bool = False

    # Optional overrides / stress tests
    force_bess_installed: bool = False
    min_bess_energy_kwh: float = 0.0
    force_zero_assets: bool = False  # True for existing UW baseline evaluation
    grid_capacity_scale: float = 1.0
    outage_hours: Optional[List[int]] = None  # Hour indices t in 0..8759 where g_{t,s} = 0
    allow_load_shedding: bool = False
    voll_per_kwh: float = 10.0  # Value of lost load ($/kWh) if load shedding enabled

    # Tariff & data preprocessing options
    tariff_mode: str = "tou"  # 'tou', 'hoep_avg' (2020-2025 avg), 'hoep_latest' (2024-2025)
    price_multiplier: float = 1.0  # Scales active grid electricity price (for sensitivity sweeps)
    clip_pv_cf_at_one: bool = False

    # Solver settings ('auto' uses Gurobi primarily if full license/size allows, else HiGHS)
    solver_name: str = "auto"  # 'auto', 'gurobi', 'highs'
    solver_time_limit_sec: Optional[int] = 600
    mip_rel_gap: float = 1e-4
    solver_msg: bool = False


# Drop-in locations checked automatically for Gurobi license files
GUROBI_LICENSE_CANDIDATES: Tuple[Path, ...] = (
    BASE_DIR / "gurobi.lic",
    Path.home() / "gurobi.lic",
    Path("C:/gurobi/gurobi.lic"),
)
