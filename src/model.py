"""
Two-Stage Stochastic Mixed-Integer Linear Programming (MILP) Model for the
University of Waterloo (UW) Campus Microgrid (MSE 332).

Every constraint below is annotated with its Equation number/name corresponding
to the mathematical formulation in the final report:
- Eq. (0a-0d): Objective variants (Cost, Grid Energy, Peak Grid, Carbon)
- Eq. (1):     Hourly power balance
- Eq. (2):     Solar PV generation upper bound
- Eq. (3):     Provincial grid import capacity & outage limit
- Eq. (4):     Cyclic Battery Energy Storage System (BESS) state-of-charge (SOC)
- Eq. (5):     BESS energy capacity limit
- Eq. (6a-6b): BESS charge and discharge power rating limits
- Eq. (7a-7b): Non-simultaneous BESS charge/discharge (optional binary u_{y,s,t})
- Eq. (8a-8e): Stage-1 design capacity bounds & optional BESS/baseline overrides
- Eq. (9a-9b): Demand flexibility bounds & daily demand energy conservation
- Eq. (10):    Peak grid import epigraph constraint
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd
import pulp

import config
from data_loader import MicrogridData, get_grid_price_vector


VALID_OBJECTIVES = ("min_cost", "min_grid_energy", "min_peak_grid", "min_carbon")


@dataclass
class MicrogridSolution:
    """Structured output returned by `solve_microgrid`."""

    status: str
    solver_used: str
    solve_time_sec: float
    build_time_sec: float
    mip_gap: Optional[float]
    objective_name: str
    objective_value: float

    # Stage-1 optimal capacities
    k_pv_kw: float
    k_e_kwh: float
    k_p_kw: float
    b_bess: int
    g_peak_kw: float

    # Cost breakdown (CAD, discounted over Y years)
    capex_total_cad: float
    capex_pv_cad: float
    capex_bess_cad: float
    opex_grid_discounted_cad: float
    opex_deg_discounted_cad: float
    opex_om_discounted_cad: float
    carbon_cost_discounted_cad: float
    load_shed_cost_discounted_cad: float
    total_discounted_cost_cad: float

    # Expected annual & lifetime energy/emission KPIs
    expected_annual_demand_mwh: float
    expected_annual_grid_mwh: float
    expected_annual_pv_used_mwh: float
    expected_annual_pv_curtailed_mwh: float
    expected_annual_bess_discharge_mwh: float
    expected_annual_unserved_mwh: float
    expected_annual_co2_tonnes: float
    lifetime_co2_tonnes: float
    pv_self_supply_pct: float

    # Validation report
    validation_passed: bool
    validation_details: Dict[str, Any] = field(default_factory=dict)

    # Full hourly dispatch table across (milestone_year, scenario, t)
    dispatch_df: Optional[pd.DataFrame] = None


def _get_milestone_schedule(
    params: config.MicrogridParams,
    cfg: config.ModelConfig,
    n_hours: int,
) -> Tuple[List[int], Dict[int, float], Dict[int, float]]:
    """
    Determine representative milestone years, their present-value discount weights,
    and demand escalation factors.

    If `n_hours < 8760` (e.g., a 1-week sanity slice), weights are scaled by
    `8760 / n_hours` so annualized OPEX remains commensurate with 30-year CAPEX.
    """
    horizon_scale = float(config.HOURS_PER_YEAR) / float(n_hours)
    if cfg.enable_demand_growth:
        raw_weights = config.milestone_year_weights(
            params.milestone_years, params.years, params.discount_rate
        )
        years = list(params.milestone_years)
        weights = {y: raw_weights[y] * horizon_scale for y in years}
        # Eq. (Demand Growth): D_{t,y} = D_t * (1 + g)^y
        scales = {y: (1.0 + params.demand_growth_rate) ** y for y in years}
    else:
        a_factor = config.discount_factor(params.years, params.discount_rate)
        years = [0]
        weights = {0: a_factor * horizon_scale}
        scales = {0: 1.0}
    return years, weights, scales


_GUROBI_LICENSE_CACHE: Optional[bool] = None


def _configure_gurobi_license() -> Optional[str]:
    """
    If GRB_LICENSE_FILE is not already set, automatically point it at the first
    existing drop-in `gurobi.lic` (project root, user home, or C:/gurobi/).
    """
    existing = os.environ.get("GRB_LICENSE_FILE")
    if existing and os.path.exists(existing):
        return existing
    for candidate in config.GUROBI_LICENSE_CANDIDATES:
        if candidate.exists():
            os.environ["GRB_LICENSE_FILE"] = str(candidate)
            return str(candidate)
    return None


def _gurobi_has_full_license() -> bool:
    """
    Return True if `gurobipy` is installed and holds an unrestricted license
    capable of solving > 2,000 variables/constraints. Cached per process.
    """
    global _GUROBI_LICENSE_CACHE
    if _GUROBI_LICENSE_CACHE is not None:
        return _GUROBI_LICENSE_CACHE

    _configure_gurobi_license()
    try:
        import gurobipy as gp

        env = gp.Env(empty=True)
        env.setParam("OutputFlag", 0)
        env.start()
        m = gp.Model("license_probe", env=env)
        x = m.addVars(2005, lb=0.0)
        m.setObjective(x.sum())
        m.optimize()
        m.dispose()
        env.dispose()
        _GUROBI_LICENSE_CACHE = True
    except Exception:
        _GUROBI_LICENSE_CACHE = False
    return _GUROBI_LICENSE_CACHE


def _select_solver(cfg: config.ModelConfig, n_vars: int, n_constrs: int) -> Tuple[str, Any]:
    """
    Select the optimization solver backend.

    When `cfg.solver_name == 'auto'` (default), Gurobi is used as the primary
    solver whenever a full/academic `gurobi.lic` is detected (or the model fits
    within the 2,000-var/constr size-limited license); otherwise HiGHS is used.
    """
    mode = cfg.solver_name.lower()
    if mode not in ("auto", "gurobi", "highs"):
        raise ValueError(f"Unknown solver_name {cfg.solver_name!r}; expected 'auto', 'gurobi', or 'highs'.")

    if mode in ("auto", "gurobi"):
        _configure_gurobi_license()
        gurobi_solver = pulp.GUROBI(
            msg=cfg.solver_msg,
            timeLimit=cfg.solver_time_limit_sec,
            gapRel=cfg.mip_rel_gap,
        )
        if gurobi_solver.available():
            fits_restricted = (n_vars <= 2000) and (n_constrs <= 2000)
            if mode == "gurobi" or fits_restricted or _gurobi_has_full_license():
                return "gurobi", gurobi_solver
        elif mode == "gurobi":
            raise RuntimeError("solver_name='gurobi' requested, but gurobipy / GUROBI solver is unavailable.")

    highs_solver = pulp.HiGHS(
        msg=cfg.solver_msg,
        timeLimit=cfg.solver_time_limit_sec,
        gapRel=cfg.mip_rel_gap,
    )
    if not highs_solver.available():
        raise RuntimeError("Neither Gurobi nor HiGHS solver is available.")
    return "highs", highs_solver


def _extract_mip_gap(prob: pulp.LpProblem, solver_used: str) -> Optional[float]:
    """Safely extract MIP relative gap from HiGHS or Gurobi solverModel."""
    sm = getattr(prob, "solverModel", None)
    if sm is None:
        return None
    try:
        if solver_used == "gurobi":
            if getattr(sm, "IsMIP", 0):
                gap = float(sm.MIPGap)
            else:
                gap = 0.0
        elif hasattr(sm, "getInfo"):
            gap = float(sm.getInfo().mip_gap)
        else:
            return None
        if np.isnan(gap) or np.isinf(gap):
            return None
        return gap
    except Exception:
        return None


def validate_solution(
    dispatch_df: pd.DataFrame,
    k_pv: float,
    k_e: float,
    k_p: float,
    b_bess: int,
    g_max_vec: np.ndarray,
    pv_cf: np.ndarray,
    params: config.MicrogridParams,
    cfg: config.ModelConfig,
    tol: float = 1e-4,
    strict: bool = True,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Perform automated post-solve assertions checking every physical and design
    constraint across all milestone years, scenarios, and hours.
    """
    g = dispatch_df["grid_kw"].to_numpy()
    p = dispatch_df["pv_used_kw"].to_numpy()
    qc = dispatch_df["bess_charge_kw"].to_numpy()
    qd = dispatch_df["bess_discharge_kw"].to_numpy()
    e = dispatch_df["bess_soc_kwh"].to_numpy()
    d_eff = dispatch_df["demand_effective_kw"].to_numpy()
    d_base = dispatch_df["demand_baseline_kw"].to_numpy()
    shed = dispatch_df["unserved_kw"].to_numpy()

    # Check 1: Eq. (1) Hourly power balance residual
    balance_res = np.max(np.abs((g + p + qd + shed - qc) - d_eff))

    # Check 2: Eq. (2) Solar generation limit residual
    s_idx = dispatch_df["scenario"].to_numpy() - 1
    t_idx = dispatch_df["t"].to_numpy()
    alpha_vec = pv_cf[t_idx, s_idx]
    solar_viol = float(np.max(p - alpha_vec * k_pv))

    # Check 3: Eq. (3) Grid import capacity residual
    grid_viol = float(np.max(g - g_max_vec[t_idx]))

    # Check 4: Eq. (4) Cyclic SOC continuity across every (year, scenario) block
    soc_res_list: List[float] = []
    for (_, _), grp in dispatch_df.groupby(["milestone_year", "scenario"], sort=False):
        e_grp = grp["bess_soc_kwh"].to_numpy()
        qc_grp = grp["bess_charge_kw"].to_numpy()
        qd_grp = grp["bess_discharge_kw"].to_numpy()
        e_prev = np.roll(e_grp, 1)  # Wraps t=T-1 into t=0 for cyclic SOC
        expected_e = e_prev + params.eta_c * qc_grp * config.DELTA_T - (qd_grp / params.eta_d) * config.DELTA_T
        soc_res_list.append(float(np.max(np.abs(e_grp - expected_e))))
    soc_res = max(soc_res_list) if soc_res_list else 0.0

    # Check 5: Eq. (5) & Eq. (6) Energy and power capacity bounds
    soc_cap_viol = float(np.max(e - k_e))
    charge_cap_viol = float(np.max(qc - k_p))
    discharge_cap_viol = float(np.max(qd - k_p))

    # Check 6: Eq. (7) Non-simultaneous charge/discharge (q^c * q^d == 0)
    simultaneous_prod = float(np.max(qc * qd))

    # Check 7: Eq. (8) Stage-1 design bounds
    design_ok = (
        k_pv <= params.p_pv_max + tol
        and k_e <= params.e_max * b_bess + tol
        and k_p <= params.p_max * b_bess + tol
        and (not cfg.force_bess_installed or (b_bess == 1 and k_e >= cfg.min_bess_energy_kwh - tol))
        and (not cfg.force_zero_assets or (k_pv <= tol and k_e <= tol and k_p <= tol and b_bess == 0))
    )

    # Check 8: Eq. (9) Daily demand conservation when flexibility is active
    daily_flex_res = 0.0
    if cfg.enable_demand_flexibility:
        daily_sums = dispatch_df.groupby(["milestone_year", "scenario", "day_idx"])[
            ["demand_effective_kw", "demand_baseline_kw"]
        ].sum()
        daily_flex_res = float(
            np.max(np.abs(daily_sums["demand_effective_kw"] - daily_sums["demand_baseline_kw"]))
        )
        flex_bound_viol = float(
            np.max(np.abs(d_eff - d_base) - params.demand_flex_frac * d_base)
        )
    else:
        flex_bound_viol = 0.0

    checks = {
        "max_power_balance_residual_kw": float(balance_res),
        "max_solar_limit_violation_kw": solar_viol,
        "max_grid_limit_violation_kw": grid_viol,
        "max_soc_continuity_residual_kwh": soc_res,
        "max_soc_capacity_violation_kwh": soc_cap_viol,
        "max_charge_power_violation_kw": charge_cap_viol,
        "max_discharge_power_violation_kw": discharge_cap_viol,
        "max_simultaneous_charge_discharge_kw2": simultaneous_prod,
        "max_daily_flex_conservation_residual_kwh": daily_flex_res,
        "max_hourly_flex_bound_violation_kw": flex_bound_viol,
        "design_bounds_ok": bool(design_ok),
    }

    passed = (
        balance_res <= tol
        and solar_viol <= tol
        and grid_viol <= tol
        and soc_res <= tol
        and soc_cap_viol <= tol
        and charge_cap_viol <= tol
        and discharge_cap_viol <= tol
        and simultaneous_prod <= tol
        and daily_flex_res <= tol * 24.0
        and flex_bound_viol <= tol
        and design_ok
    )

    if strict and not passed:
        raise AssertionError(f"Microgrid solution validation failed: {checks}")

    return passed, checks


def solve_microgrid(
    data: MicrogridData,
    params: Optional[config.MicrogridParams] = None,
    cfg: Optional[config.ModelConfig] = None,
    strict_validation: bool = True,
) -> MicrogridSolution:
    """
    Build and solve the parameterized two-stage stochastic microgrid MILP.

    Parameters
    ----------
    data : MicrogridData
        Aligned hourly demand, solar scenarios, and TOU price vectors.
    params : MicrogridParams, optional
        Economic and technical model parameters (defaults to `config.MicrogridParams()`).
    cfg : ModelConfig, optional
        Formulation flags, objective choice, and solver configuration.
    strict_validation : bool
        If True and solver returns Optimal, raises AssertionError on any constraint violation.
    """
    params = params or config.MicrogridParams()
    cfg = cfg or config.ModelConfig()
    if cfg.objective not in VALID_OBJECTIVES:
        raise ValueError(f"Unknown objective {cfg.objective!r}; expected one of {VALID_OBJECTIVES}.")

    t_build_start = time.perf_counter()

    n_hours = len(data.demand_kw)
    scenarios = sorted(params.scenario_probs.keys())
    milestone_years, year_weights, demand_scales = _get_milestone_schedule(params, cfg, n_hours)
    a_total = sum(year_weights.values())
    day_indices = data.calendar["day_idx"].to_numpy(dtype=int)
    grid_price_vec = get_grid_price_vector(data, cfg.tariff_mode, cfg.price_multiplier)

    # Precompute hourly grid import upper bound vector G^{max}_t
    g_max_vec = np.full(n_hours, params.g_max * cfg.grid_capacity_scale, dtype=float)
    if cfg.outage_hours:
        for h_idx in cfg.outage_hours:
            if 0 <= h_idx < n_hours:
                g_max_vec[h_idx] = 0.0

    prob = pulp.LpProblem(f"UW_Microgrid_{cfg.objective}", pulp.LpMinimize)

    # -----------------------------------------------------------------------
    # Stage-1 Design Decision Variables
    # -----------------------------------------------------------------------
    k_pv = pulp.LpVariable("K_PV", lowBound=0.0, upBound=params.p_pv_max)
    k_e = pulp.LpVariable("K_E", lowBound=0.0, upBound=params.e_max)
    k_p = pulp.LpVariable("K_P", lowBound=0.0, upBound=params.p_max)
    b_bess = pulp.LpVariable("b_BESS", cat=pulp.LpBinary)
    g_peak = pulp.LpVariable("G_peak", lowBound=0.0)

    # -----------------------------------------------------------------------
    # Eq. (8a-8e): Stage-1 Design Capacity Bounds & Test Overrides
    # -----------------------------------------------------------------------
    # Eq. (8a): K^{PV} <= P^{PV,max} (enforced via variable upper bound)
    # Eq. (8b): K^E <= E^{max} * b
    prob += k_e <= params.e_max * b_bess, "Eq8b_BESS_Energy_Binary_Link"
    # Eq. (8c): K^P <= P^{max} * b
    prob += k_p <= params.p_max * b_bess, "Eq8c_BESS_Power_Binary_Link"

    if cfg.force_bess_installed:
        # Eq. (8d): Non-zero BESS test (force installation b = 1 and K^E >= K^{E,min})
        prob += b_bess == 1, "Eq8d_Force_BESS_Installed"
        if cfg.min_bess_energy_kwh > 0.0:
            prob += k_e >= cfg.min_bess_energy_kwh, "Eq8d_Force_BESS_Min_Energy"

    if cfg.force_zero_assets:
        # Eq. (8e): Existing UW baseline system (no PV, no BESS)
        prob += k_pv == 0.0, "Eq8e_Baseline_Zero_PV"
        prob += b_bess == 0, "Eq8e_Baseline_Zero_BESS"

    # -----------------------------------------------------------------------
    # Stage-2 Operational Decision Variables & Constraints (per y, s, t)
    # -----------------------------------------------------------------------
    g_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    p_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    qc_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    qd_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    e_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    u_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    dflex_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}
    shed_vars: Dict[Tuple[int, int, int], pulp.LpVariable] = {}

    dt_hr = config.DELTA_T
    eta_c = params.eta_c
    inv_eta_d = 1.0 / params.eta_d

    # Group hour indices by day_idx for Eq. (9b) daily demand conservation
    days_map: Dict[int, List[int]] = {}
    if cfg.enable_demand_flexibility:
        for t in range(n_hours):
            days_map.setdefault(int(day_indices[t]), []).append(t)

    for y in milestone_years:
        d_y = data.demand_kw * demand_scales[y]
        for s in scenarios:
            alpha_s = data.pv_cf[:, s - 1]
            # Pre-create Stage-2 variable blocks for (y, s)
            for t in range(n_hours):
                tag = f"y{y}_s{s}_t{t}"
                g_vars[(y, s, t)] = pulp.LpVariable(f"g_{tag}", lowBound=0.0, upBound=float(g_max_vec[t]))
                p_vars[(y, s, t)] = pulp.LpVariable(f"p_{tag}", lowBound=0.0)
                qc_vars[(y, s, t)] = pulp.LpVariable(f"qc_{tag}", lowBound=0.0, upBound=params.p_max)
                qd_vars[(y, s, t)] = pulp.LpVariable(f"qd_{tag}", lowBound=0.0, upBound=params.p_max)
                e_vars[(y, s, t)] = pulp.LpVariable(f"e_{tag}", lowBound=0.0, upBound=params.e_max)
                if cfg.use_binary_bess_dispatch:
                    u_vars[(y, s, t)] = pulp.LpVariable(f"u_{tag}", cat=pulp.LpBinary)
                if cfg.enable_demand_flexibility:
                    d_lo = (1.0 - params.demand_flex_frac) * float(d_y[t])
                    d_hi = (1.0 + params.demand_flex_frac) * float(d_y[t])
                    # Eq. (9a): Flexible hourly demand deviation bounds
                    dflex_vars[(y, s, t)] = pulp.LpVariable(f"dflex_{tag}", lowBound=d_lo, upBound=d_hi)
                if cfg.allow_load_shedding:
                    shed_vars[(y, s, t)] = pulp.LpVariable(f"shed_{tag}", lowBound=0.0)

            for t in range(n_hours):
                key = (y, s, t)
                g_t = g_vars[key]
                p_t = p_vars[key]
                qc_t = qc_vars[key]
                qd_t = qd_vars[key]
                e_t = e_vars[key]
                e_prev = e_vars[(y, s, (t - 1) % n_hours)]  # Cyclic wrap t=0 <- t=T-1

                # Eq. (1): Hourly Power Balance (g + p + q^d - q^c [+ shed] = D)
                rhs_demand = dflex_vars[key] if cfg.enable_demand_flexibility else float(d_y[t])
                lhs_supply = g_t + p_t + qd_t - qc_t
                if cfg.allow_load_shedding:
                    lhs_supply = lhs_supply + shed_vars[key]
                prob += lhs_supply == rhs_demand, f"Eq1_PowerBalance_y{y}_s{s}_t{t}"

                # Eq. (2): Solar Generation Limit (p_{y,s,t} <= alpha_{t,s} * K^{PV})
                prob += p_t <= float(alpha_s[t]) * k_pv, f"Eq2_SolarLimit_y{y}_s{s}_t{t}"

                # Eq. (3): Grid Capacity Limit (enforced via variable upper bound g_{y,s,t} <= G^{max}_t)

                # Eq. (4): Cyclic BESS State-of-Charge Dynamics
                prob += (
                    e_t == e_prev + eta_c * qc_t * dt_hr - inv_eta_d * qd_t * dt_hr,
                    f"Eq4_SOC_y{y}_s{s}_t{t}",
                )

                # Eq. (5): BESS Energy Capacity Limit (e_{y,s,t} <= K^E)
                prob += e_t <= k_e, f"Eq5_EnergyCap_y{y}_s{s}_t{t}"

                # Eq. (6a): BESS Charging Power Capacity Limit (q^c_{y,s,t} <= K^P)
                prob += qc_t <= k_p, f"Eq6a_ChargeCap_y{y}_s{s}_t{t}"

                # Eq. (6b): BESS Discharging Power Capacity Limit (q^d_{y,s,t} <= K^P)
                prob += qd_t <= k_p, f"Eq6b_DischargeCap_y{y}_s{s}_t{t}"

                # Eq. (7a-7b): Non-Simultaneous Charge/Discharge (active when binary u_{y,s,t} enabled)
                if cfg.use_binary_bess_dispatch:
                    u_t = u_vars[key]
                    # Eq. (7a): q^c_{y,s,t} <= P^{max} * u_{y,s,t}
                    prob += qc_t <= params.p_max * u_t, f"Eq7a_NoSimulCharge_y{y}_s{s}_t{t}"
                    # Eq. (7b): q^d_{y,s,t} <= P^{max} * (1 - u_{y,s,t})
                    prob += qd_t <= params.p_max * (1.0 - u_t), f"Eq7b_NoSimulDischarge_y{y}_s{s}_t{t}"

                # Eq. (10): Peak Grid Import Epigraph (g_{y,s,t} <= G_peak)
                if cfg.objective == "min_peak_grid":
                    prob += g_t <= g_peak, f"Eq10_PeakGrid_y{y}_s{s}_t{t}"

            # Eq. (9b): Daily Demand Energy Conservation (sum_{t in day} d^{flex} == sum_{t in day} D)
            if cfg.enable_demand_flexibility:
                for d_idx, t_list in days_map.items():
                    day_target = float(np.sum(d_y[t_list]))
                    prob += (
                        pulp.lpSum(dflex_vars[(y, s, t)] for t in t_list) == day_target,
                        f"Eq9b_DailyDemandCons_y{y}_s{s}_d{d_idx}",
                    )

    # -----------------------------------------------------------------------
    # Eq. (0a-0d): Objective Function Construction
    # -----------------------------------------------------------------------
    capex_expr = (
        params.c_pv * k_pv
        + params.c_e * k_e
        + params.c_p * k_p
        + params.f_b * b_bess
    )
    om_expr = a_total * (params.pv_om_annual * k_pv + params.bess_om_annual * k_p)

    carbon_price_per_kwh = (
        (params.carbon_price_per_tonne / 1000.0) * params.grid_co2_kg_per_kwh
        if cfg.enable_carbon_pricing
        else 0.0
    )

    opex_grid_terms = []
    opex_deg_terms = []
    carbon_cost_terms = []
    shed_cost_terms = []
    grid_energy_terms = []
    co2_kg_terms = []

    for y in milestone_years:
        w_y = year_weights[y]
        for s in scenarios:
            pi_s = params.scenario_probs[s]
            weight_ys = w_y * pi_s * dt_hr
            for t in range(n_hours):
                key = (y, s, t)
                g_t = g_vars[key]
                qd_t = qd_vars[key]
                c_g = float(grid_price_vec[t])

                opex_grid_terms.append(weight_ys * c_g * g_t)
                opex_deg_terms.append(weight_ys * params.c_deg * qd_t)
                grid_energy_terms.append(weight_ys * g_t)
                co2_kg_terms.append(weight_ys * params.grid_co2_kg_per_kwh * g_t)
                if carbon_price_per_kwh > 0.0:
                    carbon_cost_terms.append(weight_ys * carbon_price_per_kwh * g_t)
                if cfg.allow_load_shedding:
                    shed_cost_terms.append(weight_ys * cfg.voll_per_kwh * shed_vars[key])

    total_cost_expr = (
        capex_expr
        + om_expr
        + pulp.lpSum(opex_grid_terms)
        + pulp.lpSum(opex_deg_terms)
        + pulp.lpSum(carbon_cost_terms)
        + pulp.lpSum(shed_cost_terms)
    )

    if cfg.objective == "min_cost":
        # Eq. (0a): Minimize total discounted system cost (CAPEX + OPEX [+ Carbon])
        prob += total_cost_expr, "Eq0a_MinTotalCost"
    elif cfg.objective == "min_grid_energy":
        # Eq. (0b): Minimize discounted expected Ontario grid electricity drawn (kWh)
        prob += pulp.lpSum(grid_energy_terms) + pulp.lpSum(shed_cost_terms) * 1e6, "Eq0b_MinGridEnergy"
    elif cfg.objective == "min_peak_grid":
        # Eq. (0c): Minimize peak power drawn from Ontario grid (kW)
        prob += g_peak + pulp.lpSum(shed_cost_terms) * 1e6, "Eq0c_MinPeakGrid"
    elif cfg.objective == "min_carbon":
        # Eq. (0d): Minimize discounted expected grid CO2e emissions (kg)
        prob += pulp.lpSum(co2_kg_terms) + pulp.lpSum(shed_cost_terms) * 1e6, "Eq0d_MinCarbon"

    t_build_end = time.perf_counter()

    # -----------------------------------------------------------------------
    # Solve with Primary Solver (Gurobi if licensed/sized, else HiGHS)
    # -----------------------------------------------------------------------
    solver_used, solver = _select_solver(cfg, len(prob.variables()), len(prob.constraints))
    t_solve_start = time.perf_counter()
    prob.solve(solver)
    t_solve_end = time.perf_counter()

    status_str = pulp.LpStatus.get(prob.status, str(prob.status))
    mip_gap = _extract_mip_gap(prob, solver_used)

    if status_str not in ("Optimal", "Not Solved"):
        # Return gracefully on Infeasible/Unbounded without crashing downstream scripts
        return MicrogridSolution(
            status=status_str,
            solver_used=solver_used,
            solve_time_sec=t_solve_end - t_solve_start,
            build_time_sec=t_build_end - t_build_start,
            mip_gap=mip_gap,
            objective_name=cfg.objective,
            objective_value=float("nan"),
            k_pv_kw=float("nan"),
            k_e_kwh=float("nan"),
            k_p_kw=float("nan"),
            b_bess=-1,
            g_peak_kw=float("nan"),
            capex_total_cad=float("nan"),
            capex_pv_cad=float("nan"),
            capex_bess_cad=float("nan"),
            opex_grid_discounted_cad=float("nan"),
            opex_deg_discounted_cad=float("nan"),
            opex_om_discounted_cad=float("nan"),
            carbon_cost_discounted_cad=float("nan"),
            load_shed_cost_discounted_cad=float("nan"),
            total_discounted_cost_cad=float("nan"),
            expected_annual_demand_mwh=float("nan"),
            expected_annual_grid_mwh=float("nan"),
            expected_annual_pv_used_mwh=float("nan"),
            expected_annual_pv_curtailed_mwh=float("nan"),
            expected_annual_bess_discharge_mwh=float("nan"),
            expected_annual_unserved_mwh=float("nan"),
            expected_annual_co2_tonnes=float("nan"),
            lifetime_co2_tonnes=float("nan"),
            pv_self_supply_pct=float("nan"),
            validation_passed=False,
            validation_details={"error": f"Solver finished with status {status_str}"},
            dispatch_df=None,
        )

    # -----------------------------------------------------------------------
    # Extract Primal Values & Compute KPIs
    # -----------------------------------------------------------------------
    k_pv_val = float(pulp.value(k_pv) or 0.0)
    k_e_val = float(pulp.value(k_e) or 0.0)
    k_p_val = float(pulp.value(k_p) or 0.0)
    b_val = int(round(float(pulp.value(b_bess) or 0.0)))

    rows = []
    opex_grid_disc = 0.0
    opex_deg_disc = 0.0
    carbon_cost_disc = 0.0
    shed_cost_disc = 0.0
    lifetime_grid_kwh = 0.0

    # Weighted annual averages (normalized by sum(year_weights) = A_scaled)
    ann_demand_kwh = 0.0
    ann_grid_kwh = 0.0
    ann_pv_used_kwh = 0.0
    ann_pv_avail_kwh = 0.0
    ann_bess_dis_kwh = 0.0
    ann_shed_kwh = 0.0
    peak_grid_observed = 0.0

    horizon_scale = float(config.HOURS_PER_YEAR) / float(n_hours)

    for y in milestone_years:
        w_y = year_weights[y]
        w_y_norm = w_y / a_total
        d_y = data.demand_kw * demand_scales[y]
        for s in scenarios:
            pi_s = params.scenario_probs[s]
            alpha_s = data.pv_cf[:, s - 1]
            disc_w = w_y * pi_s * dt_hr
            ann_w = w_y_norm * pi_s * dt_hr * horizon_scale

            for t in range(n_hours):
                key = (y, s, t)
                g_val = float(pulp.value(g_vars[key]) or 0.0)
                p_val = float(pulp.value(p_vars[key]) or 0.0)
                qc_val = float(pulp.value(qc_vars[key]) or 0.0)
                qd_val = float(pulp.value(qd_vars[key]) or 0.0)
                e_val = float(pulp.value(e_vars[key]) or 0.0)
                d_base_val = float(d_y[t])
                d_eff_val = float(pulp.value(dflex_vars[key]) or 0.0) if cfg.enable_demand_flexibility else d_base_val
                shed_val = float(pulp.value(shed_vars[key]) or 0.0) if cfg.allow_load_shedding else 0.0
                pv_avail_val = float(alpha_s[t]) * k_pv_val

                peak_grid_observed = max(peak_grid_observed, g_val)

                c_g = float(grid_price_vec[t])
                opex_grid_disc += disc_w * c_g * g_val
                opex_deg_disc += disc_w * params.c_deg * qd_val
                carbon_cost_disc += disc_w * carbon_price_per_kwh * g_val
                shed_cost_disc += disc_w * (cfg.voll_per_kwh * shed_val if cfg.allow_load_shedding else 0.0)
                lifetime_grid_kwh += disc_w * g_val

                ann_demand_kwh += ann_w * d_eff_val
                ann_grid_kwh += ann_w * g_val
                ann_pv_used_kwh += ann_w * p_val
                ann_pv_avail_kwh += ann_w * pv_avail_val
                ann_bess_dis_kwh += ann_w * qd_val
                ann_shed_kwh += ann_w * shed_val

                rows.append(
                    {
                        "milestone_year": y,
                        "scenario": s,
                        "t": t,
                        "day_idx": int(day_indices[t]),
                        "tou_price": c_g,
                        "demand_baseline_kw": d_base_val,
                        "demand_effective_kw": d_eff_val,
                        "pv_avail_kw": pv_avail_val,
                        "pv_used_kw": p_val,
                        "pv_curtailed_kw": max(0.0, pv_avail_val - p_val),
                        "grid_kw": g_val,
                        "bess_charge_kw": qc_val,
                        "bess_discharge_kw": qd_val,
                        "bess_soc_kwh": e_val,
                        "unserved_kw": shed_val,
                    }
                )

    dispatch_df = pd.DataFrame(rows)

    capex_pv = params.c_pv * k_pv_val
    capex_bess = params.c_e * k_e_val + params.c_p * k_p_val + params.f_b * b_val
    capex_total = capex_pv + capex_bess
    om_disc = a_total * (params.pv_om_annual * k_pv_val + params.bess_om_annual * k_p_val)
    total_cost_cad = capex_total + om_disc + opex_grid_disc + opex_deg_disc + carbon_cost_disc + shed_cost_disc

    g_peak_val = float(pulp.value(g_peak) or 0.0) if cfg.objective == "min_peak_grid" else peak_grid_observed

    # Annual & 30-year undiscounted/discounted emissions (note: report actual undiscounted
    # annual CO2e and 30-year CO2e cleanly)
    ann_co2_tonnes = (ann_grid_kwh * params.grid_co2_kg_per_kwh) / 1000.0
    lifetime_co2_tonnes = ann_co2_tonnes * params.years

    validation_ok, validation_details = validate_solution(
        dispatch_df=dispatch_df,
        k_pv=k_pv_val,
        k_e=k_e_val,
        k_p=k_p_val,
        b_bess=b_val,
        g_max_vec=g_max_vec,
        pv_cf=data.pv_cf,
        params=params,
        cfg=cfg,
        strict=strict_validation,
    )

    return MicrogridSolution(
        status=status_str,
        solver_used=solver_used,
        solve_time_sec=t_solve_end - t_solve_start,
        build_time_sec=t_build_end - t_build_start,
        mip_gap=mip_gap,
        objective_name=cfg.objective,
        objective_value=float(pulp.value(prob.objective) or 0.0),
        k_pv_kw=k_pv_val,
        k_e_kwh=k_e_val,
        k_p_kw=k_p_val,
        b_bess=b_val,
        g_peak_kw=g_peak_val,
        capex_total_cad=capex_total,
        capex_pv_cad=capex_pv,
        capex_bess_cad=capex_bess,
        opex_grid_discounted_cad=opex_grid_disc,
        opex_deg_discounted_cad=opex_deg_disc,
        opex_om_discounted_cad=om_disc,
        carbon_cost_discounted_cad=carbon_cost_disc,
        load_shed_cost_discounted_cad=shed_cost_disc,
        total_discounted_cost_cad=total_cost_cad,
        expected_annual_demand_mwh=ann_demand_kwh / 1000.0,
        expected_annual_grid_mwh=ann_grid_kwh / 1000.0,
        expected_annual_pv_used_mwh=ann_pv_used_kwh / 1000.0,
        expected_annual_pv_curtailed_mwh=max(0.0, ann_pv_avail_kwh - ann_pv_used_kwh) / 1000.0,
        expected_annual_bess_discharge_mwh=ann_bess_dis_kwh / 1000.0,
        expected_annual_unserved_mwh=ann_shed_kwh / 1000.0,
        expected_annual_co2_tonnes=ann_co2_tonnes,
        lifetime_co2_tonnes=lifetime_co2_tonnes,
        pv_self_supply_pct=(100.0 * ann_pv_used_kwh / ann_demand_kwh) if ann_demand_kwh > 0 else 0.0,
        validation_passed=validation_ok,
        validation_details=validation_details,
        dispatch_df=dispatch_df,
    )


def _slice_data(data: MicrogridData, n_hours: int) -> MicrogridData:
    """Slice MicrogridData to the first `n_hours` for fast sanity testing."""
    return MicrogridData(
        demand_kw=data.demand_kw[:n_hours],
        pv_cf=data.pv_cf[:n_hours, :],
        tou_price=data.tou_price[:n_hours],
        hoep_avg_price=data.hoep_avg_price[:n_hours],
        hoep_latest_price=data.hoep_latest_price[:n_hours],
        tou_tier=data.tou_tier[:n_hours],
        calendar=data.calendar.iloc[:n_hours].reset_index(drop=True),
        monthly_hoep_df=data.monthly_hoep_df,
    )


if __name__ == "__main__":
    from data_loader import load_microgrid_data

    print("Loading UW microgrid data...")
    full_data = load_microgrid_data()
    week_data = _slice_data(full_data, 168)  # 1-week sanity slice

    sanity_cases = [
        ("1-Week Base MILP (binary u)", config.ModelConfig(use_binary_bess_dispatch=True)),
        ("1-Week Relaxed Dispatch (no u)", config.ModelConfig(use_binary_bess_dispatch=False)),
        ("1-Week Forced BESS + Flex", config.ModelConfig(
            use_binary_bess_dispatch=True,
            force_bess_installed=True,
            min_bess_energy_kwh=2000.0,
            enable_demand_flexibility=True,
        )),
    ]

    for label, cfg in sanity_cases:
        sol = solve_microgrid(week_data, cfg=cfg, strict_validation=True)
        print(f"\n--- {label} ---")
        print(f"Status: {sol.status} | Build: {sol.build_time_sec:.2f}s | Solve: {sol.solve_time_sec:.2f}s | Gap: {sol.mip_gap}")
        print(f"K_PV={sol.k_pv_kw:.1f} kW, K_E={sol.k_e_kwh:.1f} kWh, K_P={sol.k_p_kw:.1f} kW, b={sol.b_bess}")
        print(f"Total Discounted Cost: ${sol.total_discounted_cost_cad:,.0f} | Annual CO2e: {sol.expected_annual_co2_tonnes:,.1f} t")
        print(f"Validation Passed: {sol.validation_passed} | Max simul q_c*q_d: {sol.validation_details['max_simultaneous_charge_discharge_kw2']:.2e}")
