"""Day 5 Advanced Analytics, Risk Metrics & Recommender Pipeline for Bluestock MF Capstone.

Computes institutional tail-risk metrics, portfolio concentration (HHI),
investor acquisition cohort & retention analytics, risk-profiled fund
recommendations, and 300 DPI executive charts using `pathlib.Path`
(zero hard-coded paths):
1. Value at Risk (VaR) & Conditional VaR (CVaR / Expected Shortfall):
   - Filters `nav_history.csv` strictly to actual trading days present in
     `benchmark_indices.csv` (consistent with Day 4) and computes daily returns
     across all 40 mutual fund schemes.
   - Computes Historical VaR and Gaussian Parametric VaR at 95% and 99% confidence
     levels, Historical CVaR (Expected Shortfall = mean of daily returns at or below
     the VaR threshold) at 95% and 99%, trailing 1-year (252-trading-day) and
     full-period annualized volatility, and tail-risk ratio (`CVaR_95 / VaR_95`).
   - Exports to `data/processed/risk_metrics_var_cvar.csv`.
2. Portfolio Concentration (HHI — Herfindahl-Hirschman Index):
   - Computes per equity/hybrid/index scheme in `portfolio_holdings.csv` (34 schemes):
     `HHI = sum(weight_pct ** 2)` on the 0–10,000 scale, Top-5 holding weight %,
     Top-10 holding weight %, unique holding count, effective number of holdings,
     sector concentration, and concentration tier
     (`Low < 1,500`, `Moderate 1,500–2,500`, `High > 2,500`).
   - Exports to `data/processed/portfolio_hhi_concentration.csv`.
3. Investor Cohort & Retention Analysis:
   - Assigns all 5,000 investors in `investor_transactions.csv` to their acquisition
     quarter (`cohort_quarter` = first transaction quarter) and evaluates across
     all subsequent active quarters: cohort size, cumulative & period-over-period
     retention rates, SIP vs Lumpsum retention & transaction stickiness, average
     ticket size by channel, and Redemption-to-Inflow ratio by cohort.
   - Exports to `data/processed/investor_cohort_retention.csv`.
4. Risk-Profiled Fund Recommender (`recommend_funds`):
   - Combines `fund_scorecard.csv`, `fund_master.csv`, `risk_metrics_var_cvar.csv`,
     and `portfolio_hhi_concentration.csv` to score and filter top-N funds for
     `Conservative`, `Moderate`, and `Aggressive` investor profiles parameterized
     by `horizon_years`, with quantitative rationale text.
   - Exports top-5 recommendations per profile to `data/processed/fund_recommendations.csv`.
5. High-Resolution (300 DPI) Visual Analytics (`reports/charts/`):
   - `17_var_cvar_risk_profile.png`: Top 15 riskiest vs safest schemes (95% Hist VaR & CVaR).
   - `18_portfolio_hhi_concentration.png`: Horizontal HHI bar chart with 1,500 & 2,500 thresholds.
   - `19_investor_cohort_retention.png`: Annotated Seaborn cohort retention heatmap.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import seaborn as sns
from scipy.stats import norm

TRADING_DAYS_PER_YEAR: int = 252
EXPECTED_SCHEME_COUNT: int = 40
HHI_LOW_THRESHOLD: float = 1500.0
HHI_HIGH_THRESHOLD: float = 2500.0

VALID_RISK_PROFILES: tuple[str, ...] = ("Conservative", "Moderate", "Aggressive")
DEFAULT_PROFILE_HORIZONS: dict[str, int] = {
    "Conservative": 2,
    "Moderate": 4,
    "Aggressive": 7,
}

# Bluestock Executive Palette (Deep Navy, Teal, Amber, Slate)
PALETTE: dict[str, str] = {
    "navy": "#0B2545",
    "navy_mid": "#134074",
    "teal": "#0D9488",
    "teal_dark": "#0F766E",
    "teal_light": "#14B8A6",
    "teal_pale": "#CCFBF1",
    "amber": "#D97706",
    "amber_mid": "#F59E0B",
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


def load_input_datasets(processed_dir: Path) -> dict[str, pd.DataFrame]:
    """Load all required processed datasets for Day 5 advanced analytics.

    Args:
        processed_dir: Path to `data/processed/` directory.

    Returns:
        Dictionary mapping dataset keys (`nav_history`, `benchmark_indices`,
        `investor_transactions`, `portfolio_holdings`, `fund_master`, `fund_scorecard`)
        to loaded pandas DataFrames.
    """
    file_map: dict[str, str] = {
        "nav_history": "nav_history.csv",
        "benchmark_indices": "benchmark_indices.csv",
        "investor_transactions": "investor_transactions.csv",
        "portfolio_holdings": "portfolio_holdings.csv",
        "fund_master": "fund_master.csv",
        "fund_scorecard": "fund_scorecard.csv",
    }

    datasets: dict[str, pd.DataFrame] = {}
    for key, filename in file_map.items():
        path = processed_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"Required input file missing: {path}")
        if key in {"nav_history", "benchmark_indices"}:
            datasets[key] = pd.read_csv(path, parse_dates=["date"])
        elif key == "investor_transactions":
            datasets[key] = pd.read_csv(path, parse_dates=["transaction_date"])
        else:
            datasets[key] = pd.read_csv(path)

    for master_key in ("fund_master", "fund_scorecard"):
        scheme_count = int(datasets[master_key]["amfi_code"].nunique())
        if scheme_count != EXPECTED_SCHEME_COUNT:
            raise ValueError(
                f"Expected {EXPECTED_SCHEME_COUNT} unique schemes in {master_key}, "
                f"found {scheme_count}."
            )

    return datasets


def filter_trading_day_navs(
    nav_df: pd.DataFrame,
    benchmark_df: pd.DataFrame,
) -> pd.DataFrame:
    """Filter `nav_history.csv` strictly to trading days present in `benchmark_indices.csv`.

    Eliminates forward-filled weekend and holiday rows (synthetic 0% daily returns)
    identically to the Day 4 performance pipeline.

    Args:
        nav_df: DataFrame from `nav_history.csv` (`amfi_code`, `date`, `nav`).
        benchmark_df: DataFrame from `benchmark_indices.csv` (`date`, `index_name`, `close_value`).

    Returns:
        Filtered NAV DataFrame sorted by `['amfi_code', 'date']`.
    """
    trading_dates = set(benchmark_df["date"].dropna().unique())
    if not trading_dates:
        raise ValueError("No valid trading dates found in benchmark_indices.csv.")

    filtered_nav = (
        nav_df[nav_df["date"].isin(trading_dates)]
        .copy()
        .sort_values(["amfi_code", "date"])
        .reset_index(drop=True)
    )

    if (filtered_nav["nav"] <= 0).any():
        raise ValueError("Non-positive NAV values found in filtered trading-day NAVs.")

    if filtered_nav.duplicated(subset=["amfi_code", "date"]).any():
        raise ValueError("Duplicate (amfi_code, date) pairs detected in filtered NAVs.")

    if int(filtered_nav["amfi_code"].nunique()) != EXPECTED_SCHEME_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_SCHEME_COUNT} schemes after trading-day filter, "
            f"found {filtered_nav['amfi_code'].nunique()}."
        )

    return filtered_nav


def compute_daily_returns(trading_nav_df: pd.DataFrame) -> pd.DataFrame:
    """Compute trading-day daily simple returns (`nav_t / nav_{t-1} - 1`) for all schemes.

    Args:
        trading_nav_df: Trading-day filtered NAV DataFrame sorted by `['amfi_code', 'date']`.

    Returns:
        DataFrame with `amfi_code`, `date`, `nav`, and `daily_return` (first row per
        scheme dropped; zero NaNs/Infs verified).
    """
    df = trading_nav_df.sort_values(["amfi_code", "date"]).copy()
    prev_nav = df.groupby("amfi_code")["nav"].shift(1)
    df["daily_return"] = (df["nav"] / prev_nav) - 1.0

    first_idx = df.groupby("amfi_code", as_index=False).nth(0).index
    returns_df = df.drop(index=first_idx).reset_index(drop=True)

    nan_count = int(returns_df["daily_return"].isna().sum())
    inf_count = int(np.isinf(returns_df["daily_return"].to_numpy(dtype=float)).sum())
    if nan_count != 0 or inf_count != 0:
        raise ValueError(f"Invalid daily returns detected: NaN={nan_count}, Inf={inf_count}.")

    return returns_df


def compute_var_cvar_metrics(
    returns_df: pd.DataFrame,
    fund_master_df: pd.DataFrame,
    scorecard_df: pd.DataFrame,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """Compute Historical & Parametric VaR (95%, 99%), Historical CVaR, Volatility, and Tail-Risk Ratio.

    Definitions (daily return convention, negative values represent left-tail losses):
        - `hist_var_95`: 5th percentile of empirical daily returns (`np.percentile(r, 5)`).
        - `hist_var_99`: 1st percentile of empirical daily returns (`np.percentile(r, 1)`).
        - `param_var_95`: `mean_daily + norm.ppf(0.05) * std_daily`.
        - `param_var_99`: `mean_daily + norm.ppf(0.01) * std_daily`.
        - `hist_cvar_95`: Expected Shortfall at 95% = `mean(r[r <= hist_var_95])`.
        - `hist_cvar_99`: Expected Shortfall at 99% = `mean(r[r <= hist_var_99])`.
        - `volatility_1y_ann`: Trailing 1-year (last 252 trading days) annualized volatility
          (`std(r[-252:], ddof=1) * sqrt(252)`).
        - `volatility_full_ann`: Full-history annualized volatility (`std_daily * sqrt(252)`).
        - `tail_risk_ratio`: `hist_cvar_95 / hist_var_95` (> 1.0 indicates excess tail severity).

    Args:
        returns_df: Trading-day daily returns DataFrame for all 40 schemes.
        fund_master_df: Scheme metadata DataFrame (`fund_master.csv`).
        scorecard_df: Day 4 composite scorecard DataFrame (`fund_scorecard.csv`).
        trading_days_per_year: Number of trading days per year (default 252).

    Returns:
        40-row DataFrame enriched with scheme metadata and scorecard rank/score.
    """
    z_95 = float(norm.ppf(0.05))
    z_99 = float(norm.ppf(0.01))
    sqrt_ann = math.sqrt(trading_days_per_year)

    records: list[dict[str, Any]] = []
    for amfi_code, grp in returns_df.groupby("amfi_code", sort=True):
        grp_sorted = grp.sort_values("date")
        rets = grp_sorted["daily_return"].to_numpy(dtype=float)
        n_obs = len(rets)
        if n_obs < trading_days_per_year:
            raise ValueError(
                f"Scheme {amfi_code} has fewer than {trading_days_per_year} daily returns ({n_obs})."
            )

        mean_daily = float(np.mean(rets))
        std_daily = float(np.std(rets, ddof=1))

        hist_var_95 = float(np.percentile(rets, 5))
        hist_var_99 = float(np.percentile(rets, 1))

        param_var_95 = float(mean_daily + z_95 * std_daily)
        param_var_99 = float(mean_daily + z_99 * std_daily)

        tail_95 = rets[rets <= hist_var_95]
        tail_99 = rets[rets <= hist_var_99]
        if len(tail_95) == 0 or len(tail_99) == 0:
            raise ValueError(f"Empty left-tail slice encountered for scheme {amfi_code}.")

        hist_cvar_95 = float(np.mean(tail_95))
        hist_cvar_99 = float(np.mean(tail_99))

        rets_1y = rets[-trading_days_per_year:]
        vol_1y_ann = float(np.std(rets_1y, ddof=1) * sqrt_ann)
        vol_full_ann = float(std_daily * sqrt_ann)

        if hist_var_95 == 0.0:
            raise ValueError(f"Zero hist_var_95 encountered for scheme {amfi_code}; cannot divide.")
        tail_risk_ratio = float(hist_cvar_95 / hist_var_95)

        records.append(
            {
                "amfi_code": int(amfi_code),
                "return_obs": int(n_obs),
                "mean_daily_return": mean_daily,
                "std_daily_return": std_daily,
                "hist_var_95": hist_var_95,
                "hist_var_99": hist_var_99,
                "param_var_95": param_var_95,
                "param_var_99": param_var_99,
                "hist_cvar_95": hist_cvar_95,
                "hist_cvar_99": hist_cvar_99,
                "volatility_1y_ann": vol_1y_ann,
                "volatility_full_ann": vol_full_ann,
                "tail_risk_ratio": tail_risk_ratio,
                "hist_var_95_pct": hist_var_95 * 100.0,
                "hist_var_99_pct": hist_var_99 * 100.0,
                "param_var_95_pct": param_var_95 * 100.0,
                "param_var_99_pct": param_var_99 * 100.0,
                "hist_cvar_95_pct": hist_cvar_95 * 100.0,
                "hist_cvar_99_pct": hist_cvar_99 * 100.0,
                "volatility_1y_ann_pct": vol_1y_ann * 100.0,
                "volatility_full_ann_pct": vol_full_ann * 100.0,
            }
        )

    risk_df = pd.DataFrame(records)
    meta_cols = [
        "amfi_code",
        "scheme_name",
        "fund_house",
        "category",
        "sub_category",
        "plan",
        "risk_category",
    ]
    sc_cols = ["amfi_code", "scorecard_rank", "scorecard_score"]

    merged = (
        fund_master_df[meta_cols]
        .merge(scorecard_df[sc_cols], on="amfi_code", how="inner")
        .merge(risk_df, on="amfi_code", how="inner")
        .sort_values("amfi_code", ascending=True)
        .reset_index(drop=True)
    )
    return merged


def classify_hhi_tier(hhi_value: float) -> str:
    """Classify portfolio concentration tier from HHI on the 0–10,000 scale.

    Tiers:
        - `Low`: `HHI < 1,500`
        - `Moderate`: `1,500 <= HHI <= 2,500`
        - `High`: `HHI > 2,500`
    """
    if hhi_value < HHI_LOW_THRESHOLD:
        return "Low"
    if hhi_value <= HHI_HIGH_THRESHOLD:
        return "Moderate"
    return "High"


def compute_portfolio_hhi_concentration(
    holdings_df: pd.DataFrame,
    fund_master_df: pd.DataFrame,
    scorecard_df: pd.DataFrame,
) -> pd.DataFrame:
    """Compute Herfindahl-Hirschman Index (HHI) and concentration metrics per scheme.

    Uses the latest `portfolio_date` snapshot per scheme in `portfolio_holdings.csv`
    and aggregates by `stock_symbol` defensively before computing:
        - `hhi = sum(weight_pct ** 2)` (0–10,000 scale)
        - `top_5_weight_pct`: sum of Top-5 stock weights (%)
        - `top_10_weight_pct`: sum of Top-10 stock weights (%)
        - `unique_holding_count`: count of distinct stock symbols held
        - `concentration_tier`: `Low` (< 1,500), `Moderate` (1,500–2,500), `High` (> 2,500)

    Args:
        holdings_df: DataFrame from `portfolio_holdings.csv`.
        fund_master_df: Scheme metadata DataFrame (`fund_master.csv`).
        scorecard_df: Day 4 composite scorecard DataFrame (`fund_scorecard.csv`).

    Returns:
        Scheme-level concentration DataFrame sorted by `hhi` descending.
    """
    df = holdings_df.copy()
    latest_dates = df.groupby("amfi_code")["portfolio_date"].transform("max")
    df_latest = df[df["portfolio_date"] == latest_dates].copy()

    records: list[dict[str, Any]] = []
    for amfi_code, grp in df_latest.groupby("amfi_code", sort=True):
        portfolio_dt = str(grp["portfolio_date"].iloc[0])

        stock_agg = (
            grp.groupby(["stock_symbol", "stock_name", "sector"], as_index=False)
            .agg(
                weight_pct=("weight_pct", "sum"),
                market_value_cr=("market_value_cr", "sum"),
            )
            .sort_values("weight_pct", ascending=False)
            .reset_index(drop=True)
        )

        weights = stock_agg["weight_pct"].to_numpy(dtype=float)
        hhi = float(np.sum(np.square(weights)))
        effective_n = float(10000.0 / hhi) if hhi > 0 else 0.0
        unique_holdings = int(len(stock_agg))
        total_weight_pct = float(np.sum(weights))
        top_5_weight = float(np.sum(weights[:5]))
        top_10_weight = float(np.sum(weights[:10]))
        max_holding_weight = float(weights[0])
        top_holding_symbol = str(stock_agg.loc[0, "stock_symbol"])

        sector_agg = (
            stock_agg.groupby("sector", as_index=False)["weight_pct"]
            .sum()
            .sort_values("weight_pct", ascending=False)
            .reset_index(drop=True)
        )
        unique_sectors = int(len(sector_agg))
        top_sector = str(sector_agg.loc[0, "sector"])
        top_sector_weight = float(sector_agg.loc[0, "weight_pct"])

        records.append(
            {
                "amfi_code": int(amfi_code),
                "portfolio_date": portfolio_dt,
                "unique_holding_count": unique_holdings,
                "unique_sector_count": unique_sectors,
                "total_weight_pct": round(total_weight_pct, 4),
                "hhi": round(hhi, 4),
                "effective_holdings_n": round(effective_n, 4),
                "top_5_weight_pct": round(top_5_weight, 4),
                "top_10_weight_pct": round(top_10_weight, 4),
                "max_holding_weight_pct": round(max_holding_weight, 4),
                "top_holding_symbol": top_holding_symbol,
                "top_sector": top_sector,
                "top_sector_weight_pct": round(top_sector_weight, 4),
                "concentration_tier": classify_hhi_tier(hhi),
            }
        )

    hhi_df = pd.DataFrame(records)
    meta_cols = [
        "amfi_code",
        "scheme_name",
        "fund_house",
        "category",
        "sub_category",
        "plan",
    ]
    sc_cols = ["amfi_code", "scorecard_rank", "scorecard_score"]

    merged = (
        fund_master_df[meta_cols]
        .merge(scorecard_df[sc_cols], on="amfi_code", how="inner")
        .merge(hhi_df, on="amfi_code", how="inner")
        .sort_values("hhi", ascending=False)
        .reset_index(drop=True)
    )
    return merged


def compute_investor_cohort_retention(transactions_df: pd.DataFrame) -> pd.DataFrame:
    """Perform quarterly acquisition cohort, retention, stickiness, and flow analysis.

    Assigns each investor to their acquisition quarter (`cohort_quarter` = quarter of
    first transaction) and builds a tidy cohort-by-period table across all observed
    `(cohort_quarter, activity_quarter)` pairs with zero unelapsed-cell NaNs:
        - `cohort_size`: total investors acquired in `cohort_quarter`.
        - `retention_rate_pct`: `%` of `cohort_size` active in `activity_quarter`.
        - `pop_retention_rate_pct`: sequential quarter-over-quarter active retention `%`
          (`active_t / active_{t-1} * 100`, `100.0` at `Q+0`).
        - SIP vs Lumpsum stickiness:
          `sip_retention_rate_pct` vs `lumpsum_retention_rate_pct` (retention of investors
          who entered with SIP vs Lumpsum in `Q+0`), `sip_vs_lumpsum_retention_ratio`,
          and transaction frequency stickiness (`sip_tx_per_investor`,
          `lumpsum_tx_per_investor`, `sip_tx_stickiness_ratio`, plus cohort repeat rates).
        - Ticket sizes (`avg_ticket_size_inr`, `sip_avg_ticket_size_inr`,
          `lumpsum_avg_ticket_size_inr`) and `redemption_to_inflow_ratio` (both period
          and cumulative cohort lifetime).

    Args:
        transactions_df: DataFrame from `investor_transactions.csv`.

    Returns:
        Tidy cohort retention DataFrame sorted by `['cohort_quarter', 'period_offset']`.
    """
    tx = transactions_df.copy()
    tx["tx_quarter"] = tx["transaction_date"].dt.to_period("Q")
    tx["cohort_q"] = tx.groupby("investor_id")["tx_quarter"].transform("min")
    tx["period_offset"] = (tx["tx_quarter"] - tx["cohort_q"]).apply(lambda x: int(x.n))

    q0_tx = tx[tx["period_offset"] == 0]
    q0_sip_sets: dict[pd.Period, set[str]] = (
        q0_tx[q0_tx["transaction_type"] == "SIP"]
        .groupby("cohort_q")["investor_id"]
        .apply(set)
        .to_dict()
    )
    q0_lum_sets: dict[pd.Period, set[str]] = (
        q0_tx[q0_tx["transaction_type"] == "Lumpsum"]
        .groupby("cohort_q")["investor_id"]
        .apply(set)
        .to_dict()
    )

    cohort_summary: dict[pd.Period, dict[str, Any]] = {}
    for cq, cgrp in tx.groupby("cohort_q", sort=True):
        c_size = int(cgrp["investor_id"].nunique())
        c_inflow = float(
            cgrp.loc[cgrp["transaction_type"].isin(["SIP", "Lumpsum"]), "amount_inr"].sum()
        )
        c_redemption = float(
            cgrp.loc[cgrp["transaction_type"] == "Redemption", "amount_inr"].sum()
        )
        c_avg_ticket = float(cgrp["amount_inr"].mean())

        sip_counts = cgrp[cgrp["transaction_type"] == "SIP"].groupby("investor_id").size()
        lum_counts = cgrp[cgrp["transaction_type"] == "Lumpsum"].groupby("investor_id").size()

        sip_repeat_pct = (
            float((sip_counts >= 2).mean() * 100.0) if len(sip_counts) > 0 else 0.0
        )
        lum_repeat_pct = (
            float((lum_counts >= 2).mean() * 100.0) if len(lum_counts) > 0 else 0.0
        )

        cohort_summary[cq] = {
            "cohort_size": c_size,
            "cohort_q0_sip_investors": len(q0_sip_sets.get(cq, set())),
            "cohort_q0_lumpsum_investors": len(q0_lum_sets.get(cq, set())),
            "cohort_sip_repeat_rate_pct": sip_repeat_pct,
            "cohort_lumpsum_repeat_rate_pct": lum_repeat_pct,
            "cohort_lifetime_avg_ticket_inr": c_avg_ticket,
            "cohort_total_inflow_inr": c_inflow,
            "cohort_total_redemption_inr": c_redemption,
            "cohort_redemption_to_inflow_ratio": (
                c_redemption / c_inflow if c_inflow > 0 else 0.0
            ),
        }

    records: list[dict[str, Any]] = []
    for cq, cgrp in tx.groupby("cohort_q", sort=True):
        csum = cohort_summary[cq]
        c_size = csum["cohort_size"]
        q0_sip_ids = q0_sip_sets.get(cq, set())
        q0_lum_ids = q0_lum_sets.get(cq, set())
        n_q0_sip = len(q0_sip_ids)
        n_q0_lum = len(q0_lum_ids)

        prev_active: int | None = None
        for offset, pgrp in cgrp.groupby("period_offset", sort=True):
            act_q = pgrp["tx_quarter"].iloc[0]
            active_ids = set(pgrp["investor_id"].unique())
            n_active = len(active_ids)

            inflow_grp = pgrp[pgrp["transaction_type"].isin(["SIP", "Lumpsum"])]
            sip_grp = pgrp[pgrp["transaction_type"] == "SIP"]
            lum_grp = pgrp[pgrp["transaction_type"] == "Lumpsum"]
            red_grp = pgrp[pgrp["transaction_type"] == "Redemption"]

            n_active_inflow = int(inflow_grp["investor_id"].nunique())
            retention_pct = (n_active / c_size) * 100.0
            inflow_retention_pct = (n_active_inflow / c_size) * 100.0
            pop_retention_pct = (
                100.0
                if (offset == 0 or prev_active is None or prev_active == 0)
                else (n_active / prev_active) * 100.0
            )
            prev_active = n_active

            active_q0_sip = len(active_ids & q0_sip_ids)
            active_q0_lum = len(active_ids & q0_lum_ids)
            sip_ret_pct = (active_q0_sip / n_q0_sip * 100.0) if n_q0_sip > 0 else 0.0
            lum_ret_pct = (active_q0_lum / n_q0_lum * 100.0) if n_q0_lum > 0 else 0.0
            sip_vs_lum_ret_ratio = (
                sip_ret_pct / lum_ret_pct if lum_ret_pct > 0 else 0.0
            )

            period_sip_inv = int(sip_grp["investor_id"].nunique())
            period_lum_inv = int(lum_grp["investor_id"].nunique())
            sip_tx_per_inv = (
                float(len(sip_grp) / period_sip_inv) if period_sip_inv > 0 else 0.0
            )
            lum_tx_per_inv = (
                float(len(lum_grp) / period_lum_inv) if period_lum_inv > 0 else 0.0
            )
            sip_tx_stickiness_ratio = (
                sip_tx_per_inv / lum_tx_per_inv if lum_tx_per_inv > 0 else 0.0
            )

            avg_ticket = float(pgrp["amount_inr"].mean())
            sip_avg_ticket = (
                float(sip_grp["amount_inr"].mean()) if len(sip_grp) > 0 else 0.0
            )
            lum_avg_ticket = (
                float(lum_grp["amount_inr"].mean()) if len(lum_grp) > 0 else 0.0
            )
            red_avg_ticket = (
                float(red_grp["amount_inr"].mean()) if len(red_grp) > 0 else 0.0
            )

            sip_inflow = float(sip_grp["amount_inr"].sum())
            lum_inflow = float(lum_grp["amount_inr"].sum())
            total_inflow = sip_inflow + lum_inflow
            redemption_amt = float(red_grp["amount_inr"].sum())
            net_inflow = total_inflow - redemption_amt
            red_to_inflow = (
                redemption_amt / total_inflow if total_inflow > 0 else 0.0
            )

            records.append(
                {
                    "cohort_quarter": str(cq),
                    "activity_quarter": str(act_q),
                    "period_offset": int(offset),
                    "period_label": f"Q+{int(offset)}",
                    "cohort_size": c_size,
                    "active_investors": n_active,
                    "active_inflow_investors": n_active_inflow,
                    "retention_rate_pct": round(retention_pct, 4),
                    "inflow_retention_rate_pct": round(inflow_retention_pct, 4),
                    "pop_retention_rate_pct": round(pop_retention_pct, 4),
                    "cohort_q0_sip_investors": n_q0_sip,
                    "cohort_q0_lumpsum_investors": n_q0_lum,
                    "active_q0_sip_investors": active_q0_sip,
                    "active_q0_lumpsum_investors": active_q0_lum,
                    "sip_retention_rate_pct": round(sip_ret_pct, 4),
                    "lumpsum_retention_rate_pct": round(lum_ret_pct, 4),
                    "sip_vs_lumpsum_retention_ratio": round(sip_vs_lum_ret_ratio, 4),
                    "period_sip_investors": period_sip_inv,
                    "period_lumpsum_investors": period_lum_inv,
                    "sip_tx_per_investor": round(sip_tx_per_inv, 4),
                    "lumpsum_tx_per_investor": round(lum_tx_per_inv, 4),
                    "sip_tx_stickiness_ratio": round(sip_tx_stickiness_ratio, 4),
                    "cohort_sip_repeat_rate_pct": round(
                        csum["cohort_sip_repeat_rate_pct"], 4
                    ),
                    "cohort_lumpsum_repeat_rate_pct": round(
                        csum["cohort_lumpsum_repeat_rate_pct"], 4
                    ),
                    "transaction_count": int(len(pgrp)),
                    "avg_ticket_size_inr": round(avg_ticket, 2),
                    "sip_avg_ticket_size_inr": round(sip_avg_ticket, 2),
                    "lumpsum_avg_ticket_size_inr": round(lum_avg_ticket, 2),
                    "redemption_avg_ticket_size_inr": round(red_avg_ticket, 2),
                    "cohort_lifetime_avg_ticket_inr": round(
                        csum["cohort_lifetime_avg_ticket_inr"], 2
                    ),
                    "period_sip_inflow_inr": round(sip_inflow, 2),
                    "period_lumpsum_inflow_inr": round(lum_inflow, 2),
                    "period_total_inflow_inr": round(total_inflow, 2),
                    "period_redemption_inr": round(redemption_amt, 2),
                    "period_net_inflow_inr": round(net_inflow, 2),
                    "redemption_to_inflow_ratio": round(red_to_inflow, 4),
                    "cohort_total_inflow_inr": round(
                        csum["cohort_total_inflow_inr"], 2
                    ),
                    "cohort_total_redemption_inr": round(
                        csum["cohort_total_redemption_inr"], 2
                    ),
                    "cohort_redemption_to_inflow_ratio": round(
                        csum["cohort_redemption_to_inflow_ratio"], 4
                    ),
                }
            )

    cohort_df = (
        pd.DataFrame(records)
        .sort_values(["cohort_quarter", "period_offset"])
        .reset_index(drop=True)
    )
    return cohort_df


# ---------------------------------------------------------------------------
# Risk-Profiled Fund Recommender
# ---------------------------------------------------------------------------


def build_recommender_universe(
    fund_master_df: pd.DataFrame,
    scorecard_df: pd.DataFrame,
    risk_df: pd.DataFrame,
    hhi_df: pd.DataFrame,
) -> pd.DataFrame:
    """Combine master metadata, Day 4 scorecard, VaR/CVaR, and HHI into a 40-scheme universe.

    For the 6 Debt schemes without equity holdings in `portfolio_holdings.csv`,
    `portfolio_hhi` is set to `0.0` (no single-stock equity concentration) and
    `concentration_tier` to `'Debt/Sovereign (No Equity)'` so downstream scoring
    and exported recommendation tables contain zero NaNs.

    Args:
        fund_master_df: `fund_master.csv` DataFrame.
        scorecard_df: `fund_scorecard.csv` DataFrame.
        risk_df: `risk_metrics_var_cvar.csv` DataFrame.
        hhi_df: `portfolio_hhi_concentration.csv` DataFrame.

    Returns:
        Unified 40-row scheme universe DataFrame.
    """
    master_cols = [
        "amfi_code",
        "scheme_name",
        "fund_house",
        "category",
        "sub_category",
        "plan",
        "risk_category",
        "benchmark",
        "expense_ratio_pct",
        "exit_load_pct",
        "min_sip_amount",
        "min_lumpsum_amount",
        "fund_manager",
    ]
    sc_cols = [
        "amfi_code",
        "scorecard_rank",
        "scorecard_score",
        "cagr_1y",
        "cagr_3y",
        "sharpe_ratio",
        "sortino_ratio",
        "alpha",
        "beta",
        "max_drawdown",
        "tracking_error_pct",
    ]
    risk_cols = [
        "amfi_code",
        "hist_var_95",
        "hist_var_99",
        "param_var_95",
        "hist_cvar_95",
        "hist_cvar_99",
        "volatility_1y_ann",
        "volatility_full_ann",
        "tail_risk_ratio",
    ]
    hhi_cols = [
        "amfi_code",
        "hhi",
        "top_5_weight_pct",
        "unique_holding_count",
        "concentration_tier",
    ]

    universe = (
        fund_master_df[master_cols]
        .merge(scorecard_df[sc_cols], on="amfi_code", how="inner")
        .merge(risk_df[risk_cols], on="amfi_code", how="inner")
        .merge(hhi_df[hhi_cols], on="amfi_code", how="left")
    )

    universe["portfolio_hhi"] = universe["hhi"].fillna(0.0).astype(float)
    universe["top_5_weight_pct"] = universe["top_5_weight_pct"].fillna(0.0).astype(float)
    universe["unique_holding_count"] = (
        universe["unique_holding_count"].fillna(0).astype(int)
    )
    universe["concentration_tier"] = universe["concentration_tier"].fillna(
        "Debt/Sovereign (No Equity)"
    )
    universe = universe.drop(columns=["hhi"])
    return universe


def _pct_rank_score(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """Convert a numeric series into 0–100 percentile scores within the candidate pool."""
    if len(series) <= 1:
        return pd.Series(100.0, index=series.index)
    s = series if higher_is_better else -series
    return s.rank(pct=True, method="average") * 100.0


def _format_rationale(
    row: pd.Series,
    risk_profile: str,
    horizon_years: float | int,
    rec_rank: int,
) -> str:
    """Build concise, metric-backed rationale text for a recommended mutual fund scheme."""
    horizon_str = (
        f"{int(horizon_years)}Y"
        if float(horizon_years).is_integer()
        else f"{horizon_years:.1f}Y"
    )
    sub_cat = row["sub_category"]
    cat = row["category"]

    if risk_profile == "Conservative":
        return (
            f"#{rec_rank} Conservative pick ({horizon_str} horizon, {cat} - {sub_cat}): "
            f"Capital-preservation profile with {row['volatility_1y_ann'] * 100:.2f}% 1Y volatility, "
            f"{row['max_drawdown'] * 100:.2f}% max drawdown, and {row['hist_var_95'] * 100:.2f}% "
            f"daily 95% VaR (1Y CAGR {row['cagr_1y'] * 100:.2f}%, TER {row['expense_ratio_pct']:.2f}%)."
        )

    if risk_profile == "Moderate":
        return (
            f"#{rec_rank} Moderate pick ({horizon_str} horizon, {sub_cat}): "
            f"Balanced risk-reward with Composite Scorecard {row['scorecard_score']:.1f}/100 "
            f"(#{int(row['scorecard_rank'])} overall), Sharpe {row['sharpe_ratio']:.2f}, "
            f"controlled 95% VaR ({row['hist_var_95'] * 100:.2f}%), HHI {row['portfolio_hhi']:.0f} "
            f"({row['concentration_tier']}), and 3Y CAGR {row['cagr_3y'] * 100:.2f}%."
        )

    return (
        f"#{rec_rank} Aggressive pick ({horizon_str} horizon, {sub_cat}): "
        f"High-conviction growth compounder delivering {row['cagr_3y'] * 100:.2f}% 3Y CAGR, "
        f"{row['alpha'] * 100:+.2f}% annualized OLS Alpha, Scorecard {row['scorecard_score']:.1f}/100, "
        f"and Sortino {row['sortino_ratio']:.2f} (95% CVaR {row['hist_cvar_95'] * 100:.2f}%, "
        f"HHI {row['portfolio_hhi']:.0f})."
    )


def recommend_funds(
    risk_profile: str,
    horizon_years: float | int,
    top_n: int = 5,
    universe_df: pd.DataFrame | None = None,
    processed_dir: Path | None = None,
) -> pd.DataFrame:
    """Score, filter, and rank Top-N mutual funds tailored to investor risk profile and horizon.

    Profile Rules:
        - `Conservative`: Filters to `Debt`, `Liquid`, `Short Duration`, `Gilt`, `Hybrid`,
          and `Large Cap` / `Index` categories (excluding ELSS when `horizon_years < 3`).
          Prioritizes low 1Y annualized volatility, shallow Max Drawdown, mild 95% VaR,
          cost efficiency, and horizon alignment (favoring Debt/Liquid for short `<= 2Y` horizons).
        - `Moderate`: Filters to `Large Cap`, `Flexi Cap`, `Hybrid`, `Large & Mid Cap`,
          `Index`/`Index/ETF`, and `Value` (plus `ELSS` when `horizon_years >= 3`).
          Balances composite `scorecard_score`, `sharpe_ratio`, moderate 95% VaR & tail-risk
          control, and low HHI concentration.
        - `Aggressive`: Filters to `Mid Cap`, `Small Cap`, `Flexi Cap`, and `Large & Mid Cap`
          (plus `ELSS` when `horizon_years >= 3`). Prioritizes `cagr_3y`, OLS `alpha`,
          composite `scorecard_score`, and `sortino_ratio`.

    Args:
        risk_profile: One of `"Conservative"`, `"Moderate"`, or `"Aggressive"`.
        horizon_years: Investment horizon in years (`> 0`).
        top_n: Number of top schemes to return (default `5`).
        universe_df: Optional pre-built 40-scheme universe DataFrame; loaded automatically
            from `data/processed/` via `pathlib.Path` when omitted.
        processed_dir: Optional directory override when `universe_df` is omitted.

    Returns:
        Top-N recommended funds DataFrame with `recommendation_score` and `rationale`.
    """
    normalized_profile = risk_profile.strip().title()
    if normalized_profile not in VALID_RISK_PROFILES:
        raise ValueError(
            f"Unsupported risk_profile '{risk_profile}'. Expected one of {VALID_RISK_PROFILES}."
        )
    if horizon_years <= 0:
        raise ValueError(f"horizon_years must be positive; received {horizon_years}.")
    if top_n <= 0:
        raise ValueError(f"top_n must be >= 1; received {top_n}.")

    if universe_df is None:
        p_dir = processed_dir or (get_project_root() / "data" / "processed")
        universe_df = build_recommender_universe(
            fund_master_df=pd.read_csv(p_dir / "fund_master.csv"),
            scorecard_df=pd.read_csv(p_dir / "fund_scorecard.csv"),
            risk_df=pd.read_csv(p_dir / "risk_metrics_var_cvar.csv"),
            hhi_df=pd.read_csv(p_dir / "portfolio_hhi_concentration.csv"),
        )

    df = universe_df.copy()

    # Enforce statutory 3Y lock-in check on ELSS schemes
    if horizon_years < 3:
        df = df[df["sub_category"] != "ELSS"].copy()

    if normalized_profile == "Conservative":
        eligible_mask = df["category"].isin(["Debt", "Hybrid"]) | df[
            "sub_category"
        ].isin(["Liquid", "Short Duration", "Gilt", "Hybrid", "Large Cap", "Index", "Index/ETF"])
        pool = df[eligible_mask].copy()

        vol_score = _pct_rank_score(pool["volatility_1y_ann"], higher_is_better=False)
        mdd_score = _pct_rank_score(pool["max_drawdown"], higher_is_better=True)
        var_score = _pct_rank_score(pool["hist_var_95"], higher_is_better=True)
        ter_score = _pct_rank_score(pool["expense_ratio_pct"], higher_is_better=False)
        ret_col = "cagr_1y" if horizon_years <= 2 else "cagr_3y"
        ret_score = _pct_rank_score(pool[ret_col], higher_is_better=True)

        # Short-horizon capital stability alignment bonus for Debt/Liquid/Hybrid
        if horizon_years <= 2:
            cat_fit = np.where(pool["category"].isin(["Debt", "Hybrid"]), 100.0, 65.0)
        else:
            cat_fit = np.where(pool["category"].isin(["Debt", "Hybrid"]), 92.0, 88.0)

        pool["recommendation_score"] = (
            0.28 * vol_score
            + 0.25 * mdd_score
            + 0.22 * var_score
            + 0.10 * pool["scorecard_score"]
            + 0.08 * ret_score
            + 0.07 * (0.5 * ter_score + 0.5 * pd.Series(cat_fit, index=pool.index))
        )

    elif normalized_profile == "Moderate":
        eligible_subcats = {
            "Large Cap",
            "Flexi Cap",
            "Hybrid",
            "Large & Mid Cap",
            "Index",
            "Index/ETF",
            "Value",
        }
        if horizon_years >= 3:
            eligible_subcats.add("ELSS")
        eligible_mask = (df["category"] == "Hybrid") | df["sub_category"].isin(
            eligible_subcats
        )
        pool = df[eligible_mask].copy()

        sharpe_score = _pct_rank_score(pool["sharpe_ratio"], higher_is_better=True)
        var_score = _pct_rank_score(pool["hist_var_95"], higher_is_better=True)
        tail_score = _pct_rank_score(pool["tail_risk_ratio"], higher_is_better=False)
        hhi_score = _pct_rank_score(pool["portfolio_hhi"], higher_is_better=False)
        ter_score = _pct_rank_score(pool["expense_ratio_pct"], higher_is_better=False)
        ret_col = "cagr_1y" if horizon_years < 3 else "cagr_3y"
        ret_score = _pct_rank_score(pool[ret_col], higher_is_better=True)

        # Core Moderate categories (Large Cap / Flexi Cap / Hybrid) receive priority fit
        core_fit = pd.Series(
            np.where(
                pool["sub_category"].isin(["Large Cap", "Flexi Cap", "Hybrid"]),
                100.0,
                85.0,
            ),
            index=pool.index,
        )

        pool["recommendation_score"] = (
            0.32 * pool["scorecard_score"]
            + 0.25 * sharpe_score
            + 0.18 * (0.70 * var_score + 0.30 * tail_score)
            + 0.12 * (0.60 * hhi_score + 0.40 * ter_score)
            + 0.08 * ret_score
            + 0.05 * core_fit
        )

    else:  # Aggressive
        eligible_subcats = {"Mid Cap", "Small Cap", "Flexi Cap", "Large & Mid Cap"}
        if horizon_years >= 3:
            eligible_subcats.add("ELSS")
        pool = df[df["sub_category"].isin(eligible_subcats)].copy()

        cagr3_score = _pct_rank_score(pool["cagr_3y"], higher_is_better=True)
        alpha_score = _pct_rank_score(pool["alpha"], higher_is_better=True)
        sortino_score = _pct_rank_score(pool["sortino_ratio"], higher_is_better=True)
        hhi_score = _pct_rank_score(pool["portfolio_hhi"], higher_is_better=False)

        # Long horizons (>= 5Y) unlock full Small/Mid Cap growth weighting
        horizon_fit = pd.Series(
            np.where(
                (horizon_years < 5) & (pool["sub_category"] == "Small Cap"),
                80.0,
                100.0,
            ),
            index=pool.index,
        )

        pool["recommendation_score"] = (
            0.35 * cagr3_score
            + 0.25 * alpha_score
            + 0.25 * pool["scorecard_score"]
            + 0.10 * sortino_score
            + 0.05 * (0.50 * hhi_score + 0.50 * horizon_fit)
        )

    ranked = (
        pool.sort_values(
            ["recommendation_score", "scorecard_score"], ascending=[False, False]
        )
        .head(top_n)
        .copy()
        .reset_index(drop=True)
    )

    ranked["risk_profile"] = normalized_profile
    ranked["horizon_years"] = horizon_years
    ranked["recommendation_rank"] = np.arange(1, len(ranked) + 1, dtype=int)
    ranked["recommendation_score"] = ranked["recommendation_score"].round(2)
    ranked["rationale"] = [
        _format_rationale(row, normalized_profile, horizon_years, int(row["recommendation_rank"]))
        for _, row in ranked.iterrows()
    ]

    ordered_cols = [
        "risk_profile",
        "horizon_years",
        "recommendation_rank",
        "amfi_code",
        "scheme_name",
        "fund_house",
        "category",
        "sub_category",
        "plan",
        "risk_category",
        "recommendation_score",
        "scorecard_score",
        "scorecard_rank",
        "cagr_1y",
        "cagr_3y",
        "sharpe_ratio",
        "sortino_ratio",
        "alpha",
        "max_drawdown",
        "volatility_1y_ann",
        "hist_var_95",
        "hist_cvar_95",
        "tail_risk_ratio",
        "expense_ratio_pct",
        "portfolio_hhi",
        "concentration_tier",
        "min_sip_amount",
        "min_lumpsum_amount",
        "rationale",
    ]
    return ranked[ordered_cols]


def generate_all_profile_recommendations(
    universe_df: pd.DataFrame,
    top_n: int = 5,
) -> pd.DataFrame:
    """Generate Top-N recommendations across Conservative, Moderate, and Aggressive profiles."""
    frames: list[pd.DataFrame] = []
    for profile in VALID_RISK_PROFILES:
        horizon = DEFAULT_PROFILE_HORIZONS[profile]
        rec_df = recommend_funds(
            risk_profile=profile,
            horizon_years=horizon,
            top_n=top_n,
            universe_df=universe_df,
        )
        frames.append(rec_df)
    return pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------------------
# 300 DPI Executive Visualization Functions
# ---------------------------------------------------------------------------


def _shorten_scheme_label(name: str, max_len: int = 40) -> str:
    """Cleanly abbreviate verbose mutual fund plan suffixes for chart y-axis readability."""
    cleaned = (
        name.replace(" - Regular Plan - Growth", " (Reg)")
        .replace(" - Direct Plan - Growth", " (Dir)")
        .replace(" Regular Plan - Growth", " (Reg)")
        .replace(" Direct Plan - Growth", " (Dir)")
        .replace(" - Growth", "")
    )
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def plot_var_cvar_risk_profile(
    risk_df: pd.DataFrame,
    output_path: Path,
    top_k: int = 15,
) -> None:
    """Export 300 DPI chart comparing Top 15 Safest vs Top 15 Riskiest schemes on 95% VaR & CVaR.

    Saves to `reports/charts/17_var_cvar_risk_profile.png`.
    """
    safest = (
        risk_df.sort_values("hist_cvar_95", ascending=False)
        .head(top_k)
        .iloc[::-1]
        .reset_index(drop=True)
    )
    riskiest = (
        risk_df.sort_values("hist_cvar_95", ascending=True)
        .head(top_k)
        .iloc[::-1]
        .reset_index(drop=True)
    )

    fig, axes = plt.subplots(1, 2, figsize=(18.5, 9.8), facecolor="white")
    bar_h = 0.37

    panels = [
        (
            axes[0],
            safest,
            f"Top {top_k} Safest Schemes (Mildest Left-Tail Loss)",
            PALETTE["teal"],
            PALETTE["navy"],
        ),
        (
            axes[1],
            riskiest,
            f"Top {top_k} Riskiest Schemes (Deepest Left-Tail Loss)",
            PALETTE["amber"],
            PALETTE["navy"],
        ),
    ]

    global_max_loss = float(abs(risk_df["hist_cvar_95_pct"].min()))
    x_limit = max(4.95, global_max_loss * 1.52)

    for ax, sub_df, panel_title, var_color, cvar_color in panels:
        ax.set_facecolor(PALETTE["slate_bg"])
        y_pos = np.arange(len(sub_df))

        var_mag = sub_df["hist_var_95_pct"].abs().to_numpy(dtype=float)
        cvar_mag = sub_df["hist_cvar_95_pct"].abs().to_numpy(dtype=float)
        labels = [
            f"{_shorten_scheme_label(r['scheme_name'], 36)}  [{r['sub_category']}]"
            for _, r in sub_df.iterrows()
        ]

        ax.barh(
            y_pos + bar_h / 2,
            var_mag,
            height=bar_h,
            color=var_color,
            edgecolor="white",
            linewidth=0.6,
            label="95% Historical VaR (Daily Loss %)",
            zorder=3,
        )
        ax.barh(
            y_pos - bar_h / 2,
            cvar_mag,
            height=bar_h,
            color=cvar_color,
            edgecolor="white",
            linewidth=0.6,
            label="95% Historical CVaR / Expected Shortfall (%)",
            zorder=3,
        )

        for idx, (v_val, cv_val) in enumerate(zip(var_mag, cvar_mag)):
            ax.text(
                max(v_val, cv_val) + 0.05,
                y_pos[idx],
                f"VaR -{v_val:.2f}% | CVaR -{cv_val:.2f}%",
                va="center",
                ha="left",
                fontsize=8.2,
                fontweight="bold",
                color=PALETTE["slate_dark"],
            )

        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=8.8, color=PALETTE["slate_dark"])
        ax.set_xlim(0, x_limit)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"-{x:.1f}%"))
        ax.set_xlabel(
            "Daily Left-Tail Loss Magnitude (%)",
            fontsize=10,
            fontweight="bold",
            color=PALETTE["navy"],
            labelpad=8,
        )
        ax.set_title(
            panel_title,
            fontsize=12,
            fontweight="bold",
            color=PALETTE["navy"],
            loc="left",
            pad=28,
        )
        ax.grid(axis="x", linestyle="--", alpha=0.75, color=PALETTE["grid"], zorder=0)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(PALETTE["slate_light"])
        ax.spines["bottom"].set_color(PALETTE["slate_light"])
        ax.legend(
            loc="lower right",
            bbox_to_anchor=(1.0, 1.005),
            ncol=2,
            frameon=True,
            facecolor="white",
            edgecolor=PALETTE["grid"],
            fontsize=8.3,
        )

    fig.suptitle(
        "Tail-Risk Profile: Top 15 Safest vs Top 15 Riskiest Mutual Fund Schemes (95% VaR & CVaR)",
        fontsize=15.5,
        fontweight="bold",
        color=PALETTE["navy"],
        x=0.015,
        y=0.975,
        ha="left",
    )
    fig.text(
        0.015,
        0.938,
        "Computed on trading-day filtered daily returns (1,149 obs/scheme) | "
        "VaR = 5th percentile daily loss; CVaR (Expected Shortfall) = mean loss beyond 95% VaR threshold",
        fontsize=10.2,
        color=PALETTE["slate"],
    )
    fig.text(
        0.015,
        0.012,
        "Source: Bluestock MF Capstone — Day 5 Advanced Analytics "
        "(data/processed/risk_metrics_var_cvar.csv; 40 schemes).",
        fontsize=8.6,
        color=PALETTE["slate"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(rect=[0, 0.03, 1, 0.92])
    fig.savefig(output_path, dpi=300)
    plt.close(fig)


def plot_portfolio_hhi_concentration(
    hhi_df: pd.DataFrame,
    output_path: Path,
) -> None:
    """Export 300 DPI horizontal bar chart of HHI scores across 34 equity schemes with thresholds.

    Saves to `reports/charts/18_portfolio_hhi_concentration.png`.
    """
    df = hhi_df.sort_values("hhi", ascending=True).reset_index(drop=True)

    fig, ax = plt.subplots(figsize=(15.5, 11.8), facecolor="white")
    ax.set_facecolor(PALETTE["slate_bg"])

    tier_colors = {
        "Low": PALETTE["teal"],
        "Moderate": PALETTE["amber"],
        "High": PALETTE["navy"],
    }
    bar_colors = [tier_colors.get(t, PALETTE["teal"]) for t in df["concentration_tier"]]
    y_pos = np.arange(len(df))
    labels = [
        f"{_shorten_scheme_label(r['scheme_name'], 38)}  [{r['sub_category']}]"
        for _, r in df.iterrows()
    ]

    # Subtle background concentration zones
    x_max = max(2980.0, float(df["hhi"].max()) * 1.35)
    ax.axvspan(0, HHI_LOW_THRESHOLD, color=PALETTE["teal_pale"], alpha=0.20, zorder=0)
    ax.axvspan(
        HHI_LOW_THRESHOLD,
        HHI_HIGH_THRESHOLD,
        color=PALETTE["amber_light"],
        alpha=0.35,
        zorder=0,
    )
    ax.axvspan(HHI_HIGH_THRESHOLD, x_max, color="#E2E8F0", alpha=0.30, zorder=0)

    ax.barh(
        y_pos,
        df["hhi"],
        height=0.68,
        color=bar_colors,
        edgecolor="white",
        linewidth=0.6,
        zorder=3,
    )

    for idx, (_, row) in enumerate(df.iterrows()):
        ax.text(
            float(row["hhi"]) + 28.0,
            y_pos[idx],
            f"{row['hhi']:,.0f}  (Top-5: {row['top_5_weight_pct']:.1f}% | {int(row['unique_holding_count'])} stocks)",
            va="center",
            ha="left",
            fontsize=8.3,
            fontweight="bold",
            color=PALETTE["slate_dark"],
        )

    # Threshold vertical lines at 1,500 and 2,500
    ax.axvline(
        HHI_LOW_THRESHOLD,
        color=PALETTE["amber"],
        linestyle="--",
        linewidth=2.0,
        zorder=4,
    )
    ax.axvline(
        HHI_HIGH_THRESHOLD,
        color=PALETTE["navy"],
        linestyle="--",
        linewidth=2.0,
        zorder=4,
    )

    ax.text(
        HHI_LOW_THRESHOLD - 22,
        len(df) + 1.25,
        "Moderate Threshold (HHI = 1,500)",
        color=PALETTE["amber"],
        fontsize=8.9,
        fontweight="bold",
        va="top",
        ha="right",
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=PALETTE["amber"], alpha=0.96),
        zorder=5,
    )
    ax.text(
        HHI_HIGH_THRESHOLD - 22,
        len(df) + 1.25,
        "High Threshold (HHI = 2,500)",
        color=PALETTE["navy"],
        fontsize=8.9,
        fontweight="bold",
        va="top",
        ha="right",
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=PALETTE["navy"], alpha=0.96),
        zorder=5,
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=8.8, color=PALETTE["slate_dark"])
    ax.set_xlim(0, x_max)
    ax.set_ylim(-0.7, len(df) + 1.65)
    ax.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel(
        "Herfindahl-Hirschman Index — HHI = Σ (weight_pct²) on 0–10,000 Scale",
        fontsize=10.5,
        fontweight="bold",
        color=PALETTE["navy"],
        labelpad=8,
    )
    ax.set_ylabel(
        "Mutual Fund Scheme [Sub-Category]",
        fontsize=10.5,
        fontweight="bold",
        color=PALETTE["navy"],
    )

    ax.grid(axis="x", linestyle="--", alpha=0.7, color=PALETTE["grid"], zorder=1)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(PALETTE["slate_light"])
    ax.spines["bottom"].set_color(PALETTE["slate_light"])

    tier_counts = df["concentration_tier"].value_counts().to_dict()
    legend_handles = [
        mpatches.Patch(
            color=PALETTE["teal"],
            label=f"Low Concentration (< 1,500) — {tier_counts.get('Low', 0)} Funds",
        ),
        mpatches.Patch(
            color=PALETTE["amber"],
            label=f"Moderate Concentration (1,500–2,500) — {tier_counts.get('Moderate', 0)} Funds",
        ),
        mpatches.Patch(
            color=PALETTE["navy"],
            label=f"High Concentration (> 2,500) — {tier_counts.get('High', 0)} Funds",
        ),
    ]
    ax.legend(
        handles=legend_handles,
        loc="lower right",
        frameon=True,
        facecolor="white",
        edgecolor=PALETTE["grid"],
        fontsize=9.2,
        title="HHI Concentration Tiers",
        title_fontsize=9.5,
    )

    fig.suptitle(
        "Portfolio Concentration Across Equity Mutual Fund Schemes (Herfindahl-Hirschman Index)",
        fontsize=15.5,
        fontweight="bold",
        color=PALETTE["navy"],
        x=0.015,
        y=0.98,
        ha="left",
    )
    fig.text(
        0.015,
        0.948,
        "Ranked across 34 equity schemes (6 debt schemes hold no equities) | "
        f"Median HHI = {df['hhi'].median():,.0f} (Effective Holdings ≈ {10000.0 / df['hhi'].median():.1f} equal-weight stocks)",
        fontsize=10.2,
        color=PALETTE["slate"],
    )
    fig.text(
        0.015,
        0.01,
        "Source: Bluestock MF Capstone — Day 5 Advanced Analytics "
        "(data/processed/portfolio_hhi_concentration.csv; latest disclosed holdings).",
        fontsize=8.6,
        color=PALETTE["slate"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(rect=[0, 0.025, 1, 0.935])
    fig.savefig(output_path, dpi=300)
    plt.close(fig)


def plot_investor_cohort_retention(
    cohort_df: pd.DataFrame,
    output_path: Path,
) -> None:
    """Export 300 DPI annotated Seaborn heatmap of quarterly investor cohort retention rates.

    Saves to `reports/charts/19_investor_cohort_retention.png`.
    """
    cohort_sizes = (
        cohort_df.drop_duplicates("cohort_quarter")
        .set_index("cohort_quarter")["cohort_size"]
        .to_dict()
    )
    ordered_cohorts = sorted(cohort_sizes.keys())
    max_offset = int(cohort_df["period_offset"].max())
    ordered_cols = [f"Q+{k}" for k in range(max_offset + 1)]

    ret_pivot = (
        cohort_df.pivot(
            index="cohort_quarter",
            columns="period_label",
            values="retention_rate_pct",
        )
        .reindex(index=ordered_cohorts, columns=ordered_cols)
    )
    act_pivot = (
        cohort_df.pivot(
            index="cohort_quarter",
            columns="period_label",
            values="active_investors",
        )
        .reindex(index=ordered_cohorts, columns=ordered_cols)
    )

    annot_matrix = np.empty(ret_pivot.shape, dtype=object)
    for i in range(ret_pivot.shape[0]):
        for j in range(ret_pivot.shape[1]):
            val = ret_pivot.iat[i, j]
            cnt = act_pivot.iat[i, j]
            if pd.isna(val):
                annot_matrix[i, j] = ""
            else:
                annot_matrix[i, j] = f"{val:.1f}%\n({int(cnt):,})"

    y_labels = [f"{cq}  (n = {cohort_sizes[cq]:,})" for cq in ordered_cohorts]
    x_labels = [
        "Q+0\n(Acquisition)" if col == "Q+0" else f"{col}\n(+{col[2:]} Qtrs)"
        for col in ordered_cols
    ]

    bluestock_cmap = mcolors.LinearSegmentedColormap.from_list(
        "bluestock_retention",
        [
            PALETTE["amber_light"],
            PALETTE["amber_mid"],
            PALETTE["teal_light"],
            PALETTE["teal_dark"],
            PALETTE["navy"],
        ],
    )

    fig, ax = plt.subplots(figsize=(13.5, 7.8), facecolor="white")
    ax.set_facecolor(PALETTE["slate_bg"])

    mask = ret_pivot.isna()
    sns.heatmap(
        ret_pivot,
        mask=mask,
        annot=annot_matrix,
        fmt="",
        cmap=bluestock_cmap,
        vmin=25.0,
        vmax=100.0,
        linewidths=2.0,
        linecolor="white",
        cbar_kws={
            "label": "Cohort Active Retention Rate (%)",
            "shrink": 0.88,
            "format": "%.0f%%",
        },
        annot_kws={"fontsize": 10.0, "fontweight": "bold"},
        ax=ax,
    )

    # Ensure annotation text contrast against both light amber and dark navy cells
    for text in ax.texts:
        raw_txt = text.get_text().split("%")[0].strip()
        try:
            pct_val = float(raw_txt)
            text.set_color("white" if pct_val >= 52.0 else PALETTE["navy"])
        except ValueError:
            pass

    ax.set_xticklabels(x_labels, fontsize=9.8, fontweight="bold", color=PALETTE["slate_dark"])
    ax.set_yticklabels(
        y_labels,
        fontsize=10.0,
        fontweight="bold",
        color=PALETTE["slate_dark"],
        rotation=0,
    )
    ax.set_xlabel(
        "Quarters Elapsed Since Investor Acquisition",
        fontsize=10.8,
        fontweight="bold",
        color=PALETTE["navy"],
        labelpad=10,
    )
    ax.set_ylabel(
        "Acquisition Cohort Quarter (Initial Cohort Size)",
        fontsize=10.8,
        fontweight="bold",
        color=PALETTE["navy"],
        labelpad=10,
    )

    cbar = ax.collections[0].colorbar
    cbar.ax.tick_params(labelsize=9.2, colors=PALETTE["slate_dark"])
    cbar.set_label(
        "Cohort Active Retention Rate (%)",
        fontsize=10.0,
        fontweight="bold",
        color=PALETTE["navy"],
        labelpad=10,
    )

    q1_mean = float(cohort_df.loc[cohort_df["period_offset"] == 1, "retention_rate_pct"].mean())
    sip_stick = float(cohort_df["sip_tx_stickiness_ratio"].mean())

    fig.suptitle(
        "Investor Acquisition Cohort Retention Heatmap (2024Q1 – 2025Q2)",
        fontsize=15.5,
        fontweight="bold",
        color=PALETTE["navy"],
        x=0.02,
        y=0.97,
        ha="left",
    )
    fig.text(
        0.02,
        0.922,
        f"5,000 investors across 32,778 transactions | Mean Q+1 Retention = {q1_mean:.1f}% | "
        f"SIP vs Lumpsum Transaction Stickiness = {sip_stick:.2f}x  (Cell: Retention % & Active Investors)",
        fontsize=10.0,
        color=PALETTE["slate"],
    )
    fig.text(
        0.02,
        0.015,
        "Source: Bluestock MF Capstone — Day 5 Advanced Analytics "
        "(data/processed/investor_cohort_retention.csv; unelapsed future periods shaded light slate).",
        fontsize=8.6,
        color=PALETTE["slate"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(rect=[0, 0.035, 1, 0.90])
    fig.savefig(output_path, dpi=300)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Output Validation & Master Orchestrator
# ---------------------------------------------------------------------------


def validate_output_tables(tables: dict[str, pd.DataFrame]) -> dict[str, dict[str, int]]:
    """Validate that every exported table is non-empty and free of NaN and Inf values.

    Args:
        tables: Mapping of output filename to DataFrame.

    Returns:
        Summary dictionary of `{filename: {'rows': ..., 'cols': ..., 'nans': ..., 'infs': ...}}`.
    """
    summary: dict[str, dict[str, int]] = {}
    for name, df in tables.items():
        if df.empty:
            raise ValueError(f"Generated output table '{name}' is empty.")

        nan_count = int(df.isna().sum().sum())
        num_df = df.select_dtypes(include=[np.number])
        inf_count = (
            int(np.isinf(num_df.to_numpy(dtype=float)).sum())
            if not num_df.empty
            else 0
        )

        if nan_count != 0 or inf_count != 0:
            bad_cols = df.columns[df.isna().any()].tolist()
            raise ValueError(
                f"Output validation failed for '{name}': NaNs={nan_count} "
                f"(cols={bad_cols}), Infs={inf_count}."
            )

        summary[name] = {
            "rows": int(len(df)),
            "cols": int(df.shape[1]),
            "nans": nan_count,
            "infs": inf_count,
        }
    return summary


def run_advanced_analytics_pipeline(
    project_root: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Execute the complete Day 5 Advanced Analytics, Risk Metrics, Recommender & Charts pipeline.

    Exports CSVs (`data/processed/`):
        - `risk_metrics_var_cvar.csv`
        - `portfolio_hhi_concentration.csv`
        - `investor_cohort_retention.csv`
        - `fund_recommendations.csv`

    Exports 300 DPI PNG charts (`reports/charts/`):
        - `17_var_cvar_risk_profile.png`
        - `18_portfolio_hhi_concentration.png`
        - `19_investor_cohort_retention.png`

    Args:
        project_root: Optional project root override; defaults to dynamic `Path` resolution.

    Returns:
        Tuple of `(risk_df, hhi_df, cohort_df, recommendations_df)`.
    """
    root = project_root or get_project_root()
    processed_dir = root / "data" / "processed"
    charts_dir = root / "reports" / "charts"

    datasets = load_input_datasets(processed_dir)
    trading_nav_df = filter_trading_day_navs(
        datasets["nav_history"], datasets["benchmark_indices"]
    )
    returns_df = compute_daily_returns(trading_nav_df)

    # 1. Value at Risk (VaR) & Conditional VaR (CVaR / Expected Shortfall)
    risk_df = compute_var_cvar_metrics(
        returns_df=returns_df,
        fund_master_df=datasets["fund_master"],
        scorecard_df=datasets["fund_scorecard"],
    )

    # 2. Portfolio Concentration (HHI)
    hhi_df = compute_portfolio_hhi_concentration(
        holdings_df=datasets["portfolio_holdings"],
        fund_master_df=datasets["fund_master"],
        scorecard_df=datasets["fund_scorecard"],
    )

    # 3. Investor Cohort & Retention Analysis
    cohort_df = compute_investor_cohort_retention(datasets["investor_transactions"])

    # 4. Risk-Profiled Fund Recommender (Top-5 per profile: Conservative, Moderate, Aggressive)
    universe_df = build_recommender_universe(
        fund_master_df=datasets["fund_master"],
        scorecard_df=datasets["fund_scorecard"],
        risk_df=risk_df,
        hhi_df=hhi_df,
    )
    recommendations_df = generate_all_profile_recommendations(
        universe_df=universe_df,
        top_n=5,
    )

    output_tables: dict[str, pd.DataFrame] = {
        "risk_metrics_var_cvar.csv": risk_df,
        "portfolio_hhi_concentration.csv": hhi_df,
        "investor_cohort_retention.csv": cohort_df,
        "fund_recommendations.csv": recommendations_df,
    }
    val_summary = validate_output_tables(output_tables)

    for filename, df in output_tables.items():
        out_path = processed_dir / filename
        df.to_csv(out_path, index=False)

    # 5. Export 300 DPI Executive Charts
    chart_17 = charts_dir / "17_var_cvar_risk_profile.png"
    chart_18 = charts_dir / "18_portfolio_hhi_concentration.png"
    chart_19 = charts_dir / "19_investor_cohort_retention.png"

    plot_var_cvar_risk_profile(risk_df=risk_df, output_path=chart_17, top_k=15)
    plot_portfolio_hhi_concentration(hhi_df=hhi_df, output_path=chart_18)
    plot_investor_cohort_retention(cohort_df=cohort_df, output_path=chart_19)

    chart_paths = [chart_17, chart_18, chart_19]
    for cp in chart_paths:
        if not cp.exists() or cp.stat().st_size == 0:
            raise FileNotFoundError(f"Expected 300 DPI chart missing or empty: {cp}")

    tier_counts = hhi_df["concentration_tier"].value_counts().to_dict()
    q1_rows = cohort_df[cohort_df["period_offset"] == 1]

    print("=" * 88)
    print("DAY 5 — ADVANCED ANALYTICS, RECOMMENDER & 300 DPI CHARTS VERIFICATION SUMMARY")
    print("=" * 88)
    for fname, stats in val_summary.items():
        rel_path = (processed_dir / fname).relative_to(root)
        print(
            f"[CSV OK]   {str(rel_path):<46} | rows={stats['rows']:<4} cols={stats['cols']:<3} "
            f"| NaNs={stats['nans']} | Infs={stats['infs']}"
        )
    for cp in chart_paths:
        rel_cp = cp.relative_to(root)
        kb = cp.stat().st_size / 1024.0
        print(f"[CHART OK] {str(rel_cp):<46} | 300 DPI PNG ({kb:,.1f} KB)")
    print("-" * 88)
    print(
        f"1. VaR & CVaR ({len(risk_df)} schemes)  : Hist VaR 95% [{risk_df['hist_var_95_pct'].min():.3f}%, "
        f"{risk_df['hist_var_95_pct'].max():.3f}%] | Hist CVaR 95% [{risk_df['hist_cvar_95_pct'].min():.3f}%, "
        f"{risk_df['hist_cvar_95_pct'].max():.3f}%]"
    )
    print(
        f"2. Portfolio HHI ({len(hhi_df)} eq funds): HHI [{hhi_df['hhi'].min():.1f}, {hhi_df['hhi'].max():.1f}] "
        f"| Tiers: Low={tier_counts.get('Low', 0)}, Moderate={tier_counts.get('Moderate', 0)}, "
        f"High={tier_counts.get('High', 0)}"
    )
    print(
        f"3. Investor Cohorts ({cohort_df['cohort_quarter'].nunique()} qtrs) : "
        f"5,000 investors | Q+1 Retention Mean={q1_rows['retention_rate_pct'].mean():.2f}% | "
        f"SIP Stickiness={cohort_df['sip_tx_stickiness_ratio'].mean():.2f}x"
    )
    print("-" * 88)
    print("4. TOP-5 FUND RECOMMENDATIONS BY INVESTOR PROFILE:")
    for profile in VALID_RISK_PROFILES:
        sub = recommendations_df[recommendations_df["risk_profile"] == profile]
        hz = int(sub["horizon_years"].iloc[0])
        print(f"  [{profile.upper()} | Horizon: {hz}Y]")
        for _, r in sub.iterrows():
            print(
                f"    #{int(r['recommendation_rank'])} {r['scheme_name']:<46} | "
                f"{r['sub_category']:<15} | RecScore={r['recommendation_score']:5.2f} | "
                f"3Y CAGR={r['cagr_3y'] * 100:5.2f}% | VaR95={r['hist_var_95'] * 100:6.2f}%"
            )
    print("=" * 88)

    return risk_df, hhi_df, cohort_df, recommendations_df


if __name__ == "__main__":
    run_advanced_analytics_pipeline()
