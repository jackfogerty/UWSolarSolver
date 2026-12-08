"""
Publication-ready visualization generator for the UW Campus Microgrid (MSE 332).

Reads exclusively from CSV outputs saved in `results/` by `experiments.py`
and writes high-resolution (300 DPI) PNG charts to `figures/`.
Never couples plotting to optimization solving.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Dict

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

import config


plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "legend.fontsize": 8.5,
        "figure.titlesize": 13,
        "figure.titleweight": "bold",
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def _ensure_figures_dir() -> Path:
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    return config.FIGURES_DIR


def plot_input_profiles(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 1: Input demand, PV capacity factors, and Hourly LMP vs TOU+WMS (`Solar data + charts.xlsx`)."""
    hourly = pd.read_csv(results_dir / "inputs" / "input_hourly_profile.csv")
    monthly = pd.read_csv(results_dir / "inputs" / "input_monthly_profile.csv")
    lmp_path = results_dir / "inputs" / "input_hourly_lmp.csv"

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.0))
    fig.suptitle("UW Campus Microgrid Input Profiles & Ontario Electricity Tariffs", y=0.98)

    # Panel A: Hourly Demand
    ax = axes[0, 0]
    hrs = hourly["hour"]
    ax.fill_between(hrs, hourly["demand_p05_kw"] / 1e3, hourly["demand_p95_kw"] / 1e3, alpha=0.2, color="#1f77b4", label="5th–95th pct")
    ax.plot(hrs, hourly["demand_avg_kw"] / 1e3, color="#1f77b4", lw=2.2, label="Mean")
    ax.plot(hrs, hourly["demand_p75_kw"] / 1e3, color="#0b3c5d", lw=1.3, ls="--", label="75th pct")
    ax.set_title("A. Hourly Campus Electricity Demand")
    ax.set_xlabel("Hour of Day (1–24)")
    ax.set_ylabel("Demand (MW)")
    ax.set_xticks(range(1, 25, 2))
    ax.legend(loc="upper left")

    # Panel B: Monthly Demand (ordered Jan..Dec)
    ax = axes[0, 1]
    mo_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    m_ord = monthly.sort_values("month")
    x_m = m_ord["month"]
    ax.fill_between(x_m, m_ord["demand_p05_kw"] / 1e3, m_ord["demand_p95_kw"] / 1e3, alpha=0.2, color="#2ca02c", label="5th–95th pct")
    ax.plot(x_m, m_ord["demand_avg_kw"] / 1e3, color="#2ca02c", marker="o", lw=2.2, label="Monthly Mean")
    ax.plot(x_m, m_ord["demand_p75_kw"] / 1e3, color="#145214", lw=1.3, ls="--", label="75th pct")
    ax.set_title("B. Monthly Campus Electricity Demand")
    ax.set_xlabel("Month")
    ax.set_ylabel("Demand (MW)")
    ax.set_xticks(range(1, 13))
    ax.set_xticklabels(mo_names)
    ax.legend(loc="upper left")

    # Panel C: Hourly PV Capacity Factor
    ax = axes[1, 0]
    ax.fill_between(hrs, hourly["pv_p05_pct"], hourly["pv_p95_pct"], alpha=0.2, color="#ff7f0e", label="5th–95th pct (all scenarios)")
    ax.plot(hrs, hourly["pv_s1_avg_pct"], lw=1.4, ls=":", color="#d62728", label="Scenario 1 Mean")
    ax.plot(hrs, hourly["pv_s2_avg_pct"], lw=1.4, ls="-.", color="#9467bd", label="Scenario 2 Mean")
    ax.plot(hrs, hourly["pv_s3_avg_pct"], lw=1.4, ls="--", color="#8c564b", label="Scenario 3 Mean")
    ax.plot(hrs, hourly["pv_avg_pct"], lw=2.3, color="#ff7f0e", label="3-Scenario Mean")
    ax.set_title("C. Hourly Solar PV Capacity Factor Profile")
    ax.set_xlabel("Hour of Day (1–24)")
    ax.set_ylabel("Capacity Factor (%)")
    ax.set_xticks(range(1, 25, 2))
    ax.legend(loc="upper left", ncol=2, fontsize=8)

    # Panel D: Hourly Locational Marginal Price vs. OEB TOU+WMS
    ax = axes[1, 1]
    if lmp_path.exists():
        lmp_df = pd.read_csv(lmp_path)
        ax.plot(
            lmp_df["hour"],
            lmp_df["lmp_cad_per_kwh"] * 100.0,
            color="#1565c0",
            marker="o",
            lw=2.0,
            label=f"Hourly LMP (Mean {lmp_df['lmp_cad_per_kwh'].mean()*100:.2f} ¢/kWh)",
        )
    tou_mean_cents = float(hourly["tou_avg_cad_kwh"].mean()) * 100.0
    ax.plot(
        hrs,
        hourly["tou_avg_cad_kwh"] * 100.0,
        color="black",
        lw=2.2,
        ls="--",
        label=f"OEB TOU+WMS Mean ({tou_mean_cents:.2f} ¢/kWh)",
    )
    ax.set_title("D. Hourly Locational Marginal Price (LMP) vs. OEB TOU+WMS")
    ax.set_xlabel("Hour of Day (1–24)")
    ax.set_ylabel("Energy Price (¢/kWh)")
    ax.set_xticks(range(1, 25, 2))
    ax.set_ylim(0, 18.0)
    ax.legend(loc="upper left", fontsize=8.5)

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out = fig_dir / "01_input_profiles.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def _plot_three_panel_comparison(
    results_dir: Path,
    out_path: Path,
    selected_ids: list[str],
    label_map: Dict[str, str],
    suptitle: str,
    figsize: tuple[float, float] = (14.2, 5.4),
    show_bess_mwh_tag: bool = False,
    high_precision: bool = False,
) -> Path:
    """Render a 3-panel (Cost Breakdown, Annual CO2e, Peak Grid Draw) bar comparison."""
    df = pd.read_csv(results_dir / "core_experiments.csv")
    sub = df[df["experiment_id"].isin(selected_ids)].copy()
    sub["order"] = sub["experiment_id"].map({k: i for i, k in enumerate(selected_ids)})
    sub = sub.sort_values("order")
    labels = [label_map[k] for k in sub["experiment_id"]]
    x = np.arange(len(sub))

    fig, axes = plt.subplots(1, 3, figsize=figsize)
    fig.suptitle(suptitle, y=0.98)

    # Panel A: Stacked Discounted Cost Breakdown ($M)
    ax = axes[0]
    cap_pv = sub["capex_pv_cad"] / 1e6
    cap_bess = sub["capex_bess_cad"] / 1e6
    opex_grid = (
        sub["opex_grid_discounted_cad"]
        + sub["opex_deg_discounted_cad"]
        + sub["opex_om_discounted_cad"]
    ) / 1e6
    carb = sub["carbon_cost_discounted_cad"] / 1e6
    totals_m = cap_pv + cap_bess + opex_grid + carb

    ax.bar(x, cap_pv, width=0.58, color="#ff9800", label="PV CAPEX")
    ax.bar(x, cap_bess, width=0.58, bottom=cap_pv, color="#1976d2", label="BESS CAPEX")
    ax.bar(x, opex_grid, width=0.58, bottom=cap_pv + cap_bess, color="#607d8b", label="Grid + O&M OPEX")
    if float(carb.max()) > 0.0:
        ax.bar(x, carb, width=0.58, bottom=cap_pv + cap_bess + opex_grid, color="#4caf50", label="Carbon Price")

    ax.set_title("A. Total Discounted Cost Breakdown")
    ax.set_ylabel("30-Yr Present Value ($M CAD)")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.0)
    max_cost_m = float(totals_m.max())
    ax.set_ylim(0, max(245.0, max_cost_m * 1.24))
    for xi, tot_m, b_kwh in zip(x, totals_m, sub["k_e_kwh"]):
        tag = f"${tot_m:.2f}M" if high_precision else f"${tot_m:.1f}M"
        if show_bess_mwh_tag and b_kwh > 100.0:
            tag += f"\n({b_kwh / 1e3:.0f} MWh)"
        ax.text(
            xi,
            tot_m + max_cost_m * 0.015,
            tag,
            ha="center",
            va="bottom",
            fontsize=7.6 if high_precision else 8.0,
            fontweight="bold",
        )
    ax.legend(loc="upper left", ncol=2, fontsize=8)

    # Panel B: Annual Carbon Emissions
    ax = axes[1]
    bars = ax.bar(x, sub["expected_annual_co2_tonnes"], width=0.58, color="#2e7d32", alpha=0.85)
    ax.set_title("B. Expected Annual Grid Emissions")
    ax.set_ylabel("Annual CO2e (tonnes/yr)")
    max_co2 = float(sub["expected_annual_co2_tonnes"].max())
    ax.set_ylim(0, max(4400.0, max_co2 * 1.15))
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.0)
    for bar, co2_t, pct in zip(bars, sub["expected_annual_co2_tonnes"], sub["co2_reduction_vs_baseline_pct"]):
        if high_precision:
            label_co2 = f"{co2_t:,.2f} t\n(-{pct:.3f}%)" if abs(pct) > 0.05 else f"{co2_t:,.2f} t"
        else:
            label_co2 = f"{co2_t:,.0f} t\n(-{pct:.1f}%)" if abs(pct) > 0.05 else f"{co2_t:,.0f} t"
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + max_co2 * 0.012,
            label_co2,
            ha="center",
            va="bottom",
            fontsize=7.6 if high_precision else 8.0,
            fontweight="bold",
        )

    # Panel C: Peak Grid Import vs. Year-30 Scaled Grid Limit
    ax = axes[2]
    peaks_mw = sub["g_peak_kw"] / 1e3
    yr30_limit_mw = (config.G_MAX_KW / 1e3) * (
        (1.0 + config.DEMAND_GROWTH_RATE) ** (config.PLANNING_HORIZON_YEARS - 1)
    )
    bars_p = ax.bar(x, peaks_mw, width=0.58, color="#c62828", alpha=0.85, label="Peak Grid Draw (MW)")
    ax.axhline(
        yr30_limit_mw,
        color="black",
        ls="--",
        lw=1.3,
        label=f"Yr-30 Grid Limit ({yr30_limit_mw:.2f} MW)",
    )
    ax.set_title("C. Peak Provincial Grid Power Draw (30-Yr Max)")
    ax.set_ylabel("Peak Grid Draw (MW)")
    max_pk = max(float(peaks_mw.max()), yr30_limit_mw)
    ax.set_ylim(0, max(18.5, max_pk * 1.14))
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.0)
    for bar, pk in zip(bars_p, peaks_mw):
        pk_str = f"{pk:.2f} MW" if high_precision else f"{pk:.1f} MW"
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() - max_pk * 0.035,
            pk_str,
            ha="center",
            va="top",
            fontsize=7.8 if high_precision else 8.2,
            fontweight="bold",
            color="white",
        )
    ax.legend(loc="lower right", fontsize=8)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def plot_core_comparison(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 2: Core comparison across Baseline, Base Optimal (2.47 MW PV), and Carbon Price."""
    return _plot_three_panel_comparison(
        results_dir=results_dir,
        out_path=fig_dir / "02_core_comparison.png",
        selected_ids=[
            "baseline_ms2",
            "optimal_ms2_relaxed",
            "optimal_ms2_carbon_170",
        ],
        label_map={
            "baseline_ms2": "No PV/BESS\nBaseline",
            "optimal_ms2_relaxed": "Optimal\n(2.47 MW PV)",
            "optimal_ms2_carbon_170": "With $170/t\nCarbon Price",
        },
        suptitle="Core Microgrid Comparison: Baseline, Optimal PV & Carbon Pricing (30-Year Horizon)",
        figsize=(14.0, 5.4),
        show_bess_mwh_tag=False,
    )


def plot_alternative_objectives(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 7: Comparison of alternative optimization objectives vs. base cost minimization."""
    return _plot_three_panel_comparison(
        results_dir=results_dir,
        out_path=fig_dir / "07_alternative_objectives.png",
        selected_ids=[
            "optimal_ms2_relaxed",
            "obj_ms2_min_grid_energy",
            "obj_ms2_min_peak_grid",
            "obj_ms2_min_carbon",
        ],
        label_map={
            "optimal_ms2_relaxed": "Min Cost\n(Base Optimal)",
            "obj_ms2_min_grid_energy": "Min Grid\nEnergy",
            "obj_ms2_min_peak_grid": "Min Peak\nPower",
            "obj_ms2_min_carbon": "Min Carbon\nEmissions",
        },
        suptitle="Alternative Optimization Objectives vs. Cost Minimization (30-Year Horizon)",
        figsize=(15.6, 5.6),
        show_bess_mwh_tag=True,
        high_precision=True,
    )


def plot_dispatch_and_soc(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 3: Peak summer week dispatch for Base Optimal, Forced BESS (SOC), and Demand Flex."""
    df_base = pd.read_csv(results_dir / "dispatch" / "dispatch_base_summer_week.csv")
    bess_active_path = results_dir / "dispatch" / "dispatch_bess_active_summer_week.csv"
    df_bess = pd.read_csv(
        bess_active_path if bess_active_path.exists() else (results_dir / "dispatch" / "dispatch_forced_bess_summer_week.csv")
    )
    df_flex = pd.read_csv(results_dir / "dispatch" / "dispatch_flex_summer_week.csv")

    fig, axes = plt.subplots(3, 1, figsize=(13.5, 10.5), sharex=True)
    fig.suptitle("Peak Summer Week Operations (Scenario 2): Solar PV, BESS Arbitrage & Demand Flexibility", y=0.98)

    hrs = np.arange(len(df_base))

    # Panel A: Base Optimal (PV + Grid)
    ax = axes[0]
    ax.stackplot(
        hrs,
        df_base["pv_used_kw"] / 1e3,
        df_base["grid_kw"] / 1e3,
        labels=["Solar PV Used (MW)", "Grid Import (MW)"],
        colors=["#ffb300", "#546e7a"],
        alpha=0.82,
    )
    ax.plot(hrs, df_base["demand_effective_kw"] / 1e3, color="black", lw=1.6, label="Campus Demand (MW)")
    df_core = pd.read_csv(results_dir / "core_experiments.csv")
    base_row = df_core[df_core["experiment_id"] == "optimal_ms2_relaxed"]
    k_pv_nameplate = float(base_row["k_pv_kw"].iloc[0]) if len(base_row) else float(df_base["pv_used_kw"].max())
    bess_kw_est = float(df_base["bess_discharge_kw"].max())
    if k_pv_nameplate > 10 and bess_kw_est > 10:
        title_a = f"A. Summer Peak Dispatch (Base r=4%: {k_pv_nameplate:,.0f} kW PV + BESS)"
    elif k_pv_nameplate > 10:
        title_a = f"A. Summer Peak Dispatch (Base r=4%: {k_pv_nameplate:,.0f} kW Audited PV)"
    else:
        title_a = "A. Summer Peak Dispatch (Base Optimal r=4%)"
    ax.set_title(title_a)
    ax.set_ylabel("Power (MW)")
    ax.legend(loc="upper right", ncol=3)

    # Panel B: Forced BESS (5,000 kWh) Dispatch + SOC
    ax = axes[1]
    ax.plot(hrs, df_bess["grid_kw"] / 1e3, color="#546e7a", lw=1.4, label="Grid Import (MW)")
    ax.plot(hrs, df_bess["pv_used_kw"] / 1e3, color="#ffb300", lw=1.4, label="PV Used (MW)")
    ax.bar(hrs, df_bess["bess_discharge_kw"] / 1e3, color="#2e7d32", alpha=0.8, label="BESS Discharge (+MW)")
    ax.bar(hrs, -df_bess["bess_charge_kw"] / 1e3, color="#d32f2f", alpha=0.8, label="BESS Charge (-MW)")
    ax2 = ax.twinx()
    ax2.plot(hrs, df_bess["bess_soc_kwh"] / 1e3, color="#1565c0", lw=2.0, ls="--", label="BESS SOC (MWh)")
    ax2.set_ylabel("BESS SOC (MWh)", color="#1565c0")
    ax2.spines["top"].set_visible(False)
    max_soc_mwh = float(df_bess["bess_soc_kwh"].max()) / 1e3
    title_b = (
        f"B. Active BESS Dispatch & State of Charge (70% Grid Cap: {max_soc_mwh:.1f} MWh BESS)"
        if max_soc_mwh > 0.1
        else "B. Forced BESS (5 MWh) Dispatch & State of Charge"
    )
    ax.set_title(title_b)
    ax.set_ylabel("Power (MW)")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", ncol=3, fontsize=8)

    # Panel C: Demand Flexibility (+/-5%)
    ax = axes[2]
    ax.plot(hrs, df_flex["demand_baseline_kw"] / 1e3, color="black", lw=1.5, ls="--", label="Baseline Demand (MW)")
    ax.plot(hrs, df_flex["demand_effective_kw"] / 1e3, color="#7b1fa2", lw=1.8, label="Flexible Shifted Demand (MW)")
    ax.fill_between(
        hrs,
        df_flex["demand_baseline_kw"] / 1e3,
        df_flex["demand_effective_kw"] / 1e3,
        color="#ba68c8",
        alpha=0.35,
        label="Load Shifted",
    )
    ax3 = ax.twinx()
    ax3.step(hrs, df_flex["tou_price"] * 100.0, where="mid", color="#e65100", alpha=0.55, lw=1.2, label="TOU Price (¢/kWh)")
    ax3.set_ylabel("TOU Price (¢/kWh)", color="#e65100")
    ax3.spines["top"].set_visible(False)
    ax.set_title("C. Demand Flexibility (±5% Hourly Shift, Daily Energy Conserved)")
    ax.set_xlabel("Hours into Peak Summer Week")
    ax.set_ylabel("Demand (MW)")
    ax.set_xticks(range(0, len(hrs) + 1, 24))
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax3.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", ncol=2, fontsize=8)

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    out = fig_dir / "03_dispatch_and_bess_soc.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def plot_sensitivity_2d(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 4: 2-Parameter Sensitivity Heatmaps (BESS Cost Multiplier x TOU+WMS Price Multiplier)."""
    df = pd.read_csv(results_dir / "sensitivity_2d.csv")

    piv_pv = (df.pivot(index="price_mult", columns="bess_cost_mult", values="k_pv_kw") / 1e3).map(
        lambda v: 0.0 if abs(v) < 1e-6 else v
    )
    piv_ke = (df.pivot(index="price_mult", columns="bess_cost_mult", values="k_e_kwh") / 1e3).map(
        lambda v: 0.0 if abs(v) < 1e-6 else v
    )
    piv_cost = df.pivot(index="price_mult", columns="bess_cost_mult", values="total_discounted_cost_cad") / 1e6  # $M
    mean_tou_1x = float(df.loc[df["price_mult"] == 1.0, "mean_tou_effective"].iloc[0])

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.0))
    fig.suptitle("Two-Parameter Sensitivity: BESS Capital Cost vs. Electricity Price", y=0.98)

    specs = [
        (axes[0], piv_pv, "YlOrBr", "A. Optimal PV Capacity (MW)", "PV (MW)", lambda v: f"{v:.2f}", True, (0.0, max(2.8, float(piv_pv.values.max()) * 1.1))),
        (axes[1], piv_ke, "YlGnBu", "B. Optimal BESS Energy (MWh)", "BESS (MWh)", lambda v: f"{v:.1f}", False, (0.0, max(1.0, float(piv_ke.values.max())))),
        (axes[2], piv_cost, "OrRd", "C. 30-Yr Discounted Cost ($M)", "Cost ($M)", lambda v: f"${v:.0f}M", False, (None, None)),
    ]
    for ax, piv, cmap, title, cbar_label, fmt_fn, show_ylabel, (c_min, c_max) in specs:
        im = ax.imshow(piv.values, cmap=cmap, origin="lower", aspect="auto", vmin=c_min, vmax=c_max)
        ax.set_title(title)
        ax.set_xlabel(f"4-hr BESS Cost Mult (1.0 = ${config.C_P_PER_KW:,.0f}/kW)")
        if show_ylabel:
            ax.set_ylabel(f"TOU+WMS Multiplier (1.0 = ${mean_tou_1x:.3f}/kWh avg)")
        ax.set_xticks(range(len(piv.columns)))
        ax.set_xticklabels([f"{c:.2f}x" for c in piv.columns], fontsize=8.5)
        ax.set_yticks(range(len(piv.index)))
        ax.set_yticklabels([f"{r:.2f}x" for r in piv.index], fontsize=8.5)
        vmin, vmax = float(piv.values.min()), float(piv.values.max())
        thresh = vmin + (vmax - vmin) * 0.55 if vmax > vmin else vmin + 1.0
        for i in range(piv.shape[0]):
            for j in range(piv.shape[1]):
                val = piv.values[i, j]
                txt_color = "white" if val > thresh else "black"
                ax.text(j, i, fmt_fn(val), ha="center", va="center", color=txt_color, fontweight="bold", fontsize=8.5)
        fig.colorbar(im, ax=ax, label=cbar_label)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    out = fig_dir / "04_sensitivity_2d_heatmaps.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def plot_resilience_and_stress(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 5: Stress cases (70% grid + demand growth) and 4-hr summer peak outage window."""
    df_stress = pd.read_csv(results_dir / "stress_cases.csv")
    df_out_base = pd.read_csv(results_dir / "dispatch" / "dispatch_stress_outage4h_baseline_window.csv")
    df_out_res = pd.read_csv(results_dir / "dispatch" / "dispatch_stress_outage4h_resilient_bess_window.csv")

    fig, axes = plt.subplots(1, 2, figsize=(16.0, 6.0))
    fig.suptitle("Resilience & Stress Analysis: Constrained Grid, Demand Growth & 4-Hr Outage", y=0.98)

    # Panel A: Unserved Energy & BESS Sizing across Stress Cases
    ax = axes[0]
    short_names = {
        "ms2_resilience_rho0": "Peak Test: 0% Grid Loss",
        "ms2_resilience_rho25": "Peak Test: 25% Grid Loss",
        "ms2_resilience_rho50": "Peak Test: 50% Grid Loss",
        "stress_grid70_baseline": "70% Grid Cap (Baseline)",
        "stress_grid70_optimal": "70% Grid Cap (PV + BESS)",
        "stress_frozen_grid_growth": "Frozen 16.6 MW + Growth",
        "stress_frozen_grid_growth_flex": "Frozen Grid + ±5% Flex",
        "stress_outage4h_baseline": "4-Hr Full Outage (Baseline)",
        "stress_outage4h_optimal": "4-Hr Outage (2.47 MW PV)",
        "stress_outage4h_resilient_bess": "4-Hr Outage (PV + 25 MWh)",
    }
    x = np.arange(len(df_stress))
    w = 0.38
    b1 = ax.bar(x - w / 2, df_stress["expected_annual_unserved_mwh"], width=w, color="#d32f2f", label="Unserved Load (MWh/yr)")
    ax_r = ax.twinx()
    b2 = ax_r.bar(x + w / 2, df_stress["k_e_kwh"] / 1e3, width=w, color="#1976d2", alpha=0.85, label="Installed BESS (MWh)")
    ax_r.spines["top"].set_visible(False)

    ax.set_title("A. Unserved Energy vs. Optimal BESS Under Stress")
    ax.set_ylabel("Expected Unserved Load (MWh/yr)", color="#d32f2f")
    ax_r.set_ylabel("BESS Capacity (MWh)", color="#1976d2")
    ax_r.set_ylim(0, max(29.5, float((df_stress["k_e_kwh"] / 1e3).max()) * 1.2))
    ax.set_xticks(x)
    ax.set_xticklabels([short_names.get(i, i) for i in df_stress["experiment_id"]], rotation=38, ha="right", rotation_mode="anchor", fontsize=8.5)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_r.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=8)

    # Panel B: 48-Hr Outage Window (Baseline Unserved vs Resilient BESS)
    ax = axes[1]
    hrs = np.arange(len(df_out_base))
    ax.plot(hrs, df_out_base["demand_effective_kw"] / 1e3, color="black", lw=1.7, label="Campus Load (MW)")
    ax.fill_between(
        hrs,
        0,
        df_out_base["unserved_kw"] / 1e3,
        color="#d32f2f",
        alpha=0.55,
        label="Baseline UW Unserved Load (MW)",
    )
    ax.plot(hrs, df_out_res["pv_used_kw"] / 1e3, color="#ff9800", lw=1.8, label="Resilient PV Output (MW)")
    ax.plot(hrs, df_out_res["bess_discharge_kw"] / 1e3, color="#2e7d32", lw=2.0, label="Resilient BESS Discharge (MW)")
    ax.plot(hrs, df_out_res["unserved_kw"] / 1e3, color="#1565c0", ls="--", lw=1.6, label="Resilient Unserved Load (MW)")

    # Shade 4-hr outage interval (hours 37..40 in 48-hr window)
    outage_mask = (df_out_base["grid_kw"] < 1e-3) & (df_out_base["demand_effective_kw"] > 100)
    if outage_mask.any():
        idx_out = np.where(outage_mask)[0]
        ax.axvspan(idx_out[0] - 0.5, idx_out[-1] + 0.5, color="gray", alpha=0.2, label="4-Hr Grid Outage")

    ax.set_title("B. 48-Hr Dispatch Around 4-Hr Summer Peak Grid Outage")
    ax.set_xlabel("Hour in 48-Hour Window")
    ax.set_ylabel("Power (MW)")
    ax.set_ylim(-0.5, 18.0)
    ax.legend(loc="center left", bbox_to_anchor=(0.01, 0.56), fontsize=8)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    out = fig_dir / "05_resilience_stress_and_growth.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def plot_tractability_and_tariffs(results_dir: Path, fig_dir: Path) -> Path:
    """Figure 6: MILP vs. LP-Relaxed Tractability and OEB TOU vs. IESO HOEP Tariff Comparison."""
    df = pd.read_csv(results_dir / "core_experiments.csv")

    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0))
    fig.suptitle("Solver Tractability (Full MILP vs. Relaxed) & Ontario Tariff Sensitivity", y=0.98)

    # Panel A: Tractability comparison
    ax = axes[0]
    tract_ids = [
        "optimal_year1_relaxed",
        "optimal_year1_full_milp",
        "forced_bess_5000_relaxed",
        "forced_bess_5000_full_milp",
    ]
    sub_t = df[df["experiment_id"].isin(tract_ids)].copy()
    sub_t["order"] = sub_t["experiment_id"].map({k: i for i, k in enumerate(tract_ids)})
    sub_t = sub_t.sort_values("order")
    t_labels = ["Year-1 Base\n(Relaxed)", "Year-1 Base\n(Full MILP)", "Forced BESS\n(Relaxed)", "Forced BESS\n(Full MILP)"]
    x_t = np.arange(len(sub_t))
    colors_t = ["#1976d2", "#ef6c00", "#1976d2", "#ef6c00"]
    bars = ax.bar(x_t, sub_t["solve_time_sec"], color=colors_t)
    ax.set_title("A. Solve Time: Full Binary MILP vs. LP Relaxation")
    ax.set_ylabel("HiGHS Solve Time (seconds)")
    ax.set_ylim(0, max(114.0, float(sub_t["solve_time_sec"].max()) * 1.22))
    ax.set_xticks(x_t)
    ax.set_xticklabels(t_labels)
    for bar, (_, row) in zip(bars, sub_t.iterrows()):
        gap_str = f"{row['mip_gap']*100:.2f}%" if pd.notna(row["mip_gap"]) else "N/A"
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.2,
            f"{row['solve_time_sec']:.1f}s\n(gap {gap_str})",
            ha="center",
            va="bottom",
            fontsize=8.2,
        )

    # Panel B: OEB TOU+WMS, Roof Audit Cap, & Hourly LMP Comparison
    ax = axes[1]
    hourly_in = pd.read_csv(results_dir / "inputs" / "input_hourly_profile.csv")
    tou_mean_cad = float(hourly_in["tou_avg_cad_kwh"].mean())
    lmp_mean_cad = float(hourly_in["lmp_avg_cad_kwh"].mean()) if "lmp_avg_cad_kwh" in hourly_in.columns else 0.060

    tar_ids = ["optimal_ms2_relaxed", "optimal_ms2_expanded_roof", "optimal_ms2_constant_price", "tariff_lmp"]
    sub_tar = df[df["experiment_id"].isin(tar_ids)].copy()
    sub_tar["order"] = sub_tar["experiment_id"].map({k: i for i, k in enumerate(tar_ids)})
    sub_tar = sub_tar.sort_values("order")
    tar_labels = [
        "Audited Base\nr=4%, Esc. Price",
        "Expanded Roof\n6.98 MW, Esc.",
        f"Constant 2026\nTOU (${tou_mean_cad:.3f})",
        f"Hourly LMP Yr-1\n(${lmp_mean_cad:.3f}/kWh)",
    ]
    x_r = np.arange(len(sub_tar))
    w = 0.36
    ax.bar(x_r - w / 2, sub_tar["k_pv_kw"] / 1e3, width=w, color="#ff9800", label="Optimal PV (MW)")
    ax2 = ax.twinx()
    ax2.bar(x_r + w / 2, sub_tar["total_discounted_cost_cad"] / 1e6, width=w, color="#455a64", label="30-Yr Cost ($M)")
    ax2.spines["top"].set_visible(False)
    ax.set_title("B. Tariff & Rooftop Cap Impact (TOU+WMS vs. Hourly LMP)")
    ax.set_ylabel("Optimal PV Capacity (MW)", color="#e65100")
    ax2.set_ylabel("Total 30-Yr Discounted Cost ($M)", color="#455a64")
    ax.set_ylim(0, 8.2)
    ax2.set_ylim(0, max(205, float((sub_tar["total_discounted_cost_cad"] / 1e6).max()) * 1.18))
    ax.set_xticks(x_r)
    ax.set_xticklabels(tar_labels, fontsize=8.5)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=8)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    out = fig_dir / "06_tractability_and_tariffs.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def main() -> None:
    results_dir = config.RESULTS_DIR
    fig_dir = _ensure_figures_dir()

    generated = [
        plot_input_profiles(results_dir, fig_dir),
        plot_core_comparison(results_dir, fig_dir),
        plot_dispatch_and_soc(results_dir, fig_dir),
        plot_sensitivity_2d(results_dir, fig_dir),
        plot_resilience_and_stress(results_dir, fig_dir),
        plot_tractability_and_tariffs(results_dir, fig_dir),
        plot_alternative_objectives(results_dir, fig_dir),
    ]
    print("Generated figures:")
    for p in generated:
        print(f"  - {p}")


if __name__ == "__main__":
    main()
