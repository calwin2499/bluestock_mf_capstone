# Bluestock Mutual Fund Capstone

An end-to-end Data Engineering & Analytics project analyzing Indian Mutual Fund schemes (40 schemes, 10 datasets, and live NAV feeds via `mfapi.in`), covering ETL, SQLite star-schema modeling, exploratory data analysis, financial performance metrics, risk analytics, and a 4-page Power BI dashboard.

## Project Progress
- [x] **Day 1:** Project setup, raw CSV ingestion, AMFI validation, and live NAV fetch (`mfapi.in`)
- [x] **Day 2:** Data cleaning, SQLite star-schema database (`bluestock_mf.db`), 10 analytical SQL queries, and data dictionary
- [x] **Day 3:** Exploratory Data Analysis (EDA) — 16 charts & 10 key insights
- [x] **Day 4:** Fund Performance Analytics (CAGR, Sharpe, Sortino, Alpha/Beta, Max Drawdown, 0–100 Scorecard, Benchmark Comparison)
- [x] **Day 5:** Advanced Analytics & Risk Metrics (VaR/CVaR, Portfolio HHI, Investor Cohorts, Risk-Profiled Fund Recommender)
- [x] **Day 6:** Interactive Power BI Dashboard (4 pages) — `Bluestock_MF_Dashboard.pbix` & 4-page PDF report
- [ ] **Day 7:** Final Report (PDF), Presentation (PPTX), and `v1.0` Release

## Power BI Dashboard (`powerbi/Bluestock_MF_Dashboard.pbix`)
Built on a star schema (`dim_date`, `dim_fund`, and 8 fact tables) with a centralized `_Measures` DAX table:

1. **Overview:** ₹62.74 Lakh Cr Total AUM, ₹31K Cr latest monthly SIP inflow, 9.35 Cr active folios, and 40 tracked schemes, with AMC AUM rankings, SIP/folio growth trends, and a yearly category net-inflows matrix.
2. **Performance:** 15.65% Avg 3Y CAGR, 0.54 Avg Sharpe Ratio, and 84.36 top scorecard score (*Mirae Asset Large Cap Fund*), alongside an Alpha vs. Beta scatter plot and category NAV trends.
3. **Risk & Recommender:** -1.47% Avg 95% Historical VaR, -3.25% Worst 95% CVaR, 1.40K Avg Portfolio HHI (25 low-concentration funds), sector allocation donut (Banking at 19.18%), and an interactive Risk Profile recommender (`Conservative`, `Moderate`, `Aggressive`).
4. **Investors & Cohorts:** 5K investors, ₹352.16 Cr transaction volume, 6.17% SIP share, and 49.25% Mean Q+1 retention, with a quarterly cohort retention heatmap, state-wise volume, T30 (65.86%) vs. B30 (34.14%) split, and age-group distribution.

*A static preview is available in `Bluestock_MF_Dashboard report.pdf`.*

## Setup & Installation
```powershell
git clone [https://github.com/calwin2499/bluestock_mf_capstone.git](https://github.com/calwin2499/bluestock_mf_capstone.git)
cd bluestock_mf_capstone
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt