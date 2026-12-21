# Bluestock Mutual Fund Capstone — Data Dictionary

This document provides the complete schema, data types, measurement units, business definitions, constraints, and source file lineage for all **11 SQLite Star-Schema tables** (`data/db/bluestock_mf.db`), **10 processed CSV datasets** (`data/processed/`), **10 raw CSV datasets** (`data/raw/`), and the **live MFAPI NAV feed** (`data/raw/live_nav/`).

---

## Table & Dataset Lineage Summary

| # | SQLite Table (`bluestock_mf.db`) | Schema Role | Processed CSV (`data/processed/`) | Raw Source File (`data/raw/`) | Cleaned Rows |
|---:|---|---|---|---|---:|
| 1 | `dim_fund` | Dimension | `fund_master.csv` | `1788499983024-b042c300-01_fund_master.csv` | 40 |
| 2 | `dim_date` | Dimension | *(Generated in ETL)* | *(Derived covering `2022-01-03` – `2026-05-29`)* | 1,608 |
| 3 | `fact_nav` | Fact | `nav_history.csv` | `1788499983331-4389156d-02_nav_history.csv` | 64,320 |
| 4 | `fact_transactions` | Fact | `investor_transactions.csv` | `1788499980509-304c1255-08_investor_transactions.csv` | 32,778 |
| 5 | `fact_performance` | Fact | `scheme_performance.csv` | `1788499985420-bb134abf-07_scheme_performance.csv` | 40 |
| 6 | `fact_aum` | Fact | `aum_by_fund_house.csv` | `1788499984134-b0cbf625-03_aum_by_fund_house.csv` | 90 |
| 7 | `fact_portfolio_holdings` | Fact | `portfolio_holdings.csv` | `1788499982117-e3d6ab98-09_portfolio_holdings.csv` | 322 |
| 8 | `fact_benchmark_indices` | Fact | `benchmark_indices.csv` | `1788499982615-f9647ab2-10_benchmark_indices.csv` | 8,050 |
| 9 | `fact_monthly_sip_inflows` | Fact | `monthly_sip_inflows.csv` | `1788499984405-d702a6c6-04_monthly_sip_inflows.csv` | 48 |
| 10 | `fact_category_inflows` | Fact | `category_inflows.csv` | `1788499984721-4b860901-05_category_inflows.csv` | 144 |
| 11 | `fact_industry_folio_count` | Fact | `industry_folio_count.csv` | `1788499985036-da4a0c4a-06_industry_folio_count.csv` | 21 |
| Aux | *(External API CSV)* | Live Feed | *(N/A — Raw API Feed)* | `data/raw/live_nav/all_live_nav.csv` (+ 6 scheme CSVs) | 20,618 |

> **Unit Naming Convention**: All monetary/volume columns explicitly distinguish **Crore (`_cr` = $10^7$)**, **Lakh (`_lakh` = $10^5$)**, **Lakh Crore (`_lakh_cr` = $10^{12}$)**, and **Indian Rupees (`_inr`)** so scheme-level AUM (`aum_cr`) and industry/AMC AUM (`aum_lakh_cr`) are never conflated.

---

## 1. `dim_fund` (`data/processed/fund_master.csv`)

- **Grain**: One row per unique mutual fund scheme plan (`amfi_code`).
- **Source File Reference**: Raw `data/raw/1788499983024-b042c300-01_fund_master.csv` → Processed `data/processed/fund_master.csv` → SQLite `dim_fund`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `amfi_code` | `INTEGER` / `int64` | ID Code | Unique 6-digit AMFI scheme identifier assigned to each mutual fund plan. | `PRIMARY KEY`, `NOT NULL`, 6-digit integer (`100016`–`149324`). | `01_fund_master.csv` |
| `fund_house` | `TEXT` / `str` | — | Asset Management Company (AMC) managing the scheme. | `NOT NULL`; 10 AMCs (`SBI Mutual Fund`, `HDFC Mutual Fund`, `ICICI Prudential MF`, `Axis Mutual Fund`, `Kotak Mahindra MF`, `Nippon India MF`, `Aditya Birla Sun Life MF`, `UTI Mutual Fund`, `Mirae Asset MF`, `DSP Mutual Fund`). | `01_fund_master.csv` |
| `scheme_name` | `TEXT` / `str` | — | Full official mutual fund scheme name including plan and growth option. | `NOT NULL`, non-empty trimmed text. | `01_fund_master.csv` |
| `category` | `TEXT` / `str` | — | Broad asset class classification under SEBI categorization. | `NOT NULL`; `{'Equity', 'Debt'}`. | `01_fund_master.csv` |
| `sub_category` | `TEXT` / `str` | — | Granular SEBI mutual fund sub-category. | `NOT NULL`; `{'ELSS', 'Flexi Cap', 'Gilt', 'Index', 'Index/ETF', 'Large & Mid Cap', 'Large Cap', 'Liquid', 'Mid Cap', 'Short Duration', 'Small Cap', 'Value'}`. | `01_fund_master.csv` |
| `plan` | `TEXT` / `str` | — | Distribution plan type (direct with AMC vs distributor-mediated). | `NOT NULL`; `{'Direct', 'Regular'}`. | `01_fund_master.csv` |
| `launch_date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Inception / launch date of the scheme plan. | `NOT NULL`, ISO-8601 `YYYY-MM-DD` (`1996-09-11` to `2015-12-28`). | `01_fund_master.csv` |
| `benchmark` | `TEXT` / `str` | — | Official market index used to benchmark scheme performance. | `NOT NULL` (e.g., `NIFTY 100 TRI`, `BSE 250 SmallCap TRI`, `NIFTY Midcap 150 TRI`). | `01_fund_master.csv` |
| `expense_ratio_pct` | `REAL` / `float64` | `%` (Annual TER) | Annual Total Expense Ratio charged by the scheme as a percentage of daily net assets. | `NOT NULL`, `CHECK (0.1 <= expense_ratio_pct <= 2.5)` (observed `0.55`–`1.64`). | `01_fund_master.csv` |
| `exit_load_pct` | `REAL` / `float64` | `%` | Early redemption fee charged if units are exited within the lock-in/holding window. | `NOT NULL`, `CHECK (exit_load_pct >= 0.0)` (observed `0.0`–`1.0`). | `01_fund_master.csv` |
| `min_sip_amount` | `INTEGER` / `int64` | `₹` (INR) | Minimum allowed installment amount for a Systematic Investment Plan (SIP). | `NOT NULL`, `CHECK (min_sip_amount >= 0)` (observed `100`–`1000`). | `01_fund_master.csv` |
| `min_lumpsum_amount` | `INTEGER` / `int64` | `₹` (INR) | Minimum allowed one-time lumpsum purchase amount. | `NOT NULL`, `CHECK (min_lumpsum_amount >= 0)` (observed `500`–`5000`). | `01_fund_master.csv` |
| `fund_manager` | `TEXT` / `str` | — | Name of the primary portfolio manager responsible for the scheme. | `NOT NULL`, trimmed string. | `01_fund_master.csv` |
| `risk_category` | `TEXT` / `str` | — | SEBI Riskometer classification indicating principal risk level. | `NOT NULL`; `{'Low', 'Moderate', 'Moderately High', 'High', 'Very High'}`. | `01_fund_master.csv` |
| `sebi_category_code` | `TEXT` / `str` | Code | Standardized SEBI category code for regulatory grouping. | `NOT NULL`; `{'DC01', 'DC02', 'EC01', 'EC02', 'EC03', 'EC04', 'EC05', 'EC06', 'EI01'}`. | `01_fund_master.csv` |

---

## 2. `dim_date` *(ETL-Generated Calendar Dimension)*

- **Grain**: One row per continuous calendar date covering all daily/snapshot fact tables (`2022-01-03` to `2026-05-29`, 1,608 rows).
- **Source File Reference**: Generated dynamically by `build_dim_date()` in `scripts/etl_pipeline.py` → SQLite `dim_date`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Calendar date key joining daily NAVs, investor transactions, AUM snapshots, holdings, and benchmarks. | `PRIMARY KEY`, `NOT NULL`, ISO-8601 `YYYY-MM-DD` (`2022-01-03`–`2026-05-29`). | Generated (`etl_pipeline.py`) |
| `year` | `INTEGER` / `int64` | Year | Four-digit calendar year. | `NOT NULL` (`2022`–`2026`). | Generated (`etl_pipeline.py`) |
| `quarter` | `INTEGER` / `int64` | Quarter (`1–4`) | Calendar quarter number (`1` = Jan–Mar, `2` = Apr–Jun, `3` = Jul–Sep, `4` = Oct–Dec). | `NOT NULL`, `CHECK (quarter BETWEEN 1 AND 4)`. | Generated (`etl_pipeline.py`) |
| `month` | `INTEGER` / `int64` | Month (`1–12`) | Calendar month number (`1` = January … `12` = December). | `NOT NULL`, `CHECK (month BETWEEN 1 AND 12)`. | Generated (`etl_pipeline.py`) |
| `month_name` | `TEXT` / `str` | — | Full English calendar month name. | `NOT NULL`; `{'January' .. 'December'}`. | Generated (`etl_pipeline.py`) |
| `day_of_week` | `TEXT` / `str` | — | Full English weekday name. | `NOT NULL`; `{'Monday' .. 'Sunday'}`. | Generated (`etl_pipeline.py`) |
| `is_weekend` | `INTEGER` / `int64` | Boolean Flag (`0`/`1`) | Indicator equal to `1` on Saturday/Sunday and `0` on Monday–Friday. | `NOT NULL`, `CHECK (is_weekend IN (0, 1))`. | Generated (`etl_pipeline.py`) |

---

## 3. `fact_nav` (`data/processed/nav_history.csv`)

- **Grain**: One row per `(amfi_code, date)` across continuous calendar days (weekends and market holidays forward-filled from prior trading close).
- **Source File Reference**: Raw `data/raw/1788499983331-4389156d-02_nav_history.csv` (46,000 trading rows) → Processed `data/processed/nav_history.csv` (64,320 daily rows) → SQLite `fact_nav`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `amfi_code` | `INTEGER` / `int64` | ID Code | Foreign key linking the daily NAV observation to `dim_fund`. | `PRIMARY KEY (amfi_code, date)`, `FOREIGN KEY -> dim_fund(amfi_code)`, `NOT NULL`. | `02_nav_history.csv` |
| `date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Calendar date of the NAV observation (continuous daily series via `ffill()`). | `PRIMARY KEY (amfi_code, date)`, `FOREIGN KEY -> dim_date(date)`, `NOT NULL`. | `02_nav_history.csv` |
| `nav` | `REAL` / `float64` | `₹` per Unit | Net Asset Value per mutual fund unit at end of day. | `NOT NULL`, `CHECK (nav > 0.0)` (observed `26.1366`–`4268.5497`). | `02_nav_history.csv` |

---

## 4. `fact_transactions` (`data/processed/investor_transactions.csv`)

- **Grain**: One row per individual investor purchase or redemption transaction.
- **Source File Reference**: Raw `data/raw/1788499980509-304c1255-08_investor_transactions.csv` → Processed `data/processed/investor_transactions.csv` → SQLite `fact_transactions`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `transaction_id` | `INTEGER` *(SQLite only)* | Surrogate ID | Auto-incremented primary key generated by SQLite upon table load. | `PRIMARY KEY AUTOINCREMENT` (`1`–`32778`). *(SQLite table column)* | Generated in `fact_transactions` |
| `investor_id` | `TEXT` / `str` | ID Code | Unique anonymized identifier for each retail investor (`INV000001`–`INV005000`). | `NOT NULL`, 5,000 distinct investors. | `08_investor_transactions.csv` |
| `transaction_date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Date on which the investor transaction was executed. | `NOT NULL`, `FOREIGN KEY -> dim_date(date)` (`2024-01-01`–`2025-05-30`). | `08_investor_transactions.csv` |
| `amfi_code` | `INTEGER` / `int64` | ID Code | AMFI code of the transacted mutual fund scheme. | `NOT NULL`, `FOREIGN KEY -> dim_fund(amfi_code)`. | `08_investor_transactions.csv` |
| `transaction_type` | `TEXT` / `str` | — | Standardized transaction flow type. | `NOT NULL`, `CHECK (transaction_type IN ('SIP', 'Lumpsum', 'Redemption'))`. | `08_investor_transactions.csv` |
| `amount_inr` | `REAL` / `int64` | `₹` (INR) | Gross rupee value of the transaction. | `NOT NULL`, `CHECK (amount_inr > 0.0)` (observed `₹400`–`₹597,498`). | `08_investor_transactions.csv` |
| `state` | `TEXT` / `str` | — | Indian state of residence of the investor. | `NOT NULL`; 12 states (`Delhi`, `Gujarat`, `Haryana`, `Karnataka`, `Madhya Pradesh`, `Maharashtra`, `Punjab`, `Rajasthan`, `Tamil Nadu`, `Telangana`, `Uttar Pradesh`, `West Bengal`). | `08_investor_transactions.csv` |
| `city` | `TEXT` / `str` | — | City of residence of the investor. | `NOT NULL`, trimmed city name. | `08_investor_transactions.csv` |
| `city_tier` | `TEXT` / `str` | — | SEBI geographic classification (`T30` = Top 30 cities, `B30` = Beyond Top 30 cities). | `NOT NULL`; `{'T30', 'B30'}`. | `08_investor_transactions.csv` |
| `age_group` | `TEXT` / `str` | Years Bracket | Investor age bracket at transaction time. | `NOT NULL`; `{'18-25', '26-35', '36-45', '46-55', '56+'}`. | `08_investor_transactions.csv` |
| `gender` | `TEXT` / `str` | — | Self-reported investor gender. | `NOT NULL`; `{'Female', 'Male'}`. | `08_investor_transactions.csv` |
| `annual_income_lakh` | `REAL` / `float64` | `₹ Lakh` ($10^5$ INR) | Investor's annual gross income in ₹ Lakhs. | `NOT NULL`, `CHECK (annual_income_lakh >= 0.0)`. | `08_investor_transactions.csv` |
| `payment_mode` | `TEXT` / `str` | — | Payment/settlement rail used for the transaction. | `NOT NULL`; `{'Cheque', 'Mandate', 'Net Banking', 'UPI'}`. | `08_investor_transactions.csv` |
| `kyc_status` | `TEXT` / `str` | — | Know-Your-Customer regulatory verification status at transaction execution. | `NOT NULL`, `CHECK (kyc_status IN ('Verified', 'Pending', 'Rejected'))` (observed `Verified`, `Pending`). | `08_investor_transactions.csv` |

---

## 5. `fact_performance` (`data/processed/scheme_performance.csv`)

- **Grain**: One row per mutual fund scheme (`amfi_code`) capturing trailing returns, risk ratios, AUM, and ETL validation flags.
- **Source File Reference**: Raw `data/raw/1788499985420-bb134abf-07_scheme_performance.csv` → Processed `data/processed/scheme_performance.csv` → SQLite `fact_performance`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `amfi_code` | `INTEGER` / `int64` | ID Code | Unique AMFI scheme code linking to `dim_fund`. | `PRIMARY KEY`, `FOREIGN KEY -> dim_fund(amfi_code)`, `NOT NULL`. | `07_scheme_performance.csv` |
| `scheme_name` | `TEXT` / `str` | — | Full scheme name. | `NOT NULL`. | `07_scheme_performance.csv` |
| `fund_house` | `TEXT` / `str` | — | Managing AMC name. | `NOT NULL`. | `07_scheme_performance.csv` |
| `category` | `TEXT` / `str` | — | Granular scheme category label reported in performance snapshot. | `NOT NULL` (matches sub-category level, e.g., `Large Cap`, `Mid Cap`, `Gilt`). | `07_scheme_performance.csv` |
| `plan` | `TEXT` / `str` | — | Plan type (`Direct` or `Regular`). | `NOT NULL`; `{'Direct', 'Regular'}`. | `07_scheme_performance.csv` |
| `return_1yr_pct` | `REAL` / `float64` | `%` (CAGR) | Trailing 1-year annualized return. | `NOT NULL` (observed `4.26`–`24.93`). | `07_scheme_performance.csv` |
| `return_3yr_pct` | `REAL` / `float64` | `%` (CAGR) | Trailing 3-year annualized return. | `NOT NULL` (observed `5.14`–`23.39`). | `07_scheme_performance.csv` |
| `return_5yr_pct` | `REAL` / `float64` | `%` (CAGR) | Trailing 5-year annualized return. | `NOT NULL` (observed `5.43`–`23.80`). | `07_scheme_performance.csv` |
| `benchmark_3yr_pct` | `REAL` / `float64` | `%` (CAGR) | Trailing 3-year annualized return of the scheme's benchmark index. | `NOT NULL` (observed `3.96`–`22.16`). | `07_scheme_performance.csv` |
| `alpha` | `REAL` / `float64` | `%` (Excess Return) | Excess 3-year annualized return over benchmark (`return_3yr_pct - benchmark_3yr_pct`). | `NOT NULL`. | `07_scheme_performance.csv` |
| `beta` | `REAL` / `float64` | Ratio | Sensitivity of scheme returns relative to benchmark market movements (`1.0` = market beta). | `NOT NULL` (observed `0.22`–`1.04`). | `07_scheme_performance.csv` |
| `sharpe_ratio` | `REAL` / `float64` | Ratio | Risk-adjusted excess return per unit of total annualized volatility. | `NOT NULL`. | `07_scheme_performance.csv` |
| `sortino_ratio` | `REAL` / `float64` | Ratio | Downside risk-adjusted return per unit of downside deviation. | `NOT NULL`. | `07_scheme_performance.csv` |
| `std_dev_ann_pct` | `REAL` / `float64` | `%` | Annualized standard deviation of returns (volatility). | `NOT NULL`, `CHECK (std_dev_ann_pct >= 0.0)` (observed `0.5`–`25.0`). | `07_scheme_performance.csv` |
| `max_drawdown_pct` | `REAL` / `float64` | `%` | Worst peak-to-trough percentage decline observed over the evaluation window. | `NOT NULL`, negative percentage (observed `-33.50` to `-2.30`). | `07_scheme_performance.csv` |
| `aum_cr` | `REAL` / `float64` | `₹ Crore` ($10^7$ INR) | Scheme-level Assets Under Management (renamed from `aum_crore` for explicit unit clarity). | `NOT NULL`, `CHECK (aum_cr >= 0.0)` (observed `979.0`–`49,046.0`). | `07_scheme_performance.csv` |
| `expense_ratio_pct` | `REAL` / `float64` | `%` (Annual TER) | Scheme Total Expense Ratio validated within `[0.1%, 2.5%]`. | `NOT NULL`, `CHECK (0.1 <= expense_ratio_pct <= 2.5)`. | `07_scheme_performance.csv` |
| `morningstar_rating` | `INTEGER` / `int64` | Stars (`1–5`) | Star rating (`1` lowest to `5` highest) reflecting risk-adjusted peer ranking. | `NOT NULL`, `CHECK (morningstar_rating BETWEEN 1 AND 5)`. | `07_scheme_performance.csv` |
| `risk_grade` | `TEXT` / `str` | — | Risk classification grade of the scheme. | `NOT NULL`; `{'Low', 'Moderate', 'Moderately High', 'High', 'Very High'}`. | `07_scheme_performance.csv` |
| `expense_ratio_valid` | `INTEGER` / `bool` | Flag (`0`/`1`) | ETL validation boolean confirming `0.1% <= expense_ratio_pct <= 2.5%`. | `NOT NULL`, `CHECK (expense_ratio_valid IN (0, 1))`. | Added by `etl_pipeline.py` |
| `anomaly_flag` | `TEXT` / `str` | — | ETL quality status (`'CLEAN'` if all return, drawdown, alpha, and TER checks pass, else semicolon-delimited reason). | `NOT NULL` (`'CLEAN'` across all 40 rows). | Added by `etl_pipeline.py` |

---

## 6. `fact_aum` (`data/processed/aum_by_fund_house.csv`)

- **Grain**: One row per `(date, fund_house)` periodic AMC-level AUM snapshot.
- **Source File Reference**: Raw `data/raw/1788499984134-b0cbf625-03_aum_by_fund_house.csv` → Processed `data/processed/aum_by_fund_house.csv` → SQLite `fact_aum`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Reporting snapshot date (`2022-03-31` to `2025-12-31`). | `PRIMARY KEY (date, fund_house)`, `FOREIGN KEY -> dim_date(date)`, `NOT NULL`. | `03_aum_by_fund_house.csv` |
| `fund_house` | `TEXT` / `str` | — | Asset Management Company (AMC) name. | `PRIMARY KEY (date, fund_house)`, `NOT NULL` (10 AMCs). | `03_aum_by_fund_house.csv` |
| `aum_lakh_cr` | `REAL` / `float64` | `₹ Lakh Crore` ($10^{12}$ INR) | Total AMC Assets Under Management in ₹ Lakh Crore (renamed from `aum_lakh_crore`). | `NOT NULL`, `CHECK (aum_lakh_cr >= 0.0)`. | `03_aum_by_fund_house.csv` |
| `aum_cr` | `REAL` / `float64` | `₹ Crore` ($10^7$ INR) | Total AMC Assets Under Management in ₹ Crore (`aum_lakh_cr * 100,000`; renamed from `aum_crore`). | `NOT NULL`, `CHECK (aum_cr >= 0.0)`. | `03_aum_by_fund_house.csv` |
| `num_schemes` | `INTEGER` / `int64` | Count | Total active mutual fund schemes managed by the AMC on that date. | `NOT NULL`, `CHECK (num_schemes >= 0)`. | `03_aum_by_fund_house.csv` |

---

## 7. `fact_portfolio_holdings` (`data/processed/portfolio_holdings.csv`)

- **Grain**: One row per `(amfi_code, stock_symbol, portfolio_date)` equity holding disclosure.
- **Source File Reference**: Raw `data/raw/1788499982117-e3d6ab98-09_portfolio_holdings.csv` → Processed `data/processed/portfolio_holdings.csv` → SQLite `fact_portfolio_holdings`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `amfi_code` | `INTEGER` / `int64` | ID Code | AMFI code of the equity mutual fund scheme holding the stock (34 equity schemes). | `PRIMARY KEY (amfi_code, stock_symbol, portfolio_date)`, `FOREIGN KEY -> dim_fund(amfi_code)`, `NOT NULL`. | `09_portfolio_holdings.csv` |
| `stock_symbol` | `TEXT` / `str` | Ticker | NSE/BSE uppercase equity ticker symbol (e.g., `HDFCBANK`, `POWERGRID`). | `PRIMARY KEY (...)`, `NOT NULL`, uppercase string. | `09_portfolio_holdings.csv` |
| `stock_name` | `TEXT` / `str` | — | Full company name of the underlying equity security. | `NOT NULL`. | `09_portfolio_holdings.csv` |
| `sector` | `TEXT` / `str` | — | Industry sector classification of the underlying stock. | `NOT NULL`; 14 sectors (`Automobile`, `Banking`, `Cement`, `Consumer Goods`, `Diversified`, `Energy`, `FMCG`, `IT`, `Infrastructure`, `NBFC`, `Paints`, `Pharma`, `Telecom`, `Utilities`). | `09_portfolio_holdings.csv` |
| `weight_pct` | `REAL` / `float64` | `%` of Scheme Portfolio | Percentage allocation of the scheme's net assets invested in this stock. | `NOT NULL`, `CHECK (weight_pct > 0.0)`. | `09_portfolio_holdings.csv` |
| `market_value_cr` | `REAL` / `float64` | `₹ Crore` ($10^7$ INR) | Market value of the scheme's position in ₹ Crore. | `NOT NULL`, `CHECK (market_value_cr > 0.0)`. | `09_portfolio_holdings.csv` |
| `current_price_inr` | `REAL` / `float64` | `₹` (INR) | Market share price of the underlying stock on `portfolio_date`. | `NOT NULL`, `CHECK (current_price_inr > 0.0)`. | `09_portfolio_holdings.csv` |
| `portfolio_date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Month-end portfolio disclosure date (`2025-12-31`). | `PRIMARY KEY (...)`, `FOREIGN KEY -> dim_date(date)`, `NOT NULL`. | `09_portfolio_holdings.csv` |

---

## 8. `fact_benchmark_indices` (`data/processed/benchmark_indices.csv`)

- **Grain**: One row per `(date, index_name)` market index closing observation across 7 benchmark indices.
- **Source File Reference**: Raw `data/raw/1788499982615-f9647ab2-10_benchmark_indices.csv` → Processed `data/processed/benchmark_indices.csv` → SQLite `fact_benchmark_indices`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `date` | `TEXT` / `str` | Date (`YYYY-MM-DD`) | Trading date of the index closing level (`2022-01-03` to `2026-05-29`). | `PRIMARY KEY (date, index_name)`, `FOREIGN KEY -> dim_date(date)`, `NOT NULL`. | `10_benchmark_indices.csv` |
| `index_name` | `TEXT` / `str` | — | Standardized benchmark index identifier. | `PRIMARY KEY (date, index_name)`, `NOT NULL`; `{'NIFTY50', 'NIFTY100', 'NIFTY500', 'NIFTY_MIDCAP150', 'BSE_SMALLCAP', 'CRISIL_LIQUID', 'CRISIL_GILT'}`. | `10_benchmark_indices.csv` |
| `close_value` | `REAL` / `float64` | Index Points | End-of-day closing index level. | `NOT NULL`, `CHECK (close_value > 0.0)`. | `10_benchmark_indices.csv` |

---

## 9. `fact_monthly_sip_inflows` (`data/processed/monthly_sip_inflows.csv`)

- **Grain**: One row per calendar `month` (`YYYY-MM`) tracking AMFI industry-wide SIP inflows and accounts (`2022-01` to `2025-12`, 48 months).
- **Source File Reference**: Raw `data/raw/1788499984405-d702a6c6-04_monthly_sip_inflows.csv` → Processed `data/processed/monthly_sip_inflows.csv` → SQLite `fact_monthly_sip_inflows`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `month` | `TEXT` / `str` | Year-Month (`YYYY-MM`) | Reporting month (`2022-01` to `2025-12`). | `PRIMARY KEY`, `NOT NULL`, `YYYY-MM`. | `04_monthly_sip_inflows.csv` |
| `sip_inflow_cr` | `REAL` / `float64` | `₹ Crore` ($10^7$ INR) | Gross monthly industry SIP contribution collected across India (renamed from `sip_inflow_crore`). | `NOT NULL`, `CHECK (sip_inflow_cr >= 0.0)` (`11,438`–`31,002` Cr). | `04_monthly_sip_inflows.csv` |
| `active_sip_accounts_cr` | `REAL` / `float64` | `Crore Accounts` ($10^7$) | Total active SIP accounts in crores at month-end (renamed from `active_sip_accounts_crore`). | `NOT NULL`, `CHECK (active_sip_accounts_cr >= 0.0)` (`4.91`–`9.35` Cr). | `04_monthly_sip_inflows.csv` |
| `new_sip_accounts_lakh` | `REAL` / `float64` | `Lakh Accounts` ($10^5$) | Newly registered SIP mandates during the month in lakhs. | `NOT NULL`, `CHECK (new_sip_accounts_lakh >= 0.0)`. | `04_monthly_sip_inflows.csv` |
| `sip_aum_lakh_cr` | `REAL` / `float64` | `₹ Lakh Crore` ($10^{12}$ INR) | Total industry Assets Under Management held via SIP accounts in ₹ Lakh Crore (renamed from `sip_aum_lakh_crore`). | `NOT NULL`, `CHECK (sip_aum_lakh_cr >= 0.0)` (`4.80`–`15.90` Lakh Cr). | `04_monthly_sip_inflows.csv` |
| `yoy_growth_pct` | `REAL` / `float64` | `%` (YoY) | Year-over-Year percentage growth in monthly SIP inflow (`0.0` for 2022 baseline year where 2021 lag is absent). | `NOT NULL`. | `04_monthly_sip_inflows.csv` |
| `is_yoy_baseline_year` | `INTEGER` / `bool` | Flag (`0`/`1`) | Indicator equal to `1` for `2022-01`..`2022-12` (where raw YoY was null due to no prior-year base) and `0` for `2023-01`..`2025-12`. | `NOT NULL`, `CHECK (is_yoy_baseline_year IN (0, 1))`. | Added by `etl_pipeline.py` |

---

## 10. `fact_category_inflows` (`data/processed/category_inflows.csv`)

- **Grain**: One row per `(month, category)` capturing monthly net industry mutual fund flows across 12 categories (`2024-04` to `2025-03`, 144 rows).
- **Source File Reference**: Raw `data/raw/1788499984721-4b860901-05_category_inflows.csv` → Processed `data/processed/category_inflows.csv` → SQLite `fact_category_inflows`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `month` | `TEXT` / `str` | Year-Month (`YYYY-MM`) | Reporting month (`2024-04` to `2025-03`). | `PRIMARY KEY (month, category)`, `NOT NULL`, `YYYY-MM`. | `05_category_inflows.csv` |
| `category` | `TEXT` / `str` | — | Mutual fund category receiving inflows or experiencing outflows. | `PRIMARY KEY (month, category)`, `NOT NULL`; 12 categories (`Large Cap`, `Mid Cap`, `Small Cap`, `Flexi Cap`, `Large & Mid Cap`, `ELSS`, `Value/Contra`, `Sectoral/Thematic`, `Liquid`, `Short Duration`, `Gilt`, `Hybrid`). | `05_category_inflows.csv` |
| `net_inflow_cr` | `REAL` / `float64` | `₹ Crore` ($10^7$ INR) | Net monthly flow (`Gross Purchases - Redemptions`) in ₹ Crore; negative values represent net outflows (renamed from `net_inflow_crore`). | `NOT NULL`, signed real number. | `05_category_inflows.csv` |

---

## 11. `fact_industry_folio_count` (`data/processed/industry_folio_count.csv`)

- **Grain**: One row per reporting `month` (`YYYY-MM`) tracking industry-wide investor folio counts by broad asset class (`2022-01` to `2025-12`, 21 snapshots).
- **Source File Reference**: Raw `data/raw/1788499985036-da4a0c4a-06_industry_folio_count.csv` → Processed `data/processed/industry_folio_count.csv` → SQLite `fact_industry_folio_count`.

| Column Name | SQLite / Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `month` | `TEXT` / `str` | Year-Month (`YYYY-MM`) | Reporting snapshot month (`2022-01` to `2025-12`). | `PRIMARY KEY`, `NOT NULL`, `YYYY-MM`. | `06_industry_folio_count.csv` |
| `total_folios_cr` | `REAL` / `float64` | `Crore Folios` ($10^7$) | Total mutual fund investor folios across the Indian MF industry (renamed from `total_folios_crore`). | `NOT NULL`, `CHECK (total_folios_cr >= 0.0)`. | `06_industry_folio_count.csv` |
| `equity_folios_cr` | `REAL` / `float64` | `Crore Folios` ($10^7$) | Total equity-oriented mutual fund folios in crores (renamed from `equity_folios_crore`). | `NOT NULL`, `CHECK (equity_folios_cr >= 0.0)`. | `06_industry_folio_count.csv` |
| `debt_folios_cr` | `REAL` / `float64` | `Crore Folios` ($10^7$) | Total debt-oriented mutual fund folios in crores (renamed from `debt_folios_crore`). | `NOT NULL`, `CHECK (debt_folios_cr >= 0.0)`. | `06_industry_folio_count.csv` |
| `hybrid_folios_cr` | `REAL` / `float64` | `Crore Folios` ($10^7$) | Total hybrid mutual fund folios in crores (renamed from `hybrid_folios_crore`). | `NOT NULL`, `CHECK (hybrid_folios_cr >= 0.0)`. | `06_industry_folio_count.csv` |
| `others_folios_cr` | `REAL` / `float64` | `Crore Folios` ($10^7$) | Total solution-oriented, index/ETF, and FoF folios in crores (renamed from `others_folios_crore`). | `NOT NULL`, `CHECK (others_folios_cr >= 0.0)`. | `06_industry_folio_count.csv` |

---

## 12. Auxiliary Live API Feed (`data/raw/live_nav/all_live_nav.csv`)

- **Grain**: One row per `(amfi_code, date)` fetched live from `https://api.mfapi.in/mf/{scheme_code}` across 6 target scheme codes (`125497`, `119551`, `120503`, `118632`, `119092`, `120841`).
- **Source File Reference**: Fetched by `scripts/live_nav_fetch.py` → `data/raw/live_nav/live_nav_<amfi_code>.csv` & `data/raw/live_nav/all_live_nav.csv` (20,618 rows).

| Column Name | Pandas Type | Unit | Business Definition | Valid Values / Constraints | Source File Reference |
|---|---|---|---|---|---|
| `amfi_code` | `int64` | ID Code | Real-world AMFI scheme code queried on `api.mfapi.in`. | Non-null integer in `{125497, 119551, 120503, 118632, 119092, 120841}`. | `api.mfapi.in` (`live_nav_fetch.py`) |
| `scheme_name` | `str` | — | Official `meta.scheme_name` returned by AMFI/MFAPI. | Non-null string. | `api.mfapi.in` (`live_nav_fetch.py`) |
| `fund_house` | `str` | — | Official `meta.fund_house` returned by AMFI/MFAPI. | Non-null string. | `api.mfapi.in` (`live_nav_fetch.py`) |
| `scheme_category` | `str` | — | Official `meta.scheme_category` returned by AMFI/MFAPI. | Non-null string. | `api.mfapi.in` (`live_nav_fetch.py`) |
| `date` | `str` | Date (`YYYY-MM-DD`) | Historical trading NAV date converted from `DD-MM-YYYY` to ISO `YYYY-MM-DD`. | Non-null `YYYY-MM-DD` (`2012-12-31`–`2026-12-17`). | `api.mfapi.in` (`live_nav_fetch.py`) |
| `nav` | `float64` | `₹` per Unit | Historical published daily NAV per unit. | Strictly positive float (`nav > 0`). | `api.mfapi.in` (`live_nav_fetch.py`) |
