"""Data ingestion, profiling, and AMFI validation for Bluestock Mutual Fund Capstone.

Loads all raw CSV datasets from `data/raw/`, profiles schemas/missing values/duplicates,
flags domain anomalies, explores Fund Master dimensions, cross-validates AMFI scheme codes
against NAV history, and outputs `data/processed/day1_data_quality_summary.md`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd


# Columns where negative values represent data quality anomalies (prices, amounts, counts, weights).
# Signed metrics like net_inflow_crore, return_*_pct, yoy_growth_pct, alpha, beta,
# sharpe_ratio, sortino_ratio, and max_drawdown_pct can legitimately be negative.
NON_NEGATIVE_COLUMNS: set[str] = {
    "expense_ratio_pct",
    "exit_load_pct",
    "min_sip_amount",
    "min_lumpsum_amount",
    "nav",
    "aum_lakh_crore",
    "aum_crore",
    "num_schemes",
    "sip_inflow_crore",
    "active_sip_accounts_crore",
    "new_sip_accounts_lakh",
    "sip_aum_lakh_crore",
    "total_folios_crore",
    "equity_folios_crore",
    "debt_folios_crore",
    "hybrid_folios_crore",
    "others_folios_crore",
    "std_dev_ann_pct",
    "morningstar_rating",
    "amount_inr",
    "annual_income_lakh",
    "weight_pct",
    "market_value_cr",
    "current_price_inr",
    "close_value",
}

STRICTLY_POSITIVE_PRICE_AMOUNT_COLUMNS: set[str] = {
    "nav",
    "amount_inr",
    "current_price_inr",
    "close_value",
}

EXPECTED_NUMERIC_COLUMNS: set[str] = NON_NEGATIVE_COLUMNS | {
    "amfi_code",
    "yoy_growth_pct",
    "net_inflow_crore",
    "return_1yr_pct",
    "return_3yr_pct",
    "return_5yr_pct",
    "benchmark_3yr_pct",
    "alpha",
    "beta",
    "sharpe_ratio",
    "sortino_ratio",
    "max_drawdown_pct",
}

DATE_LIKE_COLUMNS: set[str] = {
    "launch_date",
    "date",
    "month",
    "transaction_date",
    "portfolio_date",
}


def get_project_root() -> Path:
    """Resolve the project root directory dynamically using pathlib.Path."""
    return Path(__file__).resolve().parent.parent


def extract_dataset_sort_key(csv_path: Path) -> tuple[int, str]:
    """Extract logical dataset number (e.g., 01..10) from filename for consistent ordering."""
    match = re.search(r"(?:^|-)(\d{2})_[a-zA-Z0-9_]+\.csv$", csv_path.name)
    if match:
        return int(match.group(1)), csv_path.name
    return 999, csv_path.name


def discover_raw_csvs(raw_dir: Path) -> list[Path]:
    """Discover and return all CSV files inside `data/raw/` sorted in logical dataset order.

    Args:
        raw_dir: Path to the `data/raw` directory.

    Returns:
        Sorted list of CSV file Paths.

    Raises:
        FileNotFoundError: If `raw_dir` does not exist or contains no CSV files.
    """
    if not raw_dir.exists() or not raw_dir.is_dir():
        raise FileNotFoundError(f"Raw data directory not found: {raw_dir}")

    csv_files = sorted(raw_dir.glob("*.csv"), key=extract_dataset_sort_key)
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in: {raw_dir}")

    return csv_files


def detect_anomalies(df: pd.DataFrame) -> list[str]:
    """Inspect a DataFrame for nulls, unexpected data types, duplicates, and negative prices/amounts.

    Args:
        df: Loaded pandas DataFrame.

    Returns:
        List of human-readable anomaly descriptions.
    """
    anomalies: list[str] = []

    # 1. Missing values (nulls)
    null_counts = df.isna().sum()
    cols_with_nulls = null_counts[null_counts > 0]
    for col, count in cols_with_nulls.items():
        pct = (count / len(df) * 100) if len(df) > 0 else 0.0
        anomalies.append(f"Missing values in `{col}`: {int(count)} ({pct:.2f}%)")

    # 2. Duplicate rows
    dup_count = int(df.duplicated().sum())
    if dup_count > 0:
        anomalies.append(f"Duplicate full rows detected: {dup_count}")

    # 3. Unexpected column types & unparseable values
    for col in df.columns:
        if col in EXPECTED_NUMERIC_COLUMNS and not pd.api.types.is_numeric_dtype(df[col]):
            coerced = pd.to_numeric(df[col], errors="coerce")
            bad_numeric = int((coerced.isna() & df[col].notna()).sum())
            anomalies.append(
                f"Unexpected dtype for numeric column `{col}`: `{df[col].dtype}` "
                f"(non-numeric non-null entries: {bad_numeric})"
            )

        if col in DATE_LIKE_COLUMNS:
            parsed_dates = pd.to_datetime(df[col], errors="coerce")
            invalid_dates = int((parsed_dates.isna() & df[col].notna()).sum())
            if invalid_dates > 0:
                anomalies.append(
                    f"Unparseable date strings in `{col}`: {invalid_dates} non-null values failed date parsing"
                )

    # 4. Negative or zero prices / amounts / counts
    for col in df.columns:
        if col in NON_NEGATIVE_COLUMNS:
            numeric_series = pd.to_numeric(df[col], errors="coerce")
            neg_count = int((numeric_series < 0).sum())
            if neg_count > 0:
                min_val = float(numeric_series.min())
                anomalies.append(
                    f"Negative values in `{col}`: {neg_count} rows (min = {min_val})"
                )

            if col in STRICTLY_POSITIVE_PRICE_AMOUNT_COLUMNS:
                zero_count = int((numeric_series == 0).sum())
                if zero_count > 0:
                    anomalies.append(f"Zero values in price/amount column `{col}`: {zero_count} rows")

    return anomalies


def load_and_inspect_csvs(
    raw_dir: Path, verbose: bool = True
) -> tuple[dict[str, pd.DataFrame], list[dict[str, Any]]]:
    """Load all CSV files from `raw_dir`, print inspection details, and flag anomalies.

    Args:
        raw_dir: Directory containing raw CSV files.
        verbose: Whether to print detailed inspection output to stdout.

    Returns:
        Tuple of:
          - Dictionary mapping filename to loaded DataFrame.
          - List of profile metadata dictionaries per file.
    """
    csv_files = discover_raw_csvs(raw_dir)
    datasets: dict[str, pd.DataFrame] = {}
    profiles: list[dict[str, Any]] = []

    if verbose:
        print("=" * 88)
        print(f"STEP 1: LOADING & INSPECTING {len(csv_files)} RAW CSV FILES")
        print("=" * 88)

    for idx, csv_path in enumerate(csv_files, start=1):
        try:
            df = pd.read_csv(csv_path)
        except Exception as exc:
            raise RuntimeError(f"Failed to read CSV file '{csv_path.name}': {exc}") from exc

        datasets[csv_path.name] = df
        null_counts = df.isna().sum()
        total_nulls = int(null_counts.sum())
        dup_rows = int(df.duplicated().sum())
        anomalies = detect_anomalies(df)

        profile: dict[str, Any] = {
            "filename": csv_path.name,
            "path": csv_path,
            "rows": int(df.shape[0]),
            "cols": int(df.shape[1]),
            "shape": df.shape,
            "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
            "missing_by_col": {col: int(cnt) for col, cnt in null_counts.items() if cnt > 0},
            "total_missing": total_nulls,
            "duplicate_rows": dup_rows,
            "anomalies": anomalies,
        }
        profiles.append(profile)

        if verbose:
            print(f"\n[{idx}/{len(csv_files)}] File: {csv_path.name}")
            print("-" * 88)
            print(f"Shape           : {df.shape} ({df.shape[0]:,} rows x {df.shape[1]} columns)")
            print(f"Duplicate Rows  : {dup_rows:,}")
            print(f"Total Nulls     : {total_nulls:,}")

            print("\nColumn Data Types & Missing Values:")
            dtype_summary = pd.DataFrame(
                {
                    "dtype": df.dtypes.astype(str),
                    "missing_count": null_counts.astype(int),
                }
            )
            print(dtype_summary.to_string())

            print("\nFirst 3 Rows (.head(3)):")
            print(df.head(3).to_string(index=False))

            print("\nAnomaly Check:")
            if anomalies:
                for flag in anomalies:
                    print(f"  [FLAG] {flag}")
            else:
                print("  [OK] No nulls, duplicate rows, unexpected types, or negative prices/amounts.")

    return datasets, profiles


def find_dataset_by_keyword(datasets: dict[str, pd.DataFrame], keyword: str) -> tuple[str, pd.DataFrame]:
    """Locate a specific dataset by filename keyword (e.g., 'fund_master', 'nav_history').

    Args:
        datasets: Mapping of filename to DataFrame.
        keyword: Substring expected in the target CSV filename.

    Returns:
        Tuple of (filename, DataFrame).

    Raises:
        KeyError: If no matching CSV or multiple ambiguous CSVs are found.
    """
    matches = [(name, df) for name, df in datasets.items() if keyword.lower() in name.lower()]
    if not matches:
        raise KeyError(f"Could not find dataset matching keyword '{keyword}' among {list(datasets.keys())}")
    if len(matches) > 1:
        raise KeyError(f"Ambiguous keyword '{keyword}' matched multiple files: {[m[0] for m in matches]}")
    return matches[0]


def explore_fund_master(datasets: dict[str, pd.DataFrame], verbose: bool = True) -> dict[str, Any]:
    """Explore Fund Master dimensions: AMCs, categories, sub-categories, risk grades, and AMFI codes.

    Args:
        datasets: Dictionary of loaded raw DataFrames.
        verbose: Whether to print exploration results to stdout.

    Returns:
        Summary dictionary of Fund Master dimensions and AMFI code structure.
    """
    fm_filename, fm_df = find_dataset_by_keyword(datasets, "fund_master")

    required_cols = {"amfi_code", "fund_house", "category", "sub_category", "risk_category"}
    missing_cols = required_cols - set(fm_df.columns)
    if missing_cols:
        raise ValueError(f"Fund Master ({fm_filename}) is missing expected columns: {sorted(missing_cols)}")

    fund_houses = sorted(fm_df["fund_house"].dropna().astype(str).unique().tolist())
    categories = sorted(fm_df["category"].dropna().astype(str).unique().tolist())
    sub_categories = sorted(fm_df["sub_category"].dropna().astype(str).unique().tolist())
    risk_grades = sorted(fm_df["risk_category"].dropna().astype(str).unique().tolist())

    amfi_series = fm_df["amfi_code"].dropna()
    amfi_str_series = amfi_series.astype(str).str.strip()
    code_lengths = sorted(amfi_str_series.str.len().unique().tolist())
    all_digits = bool(amfi_str_series.str.isdigit().all())
    sample_codes = amfi_series.head(10).tolist()
    sample_records = fm_df[["amfi_code", "fund_house", "scheme_name", "plan"]].head(6)

    # Check if scheme_performance also has risk_grade for cross-reference note
    perf_risk_grades: list[str] = []
    try:
        _, perf_df = find_dataset_by_keyword(datasets, "scheme_performance")
        if "risk_grade" in perf_df.columns:
            perf_risk_grades = sorted(perf_df["risk_grade"].dropna().astype(str).unique().tolist())
    except KeyError:
        pass

    result: dict[str, Any] = {
        "filename": fm_filename,
        "total_rows": int(len(fm_df)),
        "unique_amfi_codes": int(fm_df["amfi_code"].nunique(dropna=True)),
        "duplicate_amfi_codes": int(fm_df["amfi_code"].duplicated().sum()),
        "fund_houses": fund_houses,
        "categories": categories,
        "sub_categories": sub_categories,
        "risk_grades": risk_grades,
        "performance_risk_grades": perf_risk_grades,
        "amfi_dtype": str(fm_df["amfi_code"].dtype),
        "amfi_min": int(amfi_series.min()) if pd.api.types.is_numeric_dtype(amfi_series) else str(amfi_series.min()),
        "amfi_max": int(amfi_series.max()) if pd.api.types.is_numeric_dtype(amfi_series) else str(amfi_series.max()),
        "amfi_code_lengths": code_lengths,
        "amfi_all_digits": all_digits,
        "sample_amfi_codes": sample_codes,
    }

    if verbose:
        print("\n" + "=" * 88)
        print(f"STEP 2: EXPLORE FUND MASTER ({fm_filename})")
        print("=" * 88)
        print(f"Total Schemes (Rows)     : {result['total_rows']:,}")
        print(f"Unique AMFI Scheme Codes : {result['unique_amfi_codes']:,} (Duplicates: {result['duplicate_amfi_codes']})")
        print(f"\nFund Houses / AMCs ({len(fund_houses)}):")
        print("  " + ", ".join(fund_houses))
        print(f"\nCategories ({len(categories)}):")
        print("  " + ", ".join(categories))
        print(f"\nSub-Categories ({len(sub_categories)}):")
        print("  " + ", ".join(sub_categories))
        print(f"\nRisk Grades (`risk_category` in Fund Master) ({len(risk_grades)}):")
        print("  " + ", ".join(risk_grades))
        if perf_risk_grades and perf_risk_grades != risk_grades:
            print(f"  (Note: `risk_grade` in Scheme Performance has {len(perf_risk_grades)}: {', '.join(perf_risk_grades)})")

        print("\nAMFI Scheme Code Structure:")
        print(f"  - Data Type    : {result['amfi_dtype']}")
        print(f"  - Numeric/Digits: {'Yes (all numeric digits)' if all_digits else 'Mixed alphanumeric'}")
        print(f"  - Digit Lengths : {code_lengths} characters")
        print(f"  - Value Range   : {result['amfi_min']} to {result['amfi_max']}")
        print(f"  - Sample Codes  : {sample_codes}")
        print("\nSample Scheme Code Mapping (Regular vs Direct Plan Structure):")
        print(sample_records.to_string(index=False))

    return result


def validate_amfi_codes(datasets: dict[str, pd.DataFrame], verbose: bool = True) -> dict[str, Any]:
    """Cross-validate AMFI codes between Fund Master and NAV History (plus auxiliary tables).

    Args:
        datasets: Dictionary of loaded raw DataFrames.
        verbose: Whether to print validation results to stdout.

    Returns:
        Dictionary containing validation counts, missing codes, and orphan codes.
    """
    fm_filename, fm_df = find_dataset_by_keyword(datasets, "fund_master")
    nav_filename, nav_df = find_dataset_by_keyword(datasets, "nav_history")

    if "amfi_code" not in fm_df.columns or "amfi_code" not in nav_df.columns:
        raise ValueError("Both Fund Master and NAV History must contain an `amfi_code` column.")

    fm_null_codes = int(fm_df["amfi_code"].isna().sum())
    nav_null_codes = int(nav_df["amfi_code"].isna().sum())

    # Normalize codes cleanly for comparison while also tracking raw dtype equality
    fm_dtype = str(fm_df["amfi_code"].dtype)
    nav_dtype = str(nav_df["amfi_code"].dtype)

    fm_codes = set(fm_df["amfi_code"].dropna().tolist())
    nav_codes = set(nav_df["amfi_code"].dropna().tolist())

    matched_codes = sorted(fm_codes & nav_codes)
    missing_in_nav = sorted(fm_codes - nav_codes)
    orphan_in_nav = sorted(nav_codes - fm_codes)
    all_fm_present_in_nav = len(missing_in_nav) == 0

    # Also inspect coverage across other scheme-level datasets for completeness
    other_tables_check: dict[str, dict[str, Any]] = {}
    for name, df in datasets.items():
        if name in (fm_filename, nav_filename) or "amfi_code" not in df.columns:
            continue
        tbl_codes = set(df["amfi_code"].dropna().tolist())
        other_tables_check[name] = {
            "unique_codes": len(tbl_codes),
            "missing_from_fund_master": sorted(tbl_codes - fm_codes),
            "fund_master_not_in_table": len(fm_codes - tbl_codes),
        }

    result: dict[str, Any] = {
        "fund_master_file": fm_filename,
        "nav_history_file": nav_filename,
        "fm_dtype": fm_dtype,
        "nav_dtype": nav_dtype,
        "fm_null_amfi_count": fm_null_codes,
        "nav_null_amfi_count": nav_null_codes,
        "fm_unique_count": len(fm_codes),
        "nav_unique_count": len(nav_codes),
        "matched_count": len(matched_codes),
        "all_fm_in_nav": all_fm_present_in_nav,
        "missing_in_nav": missing_in_nav,
        "orphan_in_nav": orphan_in_nav,
        "other_tables_check": other_tables_check,
    }

    if verbose:
        print("\n" + "=" * 88)
        print("STEP 3: VALIDATE AMFI CODES (FUND MASTER vs NAV HISTORY)")
        print("=" * 88)
        print(f"Fund Master (`{fm_filename}`) : {len(fm_codes):,} unique codes (dtype: {fm_dtype}, nulls: {fm_null_codes})")
        print(f"NAV History (`{nav_filename}`) : {len(nav_codes):,} unique codes (dtype: {nav_dtype}, nulls: {nav_null_codes})")
        print(f"Matched AMFI Codes             : {len(matched_codes):,}")
        print(f"Every Fund Master code in NAV? : {'YES' if all_fm_present_in_nav else 'NO'}")

        if missing_in_nav:
            print(f"  [MISMATCH] Codes in Fund Master missing from NAV History ({len(missing_in_nav)}): {missing_in_nav}")
        else:
            print("  [OK] 0 Fund Master codes missing from NAV History.")

        if orphan_in_nav:
            print(f"  [ORPHAN] Orphan codes in NAV History not in Fund Master ({len(orphan_in_nav)}): {orphan_in_nav}")
        else:
            print("  [OK] 0 orphan AMFI codes found in NAV History.")

        if other_tables_check:
            print("\nAuxiliary AMFI Code Referential Integrity Check:")
            for tbl_name, stats in other_tables_check.items():
                orphans = stats["missing_from_fund_master"]
                status = "[OK]" if not orphans else "[ORPHAN]"
                print(
                    f"  {status} `{tbl_name}`: {stats['unique_codes']} unique codes | "
                    f"Orphans not in Fund Master: {len(orphans)}"
                    + (f" -> {orphans}" if orphans else "")
                )

    return result


def write_data_quality_report(
    output_path: Path,
    profiles: list[dict[str, Any]],
    fund_master_info: dict[str, Any],
    amfi_validation: dict[str, Any],
) -> Path:
    """Generate and save `data/processed/day1_data_quality_summary.md`.

    Args:
        output_path: Destination Path for the Markdown summary report.
        profiles: Dataset profile dictionaries from `load_and_inspect_csvs`.
        fund_master_info: Output dictionary from `explore_fund_master`.
        amfi_validation: Output dictionary from `validate_amfi_codes`.

    Returns:
        Path to the saved Markdown report.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total_rows = sum(p["rows"] for p in profiles)
    total_missing = sum(p["total_missing"] for p in profiles)
    total_dups = sum(p["duplicate_rows"] for p in profiles)
    files_with_anomalies = [p for p in profiles if p["anomalies"]]

    lines: list[str] = [
        "# Day 1 — Data Quality & AMFI Validation Summary",
        "",
        "## 1. Dataset Overview",
        "",
        f"- **Total Raw CSV Files Inspected**: {len(profiles)}",
        f"- **Combined Row Count**: {total_rows:,}",
        f"- **Total Missing Values Across All Files**: {total_missing:,}",
        f"- **Total Duplicate Rows Across All Files**: {total_dups:,}",
        f"- **Files With Flagged Anomalies**: {len(files_with_anomalies)} of {len(profiles)}",
        "",
        "| # | File Name | Rows | Columns | Missing Values | Duplicate Rows | Status |",
        "|---|-----------|-----:|--------:|---------------:|---------------:|--------|",
    ]

    for idx, p in enumerate(profiles, start=1):
        status = "Flagged" if p["anomalies"] else "Clean"
        lines.append(
            f"| {idx} | `{p['filename']}` | {p['rows']:,} | {p['cols']} | "
            f"{p['total_missing']:,} | {p['duplicate_rows']:,} | {status} |"
        )

    lines.extend(
        [
            "",
            "## 2. Missing Values & Anomalies Found",
            "",
        ]
    )

    if not files_with_anomalies:
        lines.append("- No nulls, duplicate rows, unexpected column types, or negative prices/amounts were detected in any dataset.")
    else:
        for p in files_with_anomalies:
            lines.append(f"### `{p['filename']}`")
            for anomaly in p["anomalies"]:
                lines.append(f"- {anomaly}")
            lines.append("")

    lines.extend(
        [
            "## 3. Fund Master Exploration",
            "",
            f"- **Source File**: `{fund_master_info['filename']}`",
            f"- **Total Schemes**: {fund_master_info['total_rows']:,} ({fund_master_info['unique_amfi_codes']:,} unique AMFI scheme codes, {fund_master_info['duplicate_amfi_codes']} duplicates)",
            f"- **Fund Houses / AMCs ({len(fund_master_info['fund_houses'])})**: {', '.join(fund_master_info['fund_houses'])}",
            f"- **Categories ({len(fund_master_info['categories'])})**: {', '.join(fund_master_info['categories'])}",
            f"- **Sub-Categories ({len(fund_master_info['sub_categories'])})**: {', '.join(fund_master_info['sub_categories'])}",
            f"- **Risk Grades (`risk_category`) ({len(fund_master_info['risk_grades'])})**: {', '.join(fund_master_info['risk_grades'])}",
            f"- **AMFI Code Structure**: `{fund_master_info['amfi_dtype']}`, digit length(s) `{fund_master_info['amfi_code_lengths']}`, range `{fund_master_info['amfi_min']}`–`{fund_master_info['amfi_max']}`, sample codes: `{fund_master_info['sample_amfi_codes']}`",
            "",
            "## 4. AMFI Scheme Code Cross-Validation",
            "",
            f"- **Fund Master (`{amfi_validation['fund_master_file']}`) Unique Codes**: {amfi_validation['fm_unique_count']:,} (`dtype`: `{amfi_validation['fm_dtype']}`)",
            f"- **NAV History (`{amfi_validation['nav_history_file']}`) Unique Codes**: {amfi_validation['nav_unique_count']:,} (`dtype`: `{amfi_validation['nav_dtype']}`)",
            f"- **Matched Codes**: {amfi_validation['matched_count']:,}",
            f"- **Every Fund Master Scheme Exists in NAV History?**: **{'Yes' if amfi_validation['all_fm_in_nav'] else 'No'}**",
            f"- **Missing from NAV History**: {len(amfi_validation['missing_in_nav'])}"
            + (f" (`{amfi_validation['missing_in_nav']}`)" if amfi_validation["missing_in_nav"] else " (None)"),
            f"- **Orphan Codes in NAV History**: {len(amfi_validation['orphan_in_nav'])}"
            + (f" (`{amfi_validation['orphan_in_nav']}`)" if amfi_validation["orphan_in_nav"] else " (None)"),
        ]
    )

    if amfi_validation["other_tables_check"]:
        lines.extend(
            [
                "",
                "### Auxiliary Scheme-Level Tables Check",
                "",
            ]
        )
        for tbl_name, stats in amfi_validation["other_tables_check"].items():
            orphans = stats["missing_from_fund_master"]
            orphan_str = f"{len(orphans)} (`{orphans}`)" if orphans else "0 (None)"
            lines.append(
                f"- `{tbl_name}`: {stats['unique_codes']:,} unique codes | "
                f"Orphans not in Fund Master: {orphan_str}"
            )

    lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def run_ingestion_pipeline(project_root: Path | None = None, verbose: bool = True) -> dict[str, Any]:
    """Execute the full Day 1 data ingestion, exploration, validation, and reporting pipeline.

    Args:
        project_root: Optional explicit project root Path. Defaults to `get_project_root()`.
        verbose: Whether to print detailed console output.

    Returns:
        Dictionary containing loaded datasets, profile summaries, validation results, and report path.
    """
    root = project_root if project_root is not None else get_project_root()
    raw_dir = root / "data" / "raw"
    report_path = root / "data" / "processed" / "day1_data_quality_summary.md"

    datasets, profiles = load_and_inspect_csvs(raw_dir, verbose=verbose)
    fund_master_info = explore_fund_master(datasets, verbose=verbose)
    amfi_validation = validate_amfi_codes(datasets, verbose=verbose)
    saved_report = write_data_quality_report(report_path, profiles, fund_master_info, amfi_validation)

    if verbose:
        print("\n" + "=" * 88)
        print(f"STEP 4: DATA QUALITY SUMMARY SAVED -> {saved_report.relative_to(root)}")
        print("=" * 88)

    return {
        "datasets": datasets,
        "profiles": profiles,
        "fund_master_info": fund_master_info,
        "amfi_validation": amfi_validation,
        "report_path": saved_report,
    }


def main() -> int:
    """CLI entry point for Day 1 data ingestion."""
    try:
        run_ingestion_pipeline(verbose=True)
        return 0
    except Exception as exc:
        print(f"[ERROR] Data ingestion pipeline failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
