"""
Experiment runner for the UW Campus Microgrid MILP (MSE 332).

Executes all required studies and saves raw outputs strictly to `results/`:
1. Input profile summaries (hourly, monthly, historical IESO HOEP)
2. Baseline comparison (existing UW system)
3. Base MILP vs. LP-relaxed tractability comparison (unconstrained & forced BESS)
4. Alternative objectives (min_cost, min_grid_energy, min_peak_grid, min_carbon)
5. Group-of-5 additions: Demand Flexibility & Grid Resilience / Outage analysis
6. Annual Demand Growth & Carbon Pricing ($80 and $170 / tCO2e)
7. Tariff comparison: Ontario OEB TOU vs. IESO Monthly HOEP (`Solar data + charts.xlsx`)
8. 2-Parameter Sensitivity Sweep (BESS Capital Cost x Electricity Price)
9. Future High-Demand + Constrained-Grid Stress Cases
10. Representative hourly dispatch slices for visualization in `plots.py`

Never couples plotting to solving: `plots.py` reads exclusively from `results/`.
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
from model import MicrogridSolution, solve_microgrid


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
    df["hoep_avg_price"] = data.hoep_avg_price
    df["hoep_latest_price"] = data.hoep_latest_price

    def _pcts(series: pd.Series) -> Dict[str, float]:
        return {
            "avg": float(series.mean()),
            "p05": float(series.quantile(0.05)),
            "p75": float(series.quantile(0.75)),
            "p95": float(series.quantile(0.95)),
        }

    # Hourly (1..24) profile percentiles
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
            }
        )
    pd.DataFrame(hourly_rows).to_csv(inputs_dir / "input_hourly_profile.csv", index=False)

    # Monthly (1..12) profile percentiles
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
        "k_pv_kw": round(sol.k_pv_kw, 3),
        "k_e_kwh": round(sol.k_e_kwh, 3),
        "k_p_kw": round(sol.k_p_kw, 3),
        "b_bess": sol.b_bess,
        "g_peak_kw": round(sol.g_peak_kw, 3),
        "capex_total_cad": round(sol.capex_total_cad, 2),
        "capex_pv_cad": round(sol.capex_pv_cad, 2),
        "capex_bess_cad": round(sol.capex_bess_cad, 2),
        "opex_grid_discounted_cad": round(sol.opex_grid_discounted_cad, 2),
        "opex_deg_discounted_cad": round(sol.opex_deg_discounted_cad, 2),
        "carbon_cost_discounted_cad": round(sol.carbon_cost_discounted_cad, 2),
        "load_shed_cost_discounted_cad": round(sol.load_shed_cost_discounted_cad, 2),
        "total_discounted_cost_cad": round(sol.total_discounted_cost_cad, 2),
        "expected_annual_demand_mwh": round(sol.expected_annual_demand_mwh, 2),
        "expected_annual_grid_mwh": round(sol.expected_annual_grid_mwh, 2),
        "expected_annual_pv_used_mwh": round(sol.expected_annual_pv_used_mwh, 2),
        "expected_annual_pv_curtailed_mwh": round(sol.expected_annual_pv_curtailed_mwh, 2),
        "expected_annual_bess_discharge_mwh": round(sol.expected_annual_bess_discharge_mwh, 2),
        "expected_annual_unserved_mwh": round(sol.expected_annual_unserved_mwh, 2),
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
    extra: Optional[Dict[str, Any]] = None,
) -> tuple[Dict[str, Any], MicrogridSolution]:
    """Run one optimization case, print formatted progress, and return record + solution."""
    sol = solve_microgrid(data, params=params, cfg=cfg, strict_validation=strict_validation)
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
    """Save a clean slice (or Scenario 2 full year/sample) of dispatch_df for plotting."""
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


def run_core_experiments(data: MicrogridData, out_dir: Path) -> pd.DataFrame:
    """Run baseline, tractability, alt objectives, Group-of-5, carbon, and tariff experiments."""
    base_params = config.MicrogridParams()
    records: List[Dict[str, Any]] = []
    solutions: Dict[str, MicrogridSolution] = {}

    # Identify peak summer day and representative winter week for dispatch exports
    peak_t = int(np.argmax(data.demand_kw))
    peak_day_idx = int(data.calendar.loc[peak_t, "day_idx"])
    summer_week_start = max(0, (peak_day_idx - 3) * 24)
    summer_week_end = min(len(data.demand_kw), summer_week_start + 168)

    # 1. Existing UW Baseline
    rec, sol = _run_and_log(
        "baseline_existing_uw",
        "baseline",
        "Existing UW System (K_PV=0, K_E=0, K_P=0)",
        data,
        base_params,
        config.ModelConfig(force_zero_assets=True, use_binary_bess_dispatch=False),
    )
    records.append(rec)
    solutions["baseline_existing_uw"] = sol

    # 2. Base Optimal (Relaxed vs. Full Binary MILP Tractability)
    rec, sol = _run_and_log(
        "optimal_base_relaxed",
        "base_tractability",
        "Base Cost Min (LP-relaxed u_{t,s}, binary b)",
        data,
        base_params,
        config.ModelConfig(use_binary_bess_dispatch=False),
    )
    records.append(rec)
    solutions["optimal_base_relaxed"] = sol
    _save_dispatch_sample(sol, data, out_dir / "dispatch" / "dispatch_base_summer_week.csv", hours_range=(summer_week_start, summer_week_end))

    rec, sol = _run_and_log(
        "optimal_base_full_milp",
        "base_tractability",
        "Base Cost Min (Full binary u_{t,s}, 90s limit)",
        data,
        base_params,
        config.ModelConfig(use_binary_bess_dispatch=True, solver_time_limit_sec=90),
    )
    records.append(rec)

    # 3. Non-Zero BESS Test (Forced b=1, K_E >= 5,000 kWh) - Relaxed vs Full MILP
    rec, sol = _run_and_log(
        "forced_bess_5000_relaxed",
        "bess_test",
        "Forced BESS (b=1, K_E >= 5,000 kWh, relaxed u)",
        data,
        base_params,
        config.ModelConfig(
            use_binary_bess_dispatch=False,
            force_bess_installed=True,
            min_bess_energy_kwh=5000.0,
        ),
    )
    records.append(rec)
    _save_dispatch_sample(sol, data, out_dir / "dispatch" / "dispatch_forced_bess_summer_week.csv", hours_range=(summer_week_start, summer_week_end))

    rec, _ = _run_and_log(
        "forced_bess_5000_full_milp",
        "bess_test",
        "Forced BESS (b=1, K_E >= 5,000 kWh, full binary u, 90s limit)",
        data,
        base_params,
        config.ModelConfig(
            use_binary_bess_dispatch=True,
            force_bess_installed=True,
            min_bess_energy_kwh=5000.0,
            solver_time_limit_sec=90,
        ),
    )
    records.append(rec)

    # 4. Group-of-5 Addition #1: Demand Flexibility (+/- 10% hourly, daily conservation)
    rec, sol = _run_and_log(
        "optimal_demand_flex",
        "demand_flex",
        "Base Cost Min + Demand Flexibility (+/-10% daily conserved)",
        data,
        base_params,
        config.ModelConfig(use_binary_bess_dispatch=False, enable_demand_flexibility=True),
    )
    records.append(rec)
    _save_dispatch_sample(sol, data, out_dir / "dispatch" / "dispatch_flex_summer_week.csv", hours_range=(summer_week_start, summer_week_end))

    # 5. Annual Demand Growth (1.5%/yr across milestone years 1, 10, 20, 30)
    rec, _ = _run_and_log(
        "baseline_demand_growth",
        "demand_growth",
        "Existing UW Baseline + 1.5%/yr Demand Growth (shedding allowed)",
        data,
        base_params,
        config.ModelConfig(
            force_zero_assets=True,
            use_binary_bess_dispatch=False,
            enable_demand_growth=True,
            allow_load_shedding=True,
        ),
    )
    records.append(rec)

    rec, _ = _run_and_log(
        "optimal_demand_growth",
        "demand_growth",
        "Optimal Microgrid + 1.5%/yr Demand Growth (years 1,10,20,30)",
        data,
        base_params,
        config.ModelConfig(
            use_binary_bess_dispatch=False,
            enable_demand_growth=True,
            allow_load_shedding=True,
        ),
    )
    records.append(rec)

    rec, _ = _run_and_log(
        "optimal_growth_and_flex",
        "demand_growth",
        "Optimal Microgrid + 1.5%/yr Growth + Demand Flexibility",
        data,
        base_params,
        config.ModelConfig(
            use_binary_bess_dispatch=False,
            enable_demand_growth=True,
            enable_demand_flexibility=True,
            allow_load_shedding=True,
        ),
    )
    records.append(rec)

    # 6. Carbon Pricing Scenarios ($80/tCO2e and $170/tCO2e)
    for c_price in (80.0, 170.0):
        p_carb = replace(base_params, carbon_price_per_tonne=c_price)
        rec, _ = _run_and_log(
            f"optimal_carbon_{int(c_price)}",
            "carbon_pricing",
            f"Cost Min + Carbon Price ${int(c_price)}/tCO2e",
            data,
            p_carb,
            config.ModelConfig(use_binary_bess_dispatch=False, enable_carbon_pricing=True),
        )
        records.append(rec)

    # 7. Alternative Objectives
    for obj_name, label, use_bin in [
        ("min_grid_energy", "Alt Objective: Minimize Total Grid Energy Draw", False),
        ("min_peak_grid", "Alt Objective: Minimize Peak Grid Draw (G_peak)", True),
        ("min_carbon", "Alt Objective: Minimize Carbon Emissions", False),
    ]:
        rec, _ = _run_and_log(
            f"obj_{obj_name}",
            "alt_objectives",
            label,
            data,
            base_params,
            config.ModelConfig(
                objective=obj_name,
                use_binary_bess_dispatch=use_bin,
                solver_time_limit_sec=120 if use_bin else 600,
            ),
            strict_validation=False,
        )
        records.append(rec)

    # 8. Tariff Comparison using `Solar data + charts.xlsx` IESO Monthly HOEP
    for t_mode, desc in [
        ("hoep_avg", "Tariff Comparison: IESO 2020-2025 Monthly Avg HOEP ($0.0322/kWh)"),
        ("hoep_latest", "Tariff Comparison: IESO 2024-2025 Latest Monthly HOEP ($0.0421/kWh)"),
    ]:
        rec, _ = _run_and_log(
            f"tariff_{t_mode}",
            "tariff_comparison",
            desc,
            data,
            base_params,
            config.ModelConfig(use_binary_bess_dispatch=False, tariff_mode=t_mode),
        )
        records.append(rec)

    # Compute savings & CO2 reduction vs. Baseline Existing UW
    base_cost = solutions["baseline_existing_uw"].total_discounted_cost_cad
    base_co2 = solutions["baseline_existing_uw"].expected_annual_co2_tonnes
    for r in records:
        r["savings_vs_baseline_cad"] = round(base_cost - r["total_discounted_cost_cad"], 2)
        r["savings_vs_baseline_pct"] = round(100.0 * (base_cost - r["total_discounted_cost_cad"]) / base_cost, 3)
        r["co2_reduction_vs_baseline_pct"] = round(100.0 * (base_co2 - r["expected_annual_co2_tonnes"]) / base_co2, 3)

    df_core = pd.DataFrame(records)
    df_core.to_csv(out_dir / "core_experiments.csv", index=False)
    return df_core


def run_sensitivity_2d(data: MicrogridData, out_dir: Path) -> pd.DataFrame:
    """
    2-Parameter Sensitivity Sweep:
      - BESS Capital Cost Multiplier (c_E, c_P, F_B): [0.20, 0.35, 0.50, 0.75, 1.00]
      - TOU Electricity Price Multiplier:            [0.75, 1.00, 1.50, 2.00]
    """
    base_params = config.MicrogridParams()
    bess_mults = [0.20, 0.35, 0.50, 0.75, 1.00]
    price_mults = [0.75, 1.00, 1.50, 2.00]
    records: List[Dict[str, Any]] = []

    print("\n=== Running 2-Parameter Sensitivity Sweep (20 runs) ===")
    for bm in bess_mults:
        for pm in price_mults:
            p_s = replace(
                base_params,
                c_e=base_params.c_e * bm,
                c_p=base_params.c_p * bm,
                f_b=base_params.f_b * bm,
            )
            cfg = config.ModelConfig(use_binary_bess_dispatch=False, price_multiplier=pm)
            exp_id = f"sens_bess{int(bm*100)}_price{int(pm*100)}"
            rec, _ = _run_and_log(
                exp_id,
                "sensitivity_2d",
                f"BESS cost x{bm:.2f}, TOU price x{pm:.2f}",
                data,
                p_s,
                cfg,
                extra={
                    "bess_cost_mult": bm,
                    "c_e_effective": p_s.c_e,
                    "price_mult": pm,
                    "mean_tou_effective": float(np.mean(data.tou_price) * pm),
                },
            )
            records.append(rec)

    df_sens = pd.DataFrame(records)
    df_sens.to_csv(out_dir / "sensitivity_2d.csv", index=False)
    return df_sens


def run_stress_cases(data: MicrogridData, out_dir: Path) -> pd.DataFrame:
    """
    Group-of-5 Addition #2 (Resilience Analysis) & Stress Cases:
    - Constrained grid capacity (70% of G_max = 11,620 kW) in Year 1 & future demand growth
    - Peak summer 4-hour provincial grid outage (13:00-17:00 on peak load day)
    """
    base_params = config.MicrogridParams()
    records: List[Dict[str, Any]] = []

    peak_t = int(np.argmax(data.demand_kw))
    peak_day_idx = int(data.calendar.loc[peak_t, "day_idx"])
    # 4-hour afternoon outage window (13:00-17:00 = hours 14..17 -> offsets 13, 14, 15, 16)
    outage_hrs = [peak_day_idx * 24 + h for h in (13, 14, 15, 16)]
    outage_window_start = max(0, (peak_day_idx - 1) * 24)
    outage_window_end = min(len(data.demand_kw), (peak_day_idx + 1) * 24)

    print("\n=== Running Resilience & Stress Cases ===")
    stress_specs = [
        (
            "stress_grid70_baseline",
            "Baseline UW under 70% Grid Capacity (11,620 kW)",
            base_params,
            config.ModelConfig(
                force_zero_assets=True,
                use_binary_bess_dispatch=False,
                grid_capacity_scale=0.70,
                allow_load_shedding=True,
            ),
            0.70,
            False,
        ),
        (
            "stress_grid70_optimal",
            "Optimal Microgrid under 70% Grid Capacity (11,620 kW)",
            base_params,
            config.ModelConfig(
                use_binary_bess_dispatch=False,
                grid_capacity_scale=0.70,
                allow_load_shedding=True,
            ),
            0.70,
            False,
        ),
        (
            "stress_grid70_growth",
            "Optimal Microgrid: 70% Grid Cap + 1.5%/yr Demand Growth",
            base_params,
            config.ModelConfig(
                use_binary_bess_dispatch=False,
                grid_capacity_scale=0.70,
                enable_demand_growth=True,
                allow_load_shedding=True,
            ),
            0.70,
            False,
        ),
        (
            "stress_grid70_growth_flex",
            "Optimal Microgrid: 70% Grid Cap + 1.5%/yr Growth + Demand Flex",
            base_params,
            config.ModelConfig(
                use_binary_bess_dispatch=False,
                grid_capacity_scale=0.70,
                enable_demand_growth=True,
                enable_demand_flexibility=True,
                allow_load_shedding=True,
            ),
            0.70,
            False,
        ),
        (
            "stress_outage4h_baseline",
            "4-Hr Summer Peak Grid Outage: Baseline UW",
            base_params,
            config.ModelConfig(
                force_zero_assets=True,
                use_binary_bess_dispatch=False,
                outage_hours=outage_hrs,
                allow_load_shedding=True,
            ),
            1.0,
            True,
        ),
        (
            "stress_outage4h_optimal",
            "4-Hr Summer Peak Grid Outage: Optimal Microgrid (VOLL=$10/kWh)",
            base_params,
            config.ModelConfig(
                use_binary_bess_dispatch=False,
                outage_hours=outage_hrs,
                allow_load_shedding=True,
            ),
            1.0,
            True,
        ),
        (
            "stress_outage4h_resilient_bess",
            "4-Hr Summer Peak Grid Outage: Forced Resilient BESS (K_E>=25 MWh)",
            base_params,
            config.ModelConfig(
                use_binary_bess_dispatch=False,
                outage_hours=outage_hrs,
                force_bess_installed=True,
                min_bess_energy_kwh=25000.0,
                allow_load_shedding=True,
            ),
            1.0,
            True,
        ),
    ]

    for exp_id, desc, p_obj, cfg, g_scale, is_outage in stress_specs:
        rec, sol = _run_and_log(
            exp_id,
            "stress_resilience",
            desc,
            data,
            p_obj,
            cfg,
            extra={"grid_capacity_scale": g_scale, "has_4h_outage": is_outage},
        )
        records.append(rec)
        if exp_id in ("stress_outage4h_baseline", "stress_outage4h_optimal", "stress_outage4h_resilient_bess"):
            _save_dispatch_sample(
                sol,
                data,
                out_dir / "dispatch" / f"dispatch_{exp_id}_window.csv",
                hours_range=(outage_window_start, outage_window_end),
            )

    df_stress = pd.DataFrame(records)
    df_stress.to_csv(out_dir / "stress_cases.csv", index=False)
    return df_stress


def _fmt_gap(val: Any) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{float(val) * 100:.4f}%"


def generate_readable_report(out_dir: Path) -> tuple[Path, Path]:
    """
    Create clean, self-explanatory human-readable summary files from `results/*.csv`:
      - `results/RESULTS_SUMMARY.md`  (GitHub-flavored Markdown tables & explanations)
      - `results/experiment_summary.txt` (Plain-text formatted tables for quick reading)
    """
    df_core = pd.read_csv(out_dir / "core_experiments.csv")
    df_sens = pd.read_csv(out_dir / "sensitivity_2d.csv")
    df_stress = pd.read_csv(out_dir / "stress_cases.csv")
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

    # 1. Core scenarios view
    core_view = pd.DataFrame(
        {
            "Scenario ID": df_core["experiment_id"],
            "What Was Tested": df_core["description"],
            "Solver": df_core["solver_used"] if "solver_used" in df_core.columns else "highs",
            "Status": df_core["status"],
            "Solve (s)": df_core["solve_time_sec"].map(lambda v: f"{v:.2f}"),
            "PV (kW)": df_core["k_pv_kw"].map(lambda v: f"{v:,.0f}"),
            "BESS E (kWh)": df_core["k_e_kwh"].map(lambda v: f"{v:,.0f}"),
            "BESS P (kW)": df_core["k_p_kw"].map(lambda v: f"{v:,.0f}"),
            "Peak Grid (MW)": (df_core["g_peak_kw"] / 1e3).map(lambda v: f"{v:.2f}"),
            "30-Yr Cost ($M)": (df_core["total_discounted_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
            "Savings vs Base ($M)": (df_core["savings_vs_baseline_cad"] / 1e6).map(lambda v: f"${v:+,.2f}M"),
            "CO2 (t/yr)": df_core["expected_annual_co2_tonnes"].map(lambda v: f"{v:,.0f}"),
            "CO2 Red (%)": df_core["co2_reduction_vs_baseline_pct"].map(lambda v: f"{v:+.1f}%"),
            "Valid": df_core["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
        }
    )

    # 2. Tractability comparison table
    tract_ids = [
        "optimal_base_relaxed",
        "optimal_base_full_milp",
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

    # 3. 2D sensitivity pivoted matrices
    piv_ke = df_sens.pivot(index="price_mult", columns="bess_cost_mult", values="k_e_kwh")
    piv_ke.index = [f"TOU x{r:.2f}" for r in piv_ke.index]
    piv_ke.columns = [f"BESS x{c:.2f} (${config.C_E_PER_KWH*c:,.0f}/kWh)" for c in piv_ke.columns]
    piv_ke_fmt = piv_ke.map(lambda v: f"{v:,.0f} kWh").reset_index(names="Electricity Price \\ BESS Cost")

    piv_cost = df_sens.pivot(index="price_mult", columns="bess_cost_mult", values="total_discounted_cost_cad") / 1e6
    piv_cost.index = [f"TOU x{r:.2f}" for r in piv_cost.index]
    piv_cost.columns = [f"BESS x{c:.2f}" for c in piv_cost.columns]
    piv_cost_fmt = piv_cost.map(lambda v: f"${v:,.2f}M").reset_index(names="Electricity Price \\ BESS Cost")

    # 4. Stress & resilience table
    stress_view = pd.DataFrame(
        {
            "Stress Case ID": df_stress["experiment_id"],
            "What Was Tested": df_stress["description"],
            "Solve (s)": df_stress["solve_time_sec"].map(lambda v: f"{v:.2f}"),
            "PV (kW)": df_stress["k_pv_kw"].map(lambda v: f"{v:,.0f}"),
            "BESS E (kWh)": df_stress["k_e_kwh"].map(lambda v: f"{v:,.0f}"),
            "BESS P (kW)": df_stress["k_p_kw"].map(lambda v: f"{v:,.0f}"),
            "Unserved (MWh/yr)": df_stress["expected_annual_unserved_mwh"].map(lambda v: f"{v:,.2f}"),
            "30-Yr Cost ($M)": (df_stress["total_discounted_cost_cad"] / 1e6).map(lambda v: f"${v:,.2f}M"),
            "CO2 (t/yr)": df_stress["expected_annual_co2_tonnes"].map(lambda v: f"{v:,.0f}"),
            "Valid": df_stress["validation_passed"].map(lambda v: "PASS" if v else "FAIL"),
        }
    )

    md_sections = [
        "# UW Campus Microgrid Optimization — Experiment Results Summary (MSE 332)",
        "",
        "## Model Assumptions & Verified Parameters",
        f"- **Planning Horizon:** `{manifest['planning_horizon_years']}` years | **Discount Rate:** `{manifest['discount_rate']*100:.1f}%` | **Annuity Factor A:** `{manifest['discount_factor_A']:.4f}`",
        f"- **Asset Caps:** Rooftop PV <= `{config.P_PV_MAX_KW:,.0f} kW` | BESS Energy <= `{config.E_MAX_KWH:,.0f} kWh` | BESS Power <= `{config.P_MAX_KW:,.0f} kW` | Grid <= `{config.G_MAX_KW:,.0f} kW`",
        f"- **Cost Assumptions (MS 2 Fixed):** PV `${config.C_PV_PER_KW:,.0f}/kW`, BESS Energy `${config.C_E_PER_KWH:,.0f}/kWh`, BESS Power `${config.C_P_PER_KW:,.0f}/kW`, BESS Fixed `${config.F_B_FIXED:,.0f}`, Degradation `${config.C_DEG_PER_KWH:.2f}/kWh`",
        f"- **Validation Audit:** Core `{manifest['core_runs']}` runs (`{'ALL PASS' if manifest['all_validations_passed_core'] else 'FAIL'}`), 2D Sensitivity `{manifest['sensitivity_runs']}` runs (`{'ALL PASS' if manifest['all_validations_passed_sens'] else 'FAIL'}`), Stress `{manifest['stress_runs']}` runs (`{'ALL PASS' if manifest['all_validations_passed_stress'] else 'FAIL'}`)",
        "",
        "---",
        "",
        "## 1. Core Scenarios, Group-of-5 Extensions, Alternative Objectives & Tariffs",
        "Shows optimal sizing, 30-year discounted system cost (CAPEX + OPEX), savings vs. existing UW baseline, annual CO2e emissions, and validation.",
        "",
        _to_md_table(core_view),
        "",
        "---",
        "",
        "## 2. Solver Tractability: Full Binary MILP vs. LP-Relaxed BESS Dispatch",
        "Compares full MILP (26,280 binary charge/discharge variables `u_{t,s}`) against LP-relaxed dispatch (`u_{t,s}` dropped, Stage-1 binary `b` kept). `Max Simul qc*qd = 0.00e+00` confirms exact zero simultaneous charge/discharge post-solve.",
        "",
        _to_md_table(tract_view),
        "",
        "---",
        "",
        "## 3. Two-Parameter Sensitivity Sweep (BESS Capital Cost vs. TOU Electricity Price)",
        "### Optimal BESS Energy Capacity `K_E` (kWh) — Adoption Boundary",
        _to_md_table(piv_ke_fmt),
        "",
        "### Total 30-Year Discounted System Cost ($M CAD)",
        _to_md_table(piv_cost_fmt),
        "",
        "---",
        "",
        "## 4. Resilience & Stress Cases (70% Constrained Grid, 1.5%/yr Growth & 4-Hr Outage)",
        "Evaluates unserved load (`MWh/yr`, priced at `$10/kWh` VOLL when shedding is required) and microgrid investment under constrained provincial grid supply and peak summer outage.",
        "",
        _to_md_table(stress_view),
        "",
    ]

    md_text = "\n".join(md_sections)
    md_path = out_dir / "RESULTS_SUMMARY.md"
    md_path.write_text(md_text, encoding="utf-8")

    # Plain-text formatted report using pandas to_string for aligned fixed-width readability
    txt_sections = [
        "=" * 100,
        "UW CAMPUS MICROGRID OPTIMIZATION — CLEAN EXPERIMENT SUMMARY (MSE 332)",
        "=" * 100,
        f"Horizon: {manifest['planning_horizon_years']} yrs | Discount rate: {manifest['discount_rate']*100:.1f}% (A={manifest['discount_factor_A']:.4f})",
        f"Validation: Core={manifest['all_validations_passed_core']}, Sensitivity={manifest['all_validations_passed_sens']}, Stress={manifest['all_validations_passed_stress']}",
        "",
        "1. CORE SCENARIOS, GROUP-OF-5, ALTERNATIVE OBJECTIVES & TARIFF COMPARISON",
        "-" * 100,
        core_view.to_string(index=False),
        "",
        "2. TRACTABILITY COMPARISON (FULL BINARY MILP vs. LP-RELAXED DISPATCH)",
        "-" * 100,
        tract_view.to_string(index=False),
        "",
        "3A. 2D SENSITIVITY: OPTIMAL BESS ENERGY CAPACITY K_E (kWh)",
        "-" * 100,
        piv_ke_fmt.to_string(index=False),
        "",
        "3B. 2D SENSITIVITY: TOTAL 30-YR DISCOUNTED COST ($M CAD)",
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
    args = parser.parse_args()

    out_dir = _ensure_results_dir()
    if args.report_only:
        md_path, txt_path = generate_readable_report(out_dir)
        print(f"Generated readable reports:\n  - {md_path}\n  - {txt_path}")
        return

    print("Loading and aligning UW demand, PV scenarios, and IESO HOEP prices...")
    data = load_microgrid_data()
    _export_input_summaries(data, out_dir)

    print("\n=== Running Core Experiments ===")
    df_core = run_core_experiments(data, out_dir)
    df_sens = run_sensitivity_2d(data, out_dir)
    df_stress = run_stress_cases(data, out_dir)

    # Save JSON manifest of run metadata
    manifest = {
        "planning_horizon_years": config.PLANNING_HORIZON_YEARS,
        "discount_rate": config.DISCOUNT_RATE,
        "discount_factor_A": config.discount_factor(),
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
