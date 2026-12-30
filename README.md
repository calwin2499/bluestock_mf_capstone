# Bluestock Mutual Fund Capstone

An end-to-end Data Engineering & Analytics project analyzing Indian Mutual Fund schemes (40 schemes, 10 datasets, and live NAV feeds via `mfapi.in`), covering ETL, SQLite star-schema modeling, exploratory data analysis, financial performance metrics, tail-risk analytics, investor cohort retention, a 4-page Power BI dashboard, an executive PDF report, and a 12-slide presentation deck.

## Project Progress
- [x] **Day 1:** Project setup, raw CSV ingestion, AMFI validation, and live NAV fetch (`mfapi.in`)
- [x] **Day 2:** Data cleaning, SQLite star-schema database (`bluestock_mf.db`), 10 analytical SQL queries, and data dictionary
- [x] **Day 3:** Exploratory Data Analysis (EDA) — 16 charts & 10 key insights
- [x] **Day 4:** Fund Performance Analytics (CAGR, Sharpe, Sortino, Alpha/Beta, Max Drawdown, 0–100 Scorecard, Benchmark Comparison)
- [x] **Day 5:** Advanced Analytics & Risk Metrics (VaR/CVaR, Portfolio HHI, Investor Cohorts, Risk-Profiled Fund Recommender)
- [x] **Day 6:** Interactive Power BI Dashboard (4 pages) — `Bluestock_MF_Dashboard.pbix` & 4-page PDF report
- [x] **Day 7:** Final Report (PDF), Presentation (PPTX), and `v1.0` Release

## Deliverables & Artifacts
| Deliverable | Description | File |
| :--- | :--- | :--- |
| **Final Executive Report (PDF)** | 9-page publication-grade capstone report with embedded charts, star-schema inventory, Power BI preview & strategic recommendations | [Bluestock_MF_Final_Report.pdf](reports/Bluestock_MF_Final_Report.pdf) |
| **Executive Presentation (PPTX)** | 12-slide widescreen (16:9) deck styled to the Bluestock Deep Navy & Teal palette | [Bluestock_MF_Presentation.pptx](reports/Bluestock_MF_Presentation.pptx) |
| **Interactive Power BI Dashboard** | 4-page star-schema report (`Overview`, `Performance`, `Risk & Recommender`, `Investors & Cohorts`) with centralized `_Measures` DAX table | [Bluestock_MF_Dashboard.pbix](powerbi/Bluestock_MF_Dashboard.pbix) |
| **Power BI Static PDF Preview** | Exported 4-page static preview of the interactive Power BI report | [Bluestock_MF_Dashboard report.pdf](powerbi/Bluestock_MF_Dashboard%20report.pdf) |
| **SQLite Star-Schema Database** | Cleaned analytical warehouse (`dim_fund`, `dim_date`, and 9 fact tables) | `data/db/bluestock_mf.db` |
| **Data Dictionary & Build Guide** | Column definitions, DAX measures & Star-Schema relationship guide | [data_dictionary.md](data_dictionary.md) · [dashboard_build_guide.md](powerbi/dashboard_build_guide.md) |

## Key Findings
| Pillar | Headline Metrics | Analytical Highlight |
| :--- | :--- | :--- |
| **Industry Overview** | **₹62.74 Lakh Cr** Total AUM · **₹31K Cr** Monthly SIP · **9.35 Cr** Active Folios · **40** Schemes | Top AMCs: SBI MF (₹12.50L Cr), ICICI Prudential MF (₹10.74L Cr), HDFC MF (₹9.30L Cr) |
| **Fund Performance** | **15.65%** Avg 3Y CAGR · **0.54** Avg Sharpe Ratio · **40/40** Positive Alpha | Top Scorecard: *Mirae Asset Large Cap Fund* (**84.36/100**), followed by *ICICI Pru Midcap* & *HDFC Mid-Cap Opportunities* (**81.79**) |
| **Risk & Recommender** | **-1.47%** Avg 95% Hist. VaR · **-3.25%** Worst 95% CVaR · **1,403 (1.40K)** Avg HHI · **25** Low-Conc. Funds | Top Sectors: Banking (**19.18%**), IT (**13.40%**), Pharma (**11.98%**), Automobile (**9.52%**); 3-tier recommender (`Conservative`, `Moderate`, `Aggressive`) |
| **Investors & Cohorts** | **5,000** Investors · **₹352.16 Cr** Txn Volume · **6.17%** SIP Share (Vol) · **49.25%** Mean Q+1 Retention | `2024Q1` holds **70.92%** (Q+1) and **55.16%** (Q+5); T30 (**65.86%**) vs. B30 (**34.14%**); **26–35** leads volume (₹145.16 Cr) |

## Power BI Dashboard (`powerbi/Bluestock_MF_Dashboard.pbix`)
Built on a single-direction star schema (`dim_date`, `dim_fund`, and 8 fact tables in `powerbi/data/`) with zero many-to-many joins and a centralized `_Measures` DAX table:

1. **Overview:** Total AUM, YoY AUM Growth %, latest monthly SIP inflow, active folios, AMC AUM rankings, and yearly category net inflows.
2. **Performance:** Avg 1Y/3Y CAGR, Sharpe & Sortino ratios, Top Scorecard Score, Alpha vs. Beta scatter, and category NAV trends.
3. **Risk & Recommender:** Avg 95% Historical VaR, Worst 95% CVaR, Avg Portfolio HHI, sector allocation donut, and interactive 3-tier risk-profiled recommender.
4. **Investors & Cohorts:** Total investors, transaction volume, SIP share %, B30 city share %, quarterly cohort retention heatmap, and age/state distributions.

## Repository Structure
```text
Bluestock_mf_capstone/
├── data/
│   ├── raw/                        # 10 raw source CSVs & live NAV feeds
│   ├── processed/                  # Cleaned & engineered analytics CSVs + ETL logs
│   └── db/bluestock_mf.db          # SQLite star-schema warehouse (11 domain tables)
├── notebooks/                      # Days 1–5 Jupyter notebooks (ingestion → advanced analytics)
├── powerbi/
│   ├── Bluestock_MF_Dashboard.pbix
│   ├── Bluestock_MF_Dashboard report.pdf
│   ├── bluestock_theme.json        # Bluestock Deep Navy & Teal Power BI theme
│   ├── dax_measures.dax            # Copy-pasteable DAX measures by page
│   ├── dashboard_build_guide.md    # Star-schema & visual layout checklist
│   └── data/                       # Relationship-ready CSVs (dim_fund, dim_date, 8 facts)
├── reports/
│   ├── Bluestock_MF_Final_Report.pdf
│   ├── Bluestock_MF_Presentation.pptx
│   └── charts/                     # High-resolution EDA, performance & risk PNGs
├── scripts/
│   ├── data_ingestion.py           # Day 1 ingestion & validation
│   ├── live_nav_fetch.py           # Day 1 live NAV fetch via mfapi.in
│   ├── etl_pipeline.py             # Day 2 cleaning & SQLite load
│   ├── compute_metrics.py          # Day 4 CAGR, Sharpe, Sortino, Alpha/Beta & scorecard
│   ├── advanced_analytics.py       # Day 5 VaR/CVaR, HHI, cohorts & recommender
│   ├── prepare_powerbi_data.py     # Day 6 Power BI star-schema & theme generator
│   ├── generate_final_report.py    # Day 7 executive PDF report generator
│   └── generate_presentation.py    # Day 7 12-slide PPTX presentation generator
├── sql/
│   ├── schema.sql                  # SQLite DDL schema
│   └── queries.sql                 # 10 analytical SQL queries
├── data_dictionary.md
├── requirements.txt
└── README.md
```

## Setup & Installation
```powershell
git clone https://github.com/calwin2499/bluestock_mf_capstone.git
cd bluestock_mf_capstone
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Regenerating Day 7 Deliverables
```powershell
.\venv\Scripts\python.exe scripts/generate_final_report.py
.\venv\Scripts\python.exe scripts/generate_presentation.py
```

---
*Authored by **Calwin Fernandes** · Release `v1.0`*
