# Bluestock Mutual Fund Capstone

An end-to-end Data Engineering & Analytics project analyzing Indian Mutual Fund schemes (40 schemes, 10 datasets, and live NAV feeds via `mfapi.in`), covering ETL, SQLite star-schema modeling, exploratory data analysis, financial performance metrics, risk analytics, and a 4-page Power BI dashboard.

## Project Progress
- [x] **Day 1:** Project setup, raw CSV ingestion, AMFI validation, and live NAV fetch (`mfapi.in`)
- [x] **Day 2:** Data cleaning, SQLite star-schema database (`bluestock_mf.db`), 10 analytical SQL queries, and data dictionary
- [x] **Day 3:** Exploratory Data Analysis (EDA) — 16 charts & 10 key insights
- [x] **Day 4:** Fund Performance Analytics (CAGR, Sharpe, Sortino, Alpha/Beta, Max Drawdown, 0–100 Scorecard, Benchmark Comparison)
- [x] **Day 5:** Advanced Analytics & Risk Metrics (VaR/CVaR, Portfolio HHI, Investor Cohorts, Risk-Profiled Fund Recommender)
- [ ] **Day 6:** Interactive Power BI Dashboard (4 pages)
- [ ] **Day 7:** Final Report (PDF), Presentation (PPTX), and `v1.0` Release

## Setup & Installation
```powershell
git clone [https://github.com/calwin2499/bluestock_mf_capstone.git](https://github.com/calwin2499/bluestock_mf_capstone.git)
cd bluestock_mf_capstone
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt