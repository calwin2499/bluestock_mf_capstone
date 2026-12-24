"""Day 4 Fund Performance Analytics Pipeline for Bluestock Mutual Fund Capstone.

Computes trading-day filtered financial performance, risk, composite scorecard,
and benchmark comparison analytics across all 40 mutual fund schemes using
`pathlib.Path` (zero hard-coded paths):
1. Daily Returns (`nav_t / nav_{t-1} - 1`) filtered strictly to actual trading days
   present in `benchmark_indices.csv` (eliminating forward-filled weekend/holiday 0% rows),
   with distribution and NaN/Inf validation.
2. Trailing CAGR (1Y, 3Y, 5Y) via `(NAV_end / NAV_start) ** (252 / n_trading_days) - 1`,
   leaving 5Y CAGR as `NaN` with an explicit note when history is under 5 years.
3. Annualized Sharpe Ratio (`Rf = 0.065`, 6.5% RBI repo rate proxy) ranked descending
   across all 40 schemes.
4. Annualized Sortino Ratio using downside standard deviation of strictly negative
   return days (`std(returns[returns < 0]) * sqrt(252)`).
5. OLS Alpha & Beta against Nifty 100 (`NIFTY100`) daily returns via
   `scipy.stats.linregress(benchmark_returns, fund_returns)`, exported to
   `data/processed/alpha_beta.csv`.
6. Maximum Drawdown (`min(nav / nav.cummax() - 1)`) with exact `peak_date` and
   `trough_date` for each scheme.
7. Composite Fund Scorecard (0–100) combining percentile ranks of 3Y CAGR (30%),
   Sharpe Ratio (25%), Alpha (20%), inverse Expense Ratio (15%), and inverse
   Max Drawdown magnitude (10%), exported to `data/processed/fund_scorecard.csv`.
8. Annualized Tracking Error vs Nifty 100 (`std(fund_return - benchmark_return) * sqrt(252)`)
   for all 40 funds, plus a 300 DPI 3-year rebased (Base = 100) performance chart of the
   Top 5 Scorecard funds vs Nifty 50 and Nifty 100 saved to
   `reports/charts/benchmark_comparison_3yr.png`.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from scipy.stats import linregress

TRADING_DAYS_PER_YEAR: int = 252
RISK_FREE_RATE: float = 0.065
BENCHMARK_INDEX_NAME: str = "NIFTY100"
EXPECTED_SCHEME_COUNT: int = 40

SCORECARD_WEIGHTS: dict[str, float] = {
    "cagr_3y": 0.30,
    "sharpe_ratio": 0.25,
    "alpha": 0.20,
    "expense_ratio_inv": 0.15,
    "max_drawdown_inv": 0.10,
}

# Bluestock Executive Palette (Deep Navy, Teal, Slate, Amber Accents)
PALETTE: dict[str, str] = {
    "navy": "#0B2545",
    "navy_mid": "#134074",
    "cobalt": "#1D4ED8",
    "teal": "#0D9488",
    "teal_dark": "#0F766E",
    "teal_light": "#14B8A6",
    "amber": "#D97706",
    "amber_light": "#FEF3C7",
    "slate_dark": "#334155",
    "slate": "#475569",
    "slate_light": "#94A3B8",
    "slate_bg": "#F8FAFC",
    "grid": "#E2E8F0",
}


def get_project_root() -> Path:
    """Resolve the project root directory dynamically using `pathlib.Path`."""
    return Path(__file__).resolve().parent.parent


def load_input_datasets(
    processed_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load processed NAV, benchmark, fund master, and scheme performance CSVs.

    Args:
        processed_dir: Path to `data/processed/` directory.

    Returns:
        Tuple of `(nav_df, benchmark_df, fund_master_df, scheme_perf_df)`.
    """
    nav_path = processed_dir / "nav_history.csv"
    benchmark_path = processed_dir / "benchmark_indices.csv"
    fund_master_path = processed_dir / "fund_master.csv"
    scheme_perf_path = processed_dir / "scheme_performance.csv"

    for file_path in (nav_path, benchmark_path, fund_master_path, scheme_perf_path):
        if not file_path.exists():
            raise FileNotFoundError(f"Required input dataset not found: {file_path}")

    nav_df = pd.read_csv(nav_path, parse_dates=["date"])
    benchmark_df = pd.read_csv(benchmark_path, parse_dates=["date"])
    fund_master_df = pd.read_csv(fund_master_path)
    scheme_perf_df = pd.read_csv(scheme_perf_path)

    if fund_master_df["amfi_code"].nunique() != EXPECTED_SCHEME_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_SCHEME_COUNT} schemes in fund_master.csv, "
            f"found {fund_master_df['amfi_code'].nunique()}."
        )

    return nav_df, benchmark_df, fund_master_df, scheme_perf_df


def filter_trading_day_navs(
    nav_df: pd.DataFrame,
    benchmark_df: pd.DataFrame,
) -> pd.DataFrame:
    """Filter NAV history strictly to actual trading days in `benchmark_indices.csv`.

    Eliminates forward-filled weekend and holiday rows (0% synthetic returns) so
    daily return volatility, Sharpe, Sortino, Tracking Error, and OLS Beta are undistorted.

    Args:
        nav_df: DataFrame from `nav_history.csv` with `amfi_code`, `date`, `nav`.
        benchmark_df: DataFrame from `benchmark_indices.csv` with `date`, `index_name`, `close_value`.

    Returns:
        Filtered NAV DataFrame sorted by `['amfi_code', 'date']`.
    """
    trading_dates = set(benchmark_df["date"].dropna().unique())
    if not trading_dates:
        raise ValueError("No trading dates found in benchmark_indices.csv.")

    filtered_nav = (
        nav_df[nav_df["date"].isin(trading_dates)]
        .copy()
        .sort_values(["amfi_code", "date"])
        .reset_index(drop=True)
    )

    if (filtered_nav["nav"] <= 0).any():
        raise ValueError("Non-positive NAV values detected in trading-day NAV series.")

    if filtered_nav.duplicated(subset=["amfi_code", "date"]).any():
        raise ValueError("Duplicate (amfi_code, date) pairs found in filtered NAV history.")

    return filtered_nav


def compute_daily_returns(
    trading_nav_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compute daily simple returns (`nav_t / nav_{t-1} - 1`) and validate distributions.

    Args:
        trading_nav_df: Trading-day filtered NAV DataFrame sorted by `['amfi_code', 'date']`.

    Returns:
        Tuple of:
            - `returns_df`: DataFrame with `amfi_code`, `date`, `nav`, `daily_return`
              (initial start-date row per scheme dropped).
            - `validation_stats`: Dictionary with `total_obs`, `schemes`, `min`, `max`,
              `mean`, `std`, `nan_count`, and `inf_count`.
    """
    df = trading_nav_df.sort_values(["amfi_code", "date"]).copy()
    prev_nav = df.groupby("amfi_code")["nav"].shift(1)
    df["daily_return"] = (df["nav"] / prev_nav) - 1.0

    first_idx_per_scheme = df.groupby("amfi_code", as_index=False).nth(0).index
    returns_df = df.drop(index=first_idx_per_scheme).reset_index(drop=True)

    nan_count = int(returns_df["daily_return"].isna().sum())
    inf_count = int(np.isinf(returns_df["daily_return"].to_numpy(dtype=float)).sum())
    if nan_count != 0 or inf_count != 0:
        raise ValueError(
            f"Daily return validation failed: NaN={nan_count}, Inf={inf_count}."
        )

    validation_stats: dict[str, Any] = {
        "schemes": int(returns_df["amfi_code"].nunique()),
        "total_obs": int(len(returns_df)),
        "obs_per_scheme": int(returns_df.groupby("amfi_code").size().min()),
        "min": float(returns_df["daily_return"].min()),
        "max": float(returns_df["daily_return"].max()),
        "mean": float(returns_df["daily_return"].mean()),
        "std": float(returns_df["daily_return"].std(ddof=1)),
        "nan_count": nan_count,
        "inf_count": inf_count,
    }
    return returns_df, validation_stats


def compute_cagr_metrics(
    trading_nav_df: pd.DataFrame,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """Compute trailing 1Y, 3Y, and 5Y CAGR for all schemes on trading-day NAVs.

    Uses `CAGR = (NAV_end / NAV_start) ** (252 / n_trading_days) - 1` where a
    `k`-year horizon requires `n_trading_days = k * 252` trading intervals
    (and >= `k` calendar years for 5Y validation). Schemes with fewer than 5 years
    of history keep `cagr_5y` as `NaN` with an explanatory note.

    Args:
        trading_nav_df: Trading-day filtered NAV DataFrame sorted by `['amfi_code', 'date']`.
        trading_days_per_year: Number of trading days per year (default 252).

    Returns:
        DataFrame with `amfi_code`, `start_date`, `end_date`, `trading_days`,
        `cagr_1y`, `cagr_3y`, `cagr_5y`, `cagr_inception`, and `cagr_5y_note`.
    """
    records: list[dict[str, Any]] = []
    horizons = {
        "cagr_1y": 1 * trading_days_per_year,
        "cagr_3y": 3 * trading_days_per_year,
        "cagr_5y": 5 * trading_days_per_year,
    }

    for amfi_code, grp in trading_nav_df.groupby("amfi_code", sort=True):
        grp_sorted = grp.sort_values("date").reset_index(drop=True)
        n_points = len(grp_sorted)
        n_intervals = n_points - 1
        start_dt = grp_sorted["date"].iloc[0]
        end_dt = grp_sorted["date"].iloc[-1]
        calendar_years = (end_dt - start_dt).days / 365.25

        nav_end = float(grp_sorted["nav"].iloc[-1])
        nav_first = float(grp_sorted["nav"].iloc[0])
        cagr_inception = (nav_end / nav_first) ** (trading_days_per_year / n_intervals) - 1.0

        row: dict[str, Any] = {
            "amfi_code": int(amfi_code),
            "start_date": start_dt.strftime("%Y-%m-%d"),
            "end_date": end_dt.strftime("%Y-%m-%d"),
            "trading_days": n_points,
            "cagr_inception": float(cagr_inception),
        }

        for col_name, req_intervals in horizons.items():
            if col_name == "cagr_5y" and (
                n_intervals < req_intervals or calendar_years < 5.0
            ):
                row[col_name] = np.nan
                row["cagr_5y_note"] = (
                    f"NaN (<5Y history: {n_intervals} trading intervals / "
                    f"{calendar_years:.2f} calendar yrs)"
                )
            elif n_intervals >= req_intervals:
                nav_start = float(grp_sorted["nav"].iloc[-(req_intervals + 1)])
                row[col_name] = float(
                    (nav_end / nav_start) ** (trading_days_per_year / req_intervals) - 1.0
                )
                if col_name == "cagr_5y":
                    row["cagr_5y_note"] = "Computed (full 5Y trading history)"
            else:
                row[col_name] = np.nan

        records.append(row)

    return pd.DataFrame(records)


def compute_sharpe_and_sortino(
    returns_df: pd.DataFrame,
    risk_free_rate: float = RISK_FREE_RATE,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """Compute annualized Sharpe Ratio (with descending rank) and Sortino Ratio.

    Formulas:
        - `annualized_return = mean_daily_return * 252`
        - `annualized_volatility = std_daily_return * sqrt(252)`
        - `sharpe_ratio = (annualized_return - Rf) / annualized_volatility`
        - `downside_std_ann = std(returns[returns < 0]) * sqrt(252)`
        - `sortino_ratio = (annualized_return - Rf) / downside_std_ann`

    Args:
        returns_df: Trading-day daily returns DataFrame (`amfi_code`, `daily_return`).
        risk_free_rate: Annual risk-free rate decimal (default `0.065` for 6.5%).
        trading_days_per_year: Annualization factor (default `252`).

    Returns:
        DataFrame with return, volatility, Sharpe, `sharpe_rank` (1 = highest), and Sortino metrics.
    """
    sqrt_ann = math.sqrt(trading_days_per_year)
    records: list[dict[str, Any]] = []

    for amfi_code, grp in returns_df.groupby("amfi_code", sort=True):
        rets = grp["daily_return"]
        mean_daily = float(rets.mean())
        std_daily = float(rets.std(ddof=1))

        ann_return = mean_daily * trading_days_per_year
        ann_vol = std_daily * sqrt_ann
        excess_return = ann_return - risk_free_rate

        sharpe = excess_return / ann_vol if ann_vol > 0 else np.nan

        neg_rets = rets[rets < 0.0]
        neg_days = int(len(neg_rets))
        downside_std_daily = float(neg_rets.std(ddof=1)) if neg_days > 1 else np.nan
        downside_std_ann = (
            downside_std_daily * sqrt_ann
            if not np.isnan(downside_std_daily)
            else np.nan
        )
        sortino = (
            excess_return / downside_std_ann
            if (not np.isnan(downside_std_ann) and downside_std_ann > 0)
            else np.nan
        )

        records.append(
            {
                "amfi_code": int(amfi_code),
                "return_obs": int(len(rets)),
                "mean_daily_return": mean_daily,
                "std_daily_return": std_daily,
                "annualized_return": ann_return,
                "annualized_volatility": ann_vol,
                "sharpe_ratio": float(sharpe),
                "negative_return_days": neg_days,
                "downside_deviation_ann": float(downside_std_ann),
                "sortino_ratio": float(sortino),
            }
        )

    df_ratios = pd.DataFrame(records)
    df_ratios = df_ratios.sort_values("sharpe_ratio", ascending=False).reset_index(drop=True)
    df_ratios["sharpe_rank"] = np.arange(1, len(df_ratios) + 1, dtype=int)
    return df_ratios


def _get_benchmark_returns(
    benchmark_df: pd.DataFrame,
    benchmark_name: str = BENCHMARK_INDEX_NAME,
) -> pd.DataFrame:
    """Extract sorted daily returns for a given benchmark index."""
    bm_sub = (
        benchmark_df[benchmark_df["index_name"] == benchmark_name]
        .copy()
        .sort_values("date")
        .reset_index(drop=True)
    )
    if bm_sub.empty:
        raise ValueError(f"Benchmark '{benchmark_name}' not found in benchmark_indices.csv.")

    bm_sub["benchmark_return"] = (bm_sub["close_value"] / bm_sub["close_value"].shift(1)) - 1.0
    return bm_sub.dropna(subset=["benchmark_return"])[["date", "benchmark_return"]]


def compute_alpha_beta(
    returns_df: pd.DataFrame,
    benchmark_df: pd.DataFrame,
    fund_master_df: pd.DataFrame,
    benchmark_name: str = BENCHMARK_INDEX_NAME,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """Estimate OLS Alpha and Beta of each scheme against Nifty 100 daily returns.

    Aligns each scheme's daily returns with `NIFTY100` daily returns on `date` and
    runs `scipy.stats.linregress(benchmark_returns, fund_returns)`:
        - `beta = slope`
        - `alpha = intercept * 252`
        - `r_squared = r_value ** 2`
        - `p_value = pvalue`

    Args:
        returns_df: Trading-day daily returns DataFrame (`amfi_code`, `date`, `daily_return`).
        benchmark_df: Benchmark indices DataFrame (`date`, `index_name`, `close_value`).
        fund_master_df: Fund metadata DataFrame (`amfi_code`, `scheme_name`, etc.).
        benchmark_name: Target benchmark identifier in `benchmark_indices.csv` (`'NIFTY100'`).
        trading_days_per_year: Annualization multiplier for daily intercept (default `252`).

    Returns:
        DataFrame ready for export to `data/processed/alpha_beta.csv`.
    """
    bm_rets = _get_benchmark_returns(benchmark_df, benchmark_name=benchmark_name)

    records: list[dict[str, Any]] = []
    for amfi_code, grp in returns_df.groupby("amfi_code", sort=True):
        aligned = grp[["date", "daily_return"]].merge(bm_rets, on="date", how="inner").sort_values("date")
        if len(aligned) < 30:
            raise ValueError(f"Insufficient aligned return observations for scheme {amfi_code}: {len(aligned)}")

        reg = linregress(
            aligned["benchmark_return"].to_numpy(dtype=float),
            aligned["daily_return"].to_numpy(dtype=float),
        )
        beta = float(reg.slope)
        alpha = float(reg.intercept * trading_days_per_year)
        r_squared = float(reg.rvalue ** 2)
        p_value = float(reg.pvalue)

        records.append(
            {
                "amfi_code": int(amfi_code),
                "benchmark_index": benchmark_name,
                "aligned_obs": int(len(aligned)),
                "beta": beta,
                "alpha": alpha,
                "alpha_pct": alpha * 100.0,
                "r_squared": r_squared,
                "p_value": p_value,
                "std_err": float(reg.stderr),
            }
        )

    reg_df = pd.DataFrame(records)
    meta_cols = ["amfi_code", "scheme_name", "fund_house", "category", "sub_category", "plan"]
    alpha_beta_df = (
        fund_master_df[meta_cols]
        .merge(reg_df, on="amfi_code", how="inner")
        .sort_values("alpha", ascending=False)
        .reset_index(drop=True)
    )
    return alpha_beta_df


def compute_max_drawdown(trading_nav_df: pd.DataFrame) -> pd.DataFrame:
    """Compute Maximum Drawdown and exact peak/trough dates for each scheme.

    Formula:
        - `drawdown = nav / nav.cummax() - 1`
        - `max_drawdown = drawdown.min()`
        - `trough_date`: date where `drawdown` attains `max_drawdown`
        - `peak_date`: date on or before `trough_date` where running peak NAV occurred

    Args:
        trading_nav_df: Trading-day filtered NAV DataFrame sorted by `['amfi_code', 'date']`.

    Returns:
        DataFrame with `amfi_code`, `max_drawdown`, `max_drawdown_pct`, `peak_date`, `trough_date`.
    """
    records: list[dict[str, Any]] = []

    for amfi_code, grp in trading_nav_df.groupby("amfi_code", sort=True):
        g = grp.sort_values("date").reset_index(drop=True)
        running_max = g["nav"].cummax()
        drawdown = (g["nav"] / running_max) - 1.0

        trough_idx = int(drawdown.idxmin())
        max_dd = float(drawdown.iloc[trough_idx])
        trough_dt = g.loc[trough_idx, "date"]

        pre_trough = g.iloc[: trough_idx + 1]
        peak_idx = int(pre_trough["nav"].idxmax())
        peak_dt = g.loc[peak_idx, "date"]

        records.append(
            {
                "amfi_code": int(amfi_code),
                "max_drawdown": max_dd,
                "max_drawdown_pct": max_dd * 100.0,
                "peak_date": peak_dt.strftime("%Y-%m-%d"),
                "trough_date": trough_dt.strftime("%Y-%m-%d"),
            }
        )

    return pd.DataFrame(records)


def compute_tracking_error(
    returns_df: pd.DataFrame,
    benchmark_df: pd.DataFrame,
    benchmark_name: str = BENCHMARK_INDEX_NAME,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """Compute annualized Tracking Error vs Nifty 100 for all 40 schemes.

    Formula:
        `tracking_error = std(fund_return - benchmark_return) * sqrt(252)`
    Computes both full-history `tracking_error` and trailing 3-year `tracking_error_3y`.

    Args:
        returns_df: Trading-day daily returns DataFrame (`amfi_code`, `date`, `daily_return`).
        benchmark_df: Benchmark indices DataFrame (`date`, `index_name`, `close_value`).
        benchmark_name: Benchmark index name in `benchmark_indices.csv` (default `'NIFTY100'`).
        trading_days_per_year: Trading days per year (default `252`).

    Returns:
        DataFrame with `amfi_code`, `tracking_error`, `tracking_error_pct`,
        `tracking_error_3y`, and `tracking_error_3y_pct`.
    """
    bm_rets = _get_benchmark_returns(benchmark_df, benchmark_name=benchmark_name)
    max_dt = bm_rets["date"].max()
    cutoff_3y = max_dt - pd.DateOffset(years=3)
    sqrt_ann = math.sqrt(trading_days_per_year)

    records: list[dict[str, Any]] = []
    for amfi_code, grp in returns_df.groupby("amfi_code", sort=True):
        aligned = grp[["date", "daily_return"]].merge(bm_rets, on="date", how="inner").sort_values("date")
        active_diff = aligned["daily_return"] - aligned["benchmark_return"]
        te_full = float(active_diff.std(ddof=1) * sqrt_ann)

        aligned_3y = aligned[aligned["date"] >= cutoff_3y]
        active_diff_3y = aligned_3y["daily_return"] - aligned_3y["benchmark_return"]
        te_3y = float(active_diff_3y.std(ddof=1) * sqrt_ann)

        records.append(
            {
                "amfi_code": int(amfi_code),
                "tracking_error": te_full,
                "tracking_error_pct": te_full * 100.0,
                "tracking_error_3y": te_3y,
                "tracking_error_3y_pct": te_3y * 100.0,
            }
        )

    return pd.DataFrame(records)


def _percentile_rank_0_100(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """Scale values to a 0–100 percentile rank across schemes (`0` = worst, `100` = best).

    Args:
        series: Numeric pandas Series across schemes.
        higher_is_better: If `False`, inverts direction so smaller values get higher scores.

    Returns:
        Series of percentile scores in `[0.0, 100.0]`.
    """
    oriented = series.astype(float) if higher_is_better else -series.astype(float)
    valid_count = int(oriented.notna().sum())
    if valid_count <= 1:
        return pd.Series(100.0, index=series.index)
    ranks = oriented.rank(method="average", ascending=True)
    return ((ranks - 1.0) / (valid_count - 1.0)) * 100.0


def compute_composite_scorecard(metrics_df: pd.DataFrame) -> pd.DataFrame:
    """Build the 0–100 Composite Fund Scorecard across all 40 schemes.

    Weighting structure:
        - 30% × 3Y CAGR percentile rank (higher = better)
        - 25% × Sharpe Ratio percentile rank (higher = better)
        - 20% × Alpha percentile rank (higher = better)
        - 15% × Expense Ratio percentile rank (inverse — lower TER = higher score)
        - 10% × Max Drawdown magnitude percentile rank (inverse — smaller |MDD| = higher score)

    Args:
        metrics_df: Master metrics DataFrame containing `cagr_3y`, `sharpe_ratio`,
            `alpha`, `expense_ratio_pct`, `max_drawdown`, and `tracking_error`.

    Returns:
        Scorecard DataFrame sorted descending by `scorecard_score` with `scorecard_rank` (1–40).
    """
    df = metrics_df.copy()

    df["cagr_3y_pct_rank"] = _percentile_rank_0_100(df["cagr_3y"], higher_is_better=True)
    df["sharpe_pct_rank"] = _percentile_rank_0_100(df["sharpe_ratio"], higher_is_better=True)
    df["alpha_pct_rank"] = _percentile_rank_0_100(df["alpha"], higher_is_better=True)
    df["expense_ratio_pct_rank"] = _percentile_rank_0_100(
        df["expense_ratio_pct"], higher_is_better=False
    )
    df["max_drawdown_pct_rank"] = _percentile_rank_0_100(
        df["max_drawdown"].abs(), higher_is_better=False
    )

    df["scorecard_score"] = (
        SCORECARD_WEIGHTS["cagr_3y"] * df["cagr_3y_pct_rank"]
        + SCORECARD_WEIGHTS["sharpe_ratio"] * df["sharpe_pct_rank"]
        + SCORECARD_WEIGHTS["alpha"] * df["alpha_pct_rank"]
        + SCORECARD_WEIGHTS["expense_ratio_inv"] * df["expense_ratio_pct_rank"]
        + SCORECARD_WEIGHTS["max_drawdown_inv"] * df["max_drawdown_pct_rank"]
    )

    df = df.sort_values(
        ["scorecard_score", "sharpe_ratio", "cagr_3y"],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    df["scorecard_rank"] = np.arange(1, len(df) + 1, dtype=int)

    ordered_cols = [
        "scorecard_rank",
        "amfi_code",
        "scheme_name",
        "fund_house",
        "category",
        "sub_category",
        "plan",
        "scorecard_score",
        "cagr_3y_pct_rank",
        "sharpe_pct_rank",
        "alpha_pct_rank",
        "expense_ratio_pct_rank",
        "max_drawdown_pct_rank",
        "cagr_1y",
        "cagr_3y",
        "sharpe_ratio",
        "sortino_ratio",
        "alpha",
        "beta",
        "expense_ratio_pct",
        "max_drawdown",
        "tracking_error",
        "tracking_error_pct",
    ]
    return df[ordered_cols]


def _decollide_label_positions(
    raw_ys: list[float],
    min_gap: float,
) -> list[float]:
    """Adjust vertical label coordinates minimally so end-of-line annotations never overlap."""
    if not raw_ys:
        return []
    indexed = sorted(enumerate(raw_ys), key=lambda item: item[1])
    adjusted = [y for _, y in indexed]

    for i in range(1, len(adjusted)):
        if adjusted[i] - adjusted[i - 1] < min_gap:
            adjusted[i] = adjusted[i - 1] + min_gap

    # Center shift softly around original mean while preserving spacing
    shift = float(np.mean([y for _, y in indexed]) - np.mean(adjusted))
    adjusted = [y + shift for y in adjusted]

    out = [0.0] * len(raw_ys)
    for (orig_idx, _), adj_y in zip(indexed, adjusted):
        out[orig_idx] = adj_y
    return out


def plot_top5_benchmark_comparison_3yr(
    scorecard_df: pd.DataFrame,
    trading_nav_df: pd.DataFrame,
    benchmark_df: pd.DataFrame,
    output_path: Path,
) -> pd.DataFrame:
    """Plot 3-year rebased (Base = 100) Top 5 Scorecard funds vs Nifty 50 and Nifty 100.

    Saves a 300 DPI executive visualization using the Bluestock navy/teal/amber palette,
    including Tracking Error vs Nifty 100 in the legend and final rebased value callouts.

    Args:
        scorecard_df: Composite scorecard DataFrame sorted by `scorecard_rank`.
        trading_nav_df: Trading-day filtered NAV DataFrame.
        benchmark_df: Benchmark indices DataFrame containing `NIFTY50` and `NIFTY100`.
        output_path: Target PNG path (`reports/charts/benchmark_comparison_3yr.png`).

    Returns:
        Summary DataFrame of the 3-year rebased start/end values for the Top 5 funds + 2 benchmarks.
    """
    top5 = scorecard_df.nsmallest(5, "scorecard_rank").copy()

    end_dt = trading_nav_df["date"].max()
    start_dt = end_dt - pd.DateOffset(years=3)

    # Filter Top 5 scheme NAVs over trailing 3 years and rebase to Base = 100
    nav_3y = trading_nav_df[
        trading_nav_df["amfi_code"].isin(top5["amfi_code"])
        & (trading_nav_df["date"] >= start_dt)
        & (trading_nav_df["date"] <= end_dt)
    ].copy()

    bm_3y = benchmark_df[
        benchmark_df["index_name"].isin(["NIFTY50", "NIFTY100"])
        & (benchmark_df["date"] >= start_dt)
        & (benchmark_df["date"] <= end_dt)
    ].copy()

    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": PALETTE["slate_bg"],
            "axes.edgecolor": PALETTE["grid"],
            "axes.labelcolor": PALETTE["navy"],
            "axes.titlecolor": PALETTE["navy"],
            "xtick.color": PALETTE["slate"],
            "ytick.color": PALETTE["slate"],
            "grid.color": PALETTE["grid"],
            "grid.linestyle": "--",
            "grid.alpha": 0.7,
            "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
        }
    )

    fig, ax = plt.subplots(figsize=(15.5, 8.8), dpi=300)

    fund_colors = [
        PALETTE["amber"],       # Rank #1 accent highlight
        PALETTE["navy"],        # Rank #2
        PALETTE["teal"],        # Rank #3
        PALETTE["cobalt"],      # Rank #4
        PALETTE["teal_light"],  # Rank #5
    ]

    series_to_annotate: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []

    for idx, (_, fund_row) in enumerate(top5.iterrows()):
        code = int(fund_row["amfi_code"])
        f_series = nav_3y[nav_3y["amfi_code"] == code].sort_values("date").reset_index(drop=True)
        base_val = float(f_series["nav"].iloc[0])
        f_series["rebased"] = (f_series["nav"] / base_val) * 100.0
        final_val = float(f_series["rebased"].iloc[-1])

        short_name = (
            fund_row["scheme_name"]
            .replace(" - Regular Plan - Growth", " (Reg)")
            .replace(" - Direct Plan - Growth", " (Dir)")
            .replace(" - Regular - Growth", " (Reg)")
            .replace(" - Direct - Growth", " (Dir)")
        )
        rank_no = int(fund_row["scorecard_rank"])
        score_val = float(fund_row["scorecard_score"])
        te_pct = float(fund_row["tracking_error_pct"])
        color = fund_colors[idx]
        lw = 2.7 if idx == 0 else 2.05

        legend_label = (
            f"#{rank_no} {short_name}  |  Score: {score_val:.1f}  |  "
            f"TE vs Nifty 100: {te_pct:.1f}%  |  End: {final_val:.1f}"
        )
        ax.plot(
            f_series["date"],
            f_series["rebased"],
            color=color,
            linewidth=lw,
            label=legend_label,
            zorder=5 + (5 - idx),
        )
        ax.scatter(
            [f_series["date"].iloc[-1]],
            [final_val],
            color=color,
            s=36 if idx > 0 else 52,
            zorder=12,
            edgecolors="white",
            linewidths=0.8,
        )

        series_to_annotate.append(
            {
                "last_date": f_series["date"].iloc[-1],
                "final_val": final_val,
                "label": f"#{rank_no} {short_name}: {final_val:.1f} ({final_val - 100.0:+.1f}%)",
                "color": color,
                "bold": idx == 0,
            }
        )
        summary_rows.append(
            {
                "series_name": fund_row["scheme_name"],
                "type": f"Top #{rank_no} Fund",
                "start_date": f_series["date"].iloc[0].strftime("%Y-%m-%d"),
                "end_date": f_series["date"].iloc[-1].strftime("%Y-%m-%d"),
                "final_rebased_100": final_val,
                "cumulative_return_pct": final_val - 100.0,
                "tracking_error_pct": te_pct,
            }
        )

    benchmark_styles = [
        ("NIFTY100", "Nifty 100 Benchmark", PALETTE["slate_dark"], "--", 2.2),
        ("NIFTY50", "Nifty 50 Benchmark", PALETTE["slate"], "-.", 2.0),
    ]
    for bm_code, bm_title, bm_color, bm_ls, bm_lw in benchmark_styles:
        b_series = bm_3y[bm_3y["index_name"] == bm_code].sort_values("date").reset_index(drop=True)
        b_base = float(b_series["close_value"].iloc[0])
        b_series["rebased"] = (b_series["close_value"] / b_base) * 100.0
        b_final = float(b_series["rebased"].iloc[-1])

        te_note = "0.0% (Ref)" if bm_code == "NIFTY100" else "Benchmark"
        ax.plot(
            b_series["date"],
            b_series["rebased"],
            color=bm_color,
            linestyle=bm_ls,
            linewidth=bm_lw,
            label=f"{bm_title} ({bm_code})  |  {te_note}  |  End: {b_final:.1f}",
            zorder=4,
        )
        ax.scatter(
            [b_series["date"].iloc[-1]],
            [b_final],
            color=bm_color,
            s=34,
            zorder=11,
            edgecolors="white",
            linewidths=0.8,
        )
        series_to_annotate.append(
            {
                "last_date": b_series["date"].iloc[-1],
                "final_val": b_final,
                "label": f"{bm_title}: {b_final:.1f} ({b_final - 100.0:+.1f}%)",
                "color": bm_color,
                "bold": False,
            }
        )
        summary_rows.append(
            {
                "series_name": bm_title,
                "type": "Benchmark",
                "start_date": b_series["date"].iloc[0].strftime("%Y-%m-%d"),
                "end_date": b_series["date"].iloc[-1].strftime("%Y-%m-%d"),
                "final_rebased_100": b_final,
                "cumulative_return_pct": b_final - 100.0,
                "tracking_error_pct": 0.0 if bm_code == "NIFTY100" else np.nan,
            }
        )

    # Base = 100 reference line
    ax.axhline(100.0, color=PALETTE["slate_light"], linestyle=":", linewidth=1.2, zorder=2)

    # De-collide right-edge final value callout labels
    y_min, y_max = ax.get_ylim()
    y_span = max(y_max - y_min, 40.0)
    min_gap = y_span * 0.043
    adj_ys = _decollide_label_positions([item["final_val"] for item in series_to_annotate], min_gap=min_gap)

    max_x = max(item["last_date"] for item in series_to_annotate)
    ax.set_xlim(start_dt - pd.Timedelta(days=12), max_x + pd.Timedelta(days=235))

    for item, adj_y in zip(series_to_annotate, adj_ys):
        ax.annotate(
            item["label"],
            xy=(item["last_date"], item["final_val"]),
            xytext=(item["last_date"] + pd.Timedelta(days=12), adj_y),
            fontsize=8.9,
            fontweight="bold" if item["bold"] else "semibold",
            color=item["color"],
            va="center",
            ha="left",
            bbox=dict(
                boxstyle="round,pad=0.22",
                facecolor=PALETTE["amber_light"] if item["bold"] else "white",
                edgecolor=item["color"],
                linewidth=1.1 if item["bold"] else 0.75,
                alpha=0.95,
            ),
            arrowprops=dict(
                arrowstyle="-",
                color=item["color"],
                lw=0.85,
                alpha=0.75,
            ),
            zorder=15,
        )

    actual_start_str = nav_3y["date"].min().strftime("%d %b %Y")
    actual_end_str = nav_3y["date"].max().strftime("%d %b %Y")

    ax.set_title(
        "Top 5 Composite Scorecard Mutual Funds vs Nifty 50 & Nifty 100 (3-Year Rebased = 100)\n",
        loc="left",
        fontsize=14.5,
        fontweight="bold",
        color=PALETTE["navy"],
        pad=14,
    )
    ax.text(
        0.0,
        1.015,
        f"Trading-day NAVs & benchmarks rebased to 100 on {actual_start_str} through {actual_end_str}  |  "
        "Legend reports Composite Score (0–100) & Annualized Tracking Error vs Nifty 100",
        transform=ax.transAxes,
        fontsize=10.0,
        color=PALETTE["slate"],
    )

    ax.set_xlabel("Trading Date", fontsize=11, fontweight="bold", labelpad=8)
    ax.set_ylabel("Rebased Index Value (Base = 100)", fontsize=11, fontweight="bold", labelpad=8)
    tick_dates = pd.date_range(
        start=pd.Timestamp(start_dt.year, start_dt.month, 1) + pd.offsets.MonthBegin(1),
        end=max_x + pd.Timedelta(days=5),
        freq="3MS",
    )
    ax.set_xticks(tick_dates)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("%.0f"))
    ax.grid(True)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.legend(
        loc="upper left",
        frameon=True,
        facecolor="white",
        edgecolor=PALETTE["grid"],
        framealpha=0.96,
        fontsize=8.8,
        title="Scheme / Benchmark  |  Scorecard & Tracking Error Summary",
        title_fontsize=9.3,
    )

    fig.text(
        0.01,
        0.01,
        "Source: Bluestock MF Capstone — Day 4 Performance Analytics "
        "(Composite Scorecard: 30% 3Y CAGR, 25% Sharpe, 20% Alpha, 15% Inv. TER, 10% Inv. Max Drawdown).",
        fontsize=8.6,
        color=PALETTE["slate"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    fig.savefig(output_path, dpi=300)
    plt.close(fig)

    return pd.DataFrame(summary_rows)


def run_metrics_pipeline(
    project_root: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Execute the full Day 4 performance metrics, scorecard, and chart pipeline.

    Exports:
        - `data/processed/alpha_beta.csv`
        - `data/processed/fund_performance_metrics.csv`
        - `data/processed/fund_scorecard.csv`
        - `reports/charts/benchmark_comparison_3yr.png`

    Args:
        project_root: Optional project root override; defaults to dynamic `Path` resolution.

    Returns:
        Tuple of `(metrics_master_df, alpha_beta_df, scorecard_df)`.
    """
    root = project_root or get_project_root()
    processed_dir = root / "data" / "processed"
    charts_dir = root / "reports" / "charts"

    nav_df, benchmark_df, fund_master_df, _ = load_input_datasets(processed_dir)
    trading_nav_df = filter_trading_day_navs(nav_df, benchmark_df)
    returns_df, ret_stats = compute_daily_returns(trading_nav_df)
    cagr_df = compute_cagr_metrics(trading_nav_df)
    ratios_df = compute_sharpe_and_sortino(returns_df)
    alpha_beta_df = compute_alpha_beta(returns_df, benchmark_df, fund_master_df)
    mdd_df = compute_max_drawdown(trading_nav_df)
    te_df = compute_tracking_error(returns_df, benchmark_df)

    # Export OLS regression results to data/processed/alpha_beta.csv
    alpha_beta_path = processed_dir / "alpha_beta.csv"
    alpha_beta_df.to_csv(alpha_beta_path, index=False)

    # Assemble complete 40-scheme master metrics table
    meta_cols = [
        "amfi_code",
        "scheme_name",
        "fund_house",
        "category",
        "sub_category",
        "plan",
        "expense_ratio_pct",
    ]
    metrics_master_df = (
        fund_master_df[meta_cols]
        .merge(cagr_df, on="amfi_code", how="inner")
        .merge(ratios_df, on="amfi_code", how="inner")
        .merge(
            alpha_beta_df[
                ["amfi_code", "benchmark_index", "beta", "alpha", "alpha_pct", "r_squared", "p_value"]
            ],
            on="amfi_code",
            how="inner",
        )
        .merge(mdd_df, on="amfi_code", how="inner")
        .merge(te_df, on="amfi_code", how="inner")
        .sort_values("sharpe_rank", ascending=True)
        .reset_index(drop=True)
    )

    metrics_master_path = processed_dir / "fund_performance_metrics.csv"
    metrics_master_df.to_csv(metrics_master_path, index=False)

    # Task 7: Composite Fund Scorecard (0–100)
    scorecard_df = compute_composite_scorecard(metrics_master_df)
    scorecard_path = processed_dir / "fund_scorecard.csv"
    scorecard_df.to_csv(scorecard_path, index=False)

    # Task 8: 3-Year Rebased Benchmark Comparison Chart (300 DPI)
    chart_path = charts_dir / "benchmark_comparison_3yr.png"
    rebased_summary_df = plot_top5_benchmark_comparison_3yr(
        scorecard_df=scorecard_df,
        trading_nav_df=trading_nav_df,
        benchmark_df=benchmark_df,
        output_path=chart_path,
    )

    # Domain & completeness assertions across all 40 schemes
    assert len(metrics_master_df) == EXPECTED_SCHEME_COUNT, "Scheme count mismatch in metrics_master_df."
    assert len(alpha_beta_df) == EXPECTED_SCHEME_COUNT, "Scheme count mismatch in alpha_beta_df."
    assert len(scorecard_df) == EXPECTED_SCHEME_COUNT, "Scheme count mismatch in scorecard_df."
    assert chart_path.exists() and chart_path.stat().st_size > 0, "3Y benchmark chart missing or empty."

    required_non_null = [
        "cagr_1y",
        "cagr_3y",
        "sharpe_ratio",
        "sortino_ratio",
        "beta",
        "alpha",
        "r_squared",
        "p_value",
        "max_drawdown",
        "peak_date",
        "trough_date",
        "tracking_error",
    ]
    for col in required_non_null:
        nulls = int(metrics_master_df[col].isna().sum())
        if nulls != 0:
            raise ValueError(f"Unexpected NaN count ({nulls}) in computed metric column '{col}'.")

    top_sharpe = metrics_master_df.iloc[0]
    bot_sharpe = metrics_master_df.iloc[-1]
    worst_mdd = metrics_master_df.loc[metrics_master_df["max_drawdown"].idxmin()]
    top_alpha = alpha_beta_df.iloc[0]
    top5_sc = scorecard_df.head(5)

    print("=" * 82)
    print("DAY 4 — FUND PERFORMANCE ANALYTICS & SCORECARD VERIFICATION SUMMARY")
    print("=" * 82)
    print(
        f"Schemes Computed      : {len(metrics_master_df)} / {EXPECTED_SCHEME_COUNT} "
        f"(Raw NAV rows: {len(nav_df):,} -> Trading-day NAV rows: {len(trading_nav_df):,})"
    )
    print(
        f"Daily Returns Valid   : {ret_stats['total_obs']:,} obs ({ret_stats['obs_per_scheme']} per scheme) | "
        f"NaN={ret_stats['nan_count']}, Inf={ret_stats['inf_count']}"
    )
    print(
        f"Daily Return Dist     : min={ret_stats['min']:.4%}, max={ret_stats['max']:.4%}, "
        f"mean={ret_stats['mean']:.4%}, std={ret_stats['std']:.4%}"
    )
    print(
        f"CAGR Summary (Mean)   : 1Y={metrics_master_df['cagr_1y'].mean():.2%}, "
        f"3Y={metrics_master_df['cagr_3y'].mean():.2%}, "
        f"5Y=NaN for {int(metrics_master_df['cagr_5y'].isna().sum())}/40 schemes (<5Y history: 4.40 cal yrs)"
    )
    print(
        f"Sharpe Ratio (Rf=6.5%): Rank #1 = {top_sharpe['scheme_name']} ({top_sharpe['sharpe_ratio']:.3f}) | "
        f"Rank #40 = {bot_sharpe['scheme_name']} ({bot_sharpe['sharpe_ratio']:.3f})"
    )
    print(
        f"Sortino Ratio Range   : min={metrics_master_df['sortino_ratio'].min():.3f}, "
        f"median={metrics_master_df['sortino_ratio'].median():.3f}, "
        f"max={metrics_master_df['sortino_ratio'].max():.3f}"
    )
    print(
        f"OLS vs NIFTY100       : Beta range [{alpha_beta_df['beta'].min():.4f}, {alpha_beta_df['beta'].max():.4f}] | "
        f"R² max={alpha_beta_df['r_squared'].max():.4f} | "
        f"Top Alpha = {top_alpha['scheme_name']} ({top_alpha['alpha']:.2%}, reg p={top_alpha['p_value']:.4g})"
    )
    print(
        f"Max Drawdown Range    : shallowest={metrics_master_df['max_drawdown'].max():.2%}, "
        f"deepest={worst_mdd['max_drawdown']:.2%} ({worst_mdd['scheme_name']}: "
        f"{worst_mdd['peak_date']} -> {worst_mdd['trough_date']})"
    )
    print(
        f"Tracking Error (Ann.) : min={metrics_master_df['tracking_error_pct'].min():.2f}%, "
        f"median={metrics_master_df['tracking_error_pct'].median():.2f}%, "
        f"max={metrics_master_df['tracking_error_pct'].max():.2f}%"
    )
    print("-" * 82)
    print("TOP 5 COMPOSITE SCORECARD FUNDS (0–100) & 3Y REBASED COMPARISON:")
    for _, r in top5_sc.iterrows():
        reb_val = float(
            rebased_summary_df.loc[
                rebased_summary_df["series_name"] == r["scheme_name"], "final_rebased_100"
            ].iloc[0]
        )
        print(
            f"  #{int(r['scorecard_rank'])} {r['scheme_name']:<48} | Score={r['scorecard_score']:5.2f} | "
            f"3Y CAGR={r['cagr_3y']:.2%} | Sharpe={r['sharpe_ratio']:.3f} | "
            f"TE={r['tracking_error_pct']:.2f}% | 3Y Rebased={reb_val:.1f}"
        )
    for _, b in rebased_summary_df[rebased_summary_df["type"] == "Benchmark"].iterrows():
        print(
            f"  [BM] {b['series_name']:<46} | 3Y Rebased={b['final_rebased_100']:.1f} "
            f"({b['cumulative_return_pct']:+.1f}%)"
        )
    print("-" * 82)
    print(f"Exported              : {alpha_beta_path.relative_to(root)} ({len(alpha_beta_df)} rows)")
    print(f"Exported              : {metrics_master_path.relative_to(root)} ({len(metrics_master_df)} rows)")
    print(f"Exported              : {scorecard_path.relative_to(root)} ({len(scorecard_df)} rows)")
    print(
        f"Saved 300 DPI Chart   : {chart_path.relative_to(root)} "
        f"({chart_path.stat().st_size / 1024:,.1f} KB)"
    )
    print("=" * 82)

    return metrics_master_df, alpha_beta_df, scorecard_df


if __name__ == "__main__":
    run_metrics_pipeline()
