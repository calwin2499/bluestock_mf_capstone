"""Day 2 ETL Cleaning & SQLite Star-Schema Pipeline for Bluestock Mutual Fund Capstone.

Cleans all 10 raw CSV datasets from `data/raw/` (excluding `live_nav/`) using
`pathlib.Path`, modular cleaning functions, structured logging, domain assertions,
and explicit AUM unit suffixes (`_cr` vs `_lakh_cr`), saves clean CSVs to
`data/processed/`, builds `data/db/bluestock_mf.db` from `sql/schema.sql`, loads
all dimension and fact tables with foreign keys enforced, and asserts row parity.
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine


# Valid canonical enums for investor_transactions.csv
TRANSACTION_TYPE_MAP: dict[str, str] = {
    "sip": "SIP",
    "systematic investment plan": "SIP",
    "lumpsum": "Lumpsum",
    "lump sum": "Lumpsum",
    "lump-sum": "Lumpsum",
    "one-time": "Lumpsum",
    "redemption": "Redemption",
    "redeem": "Redemption",
    "withdrawal": "Redemption",
}
VALID_TRANSACTION_TYPES: set[str] = {"SIP", "Lumpsum", "Redemption"}

KYC_STATUS_MAP: dict[str, str] = {
    "verified": "Verified",
    "complete": "Verified",
    "completed": "Verified",
    "approved": "Verified",
    "pending": "Pending",
    "in progress": "Pending",
    "in_progress": "Pending",
    "rejected": "Rejected",
    "failed": "Rejected",
}
VALID_KYC_STATUSES: set[str] = {"Verified", "Pending", "Rejected"}

EXPENSE_RATIO_MIN_PCT: float = 0.1
EXPENSE_RATIO_MAX_PCT: float = 2.5


def get_project_root() -> Path:
    """Resolve the project root directory dynamically using pathlib.Path."""
    return Path(__file__).resolve().parent.parent


def configure_logger(log_path: Path | None = None) -> logging.Logger:
    """Configure and return a structured logger for the ETL pipeline.

    Args:
        log_path: Optional file path to write persistent ETL logs.

    Returns:
        Configured `logging.Logger` instance.
    """
    logger = logging.getLogger("bluestock_etl")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def discover_raw_csv_map(raw_dir: Path) -> dict[str, Path]:
    """Discover the 10 top-level raw CSV files in `data/raw/` (excluding `live_nav/`).

    Maps canonical output names (e.g., `nav_history.csv`) to their raw source `Path`.

    Args:
        raw_dir: Path to `data/raw/`.

    Returns:
        Ordered dictionary mapping clean output filename to raw CSV `Path`.

    Raises:
        FileNotFoundError: If `raw_dir` does not exist or expected files are missing.
    """
    if not raw_dir.exists() or not raw_dir.is_dir():
        raise FileNotFoundError(f"Raw directory not found: {raw_dir}")

    # Only top-level files in data/raw/ (explicitly excludes data/raw/live_nav/ subfolder)
    raw_files = [p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() == ".csv"]
    if not raw_files:
        raise FileNotFoundError(f"No top-level CSV files found in {raw_dir}")

    def sort_key(path: Path) -> tuple[int, str]:
        match = re.search(r"(?:^|-)(\d{2})_([a-zA-Z0-9_]+\.csv)$", path.name)
        if match:
            return int(match.group(1)), match.group(2)
        return 999, path.name

    mapping: dict[str, Path] = {}
    for csv_path in sorted(raw_files, key=sort_key):
        match = re.search(r"(?:^|-)\d{2}_([a-zA-Z0-9_]+\.csv)$", csv_path.name)
        clean_name = match.group(1) if match else csv_path.name
        mapping[clean_name] = csv_path

    return mapping


def strip_string_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Strip leading/trailing whitespace and collapse internal multiple spaces on string columns."""
    out = df.copy()
    str_cols = out.select_dtypes(include=["object", "string", "str"]).columns
    for col in str_cols:
        mask = out[col].notna()
        out.loc[mask, col] = (
            out.loc[mask, col]
            .astype(str)
            .str.strip()
            .str.replace(r"\s+", " ", regex=True)
        )
    return out


def standardize_iso_date(series: pd.Series, col_name: str) -> pd.Series:
    """Parse date strings and format strictly to `YYYY-MM-DD`.

    Raises:
        ValueError: If any non-null value fails date parsing.
    """
    parsed = pd.to_datetime(series, errors="coerce")
    failed = int((parsed.isna() & series.notna()).sum())
    if failed > 0:
        raise ValueError(f"Column `{col_name}` contains {failed} unparseable date values.")
    return parsed.dt.strftime("%Y-%m-%d")


def standardize_year_month(series: pd.Series, col_name: str) -> pd.Series:
    """Parse year-month values and format strictly to `YYYY-MM`."""
    parsed = pd.to_datetime(series, errors="coerce")
    failed = int((parsed.isna() & series.notna()).sum())
    if failed > 0:
        raise ValueError(f"Column `{col_name}` contains {failed} unparseable month values.")
    return parsed.dt.strftime("%Y-%m")


def enforce_numeric_columns(
    df: pd.DataFrame,
    int_cols: list[str] | None = None,
    float_cols: list[str] | None = None,
) -> pd.DataFrame:
    """Coerce specified integer and float columns to strict numeric dtypes."""
    out = df.copy()
    for col in int_cols or []:
        coerced = pd.to_numeric(out[col], errors="coerce")
        if coerced.isna().any():
            raise ValueError(f"Integer column `{col}` has null or non-numeric entries after coercion.")
        out[col] = coerced.astype("int64")

    for col in float_cols or []:
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")

    return out


# ---------------------------------------------------------------------------
# Dedicated Cleaners for Core Datasets
# ---------------------------------------------------------------------------


def clean_nav_history(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `nav_history.csv`: parse dates, deduplicate, reindex continuous daily range + ffill, assert nav > 0.

    Args:
        df: Raw NAV history DataFrame.
        logger: Pipeline logger.

    Returns:
        Tuple of `(cleaned_df, details_dict)`.
    """
    out = strip_string_columns(df)
    out["amfi_code"] = pd.to_numeric(out["amfi_code"], errors="raise").astype("int64")
    out["date"] = pd.to_datetime(out["date"], errors="raise")
    out["nav"] = pd.to_numeric(out["nav"], errors="coerce").astype("float64")

    # Sort by amfi_code + date and drop duplicate (amfi_code, date) entries before reindexing
    before_dedup = len(out)
    out = out.sort_values(["amfi_code", "date"], ascending=[True, True])
    out = out.drop_duplicates(subset=["amfi_code", "date"], keep="last").reset_index(drop=True)
    dups_dropped = before_dedup - len(out)

    # Reindex each scheme to its full continuous daily calendar date range and forward-fill weekends/holidays
    reindexed_frames: list[pd.DataFrame] = []
    weekend_holiday_filled = 0

    for code, grp in out.groupby("amfi_code", sort=True):
        grp_indexed = grp.set_index("date").sort_index()
        full_daily_idx = pd.date_range(
            start=grp_indexed.index.min(),
            end=grp_indexed.index.max(),
            freq="D",
            name="date",
        )
        expanded = grp_indexed.reindex(full_daily_idx)
        missing_days = int(expanded["nav"].isna().sum())
        weekend_holiday_filled += missing_days

        expanded["amfi_code"] = int(code)
        expanded["nav"] = expanded["nav"].ffill()
        reindexed_frames.append(expanded.reset_index()[["amfi_code", "date", "nav"]])

    cleaned = pd.concat(reindexed_frames, ignore_index=True)
    cleaned = cleaned.sort_values(["amfi_code", "date"], ascending=[True, True])
    cleaned = cleaned.drop_duplicates(subset=["amfi_code", "date"], keep="last").reset_index(drop=True)

    # Domain assertion: strictly positive NAVs and zero remaining nulls
    assert cleaned["nav"].notna().all(), "Assertion failed: Null NAV values remain after daily ffill()."
    assert (cleaned["nav"] > 0).all(), f"Assertion failed: Found non-positive NAV (min={cleaned['nav'].min()})."

    # Format datetime cleanly as YYYY-MM-DD for CSV persistence while preserving datetime semantics
    cleaned["date"] = cleaned["date"].dt.strftime("%Y-%m-%d")

    logger.info(
        "nav_history.csv: %d schemes reindexed to continuous daily calendar (+%d weekend/holiday rows ffilled, %d duplicates dropped). Verified all nav > 0.",
        cleaned["amfi_code"].nunique(),
        weekend_holiday_filled,
        dups_dropped,
    )
    return cleaned, {
        "duplicates_dropped": dups_dropped,
        "weekend_holiday_rows_ffilled": weekend_holiday_filled,
        "notes": f"+{weekend_holiday_filled:,} calendar days ffilled; nav > 0 verified",
    }


def clean_investor_transactions(
    df: pd.DataFrame, logger: logging.Logger
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `investor_transactions.csv`: enforce transaction_type & KYC enums, amount > 0, ISO YYYY-MM-DD dates.

    Args:
        df: Raw investor transactions DataFrame.
        logger: Pipeline logger.

    Returns:
        Tuple of `(cleaned_df, details_dict)`.
    """
    out = strip_string_columns(df)
    before_dedup = len(out)
    out = out.drop_duplicates().reset_index(drop=True)
    dups_dropped = before_dedup - len(out)

    # Standardize dates strictly to YYYY-MM-DD
    out["transaction_date"] = standardize_iso_date(out["transaction_date"], "transaction_date")

    # Standardize transaction_type strictly to {'SIP', 'Lumpsum', 'Redemption'}
    normalized_tx = out["transaction_type"].astype(str).str.strip().str.lower().map(TRANSACTION_TYPE_MAP)
    invalid_tx_mask = normalized_tx.isna() | ~normalized_tx.isin(VALID_TRANSACTION_TYPES)
    if invalid_tx_mask.any():
        bad_vals = out.loc[invalid_tx_mask, "transaction_type"].unique().tolist()
        raise ValueError(f"Unrecognized transaction_type values encountered: {bad_vals}")
    out["transaction_type"] = normalized_tx

    # Validate amount_inr > 0
    out = enforce_numeric_columns(
        out,
        int_cols=["amfi_code"],
        float_cols=["amount_inr", "annual_income_lakh"],
    )
    # Keep amount_inr as int64 if all values are whole numbers, else float64
    if (out["amount_inr"] % 1 == 0).all():
        out["amount_inr"] = out["amount_inr"].astype("int64")

    invalid_amt_count = int((out["amount_inr"] <= 0).sum())
    if invalid_amt_count > 0:
        logger.warning("Dropping %d investor transactions with amount_inr <= 0.", invalid_amt_count)
        out = out[out["amount_inr"] > 0].reset_index(drop=True)
    assert (out["amount_inr"] > 0).all(), "Assertion failed: amount_inr must be strictly > 0."

    # Validate & standardize kyc_status enum values
    normalized_kyc = out["kyc_status"].astype(str).str.strip().str.lower().map(KYC_STATUS_MAP)
    invalid_kyc_mask = normalized_kyc.isna() | ~normalized_kyc.isin(VALID_KYC_STATUSES)
    if invalid_kyc_mask.any():
        bad_kyc = out.loc[invalid_kyc_mask, "kyc_status"].unique().tolist()
        raise ValueError(f"Unrecognized kyc_status values encountered: {bad_kyc}")
    out["kyc_status"] = normalized_kyc

    out = out.sort_values(["transaction_date", "investor_id", "amfi_code"]).reset_index(drop=True)

    logger.info(
        "investor_transactions.csv: Validated transaction_type=%s, kyc_status=%s, amount_inr > 0 across %d rows.",
        sorted(out["transaction_type"].unique().tolist()),
        sorted(out["kyc_status"].unique().tolist()),
        len(out),
    )
    return out, {
        "duplicates_dropped": dups_dropped,
        "notes": "Enums (SIP/Lumpsum/Redemption, KYC), YYYY-MM-DD, amount > 0 verified",
    }


def clean_scheme_performance(
    df: pd.DataFrame, logger: logging.Logger
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `scheme_performance.csv`: coerce return metrics, flag anomalies, validate expense_ratio in [0.1%, 2.5%], rename AUM to `aum_cr`.

    Args:
        df: Raw scheme performance DataFrame.
        logger: Pipeline logger.

    Returns:
        Tuple of `(cleaned_df, details_dict)`.
    """
    out = strip_string_columns(df)
    before_dedup = len(out)
    out = out.drop_duplicates().reset_index(drop=True)
    dups_dropped = before_dedup - len(out)

    # Rename scheme-level AUM explicitly to `aum_cr` so units are unmistakable vs industry `_lakh_cr`
    if "aum_crore" in out.columns:
        out = out.rename(columns={"aum_crore": "aum_cr"})

    return_cols = ["return_1yr_pct", "return_3yr_pct", "return_5yr_pct", "benchmark_3yr_pct"]
    other_float_cols = [
        "alpha",
        "beta",
        "sharpe_ratio",
        "sortino_ratio",
        "std_dev_ann_pct",
        "max_drawdown_pct",
        "aum_cr",
        "expense_ratio_pct",
    ]

    # Track any non-numeric coercion issues prior to numeric enforcement
    coercion_flags: list[pd.Series] = []
    for col in return_cols + other_float_cols:
        raw_non_null = out[col].notna()
        coerced = pd.to_numeric(out[col], errors="coerce")
        failed_mask = raw_non_null & coerced.isna()
        if failed_mask.any():
            logger.warning("scheme_performance.csv: Coerced %d non-numeric values in `%s` to NaN.", int(failed_mask.sum()), col)
            coercion_flags.append(failed_mask.map(lambda x, c=col: f"non_numeric_{c}" if x else ""))
        out[col] = coerced.astype("float64")

    out = enforce_numeric_columns(out, int_cols=["amfi_code", "morningstar_rating"])

    # Build row-level `anomaly_flag` column and log any domain anomalies
    anomaly_notes: list[list[str]] = [[] for _ in range(len(out))]

    for idx, row in out.iterrows():
        # 1. Expense ratio range check: 0.1% - 2.5%
        er = row["expense_ratio_pct"]
        if pd.isna(er) or er < EXPENSE_RATIO_MIN_PCT or er > EXPENSE_RATIO_MAX_PCT:
            anomaly_notes[idx].append(f"expense_ratio_out_of_range({er}%)")

        # 2. Extreme return sanity check (-80% to +150% annualized)
        for rcol in return_cols:
            rval = row[rcol]
            if pd.isna(rval) or rval < -80.0 or rval > 150.0:
                anomaly_notes[idx].append(f"extreme_or_null_{rcol}({rval})")

        # 3. Max drawdown should be <= 0
        if pd.notna(row["max_drawdown_pct"]) and row["max_drawdown_pct"] > 0:
            anomaly_notes[idx].append(f"positive_max_drawdown({row['max_drawdown_pct']})")

        # 4. Alpha consistency check against (return_3yr_pct - benchmark_3yr_pct)
        if pd.notna(row["alpha"]) and pd.notna(row["return_3yr_pct"]) and pd.notna(row["benchmark_3yr_pct"]):
            expected_alpha = row["return_3yr_pct"] - row["benchmark_3yr_pct"]
            if abs(row["alpha"] - expected_alpha) > 0.05:
                anomaly_notes[idx].append(f"alpha_mismatch({row['alpha']}_vs_{expected_alpha:.2f})")

    out["expense_ratio_valid"] = out["expense_ratio_pct"].between(
        EXPENSE_RATIO_MIN_PCT, EXPENSE_RATIO_MAX_PCT, inclusive="both"
    )
    out["anomaly_flag"] = ["; ".join(flags) if flags else "CLEAN" for flags in anomaly_notes]

    flagged_count = int((out["anomaly_flag"] != "CLEAN").sum())
    out_of_range_er = int((~out["expense_ratio_valid"]).sum())
    if flagged_count > 0:
        logger.warning("scheme_performance.csv: Flagged %d rows in `anomaly_flag` column.", flagged_count)
    else:
        logger.info(
            "scheme_performance.csv: All 40 schemes coerced cleanly; 0 return anomalies; all expense_ratio_pct within [0.1%%, 2.5%%] (range %.2f%%–%.2f%%); renamed aum_crore -> aum_cr.",
            out["expense_ratio_pct"].min(),
            out["expense_ratio_pct"].max(),
        )

    out = out.sort_values("amfi_code").reset_index(drop=True)
    return out, {
        "duplicates_dropped": dups_dropped,
        "anomalies_flagged": flagged_count,
        "expense_ratio_out_of_range": out_of_range_er,
        "notes": f"Renamed aum_crore->aum_cr; ER in [0.1, 2.5]% ({out_of_range_er} out-of-range); anomaly_flag added",
    }


# ---------------------------------------------------------------------------
# Cleaners for the Remaining 7 Datasets
# ---------------------------------------------------------------------------


def clean_fund_master(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `fund_master.csv`: strip whitespace, ISO `launch_date`, numeric dtypes, expense ratio validation."""
    out = strip_string_columns(df)
    dups_dropped = len(out) - len(out.drop_duplicates())
    out = out.drop_duplicates(subset=["amfi_code"], keep="last").reset_index(drop=True)

    out["launch_date"] = standardize_iso_date(out["launch_date"], "launch_date")
    out = enforce_numeric_columns(
        out,
        int_cols=["amfi_code", "min_sip_amount", "min_lumpsum_amount"],
        float_cols=["expense_ratio_pct", "exit_load_pct"],
    )
    assert out["expense_ratio_pct"].between(EXPENSE_RATIO_MIN_PCT, EXPENSE_RATIO_MAX_PCT).all(), (
        "fund_master.csv contains expense_ratio_pct outside [0.1%, 2.5%]."
    )
    out = out.sort_values("amfi_code").reset_index(drop=True)
    logger.info("fund_master.csv: Cleaned %d unique schemes (ISO launch_date, numeric fees/minimums).", len(out))
    return out, {"duplicates_dropped": dups_dropped, "notes": "Whitespace stripped, ISO launch_date, numeric dtypes"}


def clean_aum_by_fund_house(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `aum_by_fund_house.csv`: standardize dates, numeric dtypes, explicit `_lakh_cr` and `_cr` AUM column names."""
    out = strip_string_columns(df)
    dups_dropped = len(out) - len(out.drop_duplicates())
    out = out.drop_duplicates().reset_index(drop=True)

    out["date"] = standardize_iso_date(out["date"], "date")
    out = out.rename(
        columns={
            "aum_lakh_crore": "aum_lakh_cr",
            "aum_crore": "aum_cr",
        }
    )
    out = enforce_numeric_columns(
        out,
        int_cols=["num_schemes"],
        float_cols=["aum_lakh_cr", "aum_cr"],
    )
    out = out.sort_values(["date", "fund_house"]).reset_index(drop=True)
    logger.info("aum_by_fund_house.csv: Standardized AUM unit columns (`aum_lakh_cr`, `aum_cr`) across %d rows.", len(out))
    return out, {"duplicates_dropped": dups_dropped, "notes": "Renamed aum_lakh_crore->aum_lakh_cr, aum_crore->aum_cr"}


def clean_monthly_sip_inflows(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `monthly_sip_inflows.csv`: standardize month, explicit `_cr` / `_lakh_cr` units, handle baseline YoY nulls."""
    out = strip_string_columns(df)
    dups_dropped = len(out) - len(out.drop_duplicates())
    out = out.drop_duplicates().reset_index(drop=True)

    out["month"] = standardize_year_month(out["month"], "month")
    out = out.rename(
        columns={
            "sip_inflow_crore": "sip_inflow_cr",
            "active_sip_accounts_crore": "active_sip_accounts_cr",
            "sip_aum_lakh_crore": "sip_aum_lakh_cr",
        }
    )
    out = enforce_numeric_columns(
        out,
        float_cols=[
            "sip_inflow_cr",
            "active_sip_accounts_cr",
            "new_sip_accounts_lakh",
            "sip_aum_lakh_cr",
            "yoy_growth_pct",
        ],
    )
    out = out.sort_values("month").reset_index(drop=True)

    # Recompute exact 12-month YoY growth where 12-month lag exists inside dataset, and fill baseline year (2022)
    # nulls with 0.0 while recording `yoy_growth_baseline_imputed` flag so downstream SQL/BI has 0 unexpected NULLs
    computed_yoy = out["sip_inflow_cr"].pct_change(periods=12) * 100.0
    can_compute_mask = out["yoy_growth_pct"].isna() & computed_yoy.notna()
    if can_compute_mask.any():
        out.loc[can_compute_mask, "yoy_growth_pct"] = computed_yoy.loc[can_compute_mask].round(2)

    baseline_null_mask = out["yoy_growth_pct"].isna()
    baseline_null_count = int(baseline_null_mask.sum())
    out["is_yoy_baseline_year"] = baseline_null_mask
    out.loc[baseline_null_mask, "yoy_growth_pct"] = 0.0

    logger.info(
        "monthly_sip_inflows.csv: Renamed sip_aum_lakh_crore->sip_aum_lakh_cr & *_crore->*_cr; imputed %d first-year YoY nulls to 0.0 (tracked via `is_yoy_baseline_year`).",
        baseline_null_count,
    )
    return out, {
        "duplicates_dropped": dups_dropped,
        "notes": f"Renamed *_crore->*_cr, sip_aum_lakh_cr; {baseline_null_count} baseline YoY nulls->0.0",
    }


def clean_category_inflows(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `category_inflows.csv`: strip whitespace, YYYY-MM month, rename `net_inflow_crore` -> `net_inflow_cr`."""
    out = strip_string_columns(df)
    dups_dropped = len(out) - len(out.drop_duplicates())
    out = out.drop_duplicates().reset_index(drop=True)

    out["month"] = standardize_year_month(out["month"], "month")
    out = out.rename(columns={"net_inflow_crore": "net_inflow_cr"})
    out = enforce_numeric_columns(out, float_cols=["net_inflow_cr"])
    out = out.sort_values(["month", "category"]).reset_index(drop=True)

    logger.info("category_inflows.csv: Standardized %d rows (`net_inflow_cr`, YYYY-MM).", len(out))
    return out, {"duplicates_dropped": dups_dropped, "notes": "Renamed net_inflow_crore->net_inflow_cr; YYYY-MM"}


def clean_industry_folio_count(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `industry_folio_count.csv`: YYYY-MM month, numeric dtypes, consistent `_cr` suffix."""
    out = strip_string_columns(df)
    dups_dropped = len(out) - len(out.drop_duplicates())
    out = out.drop_duplicates().reset_index(drop=True)

    out["month"] = standardize_year_month(out["month"], "month")
    out = out.rename(
        columns={
            "total_folios_crore": "total_folios_cr",
            "equity_folios_crore": "equity_folios_cr",
            "debt_folios_crore": "debt_folios_cr",
            "hybrid_folios_crore": "hybrid_folios_cr",
            "others_folios_crore": "others_folios_cr",
        }
    )
    out = enforce_numeric_columns(
        out,
        float_cols=[
            "total_folios_cr",
            "equity_folios_cr",
            "debt_folios_cr",
            "hybrid_folios_cr",
            "others_folios_cr",
        ],
    )
    out = out.sort_values("month").reset_index(drop=True)
    logger.info("industry_folio_count.csv: Standardized %d rows (`*_folios_cr`, YYYY-MM).", len(out))
    return out, {"duplicates_dropped": dups_dropped, "notes": "Renamed *_folios_crore->*_folios_cr; YYYY-MM"}


def clean_portfolio_holdings(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `portfolio_holdings.csv`: strip whitespace, uppercase `stock_symbol`, ISO `portfolio_date`, positive prices/weights."""
    out = strip_string_columns(df)
    dups_dropped = len(out) - len(out.drop_duplicates())
    out = out.drop_duplicates().reset_index(drop=True)

    out["stock_symbol"] = out["stock_symbol"].str.upper()
    out["portfolio_date"] = standardize_iso_date(out["portfolio_date"], "portfolio_date")
    out = enforce_numeric_columns(
        out,
        int_cols=["amfi_code"],
        float_cols=["weight_pct", "market_value_cr", "current_price_inr"],
    )
    assert (out["weight_pct"] > 0).all(), "portfolio_holdings.csv has non-positive weight_pct."
    assert (out["market_value_cr"] > 0).all(), "portfolio_holdings.csv has non-positive market_value_cr."
    assert (out["current_price_inr"] > 0).all(), "portfolio_holdings.csv has non-positive current_price_inr."

    out = out.sort_values(["amfi_code", "weight_pct"], ascending=[True, False]).reset_index(drop=True)
    logger.info("portfolio_holdings.csv: Cleaned %d holdings (`market_value_cr` unit preserved, ISO dates).", len(out))
    return out, {"duplicates_dropped": dups_dropped, "notes": "ISO portfolio_date, market_value_cr & weights > 0"}


def clean_benchmark_indices(df: pd.DataFrame, logger: logging.Logger) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean `benchmark_indices.csv`: strip whitespace, ISO `date`, deduplicate, enforce `close_value > 0`."""
    out = strip_string_columns(df)
    before_dedup = len(out)
    out["date"] = standardize_iso_date(out["date"], "date")
    out = enforce_numeric_columns(out, float_cols=["close_value"])
    out = out.sort_values(["index_name", "date"]).drop_duplicates(
        subset=["index_name", "date"], keep="last"
    ).reset_index(drop=True)
    dups_dropped = before_dedup - len(out)

    assert (out["close_value"] > 0).all(), "benchmark_indices.csv contains non-positive close_value."
    logger.info("benchmark_indices.csv: Cleaned %d benchmark rows across %d indices.", len(out), out["index_name"].nunique())
    return out, {"duplicates_dropped": dups_dropped, "notes": "ISO date, sorted by index_name+date, close_value > 0"}


# Registry mapping canonical processed filename -> cleaning function
CLEANER_REGISTRY: dict[str, Callable[[pd.DataFrame, logging.Logger], tuple[pd.DataFrame, dict[str, Any]]]] = {
    "fund_master.csv": clean_fund_master,
    "nav_history.csv": clean_nav_history,
    "aum_by_fund_house.csv": clean_aum_by_fund_house,
    "monthly_sip_inflows.csv": clean_monthly_sip_inflows,
    "category_inflows.csv": clean_category_inflows,
    "industry_folio_count.csv": clean_industry_folio_count,
    "scheme_performance.csv": clean_scheme_performance,
    "investor_transactions.csv": clean_investor_transactions,
    "portfolio_holdings.csv": clean_portfolio_holdings,
    "benchmark_indices.csv": clean_benchmark_indices,
}

# Parent-before-child load specification: (sqlite_table_name, source_csv_or_generated)
SQLITE_LOAD_ORDER: list[tuple[str, str]] = [
    ("dim_fund", "fund_master.csv"),
    ("dim_date", "<generated_dim_date>"),
    ("fact_nav", "nav_history.csv"),
    ("fact_transactions", "investor_transactions.csv"),
    ("fact_performance", "scheme_performance.csv"),
    ("fact_aum", "aum_by_fund_house.csv"),
    ("fact_portfolio_holdings", "portfolio_holdings.csv"),
    ("fact_benchmark_indices", "benchmark_indices.csv"),
    ("fact_monthly_sip_inflows", "monthly_sip_inflows.csv"),
    ("fact_category_inflows", "category_inflows.csv"),
    ("fact_industry_folio_count", "industry_folio_count.csv"),
]


# ---------------------------------------------------------------------------
# SQLite Star-Schema Loading & Post-Load Verification
# ---------------------------------------------------------------------------


def build_dim_date(cleaned_datasets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Generate `dim_date` covering the continuous daily date range across NAV, transactions, and facts.

    Columns:
        `date`, `year`, `quarter`, `month`, `month_name`, `day_of_week`, `is_weekend`
    """
    date_boundaries: list[pd.Timestamp] = []
    date_sources = [
        ("nav_history.csv", "date"),
        ("investor_transactions.csv", "transaction_date"),
        ("aum_by_fund_house.csv", "date"),
        ("portfolio_holdings.csv", "portfolio_date"),
        ("benchmark_indices.csv", "date"),
    ]

    for csv_name, col_name in date_sources:
        if csv_name in cleaned_datasets:
            parsed = pd.to_datetime(cleaned_datasets[csv_name][col_name], errors="raise")
            date_boundaries.append(parsed.min())
            date_boundaries.append(parsed.max())

    if not date_boundaries:
        raise ValueError("Cannot generate `dim_date`: no date-bearing cleaned datasets provided.")

    min_date = min(date_boundaries)
    max_date = max(date_boundaries)
    calendar_idx = pd.date_range(start=min_date, end=max_date, freq="D")

    dim_date_df = pd.DataFrame(
        {
            "date": calendar_idx.strftime("%Y-%m-%d"),
            "year": calendar_idx.year.astype("int64"),
            "quarter": calendar_idx.quarter.astype("int64"),
            "month": calendar_idx.month.astype("int64"),
            "month_name": calendar_idx.strftime("%B"),
            "day_of_week": calendar_idx.strftime("%A"),
            "is_weekend": (calendar_idx.day_of_week >= 5).astype("int64"),
        }
    )
    return dim_date_df


def create_sqlite_engine(db_path: Path) -> Engine:
    """Create a SQLAlchemy SQLite engine with `PRAGMA foreign_keys = ON;` enforced on every connection."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.close()

    return engine


def execute_schema_sql(engine: Engine, schema_path: Path, logger: logging.Logger) -> None:
    """Execute `sql/schema.sql` against SQLite and verify `PRAGMA foreign_keys = ON;` is active."""
    if not schema_path.exists():
        raise FileNotFoundError(f"SQLite schema DDL file not found: {schema_path}")

    sql_script = schema_path.read_text(encoding="utf-8")

    raw_conn = engine.raw_connection()
    try:
        raw_conn.executescript(sql_script)
        raw_conn.execute("PRAGMA foreign_keys = ON;")
        fk_status = raw_conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_status == 1, f"Expected PRAGMA foreign_keys = 1, got {fk_status}"
        raw_conn.commit()
    finally:
        raw_conn.close()

    logger.info("Executed SQLite star schema DDL from %s (PRAGMA foreign_keys = ON).", schema_path.name)


def prepare_df_for_sqlite(df: pd.DataFrame) -> pd.DataFrame:
    """Convert boolean columns to 0/1 integers for strict SQLite `INTEGER CHECK IN (0, 1)` compatibility."""
    out = df.copy()
    bool_cols = out.select_dtypes(include=["bool"]).columns
    for col in bool_cols:
        out[col] = out[col].astype("int64")
    return out


def load_and_verify_sqlite(
    cleaned_datasets: dict[str, pd.DataFrame],
    project_root: Path | None = None,
    logger: logging.Logger | None = None,
    verbose: bool = True,
) -> pd.DataFrame:
    """Build `data/db/bluestock_mf.db`, execute `sql/schema.sql`, load all tables, and assert row parity.

    Args:
        cleaned_datasets: Dictionary mapping processed CSV filename to cleaned DataFrame.
        project_root: Project root Path. Defaults to `get_project_root()`.
        logger: Optional pipeline logger.
        verbose: Whether to print the post-load verification summary table.

    Returns:
        Post-load verification DataFrame comparing Source CSV Rows vs SQLite Table Rows.
    """
    root = project_root if project_root is not None else get_project_root()
    processed_dir = root / "data" / "processed"
    db_path = root / "data" / "db" / "bluestock_mf.db"
    schema_path = root / "sql" / "schema.sql"
    active_logger = logger if logger is not None else configure_logger()

    dim_date_df = build_dim_date(cleaned_datasets)
    active_logger.info(
        "Generated dim_date: %d daily calendar rows (%s to %s).",
        len(dim_date_df),
        dim_date_df["date"].min(),
        dim_date_df["date"].max(),
    )

    engine = create_sqlite_engine(db_path)
    try:
        execute_schema_sql(engine, schema_path, active_logger)

        # Load tables inside a transaction in strict parent-before-child order
        with engine.begin() as conn:
            fk_enabled = conn.execute(text("PRAGMA foreign_keys;")).scalar()
            assert fk_enabled == 1, "PRAGMA foreign_keys must be ON during table loading!"

            for table_name, source_name in SQLITE_LOAD_ORDER:
                if source_name == "<generated_dim_date>":
                    df_to_load = prepare_df_for_sqlite(dim_date_df)
                else:
                    if source_name not in cleaned_datasets:
                        raise KeyError(f"Cleaned dataset `{source_name}` missing for table `{table_name}`.")
                    df_to_load = prepare_df_for_sqlite(cleaned_datasets[source_name])

                df_to_load.to_sql(
                    table_name,
                    con=conn,
                    if_exists="append",
                    index=False,
                )
                active_logger.info(
                    "Loaded %s <- %s (%d rows).",
                    table_name,
                    source_name,
                    len(df_to_load),
                )

        # Post-load verification: compare disk Source CSV Rows (or generated dim_date) vs SQLite Table Rows
        verification_rows: list[dict[str, Any]] = []
        with engine.connect() as conn:
            fk_violations = conn.execute(text("PRAGMA foreign_key_check;")).fetchall()
            assert len(fk_violations) == 0, f"Foreign key violations detected: {fk_violations}"

            for table_name, source_name in SQLITE_LOAD_ORDER:
                if source_name == "<generated_dim_date>":
                    source_label = "generated (dim_date)"
                    source_row_count = int(len(dim_date_df))
                else:
                    csv_disk_path = processed_dir / source_name
                    source_label = source_name
                    source_row_count = int(len(pd.read_csv(csv_disk_path)))

                sqlite_row_count = int(
                    conn.execute(text(f"SELECT COUNT(*) FROM {table_name};")).scalar_one()
                )
                matches = source_row_count == sqlite_row_count
                assert matches, (
                    f"Row count mismatch for `{table_name}` ({source_label}): "
                    f"Source={source_row_count} vs SQLite={sqlite_row_count}"
                )

                verification_rows.append(
                    {
                        "sqlite_table": table_name,
                        "source_dataset": source_label,
                        "source_csv_rows": source_row_count,
                        "sqlite_table_rows": sqlite_row_count,
                        "row_diff": sqlite_row_count - source_row_count,
                        "status": "MATCH",
                    }
                )
    finally:
        engine.dispose()

    verification_df = pd.DataFrame(verification_rows)

    if verbose:
        print("\n" + "=" * 100)
        print(f"POST-LOAD SQLITE VERIFICATION ({db_path.relative_to(root)})")
        print("=" * 100)
        print(verification_df.to_string(index=False))
        print("-" * 100)
        print(
            f"VERIFIED | Tables Loaded: {len(verification_df)} | "
            f"Total Source Rows: {verification_df['source_csv_rows'].sum():,} == "
            f"Total SQLite Rows: {verification_df['sqlite_table_rows'].sum():,} | "
            f"PRAGMA foreign_keys = ON (0 violations)"
        )
        print("=" * 100)

    return verification_df


def validate_analytical_queries(
    project_root: Path | None = None,
    verbose: bool = True,
) -> pd.DataFrame:
    """Execute all analytical queries in `sql/queries.sql` against `bluestock_mf.db` and assert rows > 0."""
    root = project_root if project_root is not None else get_project_root()
    db_path = root / "data" / "db" / "bluestock_mf.db"
    queries_path = root / "sql" / "queries.sql"

    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    if not queries_path.exists():
        raise FileNotFoundError(f"Queries file not found: {queries_path}")

    sql_text = queries_path.read_text(encoding="utf-8")
    raw_blocks = [b.strip() for b in sql_text.split(";") if b.strip()]
    queries: list[tuple[str, str]] = []
    for block in raw_blocks:
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines or all(ln.strip().startswith("--") for ln in lines):
            continue
        title_match = next(
            (ln.strip().lstrip("-").strip() for ln in lines if re.match(r"^--\s*Q\d+\s*:", ln.strip())),
            f"Q{len(queries) + 1}",
        )
        queries.append((title_match, block))

    engine = create_sqlite_engine(db_path)
    results: list[dict[str, Any]] = []
    try:
        with engine.connect() as conn:
            for idx, (label, sql_stmt) in enumerate(queries, start=1):
                df_res = pd.read_sql(text(sql_stmt), con=conn)
                row_count = int(len(df_res))
                assert row_count > 0, f"Analytical query #{idx} ({label}) returned 0 rows!"
                results.append(
                    {
                        "query_id": f"Q{idx}",
                        "description": label,
                        "rows_returned": row_count,
                        "columns_returned": int(df_res.shape[1]),
                        "status": "PASS",
                    }
                )
    finally:
        engine.dispose()

    check_df = pd.DataFrame(results)
    if verbose:
        print("\n" + "=" * 100)
        print(f"ANALYTICAL QUERIES VALIDATION ({queries_path.relative_to(root)})")
        print("=" * 100)
        print(check_df.to_string(index=False))
        print("=" * 100)

    return check_df


def run_etl_pipeline(
    project_root: Path | None = None,
    load_sqlite: bool = True,
    verbose: bool = True,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Execute the full Day 2 ETL cleaning and SQLite loading pipeline across all 10 datasets.

    Args:
        project_root: Optional explicit project root Path. Defaults to `get_project_root()`.
        load_sqlite: Whether to also create/load `data/db/bluestock_mf.db` and verify row counts.
        verbose: Whether to print before/after cleaning and SQLite verification tables.

    Returns:
        Tuple of `(cleaned_datasets_dict, summary_df)`.
    """
    root = project_root if project_root is not None else get_project_root()
    raw_dir = root / "data" / "raw"
    processed_dir = root / "data" / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)

    log_file = processed_dir / "day2_etl_pipeline.log"
    logger = configure_logger(log_path=log_file)
    if not verbose:
        # Keep file handler only when silent execution is requested
        logger.handlers = [h for h in logger.handlers if isinstance(h, logging.FileHandler)]

    logger.info("Starting Day 2 ETL cleaning pipeline | Root: %s", root)
    raw_map = discover_raw_csv_map(raw_dir)

    missing_cleaners = set(CLEANER_REGISTRY.keys()) - set(raw_map.keys())
    if missing_cleaners:
        raise FileNotFoundError(f"Expected raw CSV datasets missing from {raw_dir}: {sorted(missing_cleaners)}")

    cleaned_datasets: dict[str, pd.DataFrame] = {}
    summary_records: list[dict[str, Any]] = []

    for clean_filename, raw_path in raw_map.items():
        if clean_filename not in CLEANER_REGISTRY:
            logger.warning("Skipping unregistered CSV file in raw/: %s", raw_path.name)
            continue

        raw_df = pd.read_csv(raw_path)
        rows_before = int(len(raw_df))
        nulls_before = int(raw_df.isna().sum().sum())

        cleaner_fn = CLEANER_REGISTRY[clean_filename]
        clean_df, meta = cleaner_fn(raw_df, logger)

        rows_after = int(len(clean_df))
        cols_after = int(clean_df.shape[1])
        nulls_after = int(clean_df.isna().sum().sum())
        nulls_fixed = max(0, nulls_before - nulls_after)

        out_path = processed_dir / clean_filename
        clean_df.to_csv(out_path, index=False)
        cleaned_datasets[clean_filename] = clean_df

        summary_records.append(
            {
                "output_file": clean_filename,
                "rows_before": rows_before,
                "rows_after": rows_after,
                "row_delta": rows_after - rows_before,
                "nulls_before": nulls_before,
                "nulls_after": nulls_after,
                "nulls_fixed": nulls_fixed,
                "duplicates_dropped": int(meta.get("duplicates_dropped", 0)),
                "cols_after": cols_after,
                "key_actions": str(meta.get("notes", "")),
            }
        )

    summary_df = pd.DataFrame(summary_records)
    summary_csv_path = processed_dir / "day2_etl_summary.csv"
    summary_df.to_csv(summary_csv_path, index=False)

    if verbose:
        print("\n" + "=" * 124)
        print("DAY 2 ETL CLEANING SUMMARY (BEFORE vs AFTER)")
        print("=" * 124)
        display_cols = [
            "output_file",
            "rows_before",
            "rows_after",
            "row_delta",
            "nulls_before",
            "nulls_after",
            "nulls_fixed",
            "duplicates_dropped",
            "key_actions",
        ]
        print(summary_df[display_cols].to_string(index=False))
        print("-" * 124)
        print(
            f"TOTALS | Files: {len(summary_df)} | "
            f"Rows Before: {summary_df['rows_before'].sum():,} -> Rows After: {summary_df['rows_after'].sum():,} "
            f"(Delta: +{summary_df['row_delta'].sum():,}) | "
            f"Nulls Fixed: {summary_df['nulls_fixed'].sum():,} "
            f"(Before: {summary_df['nulls_before'].sum():,} -> After: {summary_df['nulls_after'].sum():,})"
        )
        print(f"Saved processed CSVs to: {processed_dir.relative_to(root)}")
        print(f"Saved ETL log to       : {log_file.relative_to(root)}")
        print("=" * 124)

    if load_sqlite:
        load_and_verify_sqlite(
            cleaned_datasets=cleaned_datasets,
            project_root=root,
            logger=logger,
            verbose=verbose,
        )

    return cleaned_datasets, summary_df


def main() -> int:
    """CLI entry point for Day 2 ETL cleaning pipeline."""
    try:
        run_etl_pipeline(verbose=True)
        return 0
    except Exception as exc:
        print(f"[ERROR] ETL cleaning pipeline failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
