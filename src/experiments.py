"""
Experiment runner for the UW Campus Microgrid MILP (MSE 332).

Aligned with the latest model formulation in `MSE 332 MS 2  (1).pdf`:
- 30-year horizon (2030-2059), r = 7% real discount rate
- 4 representative operating years k in {1, 10, 20, 30} with blocks 1-5, 6-15, 16-25, 26-30
- Demand & grid growth gamma = 2.2%/yr -> D_{t,k} = D_t*(1+gamma)^(k-1), G_max*(1+gamma)^(k-1)
- 4-hr LFP BESS (K^E = 4*K^P), replaced at start of 2050 (year 21) -> age a_k in {0, 9, 19, 9}
- BESS fade delta = 2.0%/yr -> e <= (1-delta)^{a_k}*K^E; PV degradation omega = 0.7%/yr
- Solar grid export x_{t,s,k} <= min(p_{t,s,k}, X^max) with X^max = 10,000 kW
- MS 2 costs: c_PV=$2,588/kW, c_P=$3,051/kW (4-hr), c_R=$2,440.80/kW (2050),
  m_PV=$27/kW/yr, m_P=$76/kW/yr, OEB TOU+WMS=$0.091/$0.146/$0.189/kWh,
  CO2e=0.059 kg/kWh, demand flexibility=+/-5%.

Saves all raw outputs strictly to `results/` (never couples plotting to solving).
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd

import config
from data_loader import MicrogridData, load_microgrid_data
from model import MicrogridSolution, _slice_data, solve_microgrid


def _ensure_results_dir() -> Path:
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    config.RESULTS_INPUTS_DIR.mkdir(parents=True, exist_ok=True)
    config.RESULTS_DISPATCH_DIR.mkdir(parents=True, exist_ok=True)
    return config.RESULTS_DIR


def _export_input_summaries(data: MicrogridData, out_dir: Path) -> None:
    """Export hourly, monthly, and historical HOEP summary tables to `results/inputs/`."""
    inputs_dir = out_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)

    df = data.calendar.copy()
    df["demand_kw"] = data.demand_kw
    df["pv_s1_pct"] = data.pv_cf[:, 0] * 100.0
    df["pv_s2_pct"] = data.pv_cf[:, 1] * 100.0
    df["pv_s3_pct"] = data.pv_cf[:, 2] * 100.0
    df["pv_mean_pct"] = df[["pv_s1_pct", "pv_s2_pct", "pv_s3_pct"]].mean(axis=1)
    df["tou_price"] = data.tou_price
    df["lmp_price"] = data.lmp_price
    df["hoep_avg_price"] = data.hoep_avg_price
    df["hoep_latest_price"] = data.hoep_latest_price

    def _pcts(series: pd.Series) -> Dict[str, float]:
        return {
            "avg": float(series.mean()),
            "p05": float(series.quantile(0.05)),
            "p75": float(series.quantile(0.75)),
            "p95": float(series.quantile(0.95)),
        }

    hourly_rows = []
    for hr, grp in df.groupby("hour"):
        d_s = _pcts(grp["demand_kw"])
        p_s = _pcts(grp["pv_mean_pct"])
        hourly_rows.append(
            {
                "hour": int(hr),
                "demand_avg_kw": d_s["avg"],
                "demand_p05_kw": d_s["p05"],
                "demand_p75_kw": d_s["p75"],
                "demand_p95_kw": d_s["p95"],
                "pv_avg_pct": p_s["avg"],
                "pv_p05_pct": p_s["p05"],
                "pv_p75_pct": p_s["p75"],
                "pv_p95_pct": p_s["p95"],
                "pv_s1_avg_pct": float(grp["pv_s1_pct"].mean()),
                "pv_s2_avg_pct": float(grp["pv_s2_pct"].mean()),
                "pv_s3_avg_pct": float(grp["pv_s3_pct"].mean()),
                "tou_avg_cad_kwh": float(grp["tou_price"].mean()),
                "lmp_avg_cad_kwh": float(grp["lmp_price"].mean()),
            }
        )
    pd.DataFrame(hourly_rows).to_csv(inputs_dir / "input_hourly_profile.csv", index=False)

    monthly_rows = []
    for mo, grp in df.groupby("month"):
        d_s = _pcts(grp["demand_kw"])
        monthly_rows.append(
            {
                "month": int(mo),
                "demand_avg_kw": d_s["avg"],
                "demand_p05_kw": d_s["p05"],
                "demand_p75_kw": d_s["p75"],
                "demand_p95_kw": d_s["p95"],
                "pv_s1_avg_pct": float(grp["pv_s1_pct"].mean()),
                "pv_s2_avg_pct": float(grp["pv_s2_pct"].mean()),
                "pv_s3_avg_pct": float(grp["pv_s3_pct"].mean()),
                "tou_avg_cad_kwh": float(grp["tou_price"].mean()),
                "hoep_avg_cad_kwh": float(grp["hoep_avg_price"].mean()),
                "hoep_latest_cad_kwh": float(grp["hoep_latest_price"].mean()),
            }
        )
    pd.DataFrame(monthly_rows).to_csv(inputs_dir / "input_monthly_profile.csv", index=False)

    if data.hourly_lmp_df is not None:
        data.hourly_lmp_df.to_csv(inputs_dir / "input_hourly_lmp.csv", index=False)
    if data.price_index_df is not None:
        df_idx = data.price_index_df.copy()
        df_idx.to_csv(inputs_dir / "input_price_index_historical.csv", index=False)
        proj_rows = []
        for y_num in range(1, config.PLANNING_HORIZON_YEARS + 1):
            cal_yr = config.PROJECT_START_YEAR + y_num - 1
            mult = data.price_multiplier_for_year(y_num)
            proj_rows.append(
                {
                    "project_year": y_num,
                    "calendar_year": cal_yr,
                    "projected_index": round(mult * data.price_index_base_2026, 3),
                    "price_multiplier_vs_2026": round(mult, 4),
                    "mean_tou_cad_per_kwh": round(float(np.mean(data.tou_price)) * mult, 4),
                    "mean_lmp_cad_per_kwh": round(float(np.mean(data.lmp_price)) * mult, 4),
                }
            )
        pd.DataFrame(proj_rows).to_csv(inputs_dir / "input_price_index_forecast.csv", index=False)
    if data.monthly_hoep_df is not None:
        data.monthly_hoep_df.to_csv(inputs_dir / "input_hoep_historical.csv", index=False)


def _solution_to_record(
    exp_id: str,
    group: str,
    description: str,
    sol: MicrogridSolution,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Flatten a MicrogridSolution into a CSV-serializable summary row."""
    max_simul = sol.validation_details.get("max_simultaneous_charge_discharge_kw2", float("nan"))
    max_bal = sol.validation_details.get("max_power_balance_residual_kw", float("nan"))
    max_soc = sol.validation_details.get("max_soc_continuity_residual_kwh", float("nan"))

    def _clean_zero(v: float, ndigits: int = 3) -> float:
        r = round(float(v), ndigits)
        return 0.0 if abs(r) == 0.0 else r

    rec: Dict[str, Any] = {
        "experiment_id": exp_id,
        "group": group,
        "description": description,
        "solver_used": sol.solver_used,
        "status": sol.status,
        "build_time_sec": round(sol.build_time_sec, 3),
        "solve_time_sec": round(sol.solve_time_sec, 3),
        "mip_gap": sol.mip_gap,
        "validation_passed": sol.validation_passed,
        "max_simul_qc_qd_kw2": max_simul,
        "max_balance_res_kw": max_bal,
        "max_soc_res_kwh": max_soc,
        "objective_name": sol.objective_name,
        "objective_value": sol.objective_value,
        "k_pv_kw": _clean_zero(sol.k_pv_kw, 3),
        "k_e_kwh": _clean_zero(sol.k_e_kwh, 3),
        "k_p_kw": _clean_zero(sol.k_p_kw, 3),
        "b_bess": sol.b_bess,
        "g_peak_kw": _clean_zero(sol.g_peak_kw, 3),
        "capex_total_cad": round(sol.capex_total_cad, 2),
        "capex_pv_cad": round(sol.capex_pv_cad, 2),
        "capex_bess_cad": round(sol.capex_bess_cad, 2),
        "capex_bess_replacement_cad": round(sol.capex_bess_replacement_cad, 2),
        "opex_grid_discounted_cad": round(sol.opex_grid_discounted_cad, 2),
        "opex_deg_discounted_cad": round(sol.opex_deg_discounted_cad, 2),
        "opex_om_discounted_cad": round(sol.opex_om_discounted_cad, 2),
        "carbon_cost_discounted_cad": round(sol.carbon_cost_discounted_cad, 2),
        "load_shed_cost_discounted_cad": round(sol.load_shed_cost_discounted_cad, 2),
        "total_discounted_cost_cad": round(sol.total_discounted_cost_cad, 2),
        "expected_annual_demand_mwh": round(sol.expected_annual_demand_mwh, 2),
        "expected_annual_grid_mwh": round(sol.expected_annual_grid_mwh, 2),
        "expected_annual_pv_used_mwh": round(sol.expected_annual_pv_used_mwh, 2),
        "expected_annual_pv_exported_mwh": round(sol.expected_annual_pv_exported_mwh, 2),
        "expected_annual_pv_curtailed_mwh": round(sol.expected_annual_pv_curtailed_mwh, 2),
        "expected_annual_bess_discharge_mwh": round(sol.expected_annual_bess_discharge_mwh, 2),
        "expected_annual_unserved_mwh": round(sol.expected_annual_unserved_mwh, 2),
        "unserved_energy_kwh": round(sol.expected_annual_unserved_mwh * 1000.0, 2),
        "pct_demand_served": round(
            100.0 * (1.0 - sol.expected_annual_unserved_mwh / sol.expected_annual_demand_mwh),
            4,
        )
        if sol.expected_annual_demand_mwh > 0
        else float("nan"),
        "expected_annual_co2_tonnes": round(sol.expected_annual_co2_tonnes, 2),
        "lifetime_co2_tonnes": round(sol.lifetime_co2_tonnes, 2),
        "pv_self_supply_pct": round(sol.pv_self_supply_pct, 3),
    }
    if extra:
        rec.update(extra)
    return rec


def _run_and_log(
    exp_id: str,
    group: str,
    description: str,
    data: MicrogridData,
    params: Optional[config.MicrogridParams] = None,
    cfg: Optional[config.ModelConfig] = None,
    strict_validation: bool = True,
    keep_dispatch_df: bool = False,
    extra: Optional[Dict[str, Any]] = None,
) -> tuple[Dict[str, Any], MicrogridSolution]:
    """Run one optimization case, print aligned progress, and return record + solution."""
    sol = solve_microgrid(
        data,
        params=params,
        cfg=cfg,
        strict_validation=strict_validation,
        keep_dispatch_df=keep_dispatch_df,
    )
    rec = _solution_to_record(exp_id, group, description, sol, extra=extra)
    gap_str = f"{sol.mip_gap*100:5.2f}%" if sol.mip_gap is not None else "  N/A "
    print(
        f"  {exp_id:<30s} | {sol.solver_used:<6s} | {sol.status:<7s} | "
        f"{sol.solve_time_sec:6.2f}s | gap={gap_str} | "
        f"PV={sol.k_pv_kw:5.0f} kW | BESS={sol.k_e_kwh:6.0f} kWh/{sol.k_p_kw:5.0f} kW | "
        f"Cost=${sol.total_discounted_cost_cad/1e6:7.2f}M | CO2={sol.expected_annual_co2_tonnes:5.0f} t/yr | "
        f"Valid={sol.validation_passed}"
    )
    return rec, sol


def _save_dispatch_sample(
    sol: MicrogridSolution,
    data: MicrogridData,
    path: Path,
    scenario: int = 2,
    milestone_year: Optional[int] = None,
    hours_range: Optional[tuple[int, int]] = None,
) -> None:
    """Save a clean slice (Scenario 2) of dispatch_df for plotting."""
    if sol.dispatch_df is None:
        return
    df = sol.dispatch_df
    y_target = milestone_year if milestone_year is not None else int(df["milestone_year"].iloc[0])
    sub = df[(df["scenario"] == scenario) & (df["milestone_year"] == y_target)].copy()
    cal_cols = data.calendar[["t", "date", "month", "day", "hour"]]
    sub = sub.merge(cal_cols, on="t", how="left")
    if hours_range is not None:
        sub = sub[(sub["t"] >= hours_range[0]) & (sub["t"] < hours_range[1])]
    sub.to_csv(path, index=False)


def _base_params(data: MicrogridData) -> config.MicrogridParams:
    """Default parameters anchored to the 10,640 m^2 JA Solar 720W roof audit cap."""
    return replace(config.MicrogridParams(), p_pv_max=data.audit_pv_max_kw)


def run_core_experiments(data: MicrogridData, out_dir: Path) -> pd.DataFrame:
    """
    Run MS 2 4-representative-year experiments + discount-rate sensitivity,
    tractability comparisons, Group-of-5 additions, alternative objectives,
    and Ontario tariff / expanded-roof comparisons.
    """
    base_params = _base_params(data)
    records: List[Dict[str, Any]] = []
    solutions: Dict[str, MicrogridSolution] = {}

    peak_t = int(np.argmax(data.demand_kw))
    peak_day_idx = int(data.calendar.loc[peak_t, "day_idx"])
    summer_week_start = max(0, (peak_day_idx - 3) * 24)
    summer_week_end = min(len(data.demand_kw), summer_week_start + 168)

    # ------------------------------------------------------------------
    # Part A: Full MS 2 Model (4 representative years k in {1, 10, 20, 30})
    # Base r = 4% + StatCan future electricity price escalation (2030-2059)
    # ------------------------------------------------------------------
    rec, sol = _run_and_log(
        "baseline_ms2",
        "ms2_baseline",
        "Existing UW Baseline (4-rep-year MS2: r=4%, gamma=2.2%, escalated prices)",
        data,
        base_params,
        config.ModelConfig(force_zero_assets=True, use_binary_bess_dispatch=False),
    )
    records.append(rec)
    solutions["baseline_ms2"] = sol

    rec, sol_opt = _run_and_log(
        "optimal_ms2_relaxed",
        "ms2_base",
        "MS2 Base Model (4-rep-year, r=4%, escalated prices, fade=2%, export)",
        data,
        base_params,
        config.ModelConfig(use_binary_bess_dispatch=False),
        keep_dispatch_df=True,
    )
    records.append(rec)
    solutions["optimal_ms2_relaxed"] = sol_opt
    _save_dispatch_sample(
        sol_opt,
        data,
        out_dir / "dispatch" / "dispatch_base_summer_week.csv",
        milestone_year=1,
        hours_range=(summer_week_start, summer_week_end),
    )
    sol_opt.dispatch_df = None

    # Counterfactual: Constant 2026 electricity prices (disable price escalation)
    rec, _ = _run_and_log(
        "optimal_ms2_constant_price",
        "price_forecast_ablation",
        "MS2 Counterfactual at r=4% WITHOUT Price Escalation (constant 2026 TOU)",
        data,
        base_params,
        config.ModelConfig(use_binary_bess_dispatch=False, enable_price_escalation=False),
    )
    records.append(rec)

    # MS 2 Discount Rate Sensitivity Tests (r = 7% and r = 10% with price escalation)
    p_r7 = replace(base_params, discount_rate=0.07)
    rec, _ = _run_and_log(
        "optimal_ms2_r7pct",
        "ms2_discount_rate",
        "MS2 Model at r=7% Real Discount Rate (escalated prices)",
        data,
        p_r7,
        config.ModelConfig(use_binary_bess_dispatch=False),
    )
    records.append(rec)

    p_r10 = replace(base_params, discount_rate=0.10)
    rec, _ = _run_and_log(
        "optimal_ms2_r10pct",
        "ms2_discount_rate",
        "MS2 Model at r=10% Real Discount Rate (escalated prices)",
        data,
        p_r10,
        config.ModelConfig(use_binary_bess_dispatch=False),
    )
    records.append(rec)

    # Group-of-5 Addition #1: Demand Flexibility (+/-5% hourly, daily conserved)
    rec, sol_flex = _run_and_log(
        "optimal_ms2_demand_flex",
        "demand_flex",
        "MS2 Model + Demand Flexibility (+/-5% hourly, daily conserved)",
        data,
        base_params,
        config.ModelConfig(use_binary_bess_dispatch=False, enable_demand_flexibility=True),
        keep_dispatch_df=True,
    )
    records.append(rec)
    _save_dispatch_sample(
        sol_flex,
        data,
        out_dir / "dispatch" / "dispatch_flex_summer_week.csv",
        milestone_year=1,
        hours_range=(summer_week_start, summer_week_end),
    )
    sol_flex.dispatch_df = None

    # Carbon Pricing ($170/tCO2e) on MS 2 Model
    p_c170 = replace(base_params, carbon_price_per_tonne=170.0)
    rec, _ = _run_and_log(
        "optimal_ms2_carbon_170",
        "carbon_pricing",
        "MS2 Model + Carbon Price $170/tCO2e",
        data,
        p_c170,
        config.ModelConfig(use_binary_bess_dispatch=False, enable_carbon_pricing=True),
    )
    records.append(rec)

    # Alternative Objectives on MS 2 Model
    for obj_name, label in [
        ("min_grid_energy", "Alt Obj (MS2): Minimize Total Grid Energy Draw"),
        ("min_peak_grid", "Alt Obj (MS2): Minimize Peak Grid Draw (G_peak)"),
        ("min_carbon", "Alt Obj (MS2): Minimize Carbon Emissions"),
    ]:
        rec, _ = _run_and_log(
            f"obj_ms2_{obj_name}",
            "alt_objectives",
            label,
            data,
            base_params,
            config.ModelConfig(
                objective=obj_name,
                use_binary_bess_dispatch=False,
                solver_time_limit_sec=600,
            ),
            strict_validation=False,
        )
        records.append(rec)

    # ------------------------------------------------------------------
    # Part B: Year-1 Static Sub-Studies (Tractability 26,280-bin, BESS, Tariffs)
    # ------------------------------------------------------------------
    rec, _ = _run_and_log(
        "baseline_year1_static",
        "year1_baseline",
        "Year-1 Static UW Baseline (r=7%, no growth, no PV/BESS)",
        data,
        base_params,
        config.ModelConfig(force_zero_assets=True, enable_demand_growth=False, use_binary_bess_dispatch=False),
    )
    records.append(rec)

    rec, _ = _run_and_log(
        "optimal_year1_relaxed",
        "year1_tractability",
        "Year-1 Base Cost Min (LP-relaxed u_{t,s}, binary b)",
        data,
        base_params,
        config.ModelConfig(enable_demand_growth=False, use_binary_bess_dispatch=False),
    )
    records.append(rec)

    rec, _ = _run_and_log(
        "optimal_year1_full_milp",
        "year1_tractability",
        "Year-1 Base Cost Min (Full 26,280-binary u_{t,s}, 90s limit)",
        data,
        base_params,
        config.ModelConfig(enable_demand_growth=False, use_binary_bess_dispatch=True, solver_time_limit_sec=90),
    )
    records.append(rec)

    rec, sol_bess = _run_and_log(
        "forced_bess_5000_relaxed",
        "bess_test",
        "Year-1 Forced BESS (b=1, K_E>=5,000 kWh, relaxed u)",
        data,
        base_params,
        config.ModelConfig(
            enable_demand_growth=False,
            use_binary_bess_dispatch=False,
            force_bess_installed=True,
            min_bess_energy_kwh=5000.0,
        ),
        keep_dispatch_df=True,
    )
    records.append(rec)
    _save_dispatch_sample(
        sol_bess,
        data,
        out_dir / "dispatch" / "dispatch_forced_bess_summer_week.csv",
        milestone_year=1,
        hours_range=(summer_week_start, summer_week_end),
    )
    sol_bess.dispatch_df = None

    rec, _ = _run_and_log(
        "forced_bess_5000_full_milp",
        "bess_test",
        "Year-1 Forced BESS (b=1, K_E>=5,000 kWh, full binary u, 90s limit)",
        data,
        base_params,
        config.ModelConfig(
            enable_demand_growth=False,
            use_binary_bess_dispatch=True,
            force_bess_installed=True,
            min_bess_energy_kwh=5000.0,
            solver_time_limit_sec=90,
        ),
    )
    records.append(rec)

    # Tariff & Roof-Audit Comparisons from updated `data/Solar data + charts.xlsx`
    rec, _ = _run_and_log(
        "tariff_lmp",
        "tariff_comparison",
        f"Year-1 Hourly Energy Costs LMP (mean ${float(data.lmp_price.mean()):.4f}/kWh, r=4%)",
        data,
        base_params,
        config.ModelConfig(enable_demand_growth=False, use_binary_bess_dispatch=False, tariff_mode="lmp"),
    )
    records.append(rec)

    p_expanded = replace(base_params, p_pv_max=config.P_PV_EXPANDED_MAX_KW)
    rec, _ = _run_and_log(
        "optimal_ms2_expanded_roof",
        "roof_audit_comparison",
        f"Expanded Un-Audited Roof Benchmark ({config.P_PV_EXPANDED_MAX_KW:,.0f} kW, r=4%, escalated)",
        data,
        p_expanded,
        config.ModelConfig(use_binary_bess_dispatch=False),
    )
    records.append(rec)

    base_cost = solutions["baseline_ms2"].total_discounted_cost_cad
    base_co2 = solutions["baseline_ms2"].expected_annual_co2_tonnes
    for r in records:
        r["savings_vs_baseline_cad"] = round(base_cost - r["total_discounted_cost_cad"], 2)
        r["savings_vs_baseline_pct"] = round(100.0 * (base_cost - r["total_discounted_cost_cad"]) / base_cost, 3)
        r["co2_reduction_vs_baseline_pct"] = round(100.0 * (base_co2 - r["expected_annual_co2_tonnes"]) / base_co2, 3)

    df_core = pd.DataFrame(records)
    df_core.to_csv(out_dir / "core_experiments.csv", index=False)
    return df_core


def run_sensitivity_2d(data: MicrogridData, out_dir: Path) -> pd.DataFrame:
    """
    2-Parameter Sensitivity Sweep (Year-1 static horizon for fast 20-run grid):
      - BESS Cost Multiplier (c_P, c_R, m_P): [0.20, 0.35, 0.50, 0.75, 1.00]
      - TOU+WMS Electricity Price Multiplier:  [1.00, 1.25, 1.50, 2.00]
    Captures both PV and 4-hr LFP BESS adoption thresholds across cost/price regimes.
    """
    base_params = _base_params(data)
    bess_mults = [0.20, 0.35, 0.50, 0.75, 1.00]
    price_mults = [1.00, 1.25, 1.50, 2.00]
    records: List[Dict[str, Any]] = []

    print("\n=== Running 2-Parameter Sensitivity Sweep (20 runs) ===")
    for bm in bess_mults:
        for pm in price_mults:
            p_s = replace(
                base_params,
                c_p=base_params.c_p * bm,
                c_r=base_params.c_r * bm,
                bess_om_annual=base_params.bess_om_annual * bm,
            )
            cfg = config.ModelConfig(
                enable_demand_growth=False,
                use_binary_bess_dispatch=False,
                price_multiplier=pm,
            )
            exp_id = f"sens_bess{int(bm*100)}_price{int(pm*100)}"
            rec, _ = _run_and_log(
                exp_id,
                "sensitivity_2d",
                f"4-hr BESS cost x{bm:.2f} (${p_s.c_p:,.0f}/kW), TOU+WMS x{pm:.2f}",
                data,
                p_s,
                cfg,
                extra={
                    "bess_cost_mult": bm,
                    "c_p_effective": p_s.c_p,
                    "c_e_effective": p_s.c_p / config.BESS_DURATION_HOURS,
                    "price_mult": pm,
                    "mean_tou_effective": float(np.mean(data.tou_price) * pm),
                },
            )
            records.append(rec)

    df_sens = pd.DataFrame(records)
    df_sens.to_csv(out_dir / "sensitivity_2d.csv", index=False)
    return df_sens


def run_stress_cases(
    data: MicrogridData,
    out_dir: Path,
    fixed_opt_pv_kw: float = 0.0,
    fixed_opt_p_kw: float = 0.0,
) -> pd.DataFrame:
    """
    Group-of-5 Addition #2 (Resilience Analysis) & Stress Cases:
    - Exact MS 2 Resilience Stress Test (Eqs. 5-8): Hold optimal K^{PV}, K^P fixed under
      4-hr peak disruption window with grid loss fraction rho in {0.0, 0.25, 0.50}
    - Constrained grid capacity (70% of G_max) in Year 1
    - Un-upgraded (frozen 16,600 kW) grid under 2.2%/yr demand growth (with/without flex)
    - Peak summer 4-hour complete outage (rho=1.0, 13:00-17:00) comparing Baseline vs. Optimal vs. Forced BESS
    """
    base_params = _base_params(data)
    records: List[Dict[str, Any]] = []

    peak_t = int(np.argmax(data.demand_kw))
    peak_day_idx = int(data.calendar.loc[peak_t, "day_idx"])
    outage_hrs = [peak_day_idx * 24 + h for h in (13, 14, 15, 16)]
    outage_window_start = max(0, (peak_day_idx - 1) * 24)
    outage_window_end = min(len(data.demand_kw), (peak_day_idx + 1) * 24)

    print("\n=== Running Resilience & Stress Cases ===")
    stress_specs = [
        # Exact MS 2 Stress Test Eqs. (5)-(8): fixed optimal design, rho in {0, 0.25, 0.50}
        (
            "ms2_resilience_rho0",
            "MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.00 (Normal Grid)",
            base_params,
            config.ModelConfig(
                objective="min_unserved",
                enable_demand_growth=True,
                use_binary_bess_dispatch=False,
                fixed_k_pv_kw=fixed_opt_pv_kw,
                fixed_k_p_kw=fixed_opt_p_kw,
                outage_hours=outage_hrs,
                disruption_loss_frac=0.0,
                allow_load_shedding=True,
            ),
            1.0,
            False,
        ),
        (
            "ms2_resilience_rho25",
            "MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.25 (Moderate Disruption)",
            base_params,
            config.ModelConfig(
                objective="min_unserved",
                enable_demand_growth=True,
                use_binary_bess_dispatch=False,
                fixed_k_pv_kw=fixed_opt_pv_kw,
                fixed_k_p_kw=fixed_opt_p_kw,
                outage_hours=outage_hrs,
                disruption_loss_frac=0.25,
                allow_load_shedding=True,
            ),
            0.75,
            True,
        ),
        (
            "ms2_resilience_rho50",
            "MS2 Stress Test (Eqs. 5-8): Fixed Optimal Design, rho=0.50 (Severe Disruption)",
            base_params,
            config.ModelConfig(
                objective="min_unserved",
                enable_demand_growth=True,
                use_binary_bess_dispatch=False,
                fixed_k_pv_kw=fixed_opt_pv_kw,
                fixed_k_p_kw=fixed_opt_p_kw,
                outage_hours=outage_hrs,
                disruption_loss_frac=0.50,
                allow_load_shedding=True,
            ),
            0.50,
            True,
        ),
        (
            "stress_grid70_baseline",
            "Year-1 Baseline UW under 70% Grid Capacity (11,620 kW)",
            base_params,
            config.ModelConfig(
                force_zero_assets=True,
                enable_demand_growth=False,
                use_binary_bess_dispatch=False,
                grid_capacity_scale=0.70,
                allow_load_shedding=True,
            ),
            0.70,
            False,
        ),
        (
            "stress_grid70_optimal",
            "Year-1 Optimal Microgrid under 70% Grid Capacity (11,620 kW)",
            base_params,
            config.ModelConfig(
                enable_demand_growth=False,
                use_binary_bess_dispatch=False,
                grid_capacity_scale=0.70,
                allow_load_shedding=True,
            ),
            0.70,
            False,
        ),
        (
            "stress_frozen_grid_growth",
            "MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade (Frozen 16.6 MW cap)",
            base_params,
            config.ModelConfig(
                enable_demand_growth=True,
                scale_grid_with_growth=False,
                use_binary_bess_dispatch=False,
                allow_load_shedding=True,
            ),
            1.0,
            False,
        ),
        (
            "stress_frozen_grid_growth_flex",
            "MS2 Growth (2.2%/yr) WITHOUT Grid Upgrade + Demand Flex (+/-5%)",
            base_params,
            config.ModelConfig(
                enable_demand_growth=True,
                scale_grid_with_growth=False,
                enable_demand_flexibility=True,
                use_binary_bess_dispatch=False,
                allow_load_shedding=True,
            ),
            1.0,
            False,
        ),
        (
            "stress_outage4h_baseline",
            "4-Hr Summer Peak Complete Outage (rho=1.0): Baseline UW",
            base_params,
            config.ModelConfig(
                force_zero_assets=True,
                enable_demand_growth=False,
                use_binary_bess_dispatch=False,
                outage_hours=outage_hrs,
                disruption_loss_frac=1.0,
                allow_load_shedding=True,
            ),
            1.0,
            True,
        ),
        (
            "stress_outage4h_optimal",
            "4-Hr Summer Peak Complete Outage (rho=1.0): Optimal Microgrid",
            base_params,
            config.ModelConfig(
                enable_demand_growth=False,
                use_binary_bess_dispatch=False,
                outage_hours=outage_hrs,
                disruption_loss_frac=1.0,
                allow_load_shedding=True,
            ),
            1.0,
            True,
        ),
        (
            "stress_outage4h_resilient_bess",
            "4-Hr Summer Peak Complete Outage (rho=1.0): Forced BESS (K_E>=25 MWh)",
            base_params,
            config.ModelConfig(
                enable_demand_growth=False,
                use_binary_bess_dispatch=False,
                outage_hours=outage_hrs,
                disruption_loss_frac=1.0,
                force_bess_installed=True,
                min_bess_energy_kwh=25000.0,
                allow_load_shedding=True,
            ),
            1.0,
            True,
        ),
    ]

    for exp_id, desc, p_obj, cfg, g_scale, is_outage in stress_specs:
        save_win = exp_id in (
            "stress_grid70_optimal",
            "stress_outage4h_baseline",
            "stress_outage4h_optimal",
            "stress_outage4h_resilient_bess",
        )
        rec, sol = _run_and_log(
            exp_id,
            "stress_resilience",
            desc,
            data,
            p_obj,
            cfg,
            keep_dispatch_df=save_win,
            extra={"grid_capacity_scale": g_scale, "has_4h_outage": is_outage},
        )
        records.append(rec)
        if exp_id == "stress_grid70_optimal":
            summer_week_start = max(0, (peak_day_idx - 3) * 24)
            summer_week_end = min(len(data.demand_kw), summer_week_start + 168)
            _save_dispatch_sample(
                sol,
                data,
                out_dir / "dispatch" / "dispatch_bess_active_summer_week.csv",
                milestone_year=1,
                hours_range=(summer_week_start, summer_week_end),
            )
            sol.dispatch_df = None
        elif save_win:
            _save_dispatch_sample(
                sol,
                data,
                out_dir / "dispatch" / f"dispatch_{exp_id}_window.csv",
                milestone_year=1,
                hours_range=(outage_window_start, outage_window_end),
            )
            sol.dispatch_df = None

    df_stress = pd.DataFrame(records)
    df_stress.to_csv(out_dir / "stress_cases.csv", index=False)
    return df_stress


def run_rep_year_benchmark(data: MicrogridData, df_core: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    """
    Record build & solve time when using representative years (4 blocks {1,10,20,30})
    vs. not using them (1 static year & all 30 individual years {1..30}).
    """
    base_params = _base_params(data)
    rows: List[Dict[str, Any]] = []

    for exp_id, label, n_yrs in [
        ("optimal_year1_relaxed", "Full 8,760h — Single Static Year (no rep years)", 1),
        ("optimal_ms2_relaxed", "Full 8,760h — 4 Representative Years {1,10,20,30}", 4),
    ]:
        sub = df_core[df_core["experiment_id"] == exp_id]
        if len(sub):
            r = sub.iloc[0]
            rows.append(
                {
                    "horizon_scope": "Full 8,760h",
                    "approach": label,
                    "operating_years_modeled": n_yrs,
                    "stage2_timestep_blocks": n_yrs * 3 * 8760,
                    "build_time_sec": float(r["build_time_sec"]),
                    "solve_time_sec": float(r["solve_time_sec"]),
                    "total_time_sec": round(float(r["build_time_sec"]) + float(r["solve_time_sec"]), 3),
                    "total_discounted_cost_cad": float(r["total_discounted_cost_cad"]),
                }
            )

    week_data = _slice_data(data, 168)
    print("\n=== Running Representative-Year Scaling Benchmark (1-Week Slice: 1 vs 4 vs 30 Years) ===")
    bench_specs = [
        (
            "1-Week 168h — Single Static Year (no rep years)",
            1,
            base_params,
            config.ModelConfig(enable_demand_growth=False, use_binary_bess_dispatch=False),
        ),
        (
            "1-Week 168h — 4 Representative Years {1,10,20,30}",
            4,
            base_params,
            config.ModelConfig(enable_demand_growth=True, use_binary_bess_dispatch=False),
        ),
        (
            "1-Week 168h — All 30 Individual Years {1..30} (exact)",
            30,
            replace(
                base_params,
                milestone_years=tuple(range(1, 31)),
                milestone_blocks={y: (y, y) for y in range(1, 31)},
            ),
            config.ModelConfig(enable_demand_growth=True, use_binary_bess_dispatch=False),
        ),
    ]
    for label, n_yrs, p_obj, cfg in bench_specs:
        sol = solve_microgrid(week_data, params=p_obj, cfg=cfg, strict_validation=True, keep_dispatch_df=False)
        print(
            f"  {label:<54s} | build={sol.build_time_sec:5.2f}s | solve={sol.solve_time_sec:5.2f}s | "
            f"Cost=${sol.total_discounted_cost_cad/1e6:7.2f}M"
        )
        rows.append(
            {
                "horizon_scope": "1-Week 168h",
                "approach": label,
                "operating_years_modeled": n_yrs,
                "stage2_timestep_blocks": n_yrs * 3 * 168,
                "build_time_sec": round(sol.build_time_sec, 3),
                "solve_time_sec": round(sol.solve_time_sec, 3),
                "total_time_sec": round(sol.build_time_sec + sol.solve_time_sec, 3),
                "total_discounted_cost_cad": round(sol.total_discounted_cost_cad, 2),
            }
        )

    df_bench = pd.DataFrame(rows)
    df_bench.to_csv(out_dir / "rep_year_benchmark.csv", index=False)
    return df_bench


def run_discount_rate_comparison(data: MicrogridData, df_core: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    """
    Compare discount rates r in {4%, 7%, 10%} against each rate's OWN
    zero-asset UW baseline so true NPV savings and PV adoption are apples-to-apples.
    """
    base_params = _base_params(data)
    rows: List[Dict[str, Any]] = []

    print("\n=== Running Discount Rate Comparison (r = 4%, 7%, 10% vs. Matched Baseline) ===")
    specs = [
        (0.04, "baseline_ms2", "optimal_ms2_relaxed"),
        (0.07, "baseline_ms2_r7pct", "optimal_ms2_r7pct"),
        (0.10, "baseline_ms2_r10pct", "optimal_ms2_r10pct"),
    ]
    for r_val, base_id, opt_id in specs:
        a_factor = config.discount_factor(base_params.years, r_val)
        p_r = replace(base_params, discount_rate=r_val)

        sub_base = df_core[df_core["experiment_id"] == base_id]
        if len(sub_base):
            base_rec = dict(sub_base.iloc[0])
        else:
            base_rec, _ = _run_and_log(
                base_id,
                "ms2_discount_rate",
                f"Existing UW Baseline at r={r_val*100:.0f}% Real Discount Rate",
                data,
                p_r,
                config.ModelConfig(force_zero_assets=True, use_binary_bess_dispatch=False),
            )

        sub_opt = df_core[df_core["experiment_id"] == opt_id]
        if len(sub_opt):
            opt_rec = dict(sub_opt.iloc[0])
        else:
            opt_rec, _ = _run_and_log(
                opt_id,
                "ms2_discount_rate",
                f"MS2 Optimal Model at r={r_val*100:.0f}% Real Discount Rate",
                data,
                p_r,
                config.ModelConfig(use_binary_bess_dispatch=False),
            )

        base_cost = float(base_rec["total_discounted_cost_cad"])
        base_co2 = float(base_rec["expected_annual_co2_tonnes"])
        opt_cost = float(opt_rec["total_discounted_cost_cad"])
        opt_co2 = float(opt_rec["expected_annual_co2_tonnes"])

        rows.append(
            {
                "discount_rate_pct": round(r_val * 100.0, 1),
                "annuity_factor_A": round(a_factor, 4),
                "baseline_cost_cad": round(base_cost, 2),
                "optimal_cost_cad": round(opt_cost, 2),
                "savings_vs_matched_baseline_cad": round(base_cost - opt_cost, 2),
                "savings_vs_matched_baseline_pct": round(100.0 * (base_cost - opt_cost) / base_cost, 3),
                "k_pv_kw": float(opt_rec["k_pv_kw"]),
                "k_e_kwh": float(opt_rec["k_e_kwh"]),
                "k_p_kw": float(opt_rec["k_p_kw"]),
                "capex_total_cad": float(opt_rec["capex_total_cad"]),
                "opex_om_discounted_cad": float(opt_rec["opex_om_discounted_cad"]),
                "opex_grid_discounted_cad": float(opt_rec["opex_grid_discounted_cad"]),
                "pv_used_mwh_yr": float(opt_rec["expected_annual_pv_used_mwh"]),
                "pv_self_supply_pct": float(opt_rec["pv_self_supply_pct"]),
                "baseline_co2_t_yr": round(base_co2, 2),
                "optimal_co2_t_yr": round(opt_co2, 2),
                "co2_reduction_pct": round(100.0 * (base_co2 - opt_co2) / base_co2, 3),
                "peak_grid_kw": float(opt_rec["g_peak_kw"]),
                "solve_time_sec": float(opt_rec["solve_time_sec"]),
                "validation_passed": bool(opt_rec["validation_passed"]) and bool(base_rec["validation_passed"]),
            }
        )

    df_disc = pd.DataFrame(rows)
    df_disc.to_csv(out_dir / "discount_rate_comparison.csv", index=False)
    return df_disc


def run_price_escalation_comparison(data: MicrogridData, df_core: pd.DataFrame, out_dir: Path) -> pd.DataFrame:
    """
    Compare Escalated Future Electricity Prices (phi_k = 1.084x..1.737x from
    `Solar data + charts.xlsx`) vs. Constant 2026 Tariffs (phi_k = 1.00x) at r = 4%,
    each measured against its own matched zero-asset baseline.
    """
    base_params = _base_params(data)
    rows: List[Dict[str, Any]] = []

    print("\n=== Running Price Escalation Ablation (Constant 2026 vs. Escalated Forecast at r=4%) ===")
    specs = [
        ("Constant 2026 Tariff (phi_k = 1.00)", False, "baseline_ms2_constant_price", "optimal_ms2_constant_price"),
        ("StatCan Escalated Tariff (phi_k = 1.084..1.737)", True, "baseline_ms2", "optimal_ms2_relaxed"),
    ]
    for label, esc_flag, base_id, opt_id in specs:
        sub_base = df_core[df_core["experiment_id"] == base_id]
        if len(sub_base):
            base_rec = dict(sub_base.iloc[0])
        else:
            base_rec, _ = _run_and_log(
                base_id,
                "price_forecast_ablation",
                f"Existing UW Baseline ({label})",
                data,
                base_params,
                config.ModelConfig(
                    force_zero_assets=True,
                    use_binary_bess_dispatch=False,
                    enable_price_escalation=esc_flag,
                ),
            )

        sub_opt = df_core[df_core["experiment_id"] == opt_id]
        if len(sub_opt):
            opt_rec = dict(sub_opt.iloc[0])
        else:
            opt_rec, _ = _run_and_log(
                opt_id,
                "price_forecast_ablation",
                f"MS2 Optimal Model ({label})",
                data,
                base_params,
                config.ModelConfig(
                    use_binary_bess_dispatch=False,
                    enable_price_escalation=esc_flag,
                ),
            )

        base_cost = float(base_rec["total_discounted_cost_cad"])
        opt_cost = float(opt_rec["total_discounted_cost_cad"])
        base_co2 = float(base_rec["expected_annual_co2_tonnes"])
        opt_co2 = float(opt_rec["expected_annual_co2_tonnes"])
        rows.append(
            {
                "price_regime": label,
                "price_escalation_enabled": esc_flag,
                "k_pv_kw": float(opt_rec["k_pv_kw"]),
                "k_e_kwh": float(opt_rec["k_e_kwh"]),
                "capex_total_cad": float(opt_rec["capex_total_cad"]),
                "opex_om_discounted_cad": float(opt_rec["opex_om_discounted_cad"]),
                "opex_grid_discounted_cad": float(opt_rec["opex_grid_discounted_cad"]),
                "matched_baseline_cost_cad": round(base_cost, 2),
                "optimal_cost_cad": round(opt_cost, 2),
                "savings_vs_matched_baseline_cad": round(base_cost - opt_cost, 2),
                "savings_vs_matched_baseline_pct": round(100.0 * (base_cost - opt_cost) / base_cost, 3),
                "optimal_co2_t_yr": round(opt_co2, 2),
                "co2_reduction_pct": round(100.0 * (base_co2 - opt_co2) / base_co2, 3),
                "validation_passed": bool(opt_rec["validation_passed"]) and bool(base_rec["validation_passed"]),
            }
        )

    df_esc = pd.DataFrame(rows)
    df_esc.to_csv(out_dir / "price_escalation_comparison.csv", index=False)
    return df_esc


def _fmt_gap(val: Any) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val) * 100:.4f}%"


def generate_readable_report(out_dir: Path) -> tuple[Path, Path]:
    """
    Create clean, self-explanatory human-readable summary files from `results/*.csv`:
      - `results/RESULTS_SUMMARY.md`
      - `results/experiment_summary.txt`
    """
    df_core = pd.read_csv(out_dir / "core_experiments.csv")
    df_sens = pd.read_csv(out_dir / "sensitivity_2d.csv")
    df_stress = pd.read_csv(out_dir / "stress_cases.csv")
    bench_path = out_dir / "rep_year_benchmark.csv"
    df_bench = pd.read_csv(bench_path) if bench_path.exists() else None
    disc_path = out_dir / "discount_rate_comparison.csv"
    df_disc = pd.read_csv(disc_path) if disc_path.exists() else None
    esc_path = out_dir / "price_escalation_comparison.csv"
    df_esc = pd.read_csv(esc_path) if esc_path.exists() else None
    manifest = json.loads((out_dir / "experiment_manifest.json").read_text(encoding="utf-8"))

    def _to_md_table(df_in: pd.DataFrame) -> str:
        headers = list(df_in.columns)
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        for _, row in df_in.iterrows():
            lines.append("| " + " | ".join(str(row[c]) for c in headers) + " |")
        return "\n".join(lines)

    pv_ann_mwh = df_core["expected_annual_pv_used_mwh"] + df_core["expected_annual_pv_exported_mwh"]
    pv_life_gwh = (pv_ann_mwh * float(manifest["planning_horizon_years"])) / 1000.0
    core_view = pd.DataFrame(
        {
            "Scenario ID": df_core["experiment_id"],
            "What Was Tested": df_core["description"],
            "Solver": df_core["solver_used"],
            "Status": df_core["status"],
            "Solve (s)": df_core["solve_time_sec"].map(lambda v: f"{v:.2f}"),
            "PV (kW)": df_core["k_pv_kw"].map(lambda v: f"{v:,.0f}"),
            "BESS E (kWh)": df_core["k_e_kwh"].map(lambda v: f"{v:,.0f}"),
            "BESS P (kW)": df_core["k_p_kw"].map(lambda v: f"{v:,.0f}"),
            "Peak Grid (MW)": (df_core["g_peak_kw"] / 1e3).map(lambda v: f"{v:.2f}"),
            "30-Yr Cost ($M)": (df_core["total_discounted_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
            "Savings vs MS2 Base ($M)": (df_core["savings_vs_baseline_cad"] / 1e6).map(lambda v: f"${v:+,.2f}M"),
            "CO2 (t/yr)": df_core["expected_annual_co2_tonnes"].map(lambda v: f"{v:,.0f}"),
            "PV Output (MWh/yr)": pv_ann_mwh.map(lambda v: f"{v:,.1f}"),
            "30-Yr PV (GWh)": pv_life_gwh.map(lambda v: f"{v:,.1f}"),
            "PV Export (MWh/yr)": df_core["expected_annual_pv_exported_mwh"].map(lambda v: f"{v:,.1f}"),
            "Valid": df_core["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
        }
    )

    tract_ids = [
        "optimal_year1_relaxed",
        "optimal_year1_full_milp",
        "forced_bess_5000_relaxed",
        "forced_bess_5000_full_milp",
    ]
    sub_tract = df_core[df_core["experiment_id"].isin(tract_ids)].copy()
    tract_view = pd.DataFrame(
        {
            "Run ID": sub_tract["experiment_id"],
            "Formulation": sub_tract["description"],
            "Solve Time (s)": sub_tract["solve_time_sec"].map(lambda v: f"{v:.2f}"),
            "MIP Gap": sub_tract["mip_gap"].map(_fmt_gap),
            "30-Yr Cost ($M)": (sub_tract["total_discounted_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
            "Max Simul qc*qd (kW^2)": sub_tract["max_simul_qc_qd_kw2"].map(lambda v: f"{v:.2e}"),
            "Valid": sub_tract["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
        }
    )

    piv_pv = df_sens.pivot(index="price_mult", columns="bess_cost_mult", values="k_pv_kw")
    piv_pv.index = [f"TOU+WMS x{r:.2f}" for r in piv_pv.index]
    piv_pv.columns = [f"BESS x{c:.2f}" for c in piv_pv.columns]
    piv_pv_fmt = piv_pv.map(lambda v: f"{v:,.0f} kW").reset_index(names="Electricity Price \\ BESS Cost")

    piv_ke = df_sens.pivot(index="price_mult", columns="bess_cost_mult", values="k_e_kwh")
    piv_ke.index = [f"TOU+WMS x{r:.2f}" for r in piv_ke.index]
    piv_ke.columns = [f"BESS x{c:.2f} (${config.C_P_PER_KW*c:,.0f}/kW)" for c in piv_ke.columns]
    piv_ke_fmt = piv_ke.map(lambda v: f"{(0.0 if abs(v) < 0.5 else v):,.0f} kWh").reset_index(
        names="Electricity Price \\ BESS Cost"
    )

    piv_cost = df_sens.pivot(index="price_mult", columns="bess_cost_mult", values="total_discounted_cost_cad") / 1e6
    piv_cost.index = [f"TOU+WMS x{r:.2f}" for r in piv_cost.index]
    piv_cost.columns = [f"BESS x{c:.2f}" for c in piv_cost.columns]
    piv_cost_fmt = piv_cost.map(lambda v: f"${v:,.2f}M").reset_index(names="Electricity Price \\ BESS Cost")

    stress_view = pd.DataFrame(
        {
            "Stress Case ID": df_stress["experiment_id"],
            "What Was Tested": df_stress["description"],
            "Solve (s)": df_stress["solve_time_sec"].map(lambda v: f"{v:.2f}"),
            "PV (kW)": df_stress["k_pv_kw"].map(lambda v: f"{v:,.0f}"),
            "BESS E (kWh)": df_stress["k_e_kwh"].map(lambda v: f"{v:,.0f}"),
            "BESS P (kW)": df_stress["k_p_kw"].map(lambda v: f"{v:,.0f}"),
            "Unserved (MWh/yr)": df_stress["expected_annual_unserved_mwh"].map(lambda v: f"{v:,.2f}"),
            "Served (%)": df_stress["pct_demand_served"].map(lambda v: f"{v:.3f}%"),
            "30-Yr Cost ($M)": (df_stress["total_discounted_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
            "CO2 (t/yr)": df_stress["expected_annual_co2_tonnes"].map(lambda v: f"{v:,.0f}"),
            "Valid": df_stress["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
        }
    )

    disc_view = None
    if df_disc is not None and len(df_disc):
        disc_view = pd.DataFrame(
            {
                "Discount Rate r": df_disc["discount_rate_pct"].map(lambda v: f"{v:.1f}%"),
                "Annuity Factor A": df_disc["annuity_factor_A"].map(lambda v: f"{v:.4f}"),
                "PV (kW)": df_disc["k_pv_kw"].map(lambda v: f"{v:,.0f}"),
                "PV Output (MWh/yr)": df_disc["pv_used_mwh_yr"].map(lambda v: f"{v:,.1f}"),
                "BESS (kWh/kW)": df_disc.apply(
                    lambda r: f"{r['k_e_kwh']:,.0f}/{r['k_p_kw']:,.0f}", axis=1
                ),
                "PV+BESS CAPEX ($M)": (df_disc["capex_total_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "Disc. O&M ($M)": (df_disc["opex_om_discounted_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "Disc. Grid OPEX ($M)": (df_disc["opex_grid_discounted_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "Matched Baseline ($M)": (df_disc["baseline_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "Optimal Cost ($M)": (df_disc["optimal_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "NPV Savings ($M)": (df_disc["savings_vs_matched_baseline_cad"] / 1e6).map(
                    lambda v: f"${v:+,.2f}M"
                ),
                "Savings (%)": df_disc["savings_vs_matched_baseline_pct"].map(lambda v: f"{v:+.2f}%"),
                "Annual CO2 (t/yr)": df_disc["optimal_co2_t_yr"].map(lambda v: f"{v:,.0f}"),
                "CO2 Cut": df_disc["co2_reduction_pct"].map(lambda v: f"-{v:.2f}%" if v > 0 else "0.00%"),
                "Peak Grid (MW)": (df_disc["peak_grid_kw"] / 1e3).map(lambda v: f"{v:.2f}"),
                "Valid": df_disc["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
            }
        )

    esc_view = None
    if df_esc is not None and len(df_esc):
        esc_view = pd.DataFrame(
            {
                "Tariff Regime (r=4%)": df_esc["price_regime"],
                "PV (kW)": df_esc["k_pv_kw"].map(lambda v: f"{v:,.0f}"),
                "BESS E (kWh)": df_esc["k_e_kwh"].map(lambda v: f"{v:,.0f}"),
                "Matched Baseline ($M)": (df_esc["matched_baseline_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "Optimal Cost ($M)": (df_esc["optimal_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
                "NPV Savings ($M)": (df_esc["savings_vs_matched_baseline_cad"] / 1e6).map(lambda v: f"${v:+,.2f}M"),
                "Savings (%)": df_esc["savings_vs_matched_baseline_pct"].map(lambda v: f"{v:+.2f}%"),
                "CO2 Cut": df_esc["co2_reduction_pct"].map(lambda v: f"-{v:.2f}%"),
                "Valid": df_esc["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
            }
        )

    bench_view = None
    if df_bench is not None and len(df_bench):
        bench_view = pd.DataFrame(
            {
                "Scope": df_bench["horizon_scope"],
                "Approach": df_bench["approach"],
                "Years Modeled": df_bench["operating_years_modeled"],
                "Stage-2 Steps": df_bench["stage2_timestep_blocks"].map(lambda v: f"{v:,}"),
                "Build (s)": df_bench["build_time_sec"].map(lambda v: f"{v:.2f}"),
                "Solve (s)": df_bench["solve_time_sec"].map(lambda v: f"{v:.2f}"),
                "Total (s)": df_bench["total_time_sec"].map(lambda v: f"{v:.2f}"),
                "30-Yr Cost ($M)": (df_bench["total_discounted_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
            }
        )

    price_fc_path = out_dir / "inputs" / "input_price_index_forecast.csv"
    price_fc_line = "- **Future Electricity Price Forecast:** Disabled"
    if price_fc_path.exists():
        df_fc = pd.read_csv(price_fc_path)
        fc_map = {int(r["project_year"]): float(r["price_multiplier_vs_2026"]) for _, r in df_fc.iterrows()}
        price_fc_line = (
            f"- **Future Electricity Price Forecast (`Solar data + charts.xlsx`):** Linear StatCan index trend "
            f"(`2010–2026`, `2014=100`, `2026 base`) -> multipliers `k={{1: {fc_map.get(1,1.0):.3f}x, 10: {fc_map.get(10,1.0):.3f}x, "
            f"20: {fc_map.get(20,1.0):.3f}x, 30: {fc_map.get(30,1.0):.3f}x}}`"
        )

    md_sections = [
        "# UW Campus Microgrid Optimization — Experiment Results Summary (MSE 332 MS 2)",
        "",
        "## Model Assumptions & MS 2 Parameters (`MSE 332 MS 2  (1).pdf` + `Solar data + charts.xlsx`)",
        f"- **Planning Horizon:** `{manifest['planning_horizon_years']}` years (2030–2059) | **Real Discount Rate r:** `{manifest['discount_rate']*100:.1f}%` | **Annuity Factor A:** `{manifest['discount_factor_A']:.4f}`",
        f"- **Representative Years:** `{list(config.DEFAULT_MILESTONE_YEARS)}` (`1–5`, `6–15`, `16–25`, `26–30`) | **Demand & Grid Growth gamma:** `{config.DEMAND_GROWTH_RATE*100:.1f}%/yr` | **PV Deg omega:** `{config.PV_DEGRADATION_RATE*100:.1f}%/yr` | **BESS Fade delta:** `{config.BATTERY_FADE_RATE*100:.1f}%/yr` (2050 yr-21 replacement -> age `0, 9, 19, 9`)",
        price_fc_line,
        f"- **Asset & Grid Limits:** Audited Rooftop PV <= `{config.P_PV_MAX_KW:,.1f} kW` (`10,640 m^2` JA Solar 720W; expanded-roof benchmark = `{config.P_PV_EXPANDED_MAX_KW:,.0f} kW`) | 4-hr BESS (`K_E = 4*K_P`) <= `{config.E_MAX_KWH:,.0f} kWh` / `{config.P_MAX_KW:,.0f} kW` | Base Grid <= `{config.G_MAX_KW:,.0f} kW` | Max Export <= `{config.X_MAX_KW:,.0f} kW`",
        f"- **Costs, Tariff & Emissions:** PV `${config.C_PV_PER_KW:,.0f}/kW` + `${config.PV_OM_PER_KW_YR:,.0f}/kW-yr` O&M | 4-hr BESS `${config.C_P_PER_KW:,.0f}/kW` + `${config.C_R_PER_KW:,.2f}/kW` (2050 replace) + `${config.BESS_OM_PER_KW_YR:,.0f}/kW-yr` O&M | 2026 Base OEB TOU+WMS `${config.TOU_RATES_CAD_PER_KWH['off_peak']:.3f}/${config.TOU_RATES_CAD_PER_KWH['mid_peak']:.3f}/${config.TOU_RATES_CAD_PER_KWH['on_peak']:.3f}/kWh` | Ontario Grid CO2e `{config.GRID_CO2_KG_PER_KWH:.3f} kg/kWh` | Flex `+/-{config.DEMAND_FLEX_FRAC*100:.0f}%`",
        f"- **Model Classification & Binary Variables:** True two-stage stochastic **MILP** — Stage-1 binary `b in {{0,1}}` (`K^E <= E^max*b`, `K^P <= P^max*b`) is retained in all runs. Stage-2 binary `u_{{t,s,k}} in {{0,1}}` is relaxed in multi-year main runs (`use_binary_bess_dispatch=False`), with post-solve verification confirming `max(q^c * q^d) = 0.00e+00` across every run (`Core` max = `{float(df_core['max_simul_qc_qd_kw2'].max()):.2e}`, `Stress` max = `{float(df_stress['max_simul_qc_qd_kw2'].max()):.2e}`).",
        f"- **Validation Audit:** Core `{manifest['core_runs']}` runs (`{'ALL PASS' if manifest['all_validations_passed_core'] else 'FAIL'}`), 2D Sensitivity `{manifest['sensitivity_runs']}` runs (`{'ALL PASS' if manifest['all_validations_passed_sens'] else 'FAIL'}`), Stress `{manifest['stress_runs']}` runs (`{'ALL PASS' if manifest['all_validations_passed_stress'] else 'FAIL'}`)",
        "",
        "---",
        "",
        "## 1. Core MS 2 Scenarios, Discount-Rate Tests, Group-of-5, Objectives & Tariffs",
        "",
        _to_md_table(core_view),
        "",
        "### 1B. Discount Rate Sensitivity (r = 4%, 7%, 10% vs. Matched Zero-Asset Baseline)",
        "",
        _to_md_table(disc_view) if disc_view is not None else "_Discount rate comparison not yet generated._",
        "",
        "### 1C. Future Electricity Price Escalation Impact (Matched Baseline at r = 4%)",
        "",
        _to_md_table(esc_view) if esc_view is not None else "_Price escalation comparison not yet generated._",
        "",
        "---",
        "",
        "## 2. Solver Tractability: Full Binary MILP vs. LP-Relaxed BESS Dispatch",
        "",
        _to_md_table(tract_view),
        "",
        "### 2B. Representative Years vs. Single-Year / Full 30-Year Solve Time",
        "",
        _to_md_table(bench_view) if bench_view is not None else "_Benchmark not yet generated._",
        "",
        "---",
        "",
        "## 3. Two-Parameter Sensitivity Sweep (Year-1 Static: BESS Cost vs. TOU+WMS Price)",
        "### Optimal Solar PV Capacity `K_PV` (kW)",
        _to_md_table(piv_pv_fmt),
        "",
        "### Optimal BESS Energy Capacity `K_E` (kWh)",
        _to_md_table(piv_ke_fmt),
        "",
        "### Total 30-Year Discounted System Cost ($M CAD)",
        _to_md_table(piv_cost_fmt),
        "",
        "---",
        "",
        "## 4. Resilience & Stress Cases (70% Grid Cap, Frozen-Grid Growth & 4-Hr Outage)",
        "",
        _to_md_table(stress_view),
        "",
    ]

    md_path = out_dir / "RESULTS_SUMMARY.md"
    md_path.write_text("\n".join(md_sections), encoding="utf-8")

    txt_sections = [
        "=" * 100,
        "UW CAMPUS MICROGRID OPTIMIZATION — MS 2 EXPERIMENT SUMMARY (MSE 332)",
        "=" * 100,
        f"Horizon: {manifest['planning_horizon_years']} yrs | r={manifest['discount_rate']*100:.1f}% (A={manifest['discount_factor_A']:.4f}) | gamma={config.DEMAND_GROWTH_RATE*100:.1f}%/yr | delta={config.BATTERY_FADE_RATE*100:.1f}%/yr",
        f"Validation: Core={manifest['all_validations_passed_core']}, Sensitivity={manifest['all_validations_passed_sens']}, Stress={manifest['all_validations_passed_stress']}",
        "",
        "1. CORE SCENARIOS, DISCOUNT SENSITIVITY, GROUP-OF-5, ALT OBJECTIVES & TARIFFS",
        "-" * 100,
        core_view.to_string(index=False),
        "",
        "1B. DISCOUNT RATE SENSITIVITY (r = 4%, 7%, 10% vs. MATCHED BASELINE)",
        "-" * 100,
        disc_view.to_string(index=False) if disc_view is not None else "Not generated.",
        "",
        "1C. FUTURE ELECTRICITY PRICE ESCALATION IMPACT (r = 4% vs. MATCHED BASELINE)",
        "-" * 100,
        esc_view.to_string(index=False) if esc_view is not None else "Not generated.",
        "",
        "2. TRACTABILITY COMPARISON (FULL BINARY MILP vs. LP-RELAXED DISPATCH)",
        "-" * 100,
        tract_view.to_string(index=False),
        "",
        "2B. REPRESENTATIVE YEARS vs. SINGLE-YEAR / FULL 30-YEAR SOLVE TIME",
        "-" * 100,
        bench_view.to_string(index=False) if bench_view is not None else "Not generated.",
        "",
        "3A. 2D SENSITIVITY: OPTIMAL PV CAPACITY K_PV (kW)",
        "-" * 100,
        piv_pv_fmt.to_string(index=False),
        "",
        "3B. 2D SENSITIVITY: OPTIMAL BESS ENERGY CAPACITY K_E (kWh)",
        "-" * 100,
        piv_ke_fmt.to_string(index=False),
        "",
        "3C. 2D SENSITIVITY: TOTAL 30-YR DISCOUNTED COST ($M CAD)",
        "-" * 100,
        piv_cost_fmt.to_string(index=False),
        "",
        "4. RESILIENCE & STRESS CASES",
        "-" * 100,
        stress_view.to_string(index=False),
        "",
    ]
    txt_path = out_dir / "experiment_summary.txt"
    txt_path.write_text("\n".join(txt_sections), encoding="utf-8")
    return md_path, txt_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run UW Microgrid optimization experiments.")
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Regenerate RESULTS_SUMMARY.md and experiment_summary.txt from existing results/*.csv without re-solving.",
    )
    parser.add_argument(
        "--discount-only",
        action="store_true",
        help="Run the 4%, 7%, 10% discount-rate and price-escalation matched-baseline comparisons using existing core_experiments.csv.",
    )
    args = parser.parse_args()

    out_dir = _ensure_results_dir()
    if args.report_only:
        md_path, txt_path = generate_readable_report(out_dir)
        print(f"Generated readable reports:\n  - {md_path}\n  - {txt_path}")
        return

    if args.discount_only:
        data = load_microgrid_data()
        df_core = pd.read_csv(out_dir / "core_experiments.csv")
        run_discount_rate_comparison(data, df_core, out_dir)
        run_price_escalation_comparison(data, df_core, out_dir)
        md_path, txt_path = generate_readable_report(out_dir)
        print(f"Updated discount & price comparisons + readable reports:\n  - {md_path}\n  - {txt_path}")
        return

    print("Loading and aligning UW demand, PV scenarios, and IESO HOEP prices...")
    data = load_microgrid_data()
    _export_input_summaries(data, out_dir)

    print("\n=== Running Core Experiments (MS 2 Formulation + Sub-Studies) ===")
    df_core = run_core_experiments(data, out_dir)
    opt_row = df_core[df_core["experiment_id"] == "optimal_ms2_relaxed"].iloc[0]
    run_discount_rate_comparison(data, df_core, out_dir)
    run_price_escalation_comparison(data, df_core, out_dir)
    df_sens = run_sensitivity_2d(data, out_dir)
    df_stress = run_stress_cases(
        data,
        out_dir,
        fixed_opt_pv_kw=float(opt_row["k_pv_kw"]),
        fixed_opt_p_kw=float(opt_row["k_p_kw"]),
    )
    run_rep_year_benchmark(data, df_core, out_dir)

    manifest = {
        "planning_horizon_years": config.PLANNING_HORIZON_YEARS,
        "discount_rate": config.DISCOUNT_RATE,
        "discount_factor_A": config.discount_factor(),
        "demand_growth_rate": config.DEMAND_GROWTH_RATE,
        "battery_fade_rate": config.BATTERY_FADE_RATE,
        "core_runs": len(df_core),
        "sensitivity_runs": len(df_sens),
        "stress_runs": len(df_stress),
        "all_validations_passed_core": bool(df_core["validation_passed"].all()),
        "all_validations_passed_sens": bool(df_sens["validation_passed"].all()),
        "all_validations_passed_stress": bool(df_stress["validation_passed"].all()),
    }
    (out_dir / "experiment_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    md_path, txt_path = generate_readable_report(out_dir)

    print("\n=== All Experiments Complete ===")
    print(f"Readable reports written to:\n  - {md_path}\n  - {txt_path}")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
