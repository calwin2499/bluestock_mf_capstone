-- ============================================================================
-- Bluestock Mutual Fund Capstone — SQLite Star Schema (sql/schema.sql)
-- Represents all 10 cleaned datasets from data/processed/ plus dim_date
-- ============================================================================

PRAGMA foreign_keys = ON;

-- Drop child fact tables first, then parent dimension tables for idempotent rebuilds
DROP TABLE IF EXISTS fact_nav;
DROP TABLE IF EXISTS fact_transactions;
DROP TABLE IF EXISTS fact_performance;
DROP TABLE IF EXISTS fact_aum;
DROP TABLE IF EXISTS fact_portfolio_holdings;
DROP TABLE IF EXISTS fact_benchmark_indices;
DROP TABLE IF EXISTS fact_monthly_sip_inflows;
DROP TABLE IF EXISTS fact_category_inflows;
DROP TABLE IF EXISTS fact_industry_folio_count;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_fund;

-- ============================================================================
-- 1. DIMENSION TABLES
-- ============================================================================

-- Source: data/processed/fund_master.csv (40 rows)
CREATE TABLE dim_fund (
    amfi_code           INTEGER PRIMARY KEY,
    fund_house          TEXT    NOT NULL,
    scheme_name         TEXT    NOT NULL,
    category            TEXT    NOT NULL,
    sub_category        TEXT    NOT NULL,
    plan                TEXT    NOT NULL,
    launch_date         TEXT    NOT NULL,
    benchmark           TEXT    NOT NULL,
    expense_ratio_pct   REAL    NOT NULL CHECK (expense_ratio_pct >= 0.1 AND expense_ratio_pct <= 2.5),
    exit_load_pct       REAL    NOT NULL CHECK (exit_load_pct >= 0.0),
    min_sip_amount      INTEGER NOT NULL CHECK (min_sip_amount >= 0),
    min_lumpsum_amount  INTEGER NOT NULL CHECK (min_lumpsum_amount >= 0),
    fund_manager        TEXT    NOT NULL,
    risk_category       TEXT    NOT NULL,
    sebi_category_code  TEXT    NOT NULL
);

-- Generated continuous daily calendar covering full date range across NAV, transactions, AUM, holdings & benchmarks
CREATE TABLE dim_date (
    date         TEXT    PRIMARY KEY,
    year         INTEGER NOT NULL,
    quarter      INTEGER NOT NULL CHECK (quarter BETWEEN 1 AND 4),
    month        INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    month_name   TEXT    NOT NULL,
    day_of_week  TEXT    NOT NULL,
    is_weekend   INTEGER NOT NULL CHECK (is_weekend IN (0, 1))
);

-- ============================================================================
-- 2. CORE SCHEME & INVESTOR FACT TABLES
-- ============================================================================

-- Source: data/processed/nav_history.csv (64,320 rows)
CREATE TABLE fact_nav (
    amfi_code  INTEGER NOT NULL,
    date       TEXT    NOT NULL,
    nav        REAL    NOT NULL CHECK (nav > 0.0),
    PRIMARY KEY (amfi_code, date),
    FOREIGN KEY (amfi_code) REFERENCES dim_fund(amfi_code) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (date)      REFERENCES dim_date(date)      ON UPDATE CASCADE ON DELETE RESTRICT
);

-- Source: data/processed/investor_transactions.csv (32,778 rows)
CREATE TABLE fact_transactions (
    transaction_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id         TEXT    NOT NULL,
    transaction_date    TEXT    NOT NULL,
    amfi_code           INTEGER NOT NULL,
    transaction_type    TEXT    NOT NULL CHECK (transaction_type IN ('SIP', 'Lumpsum', 'Redemption')),
    amount_inr          REAL    NOT NULL CHECK (amount_inr > 0.0),
    state               TEXT    NOT NULL,
    city                TEXT    NOT NULL,
    city_tier           TEXT    NOT NULL,
    age_group           TEXT    NOT NULL,
    gender              TEXT    NOT NULL,
    annual_income_lakh  REAL    NOT NULL CHECK (annual_income_lakh >= 0.0),
    payment_mode        TEXT    NOT NULL,
    kyc_status          TEXT    NOT NULL CHECK (kyc_status IN ('Verified', 'Pending', 'Rejected')),
    FOREIGN KEY (amfi_code)        REFERENCES dim_fund(amfi_code) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (transaction_date) REFERENCES dim_date(date)      ON UPDATE CASCADE ON DELETE RESTRICT
);

-- Source: data/processed/scheme_performance.csv (40 rows)
CREATE TABLE fact_performance (
    amfi_code            INTEGER PRIMARY KEY,
    scheme_name          TEXT    NOT NULL,
    fund_house           TEXT    NOT NULL,
    category             TEXT    NOT NULL,
    plan                 TEXT    NOT NULL,
    return_1yr_pct       REAL    NOT NULL,
    return_3yr_pct       REAL    NOT NULL,
    return_5yr_pct       REAL    NOT NULL,
    benchmark_3yr_pct    REAL    NOT NULL,
    alpha                REAL    NOT NULL,
    beta                 REAL    NOT NULL,
    sharpe_ratio         REAL    NOT NULL,
    sortino_ratio        REAL    NOT NULL,
    std_dev_ann_pct      REAL    NOT NULL CHECK (std_dev_ann_pct >= 0.0),
    max_drawdown_pct     REAL    NOT NULL,
    aum_cr               REAL    NOT NULL CHECK (aum_cr >= 0.0),
    expense_ratio_pct    REAL    NOT NULL CHECK (expense_ratio_pct >= 0.1 AND expense_ratio_pct <= 2.5),
    morningstar_rating   INTEGER NOT NULL CHECK (morningstar_rating BETWEEN 1 AND 5),
    risk_grade           TEXT    NOT NULL,
    expense_ratio_valid  INTEGER NOT NULL CHECK (expense_ratio_valid IN (0, 1)),
    anomaly_flag         TEXT    NOT NULL,
    FOREIGN KEY (amfi_code) REFERENCES dim_fund(amfi_code) ON UPDATE CASCADE ON DELETE RESTRICT
);

-- Source: data/processed/aum_by_fund_house.csv (90 rows)
CREATE TABLE fact_aum (
    date         TEXT    NOT NULL,
    fund_house   TEXT    NOT NULL,
    aum_lakh_cr  REAL    NOT NULL CHECK (aum_lakh_cr >= 0.0),
    aum_cr       REAL    NOT NULL CHECK (aum_cr >= 0.0),
    num_schemes  INTEGER NOT NULL CHECK (num_schemes >= 0),
    PRIMARY KEY (date, fund_house),
    FOREIGN KEY (date) REFERENCES dim_date(date) ON UPDATE CASCADE ON DELETE RESTRICT
);

-- ============================================================================
-- 3. PORTFOLIO, BENCHMARK & INDUSTRY MACRO FACT TABLES
-- ============================================================================

-- Source: data/processed/portfolio_holdings.csv (322 rows)
CREATE TABLE fact_portfolio_holdings (
    amfi_code          INTEGER NOT NULL,
    stock_symbol       TEXT    NOT NULL,
    stock_name         TEXT    NOT NULL,
    sector             TEXT    NOT NULL,
    weight_pct         REAL    NOT NULL CHECK (weight_pct > 0.0),
    market_value_cr    REAL    NOT NULL CHECK (market_value_cr > 0.0),
    current_price_inr  REAL    NOT NULL CHECK (current_price_inr > 0.0),
    portfolio_date     TEXT    NOT NULL,
    PRIMARY KEY (amfi_code, stock_symbol, portfolio_date),
    FOREIGN KEY (amfi_code)      REFERENCES dim_fund(amfi_code) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (portfolio_date) REFERENCES dim_date(date)      ON UPDATE CASCADE ON DELETE RESTRICT
);

-- Source: data/processed/benchmark_indices.csv (8,050 rows)
CREATE TABLE fact_benchmark_indices (
    date         TEXT NOT NULL,
    index_name   TEXT NOT NULL,
    close_value  REAL NOT NULL CHECK (close_value > 0.0),
    PRIMARY KEY (date, index_name),
    FOREIGN KEY (date) REFERENCES dim_date(date) ON UPDATE CASCADE ON DELETE RESTRICT
);

-- Source: data/processed/monthly_sip_inflows.csv (48 rows)
CREATE TABLE fact_monthly_sip_inflows (
    month                   TEXT    PRIMARY KEY,
    sip_inflow_cr           REAL    NOT NULL CHECK (sip_inflow_cr >= 0.0),
    active_sip_accounts_cr  REAL    NOT NULL CHECK (active_sip_accounts_cr >= 0.0),
    new_sip_accounts_lakh   REAL    NOT NULL CHECK (new_sip_accounts_lakh >= 0.0),
    sip_aum_lakh_cr         REAL    NOT NULL CHECK (sip_aum_lakh_cr >= 0.0),
    yoy_growth_pct          REAL    NOT NULL,
    is_yoy_baseline_year    INTEGER NOT NULL CHECK (is_yoy_baseline_year IN (0, 1))
);

-- Source: data/processed/category_inflows.csv (144 rows)
CREATE TABLE fact_category_inflows (
    month          TEXT NOT NULL,
    category       TEXT NOT NULL,
    net_inflow_cr  REAL NOT NULL,
    PRIMARY KEY (month, category)
);

-- Source: data/processed/industry_folio_count.csv (21 rows)
CREATE TABLE fact_industry_folio_count (
    month             TEXT PRIMARY KEY,
    total_folios_cr   REAL NOT NULL CHECK (total_folios_cr >= 0.0),
    equity_folios_cr  REAL NOT NULL CHECK (equity_folios_cr >= 0.0),
    debt_folios_cr    REAL NOT NULL CHECK (debt_folios_cr >= 0.0),
    hybrid_folios_cr  REAL NOT NULL CHECK (hybrid_folios_cr >= 0.0),
    others_folios_cr  REAL NOT NULL CHECK (others_folios_cr >= 0.0)
);

-- ============================================================================
-- 4. ANALYTICAL INDEXES
-- ============================================================================

CREATE INDEX idx_dim_fund_fund_house        ON dim_fund(fund_house);
CREATE INDEX idx_dim_fund_category          ON dim_fund(category, sub_category);
CREATE INDEX idx_dim_date_year_month        ON dim_date(year, month);
CREATE INDEX idx_fact_nav_date              ON fact_nav(date);
CREATE INDEX idx_fact_tx_amfi_code          ON fact_transactions(amfi_code);
CREATE INDEX idx_fact_tx_date               ON fact_transactions(transaction_date);
CREATE INDEX idx_fact_tx_investor           ON fact_transactions(investor_id);
CREATE INDEX idx_fact_aum_fund_house        ON fact_aum(fund_house);
CREATE INDEX idx_fact_holdings_sector       ON fact_portfolio_holdings(sector);
CREATE INDEX idx_fact_benchmark_index_name  ON fact_benchmark_indices(index_name);
