"""
Data loader and preprocessor for the UW Campus Microgrid MILP (MSE 332).

Responsibilities:
1. Parse 15-minute UW campus electricity demand (`DemandProfile_UW .xlsx`) and
   aggregate to 8,760 hourly average kW values (`D_t`).
2. Parse 3 scenarios of hourly solar PV capacity factors (`Solar PV data.xlsx`),
   fill missing days via hour-of-day linear interpolation across adjacent days,
   and convert percentages to fractional availability (`alpha_{t,s}`).
3. Align Solar PV (Jan-Dec) to Demand (Oct-Sep) by `(Month, Day, Hour)`.
4. Construct the 8,760-hour Ontario TOU grid electricity price vector (`c_t^G`).
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import openpyxl
import pandas as pd

import config


# Ontario statutory & civic holidays falling in Oct 1, 2025 - Sep 30, 2026
ONTARIO_HOLIDAYS = {
    dt.date(2025, 10, 13),  # Thanksgiving
    dt.date(2025, 12, 25),  # Christmas Day
    dt.date(2025, 12, 26),  # Boxing Day
    dt.date(2026, 1, 1),    # New Year's Day
    dt.date(2026, 2, 16),   # Family Day
    dt.date(2026, 4, 3),    # Good Friday
    dt.date(2026, 5, 18),   # Victoria Day
    dt.date(2026, 7, 1),    # Canada Day
    dt.date(2026, 8, 3),    # Civic Holiday
    dt.date(2026, 9, 7),    # Labour Day
}


@dataclass
class MicrogridData:
    """Container for aligned 8,760-hour demand, solar scenarios, and tariff arrays."""

    demand_kw: np.ndarray        # Shape: (8760,)
    pv_cf: np.ndarray            # Shape: (8760, 3), columns correspond to scenarios 1, 2, 3
    tou_price: np.ndarray        # Shape: (8760,), $/kWh (Ontario OEB TOU + WMS)
    lmp_price: np.ndarray        # Shape: (8760,), $/kWh (Hourly Energy Costs LMP)
    hoep_avg_price: np.ndarray   # Shape: (8760,), $/kWh (IESO 2020-2025 monthly avg HOEP)
    hoep_latest_price: np.ndarray  # Shape: (8760,), $/kWh (IESO 2024-2025 latest monthly HOEP)
    tou_tier: List[str]          # Length: 8760 ('off_peak', 'mid_peak', 'on_peak')
    calendar: pd.DataFrame       # Columns: t, day_idx, date, month, day, hour, is_weekend_or_holiday
    hourly_lmp_df: Optional[pd.DataFrame] = None    # 24-hr Locational Marginal Price ($/MWh)
    price_index_df: Optional[pd.DataFrame] = None   # Historical StatCan index + trendline fit
    price_index_base_2026: float = 100.0            # 2026 baseline index value for normalization
    price_forecast_slope_per_yr: float = 0.0        # Linear annual index increase (pts/yr)
    price_forecast_intercept_2014: float = 100.0    # Linear trend intercept at 2014.0
    monthly_hoep_df: Optional[pd.DataFrame] = None  # Optional historical HOEP (cents/kWh)
    audit_pv_max_kw: float = config.P_PV_MAX_KW     # From 'Available working space'/'Hourly Energy Output'
    panel_spec: Optional[Dict[str, Any]] = None     # Selected solar panel spec from workbook

    def price_multiplier_for_year(self, operating_year_k: int) -> float:
        """
        Forecast electricity price escalation multiplier for project operating year
        k (where k=1 corresponds to PROJECT_START_YEAR=2030) relative to 2026 base.
        Uses the linear trend fitted to StatCan 'Electric power selling price indexes,
        national total' (2010-2026) in 'Solar data + charts.xlsx' -> 'Hourly Energy Costs'.
        """
        if self.price_forecast_slope_per_yr <= 0.0 or self.price_index_base_2026 <= 0.0:
            return 1.0
        cal_year = float(config.PROJECT_START_YEAR + operating_year_k - 1) + 0.5
        yrs_after_2014 = cal_year - 2014.0
        projected_idx = (
            self.price_forecast_slope_per_yr * yrs_after_2014
            + self.price_forecast_intercept_2014
        )
        return max(1.0, float(projected_idx / self.price_index_base_2026))

    def summary_dict(self) -> Dict[str, float]:
        """Return summary statistics for verification against MS 2 benchmarks."""
        return {
            "hours": float(len(self.demand_kw)),
            "demand_min_kw": float(np.min(self.demand_kw)),
            "demand_mean_kw": float(np.mean(self.demand_kw)),
            "demand_max_kw": float(np.max(self.demand_kw)),
            "annual_demand_mwh": float(np.sum(self.demand_kw) / 1000.0),
            "pv_s1_mean_pct": float(np.mean(self.pv_cf[:, 0]) * 100.0),
            "pv_s2_mean_pct": float(np.mean(self.pv_cf[:, 1]) * 100.0),
            "pv_s3_mean_pct": float(np.mean(self.pv_cf[:, 2]) * 100.0),
            "pv_s1_max_pct": float(np.max(self.pv_cf[:, 0]) * 100.0),
            "pv_s2_max_pct": float(np.max(self.pv_cf[:, 1]) * 100.0),
            "pv_s3_max_pct": float(np.max(self.pv_cf[:, 2]) * 100.0),
            "tou_mean_cad_per_kwh": float(np.mean(self.tou_price)),
            "lmp_mean_cad_per_kwh": float(np.mean(self.lmp_price)),
            "hoep_avg_mean_cad_per_kwh": float(np.mean(self.hoep_avg_price)),
            "hoep_latest_mean_cad_per_kwh": float(np.mean(self.hoep_latest_price)),
            "audit_pv_max_kw": float(self.audit_pv_max_kw),
        }


def get_grid_price_vector(
    data: MicrogridData,
    tariff_mode: str = "tou",
    price_multiplier: float = 1.0,
) -> np.ndarray:
    """Return active 8,760-hour grid electricity tariff ($/kWh) for `tariff_mode`."""
    if tariff_mode == "tou":
        base = data.tou_price
    elif tariff_mode == "lmp":
        base = data.lmp_price
    elif tariff_mode == "hoep_avg":
        base = data.hoep_avg_price
    elif tariff_mode == "hoep_latest":
        base = data.hoep_latest_price
    else:
        raise ValueError(
            f"Unknown tariff_mode {tariff_mode!r}; expected 'tou', 'lmp', 'hoep_avg', or 'hoep_latest'."
        )
    return base * float(price_multiplier)


def _load_hourly_demand(demand_path: Path) -> pd.DataFrame:
    """Read 15-minute UW demand Excel file and resample to 8,760 hourly means."""
    df_raw = pd.read_excel(demand_path, sheet_name=config.DEMAND_SHEET, skiprows=1)
    expected_rows = config.HOURS_PER_YEAR * 4
    if len(df_raw) != expected_rows:
        raise ValueError(f"Expected {expected_rows} 15-min rows in {demand_path}, got {len(df_raw)}.")
    if df_raw["kW"].isna().any():
        raise ValueError("Demand 'kW' column contains missing values.")

    df_raw = df_raw.copy()
    df_raw["t"] = np.arange(len(df_raw)) // 4

    # Verify each 4-row hourly group shares the same calendar date
    date_nunique = df_raw.groupby("t")["DATE"].nunique()
    if (date_nunique != 1).any():
        raise ValueError("Found 15-minute block crossing calendar dates within a single hour.")

    hourly = df_raw.groupby("t", as_index=False).agg(
        date=("DATE", "first"),
        demand_kw=("kW", "mean"),
    )
    hourly["date"] = pd.to_datetime(hourly["date"]).dt.date
    hourly["month"] = pd.to_datetime(hourly["date"]).dt.month
    hourly["day"] = pd.to_datetime(hourly["date"]).dt.day
    hourly["hour"] = (hourly["t"] % config.HOURS_PER_DAY) + 1
    hourly["day_idx"] = hourly["t"] // config.HOURS_PER_DAY
    return hourly


def _load_solar_scenarios(solar_path: Path, clip_at_one: bool = False) -> pd.DataFrame:
    """
    Read Solar PV capacity factor scenarios (%), interpolate missing blocks
    along matching Hour-of-Day across adjacent days, and convert to [0, 1+] fractions.
    """
    df_sol = pd.read_excel(solar_path, sheet_name=config.SOLAR_SHEET).dropna(how="all").copy()
    if len(df_sol) != config.HOURS_PER_YEAR:
        raise ValueError(f"Expected {config.HOURS_PER_YEAR} rows in {solar_path}, got {len(df_sol)}.")

    df_sol["month"] = df_sol["Month"].astype(int)
    df_sol["day"] = df_sol["Day"].astype(int)
    df_sol["hour"] = df_sol["Hour"].astype(int)

    cf_cols = [
        "Year 1 capacity factor (%)",
        "Year 2 capacity factor (%)",
        "Year 3 capacity factor (%)",
    ]

    for idx, col in enumerate(cf_cols, start=1):
        # Hour-of-day interpolation preserves diurnal solar profile across full missing days
        filled = df_sol.groupby("hour")[col].transform(
            lambda s: s.interpolate(method="linear", limit_direction="both")
        )
        frac = filled.to_numpy(dtype=float) / 100.0
        if clip_at_one:
            frac = np.clip(frac, 0.0, 1.0)
        else:
            frac = np.maximum(frac, 0.0)
        df_sol[f"alpha_s{idx}"] = frac

    return df_sol[["month", "day", "hour", "alpha_s1", "alpha_s2", "alpha_s3"]]


def _assign_tou_tier(date_val: dt.date, month: int, hour: int) -> str:
    """
    Assign Ontario OEB TOU tier ('off_peak', 'mid_peak', 'on_peak')
    using Hour in 1..24 (Hour 1 = 00:00-01:00, Hour 8 = 07:00-08:00, etc.).
    """
    is_weekend = date_val.weekday() >= 5
    if is_weekend or date_val in ONTARIO_HOLIDAYS:
        return "off_peak"

    is_summer = 5 <= month <= 10  # May 1 - Oct 31
    if 1 <= hour <= 7 or 20 <= hour <= 24:
        return "off_peak"
    if 8 <= hour <= 11 or 18 <= hour <= 19:
        return "mid_peak" if is_summer else "on_peak"
    # Hours 12..17 (11:00 - 17:00)
    return "on_peak" if is_summer else "mid_peak"


def _load_charts_workbook_extras(
    charts_path: Path,
) -> Tuple[
    Optional[pd.DataFrame],
    Optional[Dict[int, float]],
    Optional[pd.DataFrame],
    float,
    float,
    float,
    Optional[pd.DataFrame],
    Optional[Dict[int, float]],
    Optional[Dict[int, float]],
    float,
    Optional[Dict[str, Any]],
]:
    """
    Parse updated sheets in `data/Solar data + charts.xlsx`:
      - 'Hourly Energy Costs': 24-hr Locational Marginal Price ($/MWh -> $/kWh) AND
        monthly 'Electric power selling price indexes, national total' (2010-2026) for future price trend
      - 'Hourly Energy Output': selected solar panel & available roof area cap
      - 'Monthly KWH Prices' (if present in older workbook versions): monthly HOEP
    """
    wb = openpyxl.load_workbook(charts_path, read_only=True, data_only=True)
    sheet_names = set(wb.sheetnames)

    # 1. 'Hourly Energy Costs' (24-hr LMP $/MWh + 2010-2026 Selling Price Index trend)
    df_lmp: Optional[pd.DataFrame] = None
    lmp_by_hour: Optional[Dict[int, float]] = None
    df_price_idx: Optional[pd.DataFrame] = None
    base_2026 = 100.0
    slope_per_yr = 0.0
    intercept_2014 = 100.0
    if config.LMP_SHEET in sheet_names:
        ws_lmp = wb[config.LMP_SHEET]
        all_hec = list(ws_lmp.iter_rows(min_row=2, max_row=29, values_only=True))
        # Row 2 (all_hec[0]) = dates, Row 3 (all_hec[1]) = index values
        date_row = all_hec[0][2:] if len(all_hec) >= 2 else ()
        val_row = all_hec[1][2:] if len(all_hec) >= 2 else ()
        idx_records = []
        for d_cell, v_cell in zip(date_row, val_row):
            if isinstance(d_cell, (dt.datetime, dt.date)) and v_cell is not None:
                yrs_2014 = (float(d_cell.year) + (float(d_cell.month) - 0.5) / 12.0) - 2014.0
                idx_records.append(
                    {
                        "date": d_cell.date() if isinstance(d_cell, dt.datetime) else d_cell,
                        "year": int(d_cell.year),
                        "month": int(d_cell.month),
                        "years_after_2014": yrs_2014,
                        "price_index": float(v_cell),
                    }
                )
        if idx_records:
            df_price_idx = pd.DataFrame(idx_records)
            slope_f, intercept_f = np.polyfit(
                df_price_idx["years_after_2014"].to_numpy(dtype=float),
                df_price_idx["price_index"].to_numpy(dtype=float),
                1,
            )
            slope_per_yr = float(slope_f)
            intercept_2014 = float(intercept_f)
            sub_2026 = df_price_idx[df_price_idx["year"] == 2026]["price_index"]
            base_2026 = float(sub_2026.mean()) if len(sub_2026) else float(slope_per_yr * 12.5 + intercept_2014)
            df_price_idx["fitted_trend"] = (
                slope_per_yr * df_price_idx["years_after_2014"] + intercept_2014
            )

        lmp_rows = [r[1:3] for r in all_hec[4:28]]
        records = []
        lmp_by_hour = {}
        for hr_idx, r in enumerate(lmp_rows, start=1):
            price_mwh = float(r[1])
            lmp_by_hour[hr_idx] = price_mwh / 1000.0
            records.append({"hour": hr_idx, "lmp_cad_per_mwh": price_mwh, "lmp_cad_per_kwh": price_mwh / 1000.0})
        df_lmp = pd.DataFrame(records)

    # 2. 'Hourly Energy Output' (panel & 10,640 m^2 audit cap)
    audit_pv_max_kw = config.P_PV_MAX_KW
    panel_spec: Optional[Dict[str, Any]] = None
    if config.PV_OUTPUT_SHEET in sheet_names:
        ws_out = wb[config.PV_OUTPUT_SHEET]
        row3 = next(ws_out.iter_rows(min_row=3, max_row=3, min_col=2, max_col=8, values_only=True), None)
        if row3 and row3[0] is not None:
            watts = float(row3[1])
            area_m2 = float(row3[2])
            eff = float(row3[3])
            avail_m2 = float(row3[5])
            max_panels = float(row3[6])
            audit_pv_max_kw = (watts * max_panels) / 1000.0
            panel_spec = {
                "model": str(row3[0]),
                "watts_per_panel": watts,
                "panel_area_m2": area_m2,
                "efficiency": eff,
                "available_roof_m2": avail_m2,
                "max_panels": max_panels,
                "audit_pv_max_kw": audit_pv_max_kw,
            }

    # 3. Optional 'Monthly KWH Prices'
    df_hoep: Optional[pd.DataFrame] = None
    avg_cad_by_month: Optional[Dict[int, float]] = None
    latest_cad_by_month: Optional[Dict[int, float]] = None
    if config.HOEP_SHEET in sheet_names:
        ws_h = wb[config.HOEP_SHEET]
        rows = list(ws_h.iter_rows(min_row=2, max_row=8, min_col=2, max_col=14, values_only=True))
        headers = [str(h) for h in rows[0]]
        df_hoep = pd.DataFrame(rows[1:], columns=headers)
        df_hoep["Year"] = df_hoep["Year"].astype(int)
        month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        for m in month_names:
            df_hoep[m] = pd.to_numeric(df_hoep[m], errors="coerce")
        df_sorted = df_hoep.sort_values("Year", ascending=False)
        avg_cad_by_month = {}
        latest_cad_by_month = {}
        for m_idx, m_name in enumerate(month_names, start=1):
            avg_cents = float(df_hoep[m_name].mean(skipna=True))
            latest_series = df_sorted[m_name].dropna()
            latest_cents = float(latest_series.iloc[0]) if len(latest_series) else avg_cents
            avg_cad_by_month[m_idx] = avg_cents / 100.0
            latest_cad_by_month[m_idx] = latest_cents / 100.0

    wb.close()
    return (
        df_lmp,
        lmp_by_hour,
        df_price_idx,
        base_2026,
        slope_per_yr,
        intercept_2014,
        df_hoep,
        avg_cad_by_month,
        latest_cad_by_month,
        audit_pv_max_kw,
        panel_spec,
    )


def load_microgrid_data(
    demand_path: Optional[Path] = None,
    solar_path: Optional[Path] = None,
    charts_path: Optional[Path] = None,
    tou_rates: Optional[Dict[str, float]] = None,
    clip_pv_cf_at_one: bool = False,
) -> MicrogridData:
    """
    Load, clean, and calendar-align UW campus demand, 3 solar PV scenarios,
    Ontario TOU+WMS rates, and Hourly Energy Costs (LMP + future price index)
    from `Solar data + charts.xlsx`.
    """
    demand_path = Path(demand_path or config.DEMAND_FILE)
    solar_path = Path(solar_path or config.SOLAR_FILE)
    charts_path = Path(charts_path or config.SOLAR_CHARTS_FILE)
    rates = tou_rates or config.TOU_RATES_CAD_PER_KWH

    df_demand = _load_hourly_demand(demand_path)
    df_solar = _load_solar_scenarios(solar_path, clip_at_one=clip_pv_cf_at_one)

    merged = df_demand.merge(
        df_solar,
        on=["month", "day", "hour"],
        how="left",
        validate="one_to_one",
    )

    if merged[["demand_kw", "alpha_s1", "alpha_s2", "alpha_s3"]].isna().any().any():
        raise ValueError("Aligned dataset contains NaN values after (month, day, hour) merge.")

    tiers = [
        _assign_tou_tier(d, int(m), int(h))
        for d, m, h in zip(merged["date"], merged["month"], merged["hour"])
    ]
    prices = np.array([rates[tier] for tier in tiers], dtype=float)

    df_lmp: Optional[pd.DataFrame] = None
    lmp_vec = prices.copy()
    df_price_idx: Optional[pd.DataFrame] = None
    base_2026 = 100.0
    slope_per_yr = 0.0
    intercept_2014 = 100.0
    df_hoep: Optional[pd.DataFrame] = None
    hoep_avg_vec = prices.copy()
    hoep_latest_vec = prices.copy()
    audit_pv_max_kw = config.P_PV_MAX_KW
    panel_spec: Optional[Dict[str, Any]] = None

    if charts_path.exists():
        (
            df_lmp,
            lmp_by_hr,
            df_price_idx,
            base_2026,
            slope_per_yr,
            intercept_2014,
            df_hoep,
            avg_by_m,
            latest_by_m,
            audit_pv_max_kw,
            panel_spec,
        ) = _load_charts_workbook_extras(charts_path)
        if lmp_by_hr is not None:
            lmp_vec = np.array([lmp_by_hr[int(h)] for h in merged["hour"]], dtype=float)
        if avg_by_m is not None and latest_by_m is not None:
            hoep_avg_vec = np.array([avg_by_m[int(m)] for m in merged["month"]], dtype=float)
            hoep_latest_vec = np.array([latest_by_m[int(m)] for m in merged["month"]], dtype=float)

    merged["is_weekend_or_holiday"] = [
        (d.weekday() >= 5) or (d in ONTARIO_HOLIDAYS) for d in merged["date"]
    ]
    calendar_cols = ["t", "day_idx", "date", "month", "day", "hour", "is_weekend_or_holiday"]

    return MicrogridData(
        demand_kw=merged["demand_kw"].to_numpy(dtype=float),
        pv_cf=merged[["alpha_s1", "alpha_s2", "alpha_s3"]].to_numpy(dtype=float),
        tou_price=prices,
        lmp_price=lmp_vec,
        hoep_avg_price=hoep_avg_vec,
        hoep_latest_price=hoep_latest_vec,
        tou_tier=tiers,
        calendar=merged[calendar_cols].copy(),
        hourly_lmp_df=df_lmp,
        price_index_df=df_price_idx,
        price_index_base_2026=base_2026,
        price_forecast_slope_per_yr=slope_per_yr,
        price_forecast_intercept_2014=intercept_2014,
        monthly_hoep_df=df_hoep,
        audit_pv_max_kw=audit_pv_max_kw,
        panel_spec=panel_spec,
    )


def print_data_summary(data: MicrogridData) -> None:
    """Print summary statistics to verify alignment with MS 2 benchmarks."""
    s = data.summary_dict()
    print("=== UW Microgrid Input Data Summary (8,760 Hours) ===")
    print(f"Calendar span         : {data.calendar['date'].iloc[0]} to {data.calendar['date'].iloc[-1]}")
    print(f"Hourly demand (kW)    : min={s['demand_min_kw']:.2f}, mean={s['demand_mean_kw']:.2f}, max={s['demand_max_kw']:.2f}")
    print(f"Annual campus load    : {s['annual_demand_mwh']:,.2f} MWh")
    print(f"PV Scenario 1 CF (%)  : mean={s['pv_s1_mean_pct']:.2f}%, max={s['pv_s1_max_pct']:.2f}%")
    print(f"PV Scenario 2 CF (%)  : mean={s['pv_s2_mean_pct']:.2f}%, max={s['pv_s2_max_pct']:.2f}%")
    print(f"PV Scenario 3 CF (%)  : mean={s['pv_s3_mean_pct']:.2f}%, max={s['pv_s3_max_pct']:.2f}%")
    print(f"Mean TOU+WMS ($/kWh)  : ${s['tou_mean_cad_per_kwh']:.4f} | Mean LMP ($/kWh): ${s['lmp_mean_cad_per_kwh']:.4f}")
    if data.price_forecast_slope_per_yr > 0.0:
        mults = {k: round(data.price_multiplier_for_year(k), 4) for k in config.DEFAULT_MILESTONE_YEARS}
        print(
            f"Price Index Forecast  : +{data.price_forecast_slope_per_yr:.3f}/yr "
            f"(2026 base={data.price_index_base_2026:.2f}) -> mults k={{1,10,20,30}}: {mults}"
        )
    if data.panel_spec:
        ps = data.panel_spec
        print(
            f"Roof Audit Spec       : {ps['model']} | {ps['available_roof_m2']:,.0f} m2 -> "
            f"{ps['max_panels']:,.1f} panels = {ps['audit_pv_max_kw']:,.1f} kW max"
        )
    tier_counts = pd.Series(data.tou_tier).value_counts().to_dict()
    print(f"TOU hour breakdown    : {tier_counts}")


if __name__ == "__main__":
    loaded = load_microgrid_data()
    print_data_summary(loaded)
