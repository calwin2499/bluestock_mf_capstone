# Bluestock Mutual Fund Analytics — Power BI Dashboard Build Guide

This guide documents the exact Star-Schema data model, theme setup, and visual-by-visual layout checklist for building the 4-page interactive Power BI report from `powerbi/data/`.

---

## 1. Setup & Theme Import

1. Open **Power BI Desktop** → **Get Data → Folder** (or **Text/CSV**) and load all 10 CSV files from `powerbi/data/`.
2. In **Power Query Editor**, confirm data types:
   - `scheme_code` → **Whole Number** in `dim_fund`, `fact_nav`, `fact_transactions`, `fact_holdings`, `fact_recommendations`.
   - `date` → **Date** in `dim_date`, `fact_nav`, `fact_transactions`, `fact_aum`, `fact_sip_industry`, `fact_category_flows`, `fact_holdings`.
3. Mark `dim_date` as the official Date Table: **Table tools → Mark as date table → `dim_date[date]`**.
   - In **Data view**, select `dim_date[month_name]` → **Sort by column → `month_num`**.
4. Apply the Bluestock custom theme: **View → Themes → Browse for themes → `powerbi/bluestock_theme.json`**.
5. Create an empty measure table named `_Measures` (**Home → Enter data → Load**), copy the measures from `powerbi/dax_measures.dax`, and organize them into Display Folders (`Overview`, `Performance`, `Risk & Recommender`, `Investors & Cohorts`).

---

## 2. Star-Schema Data Model (Exact Relationships)

Disable **Auto-detect new relationships** if needed and configure **only** the following single-direction **One-to-Many (`1 → *`)** relationships. There are **zero many-to-many joins** and **zero bidirectional filters**.

| From (1-Side Dimension) | To (*-Side Fact Table) | Cardinality | Cross-Filter Direction | Active |
| :--- | :--- | :---: | :---: | :---: |
| `dim_fund[scheme_code]` | `fact_nav[scheme_code]` | `1 : *` | Single (`dim_fund` → `fact_nav`) | Yes |
| `dim_fund[scheme_code]` | `fact_transactions[scheme_code]` | `1 : *` | Single (`dim_fund` → `fact_transactions`) | Yes |
| `dim_fund[scheme_code]` | `fact_holdings[scheme_code]` | `1 : *` | Single (`dim_fund` → `fact_holdings`) | Yes |
| `dim_fund[scheme_code]` | `fact_recommendations[scheme_code]` | `1 : *` | Single (`dim_fund` → `fact_recommendations`) | Yes |
| `dim_date[date]` | `fact_nav[date]` | `1 : *` | Single (`dim_date` → `fact_nav`) | Yes |
| `dim_date[date]` | `fact_transactions[date]` | `1 : *` | Single (`dim_date` → `fact_transactions`) | Yes |
| `dim_date[date]` | `fact_aum[date]` | `1 : *` | Single (`dim_date` → `fact_aum`) | Yes |
| `dim_date[date]` | `fact_sip_industry[date]` | `1 : *` | Single (`dim_date` → `fact_sip_industry`) | Yes |
| `dim_date[date]` | `fact_category_flows[date]` | `1 : *` | Single (`dim_date` → `fact_category_flows`) | Yes |
| `dim_date[date]` | `fact_holdings[date]` | `1 : *` | Single (`dim_date` → `fact_holdings`) | Yes |

> **Standalone Table:** `fact_cohort_retention` is a pre-aggregated quarterly cohort matrix (`cohort_quarter` × `period_label`) and intentionally remains unlinked to `dim_date` / `dim_fund` to prevent ambiguous date filtering.

```mermaid
erDiagram
    dim_fund ||--o{ fact_nav : "scheme_code"
    dim_fund ||--o{ fact_transactions : "scheme_code"
    dim_fund ||--o{ fact_holdings : "scheme_code"
    dim_fund ||--o{ fact_recommendations : "scheme_code"
    dim_date ||--o{ fact_nav : "date"
    dim_date ||--o{ fact_transactions : "date"
    dim_date ||--o{ fact_aum : "date"
    dim_date ||--o{ fact_sip_industry : "date"
    dim_date ||--o{ fact_category_flows : "date"
    dim_date ||--o{ fact_holdings : "date"
```

---

## 3. Page-by-Page Visual Layout Checklist

Use a **16:9 canvas (1280 × 720)** with a consistent top header bar (Deep Navy `#0B1F3A`, white title text, right-aligned global slicers) and a 5-card KPI strip directly beneath.

### Page 1: Overview — Industry & Platform Snapshot
- [ ] **Header & Slicers:** Page title (`Bluestock MF Analytics — Industry Overview`) + horizontal dropdown slicers for `dim_date[year]` and `dim_fund[category]`.
- [ ] **KPI Card Strip (5 Cards across top):**
  1. `Total AUM (Lakh Cr)`
  2. `YoY AUM Growth %` (conditional color: Teal `#0D9488` if ≥ 0, Coral `#DC2626` if < 0)
  3. `Latest Monthly SIP Inflow (Cr)`
  4. `Total Folios (Cr)`
  5. `Active Schemes Count`
- [ ] **Visual 1 (Top-Left, 6 cols) — Line & Clustered Column Chart:** Monthly SIP Growth Trend
  - X-axis: `dim_date[year_month]`
  - Column Y-axis: `fact_sip_industry[sip_inflow_cr]` (Deep Navy `#0B1F3A`)
  - Line Y-axis: `fact_sip_industry[yoy_growth_pct]` (Teal `#0D9488`)
- [ ] **Visual 2 (Top-Right, 6 cols) — Clustered Bar Chart:** AMC AUM Leaderboard
  - Y-axis: `fact_aum[fund_house]`
  - X-axis: `Total AUM (Lakh Cr)` (sorted descending, data labels on)
- [ ] **Visual 3 (Bottom-Left, 6 cols) — Clustered Column Chart:** Category Net Inflows
  - X-axis: `dim_date[year_month]`
  - Y-axis: `fact_category_flows[net_inflow_cr]`
  - Legend: `fact_category_flows[category]`
- [ ] **Visual 4 (Bottom-Right, 6 cols) — Donut Chart:** Tracked Scheme Mix by Category
  - Legend: `dim_fund[sub_category]`
  - Values: `Active Schemes Count`

---

### Page 2: Performance — Returns, Ratios & Scorecard
- [ ] **Header & Slicers:** Slicers for `dim_fund[category]`, `dim_fund[sub_category]`, `dim_fund[plan]` (Direct/Regular), and `dim_fund[fund_house]`.
- [ ] **KPI Card Strip (5 Cards across top):**
  1. `Avg 1Y CAGR`
  2. `Avg 3Y CAGR`
  3. `Avg Sharpe Ratio`
  4. `Avg Sortino Ratio`
  5. `Top Scorecard Score` (and/or `Positive Alpha Funds Count` as a 6th card or callout)
- [ ] **Visual 1 (Top-Left, 6 cols) — Scatter Chart:** Risk vs. Return Frontier
  - Values: `dim_fund[scheme_name]`
  - X-axis: `dim_fund[volatility_1y_ann]` (format `0.0%`)
  - Y-axis: `dim_fund[cagr_3y]` (format `0.0%`)
  - Size: `dim_fund[aum_cr]`
  - Legend: `dim_fund[sub_category]`
- [ ] **Visual 2 (Top-Right, 6 cols) — Line Chart:** Daily NAV Trajectory
  - X-axis: `dim_date[date]`
  - Y-axis: `AVERAGE(fact_nav[nav])`
  - Legend: `dim_fund[scheme_name]` (filter to Top 5 by `scorecard_score` via Visual-Level Filter)
- [ ] **Visual 3 (Bottom, 12 cols) — Table:** Ranked Fund Scorecard
  - Columns: `dim_fund[scorecard_rank]`, `dim_fund[scheme_name]`, `dim_fund[fund_house]`, `dim_fund[sub_category]`, `dim_fund[plan]`, `dim_fund[scorecard_score]` (data bars in Teal), `dim_fund[cagr_1y]`, `dim_fund[cagr_3y]`, `dim_fund[sharpe_ratio]`, `dim_fund[alpha]`, `dim_fund[beta]`, `dim_fund[expense_ratio_pct]`, `dim_fund[max_drawdown]`.
  - Default sort: `scorecard_rank` ascending.

---

### Page 3: Risk & Recommender — Tail Risk, HHI & Suitability
- [ ] **Header & Slicers:** Slicers for `fact_recommendations[risk_profile]`, `fact_recommendations[horizon_years]`, and `dim_fund[concentration_tier]`.
- [ ] **KPI Card Strip (4 Cards across top):**
  1. `Avg 95% Historical VaR`
  2. `Worst 95% CVaR` (Coral `#DC2626` callout)
  3. `Avg Portfolio HHI`
  4. `Low-Concentration Funds Count`
- [ ] **Visual 1 (Top-Left, 6 cols) — Clustered Bar Chart:** Tail Risk Comparison (VaR vs. CVaR by Scheme)
  - Y-axis: `dim_fund[scheme_name]`
  - X-axis: `dim_fund[hist_var_95]` (Amber `#D97706`) & `dim_fund[hist_cvar_95]` (Coral `#DC2626`)
  - Visual-level filter: Top 10 riskiest schemes by `hist_cvar_95` (Bottom 10 values).
- [ ] **Visual 2 (Top-Right, 6 cols) — Treemap:** Portfolio Sector Exposure
  - Category: `fact_holdings[sector]`
  - Values: `SUM(fact_holdings[weight_pct])`
  - Tooltips: `fact_holdings[market_value_cr]`, `dim_fund[hhi]`, `dim_fund[concentration_tier]`
- [ ] **Visual 3 (Bottom-Left, 5 cols) — Clustered Bar Chart:** Portfolio Concentration (HHI) by Scheme
  - Y-axis: `dim_fund[scheme_name]`
  - X-axis: `dim_fund[hhi]`
  - Reference line: Constant line at `1,500` (Moderate threshold, Amber dashed line).
- [ ] **Visual 4 (Bottom-Right, 7 cols) — Table:** Fund Recommendation Engine Output
  - Columns: `fact_recommendations[risk_profile]`, `fact_recommendations[horizon_years]`, `fact_recommendations[recommendation_rank]`, `fact_recommendations[scheme_name]`, `fact_recommendations[recommendation_score]`, `fact_recommendations[cagr_3y]`, `fact_recommendations[hist_var_95]`, `fact_recommendations[rationale]` (enable word wrap).

---

### Page 4: Investors & Cohorts — Behavior, Geography & Retention
- [ ] **Header & Slicers:** Slicers for `dim_date[year]`, `fact_transactions[transaction_type]`, `fact_transactions[city_tier]`, and `fact_transactions[age_group]`.
- [ ] **KPI Card Strip (5 Cards across top):**
  1. `Total Investors`
  2. `Total Transaction Volume (Cr)`
  3. `SIP Share %`
  4. `B30 City Share %`
  5. `Mean Q+1 Retention %`
- [ ] **Visual 1 (Top-Left, 7 cols) — Matrix (Heatmap):** Quarterly Investor Cohort Retention
  - Rows: `fact_cohort_retention[cohort_quarter]`
  - Columns: `fact_cohort_retention[period_label]` (sort by `period_offset`)
  - Values: `AVERAGE(fact_cohort_retention[retention_rate_pct])`
  - Conditional Formatting: Background color scale — Min Coral `#DC2626` → Mid Amber `#D97706` → Max Teal `#0D9488`.
- [ ] **Visual 2 (Top-Right, 5 cols) — Stacked Column Chart:** Transaction Mix by Age Group
  - X-axis: `fact_transactions[age_group]`
  - Y-axis: `Total Transaction Volume (Cr)`
  - Legend: `fact_transactions[transaction_type]` (SIP = Teal, Lumpsum = Navy, Redemption = Coral)
- [ ] **Visual 3 (Bottom-Left, 6 cols) — Clustered Bar Chart:** Top 10 States by Transaction Volume
  - Y-axis: `fact_transactions[state]` (Top 10 by `Total Transaction Volume (Cr)`)
  - X-axis: `Total Transaction Volume (Cr)`
  - Legend: `fact_transactions[city_tier]` (`T30` Navy, `B30` Teal)
- [ ] **Visual 4 (Bottom-Right, 6 cols) — Line Chart:** SIP vs. Lumpsum Retention Decay
  - X-axis: `fact_cohort_retention[period_label]`
  - Y-axis: `AVERAGE(fact_cohort_retention[sip_retention_rate_pct])` (Teal) & `AVERAGE(fact_cohort_retention[lumpsum_retention_rate_pct])` (Slate)

---

## 4. Final QA Checklist Before Publishing
- [ ] Verify all KPI cards respond accurately to page slicers (except `fact_cohort_retention` visuals, which are cohort-level).
- [ ] Confirm `Total AUM (Lakh Cr)` shows the latest snapshot value rather than summing across all 9 historical snapshot dates.
- [ ] Confirm `dim_date[month_name]` sorts chronologically (`January` → `December`) and `period_label` sorts `Q+0` → `Q+5`.
- [ ] Check mobile layout or page navigation buttons (Overview | Performance | Risk & Recommender | Investors & Cohorts) in the top-left header.
