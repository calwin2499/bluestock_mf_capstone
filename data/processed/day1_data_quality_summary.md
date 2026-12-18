# Day 1 — Data Quality & AMFI Validation Summary

## 1. Dataset Overview

- **Total Raw CSV Files Inspected**: 10
- **Combined Row Count**: 87,533
- **Total Missing Values Across All Files**: 12
- **Total Duplicate Rows Across All Files**: 0
- **Files With Flagged Anomalies**: 1 of 10

| # | File Name | Rows | Columns | Missing Values | Duplicate Rows | Status |
|---|-----------|-----:|--------:|---------------:|---------------:|--------|
| 1 | `1788499983024-b042c300-01_fund_master.csv` | 40 | 15 | 0 | 0 | Clean |
| 2 | `1788499983331-4389156d-02_nav_history.csv` | 46,000 | 3 | 0 | 0 | Clean |
| 3 | `1788499984134-b0cbf625-03_aum_by_fund_house.csv` | 90 | 5 | 0 | 0 | Clean |
| 4 | `1788499984405-d702a6c6-04_monthly_sip_inflows.csv` | 48 | 6 | 12 | 0 | Flagged |
| 5 | `1788499984721-4b860901-05_category_inflows.csv` | 144 | 3 | 0 | 0 | Clean |
| 6 | `1788499985036-da4a0c4a-06_industry_folio_count.csv` | 21 | 6 | 0 | 0 | Clean |
| 7 | `1788499985420-bb134abf-07_scheme_performance.csv` | 40 | 19 | 0 | 0 | Clean |
| 8 | `1788499980509-304c1255-08_investor_transactions.csv` | 32,778 | 13 | 0 | 0 | Clean |
| 9 | `1788499982117-e3d6ab98-09_portfolio_holdings.csv` | 322 | 8 | 0 | 0 | Clean |
| 10 | `1788499982615-f9647ab2-10_benchmark_indices.csv` | 8,050 | 3 | 0 | 0 | Clean |

## 2. Missing Values & Anomalies Found

### `1788499984405-d702a6c6-04_monthly_sip_inflows.csv`
- Missing values in `yoy_growth_pct`: 12 (25.00%)

## 3. Fund Master Exploration

- **Source File**: `1788499983024-b042c300-01_fund_master.csv`
- **Total Schemes**: 40 (40 unique AMFI scheme codes, 0 duplicates)
- **Fund Houses / AMCs (10)**: Aditya Birla Sun Life MF, Axis Mutual Fund, DSP Mutual Fund, HDFC Mutual Fund, ICICI Prudential MF, Kotak Mahindra MF, Mirae Asset MF, Nippon India MF, SBI Mutual Fund, UTI Mutual Fund
- **Categories (2)**: Debt, Equity
- **Sub-Categories (12)**: ELSS, Flexi Cap, Gilt, Index, Index/ETF, Large & Mid Cap, Large Cap, Liquid, Mid Cap, Short Duration, Small Cap, Value
- **Risk Grades (`risk_category`) (5)**: High, Low, Moderate, Moderately High, Very High
- **AMFI Code Structure**: `int64`, digit length(s) `[6]`, range `100016`–`149324`, sample codes: `[119551, 119552, 119598, 119599, 119120, 100016, 125497, 100033, 125498, 100025]`

## 4. AMFI Scheme Code Cross-Validation

- **Fund Master (`1788499983024-b042c300-01_fund_master.csv`) Unique Codes**: 40 (`dtype`: `int64`)
- **NAV History (`1788499983331-4389156d-02_nav_history.csv`) Unique Codes**: 40 (`dtype`: `int64`)
- **Matched Codes**: 40
- **Every Fund Master Scheme Exists in NAV History?**: **Yes**
- **Missing from NAV History**: 0 (None)
- **Orphan Codes in NAV History**: 0 (None)

### Auxiliary Scheme-Level Tables Check

- `1788499985420-bb134abf-07_scheme_performance.csv`: 40 unique codes | Orphans not in Fund Master: 0 (None)
- `1788499980509-304c1255-08_investor_transactions.csv`: 40 unique codes | Orphans not in Fund Master: 0 (None)
- `1788499982117-e3d6ab98-09_portfolio_holdings.csv`: 34 unique codes | Orphans not in Fund Master: 0 (None)
