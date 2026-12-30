"""
Day 6: Prepare Power BI Star-Schema Data & Custom Theme
=======================================================
Builds a clean, relationship-ready star schema in `powerbi/data/` so Power BI
has zero many-to-many join issues:

Dimensions (1-side, unique primary keys):
  - dim_fund.csv  (PK: scheme_code) — Master scheme metadata + Day 4 & Day 5 static KPIs
  - dim_date.csv  (PK: date)        — Complete calendar table spanning nav_history.csv

Fact Tables (*-side, consistent scheme_code & date foreign keys):
  - fact_nav.csv
  - fact_transactions.csv
  - fact_aum.csv
  - fact_sip_industry.csv
  - fact_category_flows.csv
  - fact_holdings.csv
  - fact_cohort_retention.csv
  - fact_recommendations.csv

Theme:
  - powerbi/bluestock_theme.json
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
POWERBI_DIR = ROOT_DIR / "powerbi"
POWERBI_DATA_DIR = POWERBI_DIR / "data"
THEME_PATH = POWERBI_DIR / "bluestock_theme.json"


def _month_str_to_month_end_iso(series: pd.Series) -> pd.Series:
    """Convert YYYY-MM strings to month-end ISO dates (YYYY-MM-DD)."""
    dt = pd.to_datetime(series.astype(str).str.strip(), format="%Y-%m")
    month_end = dt + pd.offsets.MonthEnd(0)
    return month_end.dt.strftime("%Y-%m-%d")


def _standardize_date_iso(series: pd.Series) -> pd.Series:
    """Parse date-like strings and format consistently as YYYY-MM-DD."""
    return pd.to_datetime(series).dt.strftime("%Y-%m-%d")


def build_dim_fund(processed_dir: Path) -> pd.DataFrame:
    """Build 1-row-per-scheme master dimension merging Day 1, Day 4, and Day 5 static KPIs."""
    fund_master = pd.read_csv(processed_dir / "fund_master.csv")
    scheme_perf = pd.read_csv(processed_dir / "scheme_performance.csv")
    scorecard = pd.read_csv(processed_dir / "fund_scorecard.csv")
    alpha_beta = pd.read_csv(processed_dir / "alpha_beta.csv")
    var_cvar = pd.read_csv(processed_dir / "risk_metrics_var_cvar.csv")
    hhi = pd.read_csv(processed_dir / "portfolio_hhi_concentration.csv")

    # Select non-overlapping static columns from each source
    dim = fund_master.copy()
    dim["launch_date"] = _standardize_date_iso(dim["launch_date"])

    perf_cols = ["amfi_code", "risk_grade", "morningstar_rating", "aum_cr"]
    dim = dim.merge(
        scheme_perf[perf_cols].drop_duplicates(subset=["amfi_code"]),
        on="amfi_code",
        how="left",
        validate="one_to_one",
    )

    scorecard_cols = [
        "amfi_code",
        "scorecard_rank",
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
        "max_drawdown",
        "tracking_error",
        "tracking_error_pct",
    ]
    dim = dim.merge(
        scorecard[scorecard_cols].drop_duplicates(subset=["amfi_code"]),
        on="amfi_code",
        how="left",
        validate="one_to_one",
    )

    ab_cols = [
        "amfi_code",
        "benchmark_index",
        "aligned_obs",
        "beta",
        "alpha",
        "alpha_pct",
        "r_squared",
        "p_value",
        "std_err",
    ]
    dim = dim.merge(
        alpha_beta[ab_cols].drop_duplicates(subset=["amfi_code"]),
        on="amfi_code",
        how="left",
        validate="one_to_one",
    )

    var_cols = [
        "amfi_code",
        "return_obs",
        "mean_daily_return",
        "std_daily_return",
        "hist_var_95",
        "hist_var_99",
        "param_var_95",
        "param_var_99",
        "hist_cvar_95",
        "hist_cvar_99",
        "volatility_1y_ann",
        "volatility_full_ann",
        "tail_risk_ratio",
        "hist_var_95_pct",
        "hist_var_99_pct",
        "param_var_95_pct",
        "param_var_99_pct",
        "hist_cvar_95_pct",
        "hist_cvar_99_pct",
        "volatility_1y_ann_pct",
        "volatility_full_ann_pct",
    ]
    dim = dim.merge(
        var_cvar[var_cols].drop_duplicates(subset=["amfi_code"]),
        on="amfi_code",
        how="left",
        validate="one_to_one",
    )

    hhi_cols = [
        "amfi_code",
        "portfolio_date",
        "unique_holding_count",
        "unique_sector_count",
        "total_weight_pct",
        "hhi",
        "effective_holdings_n",
        "top_5_weight_pct",
        "top_10_weight_pct",
        "max_holding_weight_pct",
        "top_holding_symbol",
        "top_sector",
        "top_sector_weight_pct",
        "concentration_tier",
    ]
    hhi_clean = hhi[hhi_cols].drop_duplicates(subset=["amfi_code"]).copy()
    hhi_clean["portfolio_date"] = _standardize_date_iso(hhi_clean["portfolio_date"])
    dim = dim.merge(
        hhi_clean,
        on="amfi_code",
        how="left",
        validate="one_to_one",
    )

    # Standardize primary key name to scheme_code
    dim = dim.rename(columns={"amfi_code": "scheme_code"})
    dim["scheme_code"] = dim["scheme_code"].astype("int64")
    dim = dim.sort_values("scheme_code").reset_index(drop=True)

    # Guard against accidental duplicate suffix columns
    suffix_cols = [c for c in dim.columns if c.endswith(("_x", "_y"))]
    if suffix_cols:
        raise ValueError(f"Unexpected merge suffix columns in dim_fund: {suffix_cols}")

    return dim


def build_dim_date(nav_df: pd.DataFrame) -> pd.DataFrame:
    """Build complete daily calendar table spanning min to max date in nav_history.csv."""
    nav_dates = pd.to_datetime(nav_df["date"])
    min_date = nav_dates.min()
    max_date = nav_dates.max()

    cal = pd.date_range(start=min_date, end=max_date, freq="D")
    dim_date = pd.DataFrame(
        {
            "date": cal.strftime("%Y-%m-%d"),
            "year": cal.year.astype("int64"),
            "quarter": "Q" + cal.quarter.astype(str),
            "month_num": cal.month.astype("int64"),
            "month_name": cal.strftime("%B"),
            "year_month": cal.strftime("%Y-%m"),
        }
    )
    return dim_date


def build_fact_tables(processed_dir: Path) -> dict[str, pd.DataFrame]:
    """Standardize and return all fact tables with consistent scheme_code and date keys."""
    facts: dict[str, pd.DataFrame] = {}

    # 1. fact_nav.csv
    nav = pd.read_csv(processed_dir / "nav_history.csv")
    nav = nav.rename(columns={"amfi_code": "scheme_code"})
    nav["scheme_code"] = nav["scheme_code"].astype("int64")
    nav["date"] = _standardize_date_iso(nav["date"])
    facts["fact_nav.csv"] = nav[["scheme_code", "date", "nav"]]

    # 2. fact_transactions.csv
    tx = pd.read_csv(processed_dir / "investor_transactions.csv")
    tx = tx.rename(columns={"amfi_code": "scheme_code", "transaction_date": "date"})
    tx["scheme_code"] = tx["scheme_code"].astype("int64")
    tx["date"] = _standardize_date_iso(tx["date"])
    facts["fact_transactions.csv"] = tx

    # 3. fact_aum.csv
    aum = pd.read_csv(processed_dir / "aum_by_fund_house.csv")
    aum["date"] = _standardize_date_iso(aum["date"])
    facts["fact_aum.csv"] = aum

    # 4. fact_sip_industry.csv
    sip = pd.read_csv(processed_dir / "monthly_sip_inflows.csv")
    sip = sip.rename(columns={"month": "year_month"})
    sip.insert(0, "date", _month_str_to_month_end_iso(sip["year_month"]))
    facts["fact_sip_industry.csv"] = sip

    # 5. fact_category_flows.csv
    cat_flows = pd.read_csv(processed_dir / "category_inflows.csv")
    cat_flows = cat_flows.rename(columns={"month": "year_month"})
    cat_flows.insert(0, "date", _month_str_to_month_end_iso(cat_flows["year_month"]))
    facts["fact_category_flows.csv"] = cat_flows

    # 6. fact_holdings.csv
    holdings = pd.read_csv(processed_dir / "portfolio_holdings.csv")
    holdings = holdings.rename(
        columns={"amfi_code": "scheme_code", "portfolio_date": "date"}
    )
    holdings["scheme_code"] = holdings["scheme_code"].astype("int64")
    holdings["date"] = _standardize_date_iso(holdings["date"])
    facts["fact_holdings.csv"] = holdings

    # 7. fact_cohort_retention.csv
    cohort = pd.read_csv(processed_dir / "investor_cohort_retention.csv")
    facts["fact_cohort_retention.csv"] = cohort

    # 8. fact_recommendations.csv
    recs = pd.read_csv(processed_dir / "fund_recommendations.csv")
    recs = recs.rename(columns={"amfi_code": "scheme_code"})
    recs["scheme_code"] = recs["scheme_code"].astype("int64")
    facts["fact_recommendations.csv"] = recs

    return facts


def build_bluestock_theme() -> dict:
    """Return a valid Power BI custom theme JSON dictionary using the Bluestock palette."""
    return {
        "name": "Bluestock Mutual Fund Analytics",
        "dataColors": [
            "#0B1F3A",  # Deep Navy
            "#0D9488",  # Teal
            "#475569",  # Slate
            "#D97706",  # Amber
            "#DC2626",  # Coral
            "#1E40AF",  # Royal Blue accent
            "#14B8A6",  # Light Teal accent
            "#64748B",  # Cool Slate accent
        ],
        "background": "#FFFFFF",
        "foreground": "#0B1F3A",
        "tableAccent": "#0D9488",
        "good": "#0D9488",
        "neutral": "#D97706",
        "bad": "#DC2626",
        "maximum": "#0D9488",
        "center": "#D97706",
        "minimum": "#DC2626",
        "null": "#CBD5E1",
        "textClasses": {
            "callout": {
                "fontSize": 26,
                "fontFace": "Segoe UI Semibold",
                "color": "#0B1F3A",
            },
            "title": {
                "fontSize": 13,
                "fontFace": "Segoe UI Semibold",
                "color": "#0B1F3A",
            },
            "header": {
                "fontSize": 11,
                "fontFace": "Segoe UI Semibold",
                "color": "#0B1F3A",
            },
            "label": {
                "fontSize": 10,
                "fontFace": "Segoe UI",
                "color": "#475569",
            },
        },
        "visualStyles": {
            "*": {
                "*": {
                    "background": [
                        {
                            "show": True,
                            "color": {"solid": {"color": "#FFFFFF"}},
                            "transparency": 0,
                        }
                    ],
                    "border": [
                        {
                            "show": True,
                            "color": {"solid": {"color": "#E2E8F0"}},
                            "radius": 6,
                        }
                    ],
                    "dropShadow": [
                        {
                            "show": False,
                        }
                    ],
                    "title": [
                        {
                            "show": True,
                            "fontColor": {"solid": {"color": "#0B1F3A"}},
                            "fontFamily": "Segoe UI Semibold",
                            "fontSize": 12,
                        }
                    ],
                    "visualHeader": [
                        {
                            "background": {"solid": {"color": "#FFFFFF"}},
                            "border": {"solid": {"color": "#E2E8F0"}},
                            "foreground": {"solid": {"color": "#475569"}},
                        }
                    ],
                }
            },
            "page": {
                "*": {
                    "background": [
                        {
                            "color": {"solid": {"color": "#F8FAFC"}},
                            "transparency": 0,
                        }
                    ],
                    "outspace": [
                        {
                            "color": {"solid": {"color": "#F1F5F9"}},
                        }
                    ],
                }
            },
            "card": {
                "*": {
                    "labels": [
                        {
                            "color": {"solid": {"color": "#0B1F3A"}},
                            "fontFamily": "Segoe UI Semibold",
                            "fontSize": 24,
                        }
                    ],
                    "categoryLabels": [
                        {
                            "show": True,
                            "color": {"solid": {"color": "#475569"}},
                            "fontFamily": "Segoe UI",
                            "fontSize": 10,
                        }
                    ],
                }
            },
            "slicer": {
                "*": {
                    "header": [
                        {
                            "fontColor": {"solid": {"color": "#0B1F3A"}},
                            "fontFamily": "Segoe UI Semibold",
                            "textSize": 10,
                        }
                    ],
                    "items": [
                        {
                            "fontColor": {"solid": {"color": "#475569"}},
                            "fontFamily": "Segoe UI",
                            "textSize": 10,
                        }
                    ],
                }
            },
            "tableEx": {
                "*": {
                    "columnHeaders": [
                        {
                            "fontColor": {"solid": {"color": "#FFFFFF"}},
                            "backColor": {"solid": {"color": "#0B1F3A"}},
                            "fontFamily": "Segoe UI Semibold",
                            "fontSize": 10,
                        }
                    ],
                    "values": [
                        {
                            "fontColorPrimary": {"solid": {"color": "#0B1F3A"}},
                            "backColorPrimary": {"solid": {"color": "#FFFFFF"}},
                            "fontColorSecondary": {"solid": {"color": "#0B1F3A"}},
                            "backColorSecondary": {"solid": {"color": "#F8FAFC"}},
                            "fontFamily": "Segoe UI",
                            "fontSize": 10,
                        }
                    ],
                    "grid": [
                        {
                            "gridHorizontal": True,
                            "gridHorizontalColor": {"solid": {"color": "#E2E8F0"}},
                            "gridVertical": False,
                            "outlineColor": {"solid": {"color": "#0D9488"}},
                        }
                    ],
                }
            },
            "pivotTable": {
                "*": {
                    "columnHeaders": [
                        {
                            "fontColor": {"solid": {"color": "#FFFFFF"}},
                            "backColor": {"solid": {"color": "#0B1F3A"}},
                            "fontFamily": "Segoe UI Semibold",
                            "fontSize": 10,
                        }
                    ],
                    "rowHeaders": [
                        {
                            "fontColor": {"solid": {"color": "#0B1F3A"}},
                            "backColor": {"solid": {"color": "#F8FAFC"}},
                            "fontFamily": "Segoe UI Semibold",
                            "fontSize": 10,
                        }
                    ],
                    "values": [
                        {
                            "fontColorPrimary": {"solid": {"color": "#0B1F3A"}},
                            "backColorPrimary": {"solid": {"color": "#FFFFFF"}},
                            "fontColorSecondary": {"solid": {"color": "#0B1F3A"}},
                            "backColorSecondary": {"solid": {"color": "#F8FAFC"}},
                            "fontFamily": "Segoe UI",
                            "fontSize": 10,
                        }
                    ],
                }
            },
        },
    }


def verify_star_schema(
    dim_fund: pd.DataFrame,
    dim_date: pd.DataFrame,
    facts: dict[str, pd.DataFrame],
) -> None:
    """Validate PK uniqueness and FK referential integrity across all tables."""
    dup_fund = int(dim_fund["scheme_code"].duplicated().sum())
    null_fund = int(dim_fund["scheme_code"].isna().sum())
    dup_date = int(dim_date["date"].duplicated().sum())
    null_date = int(dim_date["date"].isna().sum())

    assert dup_fund == 0 and null_fund == 0, (
        f"dim_fund PK invalid: duplicates={dup_fund}, nulls={null_fund}"
    )
    assert dup_date == 0 and null_date == 0, (
        f"dim_date PK invalid: duplicates={dup_date}, nulls={null_date}"
    )

    valid_schemes = set(dim_fund["scheme_code"])
    valid_dates = set(dim_date["date"])

    print("=" * 72)
    print("POWER BI STAR-SCHEMA VERIFICATION SUMMARY")
    print("=" * 72)
    print(
        f"{'Table':<30} {'Rows':>8} {'Cols':>6}  {'Key / Integrity Status'}"
    )
    print("-" * 72)
    print(
        f"{'dim_fund.csv':<30} {len(dim_fund):>8,} {dim_fund.shape[1]:>6}  "
        f"PK=scheme_code | dupes={dup_fund} | nulls={null_fund}"
    )
    print(
        f"{'dim_date.csv':<30} {len(dim_date):>8,} {dim_date.shape[1]:>6}  "
        f"PK=date ({dim_date['date'].min()} to {dim_date['date'].max()}) | "
        f"dupes={dup_date} | nulls={null_date}"
    )

    for fname, df in facts.items():
        checks: list[str] = []
        if "scheme_code" in df.columns:
            orphan_schemes = len(set(df["scheme_code"].dropna()) - valid_schemes)
            assert orphan_schemes == 0, f"{fname} has {orphan_schemes} orphan scheme_code(s)"
            checks.append(f"scheme_code orphans={orphan_schemes}")
        if "date" in df.columns:
            orphan_dates = len(set(df["date"].dropna()) - valid_dates)
            assert orphan_dates == 0, f"{fname} has {orphan_dates} orphan date(s)"
            checks.append(f"date orphans={orphan_dates}")
        status = " | ".join(checks) if checks else "standalone analytical fact"
        print(f"{fname:<30} {len(df):>8,} {df.shape[1]:>6}  {status}")

    print("-" * 72)
    print(f"Theme JSON: {THEME_PATH.relative_to(ROOT_DIR)} (valid JSON verified)")
    print("=" * 72)


def main() -> None:
    POWERBI_DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Build and save dimensions
    dim_fund = build_dim_fund(PROCESSED_DIR)
    dim_fund.to_csv(POWERBI_DATA_DIR / "dim_fund.csv", index=False)

    facts = build_fact_tables(PROCESSED_DIR)
    dim_date = build_dim_date(facts["fact_nav.csv"])
    dim_date.to_csv(POWERBI_DATA_DIR / "dim_date.csv", index=False)

    # 2. Save all standardized fact tables
    for fname, df in facts.items():
        df.to_csv(POWERBI_DATA_DIR / fname, index=False)

    # 3. Generate Power BI custom theme JSON
    theme = build_bluestock_theme()
    THEME_PATH.write_text(json.dumps(theme, indent=2) + "\n", encoding="utf-8")
    # Re-parse to guarantee valid JSON
    json.loads(THEME_PATH.read_text(encoding="utf-8"))

    # 4. Run integrity checks and print summary
    verify_star_schema(dim_fund, dim_date, facts)


if __name__ == "__main__":
    main()
