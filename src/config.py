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
LMP_SHEET: str = "Hourly Energy Costs"
PV_OUTPUT_SHEET: str = "Hourly Energy Output"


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
# Financial & Horizon Parameters (r = 4% Real Discount Rate + 2030-2059 Horizon)
# ---------------------------------------------------------------------------
PLANNING_HORIZON_YEARS: int = 30  # 2030-2059 (30-year financial planning horizon)
PROJECT_START_YEAR: int = 2030    # Calendar year corresponding to k = 1
DISCOUNT_RATE: float = 0.04       # 4.0% real annual discount rate (MS 2 lower-bound / base)

# Representative operating years k in K = {1, 10, 20, 30} and their year blocks Y_k
DEFAULT_MILESTONE_YEARS: Tuple[int, ...] = (1, 10, 20, 30)
DEFAULT_MILESTONE_BLOCKS: Dict[int, Tuple[int, int]] = {
    1: (1, 5),
    10: (6, 15),
    20: (16, 25),
    30: (26, 30),
}


def discount_factor(years: int = PLANNING_HORIZON_YEARS, rate: float = DISCOUNT_RATE) -> float:
    """Compute cumulative present-value annuity factor A = sum_{y=1}^Y 1/(1+r)^y."""
    if rate == 0.0:
        return float(years)
    return sum(1.0 / ((1.0 + rate) ** y) for y in range(1, years + 1))


def milestone_year_weights(
    milestone_years: Tuple[int, ...] = DEFAULT_MILESTONE_YEARS,
    years: int = PLANNING_HORIZON_YEARS,
    rate: float = DISCOUNT_RATE,
    blocks: Optional[Dict[int, Tuple[int, int]]] = None,
) -> Dict[int, float]:
    """
    Equation 1 (Representative-year weight):
      w_k = sum_{y in Y_k} 1 / (1 + r)^y

    Uses exact MS 2 block definitions Y_1=(1..5), Y_10=(6..15), Y_20=(16..25),
    Y_30=(26..30) when `blocks` matches `milestone_years`; otherwise partitions
    1..years by nearest milestone year. Sum of w_k equals discount_factor(Y, r).
    """
    if blocks is None and tuple(milestone_years) == DEFAULT_MILESTONE_YEARS and years == 30:
        blocks = DEFAULT_MILESTONE_BLOCKS

    if blocks is not None and set(blocks.keys()) == set(milestone_years):
        weights: Dict[int, float] = {}
        for k in milestone_years:
            y_start, y_end = blocks[k]
            weights[k] = sum(1.0 / ((1.0 + rate) ** y) for y in range(y_start, y_end + 1))
        return weights

    weights = {m: 0.0 for m in milestone_years}
    for y in range(1, years + 1):
        nearest = min(milestone_years, key=lambda m: (abs(m - y), m))
        weights[nearest] += 1.0 / ((1.0 + rate) ** y)
    return weights


def milestone_year_counts(
    milestone_years: Tuple[int, ...] = DEFAULT_MILESTONE_YEARS,
    years: int = PLANNING_HORIZON_YEARS,
    blocks: Optional[Dict[int, Tuple[int, int]]] = None,
) -> Dict[int, int]:
    """
    Physical year counts |Y_k| represented by each milestone year k in K
    (5, 10, 10, 5 years for K={1, 10, 20, 30} summing to 30; used for Eq. 4 emissions).
    """
    if blocks is None and tuple(milestone_years) == DEFAULT_MILESTONE_YEARS and years == 30:
        blocks = DEFAULT_MILESTONE_BLOCKS

    if blocks is not None and set(blocks.keys()) == set(milestone_years):
        return {k: int(blocks[k][1] - blocks[k][0] + 1) for k in milestone_years}

    counts = {m: 0 for m in milestone_years}
    for y in range(1, years + 1):
        nearest = min(milestone_years, key=lambda m: (abs(m - y), m))
        counts[nearest] += 1
    return counts


# ---------------------------------------------------------------------------
# Technical Capacities, Efficiencies & Degradation Rates (Updated MS 2 PDF)
# ---------------------------------------------------------------------------
P_PV_MAX_KW: float = 2466.452           # Audited rooftop solar PV cap (kW) (10,640 m^2 JA Solar 720W)
P_PV_EXPANDED_MAX_KW: float = 6977.0    # Un-audited expanded rooftop counterfactual cap (~45,352.5 m^2)
E_MAX_KWH: float = 40000.0              # BESS energy capacity upper bound (kWh = 10,000 kW x 4 h)
P_MAX_KW: float = 10000.0     # BESS power rating upper bound (kW) (Enova Power, 2026a)
G_MAX_KW: float = 16600.0     # Base-year grid import capacity (kW); scales by (1+gamma)^(k-1)
X_MAX_KW: float = 10000.0     # Max solar grid export (kW) (Enova Power, 2026a)

BESS_DURATION_HOURS: float = 4.0       # Eq. (10): 4-hour LFP system (K^E = 4 * K^P)
ETA_C: float = 0.94                    # BESS charging efficiency
ETA_D: float = 0.94                    # BESS discharging efficiency
BATTERY_FADE_RATE: float = 0.02        # delta: 2.0%/yr usable BESS capacity fade (BESS.courses, 2026)
BATTERY_LIFETIME_YEARS: int = 20       # Replaced at start of 2050 (year 21) -> age a_k = {0, 9, 19, 9}
BATTERY_REPLACEMENT_YEAR: int = 21     # Year index (start of 2050); discounted by (1+r)^(-20)
PV_DEGRADATION_RATE: float = 0.007     # omega: 0.7%/yr solar PV output degradation (NLR, 2025a)


# ---------------------------------------------------------------------------
# Capital, Replacement & Maintenance Costs (CAD) — Updated MS 2 Report Values
# ---------------------------------------------------------------------------
C_PV_PER_KW: float = 2588.0    # Solar PV installation cost ($/kW) (IESO, 2024, Table 1)
C_E_PER_KWH: float = 0.0       # Included inside 4-hr system c^P (kept for optional custom sweeps)
C_P_PER_KW: float = 3051.0     # 4-hr BESS installation cost ($/kW, includes K^E=4*K^P) (IESO, 2024, Table 1)
C_R_PER_KW: float = 2440.80    # BESS replacement cost at start of 2050 (80% * $3,051/kW)
F_B_FIXED: float = 0.0         # Removed in updated MS 2 formulation
C_DEG_PER_KWH: float = 0.0     # Cycle throughput penalty removed (20-yr calendar replacement modeled)

# Annual maintenance costs (IESO, 2024, Table 1), weighted by w_k in Eq. (2)
PV_OM_PER_KW_YR: float = 27.0     # m^{PV}: $27/kW/yr
BESS_OM_PER_KW_YR: float = 76.0   # m^{P}: $76/kW/yr


# ---------------------------------------------------------------------------
# Ontario Time-of-Use (TOU) + WMS Electricity Tariff ($/kWh)
# ---------------------------------------------------------------------------
# OEB TOU + Wholesale Market Service (WMS) from MSE 332 MS 2 (Hydro One, 2026):
# Off-Peak 9.1 c/kWh, Mid-Peak 14.6 c/kWh, On-Peak 18.9 c/kWh.
TOU_RATES_CAD_PER_KWH: Dict[str, float] = {
    "off_peak": 0.091,
    "mid_peak": 0.146,
    "on_peak": 0.189,
}


# ---------------------------------------------------------------------------
# Carbon Emissions, Demand Growth, & Group-of-5 Extensions
# ---------------------------------------------------------------------------
# Ontario 2026 grid emission intensity (Environment and Climate Change Canada, 2026, Table 5.3)
GRID_CO2_KG_PER_KWH: float = 0.059
CARBON_PRICE_CAD_PER_TONNE: float = 0.0  # $/tCO2e (0 for base cost minimization)

# Annual campus electricity demand growth rate gamma = 2.2%/yr (IESO, 2026)
DEMAND_GROWTH_RATE: float = 0.022

# Demand flexibility: +/-5% of hourly baseline demand while conserving total daily energy (lambda=0.05)
DEMAND_FLEX_FRAC: float = 0.05


@dataclass
class MicrogridParams:
    """Economic and technical parameters passed into the optimization model."""

    years: int = PLANNING_HORIZON_YEARS
    discount_rate: float = DISCOUNT_RATE

    p_pv_max: float = P_PV_MAX_KW
    e_max: float = E_MAX_KWH
    p_max: float = P_MAX_KW
    g_max: float = G_MAX_KW
    x_max: float = X_MAX_KW

    bess_duration_hours: float = BESS_DURATION_HOURS
    eta_c: float = ETA_C
    eta_d: float = ETA_D
    battery_fade_rate: float = BATTERY_FADE_RATE
    battery_lifetime_years: int = BATTERY_LIFETIME_YEARS
    battery_replacement_year: int = BATTERY_REPLACEMENT_YEAR
    pv_degradation_rate: float = PV_DEGRADATION_RATE

    c_pv: float = C_PV_PER_KW
    c_e: float = C_E_PER_KWH
    c_p: float = C_P_PER_KW
    c_r: float = C_R_PER_KW
    f_b: float = F_B_FIXED
    c_deg: float = C_DEG_PER_KWH

    pv_om_annual: float = PV_OM_PER_KW_YR
    bess_om_annual: float = BESS_OM_PER_KW_YR

    tou_rates: Dict[str, float] = field(default_factory=lambda: dict(TOU_RATES_CAD_PER_KWH))
    grid_co2_kg_per_kwh: float = GRID_CO2_KG_PER_KWH
    carbon_price_per_tonne: float = CARBON_PRICE_CAD_PER_TONNE

    demand_growth_rate: float = DEMAND_GROWTH_RATE
    milestone_years: Tuple[int, ...] = DEFAULT_MILESTONE_YEARS
    milestone_blocks: Dict[int, Tuple[int, int]] = field(
        default_factory=lambda: dict(DEFAULT_MILESTONE_BLOCKS)
    )
    demand_flex_frac: float = DEMAND_FLEX_FRAC

    scenario_probs: Dict[int, float] = field(default_factory=lambda: dict(SCENARIO_PROBS))


@dataclass
class ModelConfig:
    """Feature flags and solver settings controlling model formulation."""

    objective: str = "min_cost"  # 'min_cost', 'min_grid_energy', 'min_peak_grid', 'min_carbon', 'min_unserved'
    use_binary_bess_dispatch: bool = True  # u_{t,s,k} binary vs. LP relaxation

    # Base MS 2 formulation features
    enable_demand_growth: bool = True         # Rep years {1, 10, 20, 30} with (1+gamma)^(k-1)
    scale_grid_with_growth: bool = True       # Constraint (3): G_max * (1+gamma)^(k-1)
    enable_price_escalation: bool = True      # Escalate future grid prices using Solar data + charts.xlsx index trend
    enable_battery_fade: bool = True          # Constraint (5): (1-delta)^(a_k) * K_E
    enable_battery_replacement: bool = True   # Start-of-2050 replacement (c^R*(1+r)^(-20), age resets)
    enable_pv_degradation: bool = True        # Constraint (2): alpha * (1-omega)^(k-1) * K_PV
    enforce_bess_4h_ratio: bool = True        # Constraint (10): K^E = 4 * K^P
    enable_grid_export: bool = True           # Constraint (1) & (9): x_{t,s,k} <= min(p_{t,s,k}, X_max)

    # Group-of-5 extensions
    enable_demand_flexibility: bool = False
    enable_carbon_pricing: bool = False

    # Optional overrides / stress tests (including MS 2 Stress Test Eqs. 5-8)
    force_bess_installed: bool = False
    min_bess_energy_kwh: float = 0.0
    force_zero_assets: bool = False  # True for existing UW baseline evaluation
    fixed_k_pv_kw: Optional[float] = None  # Hold Stage-1 K^PV fixed (e.g., resilience test)
    fixed_k_p_kw: Optional[float] = None   # Hold Stage-1 K^P fixed (and K^E = 4*K^P if 4h ratio)
    grid_capacity_scale: float = 1.0
    outage_hours: Optional[List[int]] = None  # Hour indices t in 0..8759 in T^out
    disruption_loss_frac: float = 1.0         # rho in Eq. (5): g <= (1-rho)*G_max*(1+gamma)^(k-1) for t in T^out
    allow_load_shedding: bool = False
    voll_per_kwh: float = 10.0  # Value of lost load ($/kWh) if load shedding enabled during cost min

    # Tariff & data preprocessing options
    tariff_mode: str = "tou"  # 'tou', 'lmp' (Hourly Energy Costs), 'hoep_avg', 'hoep_latest'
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
