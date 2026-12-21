-- ============================================================================
-- Bluestock Mutual Fund Capstone — Analytical SQL Queries (sql/queries.sql)
-- Target Database : data/db/bluestock_mf.db (SQLite Star Schema)
-- Queries         : Q1 – Q10 covering fund AUM, NAV trends, SIP growth,
--                   regional flows, low-cost funds, and executive KPIs.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Q1: Top 5 Funds by AUM
-- Business Purpose: Identify the 5 largest mutual fund schemes by scheme-level
--                   AUM (in ₹ Crore) along with their 3Y returns & risk rating.
-- ----------------------------------------------------------------------------
SELECT
    RANK() OVER (ORDER BY p.aum_cr DESC) AS aum_rank,
    f.amfi_code,
    f.scheme_name,
    f.fund_house,
    f.category,
    f.sub_category,
    f.plan,
    ROUND(p.aum_cr, 2) AS aum_cr,
    ROUND(p.return_3yr_pct, 2) AS return_3yr_pct,
    ROUND(p.sharpe_ratio, 2) AS sharpe_ratio,
    p.morningstar_rating
FROM fact_performance AS p
INNER JOIN dim_fund AS f
    ON p.amfi_code = f.amfi_code
ORDER BY p.aum_cr DESC
LIMIT 5;


-- ----------------------------------------------------------------------------
-- Q2: Average NAV per Month per Scheme
-- Business Purpose: Compute monthly average, minimum, and maximum daily NAV
--                   for every scheme across the calendar dimension.
-- ----------------------------------------------------------------------------
SELECT
    n.amfi_code,
    f.scheme_name,
    f.fund_house,
    f.plan,
    PRINTF('%04d-%02d', d.year, d.month) AS year_month,
    COUNT(*) AS calendar_days,
    ROUND(AVG(n.nav), 4) AS avg_monthly_nav,
    ROUND(MIN(n.nav), 4) AS min_monthly_nav,
    ROUND(MAX(n.nav), 4) AS max_monthly_nav
FROM fact_nav AS n
INNER JOIN dim_fund AS f
    ON n.amfi_code = f.amfi_code
INNER JOIN dim_date AS d
    ON n.date = d.date
GROUP BY
    n.amfi_code,
    f.scheme_name,
    f.fund_house,
    f.plan,
    d.year,
    d.month
ORDER BY
    n.amfi_code ASC,
    year_month ASC;


-- ----------------------------------------------------------------------------
-- Q3: SIP Year-over-Year (YoY) Growth
-- Business Purpose: Track industry monthly SIP inflows (₹ Crore), cross-check
--                   12-month lagged inflows via SQL window function LAG(),
--                   and analyze YoY expansion alongside SIP AUM (₹ Lakh Crore).
-- ----------------------------------------------------------------------------
WITH sip_lagged AS (
    SELECT
        month,
        sip_inflow_cr,
        LAG(sip_inflow_cr, 12) OVER (ORDER BY month ASC) AS prior_year_sip_inflow_cr,
        active_sip_accounts_cr,
        new_sip_accounts_lakh,
        sip_aum_lakh_cr,
        yoy_growth_pct,
        is_yoy_baseline_year
    FROM fact_monthly_sip_inflows
)
SELECT
    month,
    ROUND(sip_inflow_cr, 2) AS sip_inflow_cr,
    ROUND(prior_year_sip_inflow_cr, 2) AS prior_year_sip_inflow_cr,
    ROUND(
        (sip_inflow_cr - prior_year_sip_inflow_cr) * 100.0
        / NULLIF(prior_year_sip_inflow_cr, 0),
        2
    ) AS computed_yoy_growth_pct,
    ROUND(yoy_growth_pct, 2) AS reported_yoy_growth_pct,
    ROUND(active_sip_accounts_cr, 2) AS active_sip_accounts_cr,
    ROUND(sip_aum_lakh_cr, 2) AS sip_aum_lakh_cr
FROM sip_lagged
WHERE is_yoy_baseline_year = 0
ORDER BY month ASC;


-- ----------------------------------------------------------------------------
-- Q4: Total and Average Transactions by State
-- Business Purpose: Evaluate geographic distribution of investor activity,
--                   comparing total transaction volume (₹ Crore), average
--                   ticket size (₹), unique investors, and net inflows by state.
-- ----------------------------------------------------------------------------
SELECT
    state,
    COUNT(*) AS total_transactions,
    COUNT(DISTINCT investor_id) AS unique_investors,
    ROUND(SUM(amount_inr) / 1e7, 2) AS total_tx_volume_cr,
    ROUND(AVG(amount_inr), 2) AS avg_tx_amount_inr,
    ROUND(
        SUM(CASE WHEN transaction_type IN ('SIP', 'Lumpsum') THEN amount_inr ELSE 0 END) / 1e7,
        2
    ) AS gross_inflow_cr,
    ROUND(
        SUM(CASE WHEN transaction_type = 'Redemption' THEN amount_inr ELSE 0 END) / 1e7,
        2
    ) AS redemption_outflow_cr
FROM fact_transactions
GROUP BY state
ORDER BY total_tx_volume_cr DESC;


-- ----------------------------------------------------------------------------
-- Q5: Funds with Expense Ratio < 1%
-- Business Purpose: Screen low-cost mutual fund schemes (TER < 1.00%) and
--                   compare their 3Y annualized returns, alpha, and AUM.
-- ----------------------------------------------------------------------------
SELECT
    f.amfi_code,
    f.scheme_name,
    f.fund_house,
    f.category,
    f.sub_category,
    f.plan,
    ROUND(f.expense_ratio_pct, 2) AS expense_ratio_pct,
    ROUND(p.return_3yr_pct, 2) AS return_3yr_pct,
    ROUND(p.alpha, 2) AS alpha_3yr,
    ROUND(p.sharpe_ratio, 2) AS sharpe_ratio,
    ROUND(p.aum_cr, 2) AS aum_cr
FROM dim_fund AS f
INNER JOIN fact_performance AS p
    ON f.amfi_code = p.amfi_code
WHERE f.expense_ratio_pct < 1.0
ORDER BY
    f.expense_ratio_pct ASC,
    p.return_3yr_pct DESC;


-- ----------------------------------------------------------------------------
-- Q6: Category & Sub-Category Average Returns and Risk-Adjusted Profile
-- Business Purpose: Benchmark 1Y, 3Y, and 5Y returns, alpha, Sharpe ratio,
--                   max drawdown, and average TER across SEBI sub-categories.
-- ----------------------------------------------------------------------------
SELECT
    f.category,
    f.sub_category,
    COUNT(*) AS num_schemes,
    ROUND(SUM(p.aum_cr), 2) AS total_aum_cr,
    ROUND(AVG(p.return_1yr_pct), 2) AS avg_return_1yr_pct,
    ROUND(AVG(p.return_3yr_pct), 2) AS avg_return_3yr_pct,
    ROUND(AVG(p.return_5yr_pct), 2) AS avg_return_5yr_pct,
    ROUND(AVG(p.alpha), 2) AS avg_alpha,
    ROUND(AVG(p.sharpe_ratio), 2) AS avg_sharpe_ratio,
    ROUND(AVG(p.max_drawdown_pct), 2) AS avg_max_drawdown_pct,
    ROUND(AVG(f.expense_ratio_pct), 2) AS avg_expense_ratio_pct
FROM fact_performance AS p
INNER JOIN dim_fund AS f
    ON p.amfi_code = f.amfi_code
GROUP BY
    f.category,
    f.sub_category
ORDER BY avg_return_3yr_pct DESC;


-- ----------------------------------------------------------------------------
-- Q7: T30 vs B30 City Tier Inflow Split
-- Business Purpose: Measure SEBI Top-30 (T30) vs Beyond-30 (B30) gross inflow
--                   share (SIP + Lumpsum), SIP penetration, and ticket sizes.
-- ----------------------------------------------------------------------------
WITH tier_inflows AS (
    SELECT
        city_tier,
        COUNT(*) AS inflow_tx_count,
        COUNT(DISTINCT investor_id) AS unique_investors,
        SUM(amount_inr) AS gross_inflow_inr,
        SUM(CASE WHEN transaction_type = 'SIP' THEN amount_inr ELSE 0 END) AS sip_inflow_inr,
        SUM(CASE WHEN transaction_type = 'Lumpsum' THEN amount_inr ELSE 0 END) AS lumpsum_inflow_inr,
        AVG(amount_inr) AS avg_inflow_ticket_inr
    FROM fact_transactions
    WHERE transaction_type IN ('SIP', 'Lumpsum')
    GROUP BY city_tier
)
SELECT
    city_tier,
    inflow_tx_count,
    unique_investors,
    ROUND(gross_inflow_inr / 1e7, 2) AS gross_inflow_cr,
    ROUND(gross_inflow_inr * 100.0 / SUM(gross_inflow_inr) OVER (), 2) AS inflow_share_pct,
    ROUND(sip_inflow_inr / 1e7, 2) AS sip_inflow_cr,
    ROUND(lumpsum_inflow_inr / 1e7, 2) AS lumpsum_inflow_cr,
    ROUND(sip_inflow_inr * 100.0 / NULLIF(gross_inflow_inr, 0), 2) AS sip_share_within_tier_pct,
    ROUND(avg_inflow_ticket_inr, 2) AS avg_inflow_ticket_inr
FROM tier_inflows
ORDER BY gross_inflow_cr DESC;


-- ----------------------------------------------------------------------------
-- Q8: AMC Market Share % (Latest Industry AUM Snapshot)
-- Business Purpose: Calculate each fund house's AUM market share (%) and
--                   cumulative industry concentration at the latest reporting date.
-- ----------------------------------------------------------------------------
WITH latest_aum AS (
    SELECT
        date,
        fund_house,
        aum_lakh_cr,
        aum_cr,
        num_schemes
    FROM fact_aum
    WHERE date = (SELECT MAX(date) FROM fact_aum)
)
SELECT
    RANK() OVER (ORDER BY aum_cr DESC) AS amc_rank,
    date AS reporting_date,
    fund_house,
    ROUND(aum_lakh_cr, 2) AS aum_lakh_cr,
    ROUND(aum_cr, 0) AS aum_cr,
    num_schemes,
    ROUND(aum_cr * 100.0 / SUM(aum_cr) OVER (), 2) AS market_share_pct,
    ROUND(
        SUM(aum_cr) OVER (ORDER BY aum_cr DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        * 100.0 / SUM(aum_cr) OVER (),
        2
    ) AS cumulative_share_pct
FROM latest_aum
ORDER BY aum_cr DESC;


-- ----------------------------------------------------------------------------
-- Q9: Top 10 Investors by Total SIP Investment
-- Business Purpose: Identify high-value systematic investors ranked by cumulative
--                   SIP contribution along with demographics and scheme breadth.
-- ----------------------------------------------------------------------------
SELECT
    investor_id,
    MAX(state) AS state,
    MAX(city) AS city,
    MAX(city_tier) AS city_tier,
    MAX(age_group) AS age_group,
    MAX(annual_income_lakh) AS annual_income_lakh,
    COUNT(*) AS sip_installment_count,
    COUNT(DISTINCT amfi_code) AS distinct_schemes,
    ROUND(SUM(amount_inr), 2) AS total_sip_amount_inr,
    ROUND(AVG(amount_inr), 2) AS avg_sip_installment_inr
FROM fact_transactions
WHERE transaction_type = 'SIP'
GROUP BY investor_id
ORDER BY total_sip_amount_inr DESC
LIMIT 10;


-- ----------------------------------------------------------------------------
-- Q10: Redemption-to-Inflow Ratio & Net Flow by Fund House
-- Business Purpose: Measure investor stickiness and churn across AMCs by
--                   comparing gross inflows (SIP + Lumpsum) against redemptions.
-- ----------------------------------------------------------------------------
WITH amc_flows AS (
    SELECT
        f.fund_house,
        COUNT(*) AS total_tx_count,
        SUM(CASE WHEN t.transaction_type = 'SIP' THEN t.amount_inr ELSE 0 END) AS sip_inflow_inr,
        SUM(CASE WHEN t.transaction_type = 'Lumpsum' THEN t.amount_inr ELSE 0 END) AS lumpsum_inflow_inr,
        SUM(CASE WHEN t.transaction_type IN ('SIP', 'Lumpsum') THEN t.amount_inr ELSE 0 END) AS gross_inflow_inr,
        SUM(CASE WHEN t.transaction_type = 'Redemption' THEN t.amount_inr ELSE 0 END) AS redemption_inr
    FROM fact_transactions AS t
    INNER JOIN dim_fund AS f
        ON t.amfi_code = f.amfi_code
    GROUP BY f.fund_house
)
SELECT
    fund_house,
    total_tx_count,
    ROUND(sip_inflow_inr / 1e7, 2) AS sip_inflow_cr,
    ROUND(lumpsum_inflow_inr / 1e7, 2) AS lumpsum_inflow_cr,
    ROUND(gross_inflow_inr / 1e7, 2) AS gross_inflow_cr,
    ROUND(redemption_inr / 1e7, 2) AS redemption_cr,
    ROUND((gross_inflow_inr - redemption_inr) / 1e7, 2) AS net_inflow_cr,
    ROUND(redemption_inr * 100.0 / NULLIF(gross_inflow_inr, 0), 2) AS redemption_to_inflow_pct
FROM amc_flows
ORDER BY redemption_to_inflow_pct ASC;
