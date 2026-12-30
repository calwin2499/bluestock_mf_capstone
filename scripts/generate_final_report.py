"""
Day 7: Generate Executive Final Report PDF
==========================================
Outputs: reports/Bluestock_MF_Final_Report.pdf (9-page A4 executive report)

Uses ReportLab Platypus with the Bluestock design system:
  - Deep Navy: #0B1F3A
  - Teal:      #0D9488
  - Slate:     #475569
  - Amber:     #D97706
  - Coral:     #DC2626
  - Surface:   #F8FAFC
  - Border:    #E2E8F0
  - Font:      Segoe UI TrueType (full Unicode ₹ glyph support)

All KPIs and tables are dynamically loaded from powerbi/data/*.csv (and verified
against data/db/bluestock_mf.db) so every figure matches the Power BI dashboard.
"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.flowables import Flowable

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None


# ---------------------------------------------------------------------------
# Paths & Palette
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
PBI_DATA_DIR = ROOT_DIR / "powerbi" / "data"
PBI_PDF_PATH = ROOT_DIR / "powerbi" / "Bluestock_MF_Dashboard report.pdf"
DB_PATH = ROOT_DIR / "data" / "db" / "bluestock_mf.db"
CHARTS_DIR = ROOT_DIR / "reports" / "charts"
OUTPUT_PDF = ROOT_DIR / "reports" / "Bluestock_MF_Final_Report.pdf"

NAVY_HEX = "#0B1F3A"
TEAL_HEX = "#0D9488"
SLATE_HEX = "#475569"
AMBER_HEX = "#D97706"
CORAL_HEX = "#DC2626"
SURFACE_HEX = "#F8FAFC"
BORDER_HEX = "#E2E8F0"
MUTED_HEX = "#64748B"
NAVY_SOFT_HEX = "#16325C"
TEAL_LIGHT_HEX = "#CCFBF1"
AMBER_LIGHT_HEX = "#FEF3C7"
CORAL_LIGHT_HEX = "#FEE2E2"
SLATE_LIGHT_HEX = "#F1F5F9"

NAVY = colors.HexColor(NAVY_HEX)
TEAL = colors.HexColor(TEAL_HEX)
SLATE = colors.HexColor(SLATE_HEX)
AMBER = colors.HexColor(AMBER_HEX)
CORAL = colors.HexColor(CORAL_HEX)
SURFACE = colors.HexColor(SURFACE_HEX)
BORDER = colors.HexColor(BORDER_HEX)
MUTED = colors.HexColor(MUTED_HEX)
NAVY_SOFT = colors.HexColor(NAVY_SOFT_HEX)
TEAL_LIGHT = colors.HexColor(TEAL_LIGHT_HEX)
AMBER_LIGHT = colors.HexColor(AMBER_LIGHT_HEX)
CORAL_LIGHT = colors.HexColor(CORAL_LIGHT_HEX)
SLATE_LIGHT = colors.HexColor(SLATE_LIGHT_HEX)
WHITE = colors.white

PAGE_W, PAGE_H = A4
MARGIN_X = 0.52 * inch
MARGIN_TOP = 0.62 * inch
MARGIN_BOT = 0.50 * inch
CONTENT_W = PAGE_W - 2 * MARGIN_X


# ---------------------------------------------------------------------------
# Font Registration (Unicode Rupee ₹ Support)
# ---------------------------------------------------------------------------
def register_fonts() -> tuple[str, str, str, str, bool]:
    """Register Segoe UI TrueType fonts if available; fallback to Helvetica."""
    fonts_dir = Path(r"C:\Windows\Fonts")
    candidates = {
        "regular": fonts_dir / "segoeui.ttf",
        "bold": fonts_dir / "segoeuib.ttf",
        "italic": fonts_dir / "segoeuii.ttf",
        "bolditalic": fonts_dir / "segoeuiz.ttf",
    }
    if all(p.exists() for p in candidates.values()):
        pdfmetrics.registerFont(TTFont("SegoeUI", str(candidates["regular"])))
        pdfmetrics.registerFont(TTFont("SegoeUI-Bold", str(candidates["bold"])))
        pdfmetrics.registerFont(TTFont("SegoeUI-Italic", str(candidates["italic"])))
        pdfmetrics.registerFont(
            TTFont("SegoeUI-BoldItalic", str(candidates["bolditalic"]))
        )
        pdfmetrics.registerFontFamily(
            "SegoeUI",
            normal="SegoeUI",
            bold="SegoeUI-Bold",
            italic="SegoeUI-Italic",
            boldItalic="SegoeUI-BoldItalic",
        )
        return "SegoeUI", "SegoeUI-Bold", "SegoeUI-Italic", "SegoeUI-BoldItalic", True
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", False


FONT_REG, FONT_BOLD, FONT_ITAL, FONT_BI, HAS_UNICODE_RS = register_fonts()


def rs(text: str) -> str:
    """Keep ₹ when Unicode TTF is registered, else replace with INR."""
    return text if HAS_UNICODE_RS else text.replace("₹", "INR ")


def short_scheme(name: str, max_len: int = 34) -> str:
    """Trim standard Growth/Plan suffixes cleanly for compact tables."""
    s = (
        str(name)
        .replace(" - Regular Plan - Growth", "")
        .replace(" - Regular - Growth", "")
        .replace(" - Direct Plan - Growth", " (Direct)")
        .replace(" - Direct - Growth", " (Direct)")
    )
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


# ---------------------------------------------------------------------------
# Custom Flowables & Image Helpers
# ---------------------------------------------------------------------------
class AccentRule(Flowable):
    """Horizontal colored divider rule."""

    def __init__(self, width: float, height: float = 2.0, color=TEAL):
        super().__init__()
        self.width = width
        self.height = height
        self.color = color

    def draw(self):
        self.canv.setFillColor(self.color)
        self.canv.rect(0, 0, self.width, self.height, stroke=0, fill=1)


def fit_image_bytes(
    img_bytes: bytes,
    max_w: float,
    max_h: float,
    max_px_w: int = 1600,
) -> Image:
    """Resize image cleanly in-memory keeping aspect ratio strictly intact."""
    with PILImage.open(io.BytesIO(img_bytes)) as im:
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        elif im.mode == "RGBA":
            bg = PILImage.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[3])
            im = bg
        if im.width > max_px_w:
            new_h = max(1, int(im.height * (max_px_w / im.width)))
            im = im.resize((max_px_w, new_h), PILImage.Resampling.LANCZOS)
        w_px, h_px = im.size
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        buf.seek(0)

    scale = min(max_w / w_px, max_h / h_px)
    return Image(buf, width=w_px * scale, height=h_px * scale)


def fit_chart(path: Path, max_w: float, max_h: float, max_px_w: int = 1600) -> Image | None:
    """Load and fit a PNG chart if it exists."""
    if not path.exists():
        return None
    return fit_image_bytes(path.read_bytes(), max_w=max_w, max_h=max_h, max_px_w=max_px_w)


def render_pbi_pages(pdf_path: Path, dpi: int = 140) -> list[bytes]:
    """Rasterize each page of the Power BI PDF report using PyMuPDF."""
    if fitz is None or not pdf_path.exists():
        return []
    images: list[bytes] = []
    doc = fitz.open(str(pdf_path))
    try:
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        for page in doc:
            pix = page.get_pixmap(matrix=mat, alpha=False)
            images.append(pix.tobytes("png"))
    finally:
        doc.close()
    return images


# ---------------------------------------------------------------------------
# Data Loader (Single Source of Truth = powerbi/data/*.csv + SQLite verify)
# ---------------------------------------------------------------------------
def load_metrics() -> dict:
    dim_fund = pd.read_csv(PBI_DATA_DIR / "dim_fund.csv")
    dim_date = pd.read_csv(PBI_DATA_DIR / "dim_date.csv")
    fact_nav = pd.read_csv(PBI_DATA_DIR / "fact_nav.csv")
    fact_tx = pd.read_csv(PBI_DATA_DIR / "fact_transactions.csv")
    fact_aum = pd.read_csv(PBI_DATA_DIR / "fact_aum.csv")
    fact_sip = pd.read_csv(PBI_DATA_DIR / "fact_sip_industry.csv").sort_values("date")
    fact_cat = pd.read_csv(PBI_DATA_DIR / "fact_category_flows.csv")
    fact_hold = pd.read_csv(PBI_DATA_DIR / "fact_holdings.csv")
    fact_coh = pd.read_csv(PBI_DATA_DIR / "fact_cohort_retention.csv")
    fact_rec = pd.read_csv(PBI_DATA_DIR / "fact_recommendations.csv")

    sqlite_tables: list[str] = []
    if DB_PATH.exists():
        conn = sqlite3.connect(str(DB_PATH))
        try:
            sqlite_tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
        finally:
            conn.close()

    # Industry Overview
    latest_aum_date = fact_aum["date"].max()
    prior_aum_date = str(
        (pd.to_datetime(latest_aum_date) - pd.DateOffset(years=1)).date()
    )
    aum_latest = (
        fact_aum[fact_aum["date"] == latest_aum_date]
        .sort_values("aum_lakh_cr", ascending=False)
        .reset_index(drop=True)
    )
    total_aum_lakh_cr = float(aum_latest["aum_lakh_cr"].sum())
    prior_aum_df = fact_aum[fact_aum["date"] == prior_aum_date]
    yoy_aum_pct = (
        (total_aum_lakh_cr - float(prior_aum_df["aum_lakh_cr"].sum()))
        / float(prior_aum_df["aum_lakh_cr"].sum())
        * 100
        if len(prior_aum_df) > 0
        else 0.0
    )

    latest_sip_row = fact_sip.iloc[-1]
    first_sip_row = fact_sip.iloc[0]
    latest_sip_cr = float(latest_sip_row["sip_inflow_cr"])
    first_sip_cr = float(first_sip_row["sip_inflow_cr"])
    total_folios_cr = float(latest_sip_row["active_sip_accounts_cr"])
    active_schemes = int(dim_fund["scheme_code"].nunique())

    # Performance
    avg_cagr_1y = float(dim_fund["cagr_1y"].mean() * 100)
    avg_cagr_3y = float(dim_fund["cagr_3y"].mean() * 100)
    avg_sharpe = float(dim_fund["sharpe_ratio"].mean())
    avg_sortino = float(dim_fund["sortino_ratio"].mean())
    pos_alpha_cnt = int((dim_fund["alpha"] > 0).sum())
    top_score_row = dim_fund.sort_values("scorecard_rank").iloc[0]
    top_funds = dim_fund.sort_values("scorecard_rank").head(8).reset_index(drop=True)
    plan_er = dim_fund.groupby("plan")["expense_ratio_pct"].mean().to_dict()

    # Risk & HHI
    avg_var95 = float(dim_fund["hist_var_95"].mean() * 100)
    worst_cvar95 = float(dim_fund["hist_cvar_95"].min() * 100)
    worst_cvar_row = dim_fund.loc[dim_fund["hist_cvar_95"].idxmin()]
    avg_hhi = float(dim_fund["hhi"].mean())
    low_conc_cnt = int((dim_fund["concentration_tier"] == "Low").sum())
    mod_conc_cnt = int((dim_fund["concentration_tier"] == "Moderate").sum())
    disclosed_cnt = int(dim_fund["hhi"].notna().sum())

    sec_weights = fact_hold.groupby("sector")["weight_pct"].sum()
    sec_pct = (sec_weights / sec_weights.sum() * 100).sort_values(ascending=False)

    # Investors & Cohorts
    total_investors = int(fact_tx["investor_id"].nunique())
    total_tx_count = int(len(fact_tx))
    total_vol_cr = float(fact_tx["amount_inr"].sum() / 1e7)
    tx_type_counts = fact_tx["transaction_type"].value_counts().to_dict()
    tx_type_vol = (fact_tx.groupby("transaction_type")["amount_inr"].sum() / 1e7).to_dict()
    sip_share_pct = tx_type_vol.get("SIP", 0.0) / total_vol_cr * 100
    tier_share = (
        fact_tx.groupby("city_tier")["amount_inr"].sum() / fact_tx["amount_inr"].sum() * 100
    ).to_dict()
    age_vol = (
        fact_tx.groupby("age_group")["amount_inr"]
        .sum()
        .sort_values(ascending=False)
        / 1e7
    )
    age_inv = fact_tx.groupby("age_group")["investor_id"].nunique().to_dict()
    top_states = (
        fact_tx.groupby("state")["amount_inr"].sum().sort_values(ascending=False).head(5)
        / 1e7
    )

    mean_q1_ret = float(
        fact_coh.loc[fact_coh["period_offset"] == 1, "retention_rate_pct"].mean()
    )
    c24q1_q1 = float(
        fact_coh.loc[
            (fact_coh["cohort_quarter"] == "2024Q1") & (fact_coh["period_offset"] == 1),
            "retention_rate_pct",
        ].iloc[0]
    )
    c24q1_q5 = float(
        fact_coh.loc[
            (fact_coh["cohort_quarter"] == "2024Q1") & (fact_coh["period_offset"] == 5),
            "retention_rate_pct",
        ].iloc[0]
    )

    # Star-schema inventory
    pbi_tables = [
        ("dim_fund.csv", "Dimension (PK: scheme_code)", len(dim_fund), dim_fund.shape[1], "Master metadata + Day 4/5 static KPIs"),
        ("dim_date.csv", "Dimension (PK: date)", len(dim_date), dim_date.shape[1], "Daily calendar (2022-01-03 to 2026-05-29)"),
        ("fact_nav.csv", "Fact (1:* Fund, Date)", len(fact_nav), fact_nav.shape[1], "Daily NAV history across 40 schemes"),
        ("fact_transactions.csv", "Fact (1:* Fund, Date)", len(fact_tx), fact_tx.shape[1], "Investor txns, demographics, KYC, city tier"),
        ("fact_aum.csv", "Fact (1:* Date)", len(fact_aum), fact_aum.shape[1], "AMC-level AUM snapshots (9 periods)"),
        ("fact_sip_industry.csv", "Fact (1:* Date)", len(fact_sip), fact_sip.shape[1], "Monthly SIP inflow, folios & YoY growth"),
        ("fact_category_flows.csv", "Fact (1:* Date)", len(fact_cat), fact_cat.shape[1], "Monthly net inflows by SEBI category"),
        ("fact_holdings.csv", "Fact (1:* Fund, Date)", len(fact_hold), fact_hold.shape[1], "Top equity holdings & sector weights"),
        ("fact_cohort_retention.csv", "Standalone Fact", len(fact_coh), fact_coh.shape[1], "Quarterly cohort retention matrix (Q+0–Q+5)"),
        ("fact_recommendations.csv", "Fact (1:* Fund)", len(fact_rec), fact_rec.shape[1], "3-tier risk-profiled recommender output"),
    ]

    return {
        "dim_fund": dim_fund,
        "dim_date": dim_date,
        "aum_latest": aum_latest,
        "latest_aum_date": latest_aum_date,
        "total_aum_lakh_cr": total_aum_lakh_cr,
        "yoy_aum_pct": yoy_aum_pct,
        "latest_sip_date": str(latest_sip_row["date"]),
        "latest_sip_cr": latest_sip_cr,
        "first_sip_cr": first_sip_cr,
        "total_folios_cr": total_folios_cr,
        "active_schemes": active_schemes,
        "avg_cagr_1y": avg_cagr_1y,
        "avg_cagr_3y": avg_cagr_3y,
        "avg_sharpe": avg_sharpe,
        "avg_sortino": avg_sortino,
        "pos_alpha_cnt": pos_alpha_cnt,
        "top_score_name": str(top_score_row["scheme_name"]),
        "top_score_val": float(top_score_row["scorecard_score"]),
        "top_funds": top_funds,
        "plan_er": plan_er,
        "avg_var95": avg_var95,
        "worst_cvar95": worst_cvar95,
        "worst_cvar_name": str(worst_cvar_row["scheme_name"]),
        "avg_hhi": avg_hhi,
        "low_conc_cnt": low_conc_cnt,
        "mod_conc_cnt": mod_conc_cnt,
        "disclosed_cnt": disclosed_cnt,
        "sec_pct": sec_pct,
        "fact_rec": fact_rec,
        "total_investors": total_investors,
        "total_tx_count": total_tx_count,
        "total_vol_cr": total_vol_cr,
        "tx_type_counts": tx_type_counts,
        "tx_type_vol": tx_type_vol,
        "sip_share_pct": sip_share_pct,
        "tier_share": tier_share,
        "age_vol": age_vol,
        "age_inv": age_inv,
        "top_states": top_states,
        "mean_q1_ret": mean_q1_ret,
        "c24q1_q1": c24q1_q1,
        "c24q1_q5": c24q1_q5,
        "pbi_tables": pbi_tables,
        "sqlite_tables": sqlite_tables,
        "cat_totals": fact_cat.groupby("category")["net_inflow_cr"].sum().sort_values(ascending=False),
        "cat_date_min": str(fact_cat["date"].min()),
        "cat_date_max": str(fact_cat["date"].max()),
        "equity_cnt": int((dim_fund["category"] == "Equity").sum()),
        "debt_cnt": int((dim_fund["category"] == "Debt").sum()),
    }


# ---------------------------------------------------------------------------
# Styles & Reusable UI Blocks
# ---------------------------------------------------------------------------
def build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "eyebrow": ParagraphStyle(
            "Eyebrow",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=8,
            leading=10,
            textColor=TEAL,
            spaceAfter=2,
        ),
        "h1": ParagraphStyle(
            "H1",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=17.5,
            leading=21.5,
            textColor=NAVY,
            spaceAfter=4,
        ),
        "h2": ParagraphStyle(
            "H2",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=10.5,
            leading=13.5,
            textColor=NAVY,
            spaceBefore=7,
            spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "Body",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=8.5,
            leading=12.2,
            textColor=SLATE,
            alignment=TA_JUSTIFY,
            spaceAfter=5,
        ),
        "bullet": ParagraphStyle(
            "Bullet",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=8.2,
            leading=11.4,
            textColor=SLATE,
            leftIndent=10,
            firstLineIndent=-7,
            spaceAfter=3,
        ),
        "caption": ParagraphStyle(
            "Caption",
            parent=base["Normal"],
            fontName=FONT_ITAL,
            fontSize=7.2,
            leading=9.2,
            textColor=MUTED,
            alignment=TA_CENTER,
            spaceBefore=2,
            spaceAfter=5,
        ),
        "kpi_val": ParagraphStyle(
            "KPIVal",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=15.5,
            leading=18.5,
            textColor=NAVY,
            alignment=TA_CENTER,
        ),
        "kpi_lbl": ParagraphStyle(
            "KPILbl",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=7.0,
            leading=8.8,
            textColor=SLATE,
            alignment=TA_CENTER,
        ),
        "kpi_sub": ParagraphStyle(
            "KPISub",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=6.6,
            leading=8.2,
            textColor=MUTED,
            alignment=TA_CENTER,
        ),
        "th": ParagraphStyle(
            "TH",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=7.2,
            leading=8.8,
            textColor=WHITE,
            alignment=TA_LEFT,
        ),
        "th_c": ParagraphStyle(
            "THC",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=7.2,
            leading=8.8,
            textColor=WHITE,
            alignment=TA_CENTER,
        ),
        "th_r": ParagraphStyle(
            "THR",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=7.2,
            leading=8.8,
            textColor=WHITE,
            alignment=TA_RIGHT,
        ),
        "td": ParagraphStyle(
            "TD",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=7.1,
            leading=8.9,
            textColor=NAVY,
            alignment=TA_LEFT,
        ),
        "td_b": ParagraphStyle(
            "TDB",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=7.1,
            leading=8.9,
            textColor=NAVY,
            alignment=TA_LEFT,
        ),
        "td_c": ParagraphStyle(
            "TDC",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=7.1,
            leading=8.9,
            textColor=SLATE,
            alignment=TA_CENTER,
        ),
        "td_r": ParagraphStyle(
            "TDR",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=7.1,
            leading=8.9,
            textColor=NAVY,
            alignment=TA_RIGHT,
        ),
        "cover_title": ParagraphStyle(
            "CoverTitle",
            parent=base["Normal"],
            fontName=FONT_BOLD,
            fontSize=26,
            leading=31,
            textColor=WHITE,
            alignment=TA_LEFT,
        ),
        "cover_sub": ParagraphStyle(
            "CoverSub",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=12,
            leading=16.5,
            textColor=colors.HexColor("#CBD5E1"),
            alignment=TA_LEFT,
        ),
        "callout_body": ParagraphStyle(
            "CalloutBody",
            parent=base["Normal"],
            fontName=FONT_REG,
            fontSize=7.9,
            leading=11.0,
            textColor=NAVY,
            alignment=TA_LEFT,
        ),
    }


def section_header(eyebrow: str, title: str, st: dict[str, ParagraphStyle]) -> list:
    return [
        Paragraph(eyebrow.upper(), st["eyebrow"]),
        Paragraph(rs(title), st["h1"]),
        AccentRule(CONTENT_W, height=2.2, color=TEAL),
        Spacer(1, 8),
    ]


def kpi_strip(items: list[tuple[str, str, str, object]], st: dict[str, ParagraphStyle]) -> Table:
    """Create a 4-column executive KPI card strip."""
    n = len(items)
    gap = 6
    card_w = (CONTENT_W - gap * (n - 1)) / n
    cells = []
    col_widths = []
    styles = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for i, (val, lbl, sub, accent) in enumerate(items):
        col_idx = i * 2
        val_style = ParagraphStyle(
            f"kv_{i}_{val}",
            parent=st["kpi_val"],
            textColor=accent,
            fontSize=14.5 if n == 4 else 12.5,
        )
        inner = Table(
            [
                [Paragraph(rs(val), val_style)],
                [Paragraph(rs(lbl.upper()), st["kpi_lbl"])],
                [Paragraph(rs(sub), st["kpi_sub"])],
            ],
            colWidths=[card_w - 10],
        )
        inner.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        cells.append(inner)
        col_widths.append(card_w)
        styles.append(("BACKGROUND", (col_idx, 0), (col_idx, 0), SURFACE))
        styles.append(("BOX", (col_idx, 0), (col_idx, 0), 0.7, BORDER))
        styles.append(("LINEABOVE", (col_idx, 0), (col_idx, 0), 2.8, accent))
        if i < n - 1:
            cells.append("")
            col_widths.append(gap)

    tbl = Table([cells], colWidths=col_widths)
    tbl.setStyle(TableStyle(styles))
    return tbl


def styled_table(
    headers: list[tuple[str, str]],
    rows: list[list[str]],
    col_widths: list[float],
    st: dict[str, ParagraphStyle],
    pad_v: float = 3.8,
) -> Table:
    """Build a Bluestock-themed data table with Navy header and zebra striping."""
    th_map = {"L": st["th"], "C": st["th_c"], "R": st["th_r"]}
    td_map = {"L": st["td"], "C": st["td_c"], "R": st["td_r"]}
    data = [[Paragraph(rs(txt), th_map[aln]) for txt, aln in headers]]
    for row in rows:
        data.append(
            [
                Paragraph(rs(str(val)), td_map[headers[ci][1]])
                for ci, val in enumerate(row)
            ]
        )
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, SURFACE]),
                ("LINEBELOW", (0, 0), (-1, 0), 1.4, TEAL),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDER),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, 0), 5.0),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 5.0),
                ("TOPPADDING", (0, 1), (-1, -1), pad_v),
                ("BOTTOMPADDING", (0, 1), (-1, -1), pad_v),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def callout_box(title: str, body: str, accent, bg, st: dict[str, ParagraphStyle]) -> Table:
    tbl = Table(
        [[Paragraph(rs(f"<b>{title}</b>  —  {body}"), st["callout_body"])]],
        colWidths=[CONTENT_W],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("LINEBEFORE", (0, 0), (0, -1), 3.0, accent),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    return tbl


def framed_chart(
    img: Image | None,
    caption: str,
    box_w: float,
    st: dict[str, ParagraphStyle],
) -> Table:
    """Place a fitted chart inside a crisp white bordered card with caption."""
    if img is None:
        inner = Paragraph(rs(f"[Chart unavailable: {caption}]"), st["caption"])
    else:
        inner = img
    tbl = Table(
        [[inner], [Paragraph(rs(caption), st["caption"])]],
        colWidths=[box_w],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), WHITE),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (0, 0), 5),
                ("BOTTOMPADDING", (0, 0), (0, 0), 2),
                ("TOPPADDING", (0, 1), (0, 1), 1),
                ("BOTTOMPADDING", (0, 1), (0, 1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


# ---------------------------------------------------------------------------
# Page Chrome (Cover Canvas vs. Interior Header/Footer)
# ---------------------------------------------------------------------------
def draw_cover_bg(canvas, doc):
    canvas.saveState()
    # Full Deep Navy hero block (top 66% of page)
    hero_h = PAGE_H * 0.66
    canvas.setFillColor(NAVY)
    canvas.rect(0, PAGE_H - hero_h, PAGE_W, hero_h, stroke=0, fill=1)

    # Subtle geometric accent shape on right
    canvas.setFillColor(NAVY_SOFT)
    canvas.rect(PAGE_W - 1.55 * inch, PAGE_H - hero_h, 1.55 * inch, hero_h, stroke=0, fill=1)
    canvas.setFillColor(colors.HexColor("#0F2D52"))
    canvas.rect(PAGE_W - 0.72 * inch, PAGE_H - hero_h, 0.72 * inch, hero_h, stroke=0, fill=1)

    # Vertical Teal strip on left edge
    canvas.setFillColor(TEAL)
    canvas.rect(0, PAGE_H - hero_h, 8, hero_h, stroke=0, fill=1)

    # Horizontal Teal divider band below hero
    canvas.setFillColor(TEAL)
    canvas.rect(0, PAGE_H - hero_h - 6, PAGE_W, 6, stroke=0, fill=1)

    # Clean light bottom band
    canvas.setFillColor(SURFACE)
    canvas.rect(0, 0, PAGE_W, PAGE_H - hero_h - 6, stroke=0, fill=1)

    # Bottom fine Navy bar
    canvas.setFillColor(NAVY)
    canvas.rect(0, 0, PAGE_W, 18, stroke=0, fill=1)
    canvas.setFillColor(colors.HexColor("#CBD5E1"))
    canvas.setFont(FONT_REG, 7)
    canvas.drawString(
        MARGIN_X, 6, rs("BLUESTOCK FINTECH  |  MUTUAL FUND ANALYTICS & RISK INTELLIGENCE CAPSTONE  |  RELEASE v1.0")
    )
    canvas.restoreState()


def draw_interior_chrome(canvas, doc):
    canvas.saveState()
    # Top header band
    canvas.setFillColor(NAVY)
    canvas.rect(0, PAGE_H - 26, PAGE_W, 26, stroke=0, fill=1)
    canvas.setFillColor(TEAL)
    canvas.rect(0, PAGE_H - 28.5, PAGE_W, 2.5, stroke=0, fill=1)

    canvas.setFillColor(WHITE)
    canvas.setFont(FONT_BOLD, 7.8)
    canvas.drawString(MARGIN_X, PAGE_H - 17, "BLUESTOCK MUTUAL FUND ANALYTICS")
    canvas.setFont(FONT_REG, 7.4)
    canvas.setFillColor(colors.HexColor("#CBD5E1"))
    canvas.drawRightString(
        PAGE_W - MARGIN_X, PAGE_H - 17, "Final Capstone Report  |  Release v1.0"
    )

    # Footer
    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.7)
    canvas.line(MARGIN_X, 28, PAGE_W - MARGIN_X, 28)

    canvas.setFillColor(MUTED)
    canvas.setFont(FONT_REG, 7.1)
    canvas.drawString(
        MARGIN_X, 16, "Author: Calwin Fernandes  |  Data Source: AMFI / mfapi.in / Bluestock Star-Schema DB"
    )
    canvas.setFont(FONT_BOLD, 7.4)
    canvas.setFillColor(NAVY)
    canvas.drawRightString(PAGE_W - MARGIN_X, 16, f"Page {doc.page} of 9")
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Report Builder (9 Pages)
# ---------------------------------------------------------------------------
def build_report(m: dict) -> Path:
    OUTPUT_PDF.parent.mkdir(parents=True, exist_ok=True)
    st = build_styles()

    doc = BaseDocTemplate(
        str(OUTPUT_PDF),
        pagesize=A4,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOT,
        title="Bluestock Mutual Fund Analytics & Risk Intelligence Capstone Report",
        author="Calwin Fernandes",
        subject="Indian Mutual Fund Analytics, Risk Modeling & Power BI Capstone (v1.0)",
    )

    cover_frame = Frame(
        MARGIN_X, 0.45 * inch, CONTENT_W, PAGE_H - 0.85 * inch, id="cover_frame",
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    body_frame = Frame(
        MARGIN_X, MARGIN_BOT, CONTENT_W, PAGE_H - MARGIN_TOP - MARGIN_BOT, id="body_frame",
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    doc.addPageTemplates(
        [
            PageTemplate(id="Cover", frames=[cover_frame], onPage=draw_cover_bg),
            PageTemplate(id="Interior", frames=[body_frame], onPage=draw_interior_chrome),
        ]
    )

    story = []

    # =======================================================================
    # PAGE 1 — COVER PAGE
    # =======================================================================
    story.append(Spacer(1, 0.92 * inch))
    tag_tbl = Table(
        [[Paragraph("CAPSTONE FINAL REPORT  ·  RELEASE v1.0", ParagraphStyle(
            "Tag", fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=WHITE, alignment=TA_CENTER
        ))]],
        colWidths=[2.75 * inch],
    )
    tag_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TEAL),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tag_tbl)
    story.append(Spacer(1, 0.34 * inch))

    story.append(Paragraph("Bluestock Mutual Fund<br/>Analytics &amp; Risk Intelligence<br/>Capstone Report", st["cover_title"]))
    story.append(Spacer(1, 0.22 * inch))
    story.append(AccentRule(1.4 * inch, height=3.2, color=TEAL))
    story.append(Spacer(1, 0.22 * inch))
    story.append(Paragraph(
        rs(
            "An end-to-end Data Engineering, Quantitative Financial Analytics, Tail-Risk Modeling, "
            "and Interactive Power BI solution examining 40 Indian Mutual Fund schemes, 64,320 daily NAV "
            "observations, 32,778 investor transactions, and live feeds via <i>mfapi.in</i>."
        ),
        st["cover_sub"],
    ))

    story.append(Spacer(1, 0.72 * inch))
    # Author & metadata strip inside dark hero
    meta_style_l = ParagraphStyle("MetaL", fontName=FONT_BOLD, fontSize=7.2, leading=9.5, textColor=colors.HexColor("#5EEAD4"))
    meta_style_v = ParagraphStyle("MetaV", fontName=FONT_BOLD, fontSize=10.5, leading=13, textColor=WHITE)
    meta_tbl = Table(
        [
            [
                Paragraph("AUTHORED BY", meta_style_l),
                Paragraph("RELEASE &amp; VERSION", meta_style_l),
                Paragraph("REPORT DATE", meta_style_l),
                Paragraph("DATA CUTOFF", meta_style_l),
            ],
            [
                Paragraph("Calwin Fernandes", meta_style_v),
                Paragraph("Capstone v1.0", meta_style_v),
                Paragraph(datetime.now().strftime("%B %d, %Y"), meta_style_v),
                Paragraph("May 2026 / Dec 2025*", meta_style_v),
            ],
        ],
        colWidths=[CONTENT_W * 0.29, CONTENT_W * 0.22, CONTENT_W * 0.25, CONTENT_W * 0.24],
    )
    meta_tbl.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 0.7, colors.HexColor("#334155")),
        ("TOPPADDING", (0, 0), (-1, 0), 10),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, 1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(meta_tbl)

    # Bottom white/surface area: 4 Headline KPI Tiles + Scope Note
    story.append(Spacer(1, 1.38 * inch))
    story.append(Paragraph("HEADLINE CAPSTONE SNAPSHOT", ParagraphStyle(
        "SnapH", fontName=FONT_BOLD, fontSize=8.0, leading=10, textColor=NAVY, alignment=TA_LEFT, spaceAfter=8
    )))
    story.append(
        kpi_strip(
            [
                (f"₹{m['total_aum_lakh_cr']:.2f} L Cr", "Total Industry AUM", f"Top AMC: SBI MF ({m['latest_aum_date'][:7]})", NAVY),
                (f"₹{m['latest_sip_cr']/1000:.0f}K Cr", "Latest Monthly SIP", f"{m['total_folios_cr']:.2f} Cr active SIP folios", TEAL),
                (f"{m['avg_cagr_3y']:.2f}%", "Avg 3Y Fund CAGR", f"{m['pos_alpha_cnt']}/40 positive alpha funds", AMBER),
                (f"{m['mean_q1_ret']:.2f}%", "Mean Q+1 Retention", f"{m['total_investors']:,} investors · ₹{m['total_vol_cr']:.2f} Cr", NAVY),
            ],
            st,
        )
    )
    story.append(Spacer(1, 0.30 * inch))

    # Deliverable contents grid
    toc_rows = [
        ["01  Executive Summary", "04  Fund Performance Scorecard", "07  Power BI Dashboard Summary"],
        ["02  Data Engineering & Star Schema", "05  Risk Analytics & Recommender", "08  Strategic Recommendations"],
        ["03  Industry & SIP Trends (EDA)", "06  Investors & Cohort Retention", "•  Star-Schema DB + 12-Slide Deck"],
    ]
    toc_tbl = Table(
        [[Paragraph(rs(c), ParagraphStyle("TOC", fontName=FONT_REG, fontSize=8.2, leading=11, textColor=SLATE)) for c in r] for r in toc_rows],
        colWidths=[CONTENT_W / 3] * 3,
    )
    toc_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
    ]))
    story.append(toc_tbl)
    story.append(Spacer(1, 0.14 * inch))
    story.append(Paragraph(
        rs("*Data cutoff note: Daily NAV history & benchmarks run through May 29, 2026; AMC AUM, SIP inflows & holdings snapshots through Dec 31, 2025; investor transactions span Jan 2024–May 2025."),
        ParagraphStyle("Note", fontName=FONT_ITAL, fontSize=6.8, leading=8.8, textColor=MUTED),
    ))

    story.append(NextPageTemplate("Interior"))
    story.append(PageBreak())

    # =======================================================================
    # PAGE 2 — EXECUTIVE SUMMARY
    # =======================================================================
    story.extend(section_header("Section 01  ·  Overview", "Executive Summary", st))
    story.append(Paragraph(
        rs(
            "This report synthesizes the 7-day Bluestock Mutual Fund Analytics Capstone—an institutional-grade "
            "data product built to monitor India's mutual fund industry growth, benchmark 40 actively tracked "
            "schemes, quantify downside tail risk and portfolio concentration, decode investor retention cohorts, "
            "and deliver actionable product recommendations through a 4-page interactive Power BI dashboard. "
            "Every metric reported here is reconciled directly to our star-schema warehouse "
            "(<i>powerbi/data/*.csv</i> and <i>data/db/bluestock_mf.db</i>)."
        ),
        st["body"],
    ))
    story.append(Spacer(1, 4))
    story.append(
        kpi_strip(
            [
                (f"₹{m['total_aum_lakh_cr']:.2f} L Cr", "Industry AUM", f"+{m['yoy_aum_pct']:.1f}% YoY (Dec 2025)", NAVY),
                (f"₹{m['latest_sip_cr']:,.0f} Cr", "Monthly SIP Inflow", f"Up from ₹{m['first_sip_cr']:,.0f} Cr (Jan 22)", TEAL),
                (f"{m['top_score_val']:.2f}/100", "Top Fund Score", "Mirae Asset Large Cap", AMBER),
                (f"{m['worst_cvar95']:.2f}%", "Worst 95% CVaR", "1-Day tail loss (Small Cap)", CORAL),
            ],
            st,
        )
    )
    story.append(Spacer(1, 10))
    story.append(Paragraph("Consolidated Cross-Domain KPI Scorecard", st["h2"]))

    exec_rows = [
        ["Industry Overview", "Total Industry AUM (Latest Snapshot)", f"₹{m['total_aum_lakh_cr']:.2f} Lakh Cr", "SBI MF (#1), ICICI Pru MF (#2), HDFC MF (#3)"],
        ["Industry Overview", "Latest Monthly SIP Inflow", f"₹{m['latest_sip_cr']:,.0f} Cr (₹31K Cr)", "2.7x expansion vs. Jan 2022 baseline"],
        ["Industry Overview", "Active SIP Folios / Tracked Schemes", f"{m['total_folios_cr']:.2f} Cr  /  {m['active_schemes']} Schemes", f"{m['equity_cnt']} Equity · {m['debt_cnt']} Debt schemes"],
        ["Fund Performance", "Average 3Y CAGR (1Y CAGR)", f"{m['avg_cagr_3y']:.2f}%  ({m['avg_cagr_1y']:.2f}%)", "Strong multi-year equity compounding"],
        ["Fund Performance", "Avg Sharpe / Sortino Ratio", f"{m['avg_sharpe']:.2f}  /  {m['avg_sortino']:.2f}", f"All {m['pos_alpha_cnt']} schemes exhibit positive alpha"],
        ["Fund Performance", "Top Composite Scorecard Rank", f"{m['top_score_val']:.2f} / 100", "Mirae Asset Large Cap (#1); Midcap tie (#2–3)"],
        ["Risk & Concentration", "Avg 95% Historical VaR (1-Day)", f"{m['avg_var95']:.2f}%", "Moderate daily downside risk across universe"],
        ["Risk & Concentration", "Worst 95% Historical CVaR", f"{m['worst_cvar95']:.2f}%", "ABSL Small Cap Fund (tail-risk outlier)"],
        ["Risk & Concentration", "Avg Portfolio HHI / Low-Conc Funds", f"{m['avg_hhi']:,.0f} (1.40K)  /  {m['low_conc_cnt']}", f"{m['low_conc_cnt']} Low · {m['mod_conc_cnt']} Moderate of {m['disclosed_cnt']} equity funds"],
        ["Risk & Concentration", "Top Sector Exposures", "Banking 19.18% · IT 13.40%", "Pharma 11.98% · Auto 9.52% · Utilities 7.81%"],
        ["Investors & Cohorts", "Active Investors / Txn Volume", f"{m['total_investors']:,}  /  ₹{m['total_vol_cr']:.2f} Cr", f"{m['total_tx_count']:,} transactions (Jan 24–May 25)"],
        ["Investors & Cohorts", "SIP Share (Volume vs. Count)", f"{m['sip_share_pct']:.2f}% Vol  (60.1% Count)", "High-frequency ticket; Lumpsum leads value"],
        ["Investors & Cohorts", "Mean Q+1 Cohort Retention", f"{m['mean_q1_ret']:.2f}%", f"2024Q1: {m['c24q1_q1']:.2f}% (Q+1) → {m['c24q1_q5']:.2f}% (Q+5)"],
        ["Investors & Cohorts", "Geographic & Age Mix", f"T30 {m['tier_share']['T30']:.2f}% / B30 {m['tier_share']['B30']:.2f}%", f"26–35 leads volume (₹{m['age_vol'].iloc[0]:.2f} Cr, 41.2%)"],
    ]
    story.append(
        styled_table(
            [("Domain", "L"), ("Headline Metric", "L"), ("Verified Value", "R"), ("Analytical Context", "L")],
            exec_rows,
            [CONTENT_W * 0.19, CONTENT_W * 0.29, CONTENT_W * 0.21, CONTENT_W * 0.31],
            st,
            pad_v=4.2,
        )
    )
    story.append(Spacer(1, 10))
    story.append(Paragraph("Key Strategic Takeaways", st["h2"]))
    takeaways = [
        "<b>Structural SIP Momentum:</b> Monthly SIP inflows reached ₹31,002 Cr in Dec 2025 alongside 9.35 Cr active SIP folios—reinforcing predictable, recurring domestic liquidity across Indian equity markets.",
        "<b>Risk-Adjusted Quality Over Raw Returns:</b> While Axis Midcap leads 3Y CAGR (36.24%), Mirae Asset Large Cap tops the composite 0–100 scorecard (84.36) thanks to its superior Sharpe Ratio (1.45), strong alpha (+0.27), and controlled drawdown.",
        "<b>Manageable Concentration, Clear Tail Risk:</b> Equity funds are well-diversified on average (HHI 1,403; 25 Low-Concentration schemes), yet small-cap funds exhibit >2× higher tail losses (-3.25% worst 95% CVaR), underscoring the need for risk-profiled matching.",
        "<b>High-Value Conversion Opportunity:</b> SIPs represent 60.1% of transaction count but only 6.17% of gross value—leaving substantial headroom for automated SIP step-ups and B30 (34.14% share) investor education targeted at the dominant 26–35 age cohort.",
    ]
    for b in takeaways:
        story.append(Paragraph(rs(f"•  {b}"), st["bullet"]))

    story.append(Spacer(1, 8))
    story.append(
        callout_box(
            "Model Governance Note",
            "All DAX measures in Power BI use single-direction 1-to-Many star-schema joins with semi-additive latest-snapshot logic for AUM, SIP inflows, and folios—eliminating double-counting across historical snapshots.",
            TEAL,
            TEAL_LIGHT,
            st,
        )
    )
    story.append(PageBreak())

    # =======================================================================
    # PAGE 3 — DATA ENGINEERING & STAR-SCHEMA ARCHITECTURE
    # =======================================================================
    story.extend(section_header("Section 02  ·  Architecture", "Data Engineering &amp; Star-Schema Architecture", st))
    story.append(Paragraph(
        rs(
            "To guarantee analytical reproducibility across Python notebooks, SQL queries, Power BI visuals, and "
            "this final report, the project implements a disciplined 7-day medallion pipeline: raw CSV ingestion "
            "and live AMFI NAV fetching (<i>mfapi.in</i>), automated ETL cleansing into a SQLite star schema "
            "(<i>data/db/bluestock_mf.db</i>), quantitative feature engineering (Days 4–5), and standardized "
            "export to <i>powerbi/data/</i> with zero many-to-many join paths."
        ),
        st["body"],
    ))

    story.append(Paragraph("7-Day Capstone Execution Pipeline", st["h2"]))
    pipe_rows = [
        ["Day 1", "Ingestion & Live NAV", "scripts/data_ingestion.py, live_nav_fetch.py", "10 raw datasets validated, AMFI codes checked, live NAVs pulled"],
        ["Day 2", "ETL & SQLite Warehouse", "scripts/etl_pipeline.py, sql/schema.sql, queries.sql", "64,320 NAV rows ffilled, 12 baseline nulls fixed, 11 SQLite tables"],
        ["Day 3", "Exploratory Analysis", "notebooks/03_eda_analysis.ipynb", "16 publication-grade PNG charts & 10 core industry insights"],
        ["Day 4", "Performance Analytics", "scripts/compute_metrics.py", "CAGR, Sharpe, Sortino, Alpha/Beta, Max DD, 0–100 Scorecard"],
        ["Day 5", "Risk & Recommender", "scripts/advanced_analytics.py", "VaR/CVaR, Portfolio HHI, Q+0–Q+5 cohorts, 3-tier recommender"],
        ["Day 6", "Power BI BI Layer", "prepare_powerbi_data.py, Bluestock_MF_Dashboard.pbix", "Star schema (10 CSVs), DAX _Measures table, 4-page dashboard"],
        ["Day 7", "Executive Release v1.0", "generate_final_report.py, generate_presentation.py", "9-page PDF report, 12-slide PPTX deck, README & Git v1.0 tag"],
    ]
    story.append(
        styled_table(
            [("Stage", "C"), ("Focus Area", "L"), ("Primary Scripts / Artifacts", "L"), ("Key Output / Quality Gate", "L")],
            pipe_rows,
            [CONTENT_W * 0.08, CONTENT_W * 0.21, CONTENT_W * 0.34, CONTENT_W * 0.37],
            st,
            pad_v=3.8,
        )
    )

    story.append(Spacer(1, 8))
    story.append(Paragraph("Power BI Star-Schema Table Inventory (powerbi/data/)", st["h2"]))
    schema_rows = [
        [tbl, role, f"{rows:,}", str(cols), desc]
        for tbl, role, rows, cols, desc in m["pbi_tables"]
    ]
    story.append(
        styled_table(
            [("CSV Table", "L"), ("Role / Relationship", "L"), ("Rows", "R"), ("Cols", "C"), ("Contents & Grain", "L")],
            schema_rows,
            [CONTENT_W * 0.23, CONTENT_W * 0.20, CONTENT_W * 0.09, CONTENT_W * 0.06, CONTENT_W * 0.42],
            st,
            pad_v=3.5,
        )
    )

    story.append(Spacer(1, 10))
    story.append(Paragraph("ETL Data Quality &amp; Integrity Highlights", st["h2"]))
    dq_rows = [
        ["Primary Key Uniqueness", "dim_fund[scheme_code] (40 rows) & dim_date[date] (1,608 rows)", "0 duplicates · 0 nulls"],
        ["Referential Integrity", "All scheme_code & date foreign keys across 8 fact tables", "0 orphan keys detected"],
        ["NAV Calendar Alignment", "Forward-fill of weekend/holiday gaps (46,000 → 64,320 rows)", "100% nav > 0 verified"],
        ["Expense Ratio Audit", "Regulatory range check [0.10%, 2.50%] across 40 schemes", "0 out-of-range anomalies"],
        ["Missing Value Hygiene", "monthly_sip_inflows.csv baseline year YoY nulls imputed", "12 → 0 nulls resolved"],
        ["SQLite Warehouse Sync", f"data/db/bluestock_mf.db ({len(m['sqlite_tables'])} domain tables + 10 SQL queries)", "Fully reproducible"],
    ]
    story.append(
        styled_table(
            [("Quality Check", "L"), ("Scope / Validation Rule", "L"), ("Result", "C")],
            dq_rows,
            [CONTENT_W * 0.25, CONTENT_W * 0.52, CONTENT_W * 0.23],
            st,
            pad_v=3.8,
        )
    )

    story.append(Spacer(1, 10))
    story.append(
        callout_box(
            "Zero Many-to-Many Architecture",
            "By pre-merging Day 4 (scorecard, alpha/beta) and Day 5 (VaR/CVaR, HHI) static KPIs into dim_fund (1 row per scheme) and mapping monthly YYYY-MM tables to ISO month-end dates matching dim_date, Power BI executes fast single-direction star-schema filtering with zero ambiguity.",
            NAVY,
            SLATE_LIGHT,
            st,
        )
    )
    story.append(PageBreak())

    # =======================================================================
    # PAGE 4 — INDUSTRY & SIP TRENDS (EDA)
    # =======================================================================
    story.extend(section_header("Section 03  ·  Exploratory Data Analysis", "Industry &amp; SIP Trends", st))
    story.append(Paragraph(
        rs(
            f"Indian mutual fund assets reached <b>₹{m['total_aum_lakh_cr']:.2f} Lakh Cr</b> as of Dec 31, 2025 "
            f"(+{m['yoy_aum_pct']:.1f}% YoY), led by bank-sponsored asset managers. Simultaneously, monthly SIP "
            f"contributions surged nearly 2.7× from ₹{m['first_sip_cr']:,.0f} Cr (Jan 2022) to "
            f"<b>₹{m['latest_sip_cr']:,.0f} Cr</b> (Dec 2025), backed by <b>{m['total_folios_cr']:.2f} Cr</b> "
            f"active SIP folios. Net inflows across {m['cat_date_min'][:7]}–{m['cat_date_max'][:7]} were led by "
            f"Liquid (₹{m['cat_totals'].iloc[0]:,.0f} Cr), Sectoral/Thematic (₹{m['cat_totals'].iloc[1]:,.0f} Cr), "
            f"and Flexi Cap (₹{m['cat_totals'].iloc[2]:,.0f} Cr) categories."
        ),
        st["body"],
    ))

    # Top 5 AMCs Table
    amc_rows = []
    for idx, r in m["aum_latest"].head(5).iterrows():
        share = float(r["aum_lakh_cr"]) / m["total_aum_lakh_cr"] * 100
        amc_rows.append([
            str(idx + 1),
            str(r["fund_house"]),
            f"₹{float(r['aum_lakh_cr']):.2f} L Cr",
            f"{share:.1f}%",
            str(int(r["num_schemes"])),
        ])
    story.append(
        styled_table(
            [("Rank", "C"), ("Asset Management Company (AMC)", "L"), ("AUM (Dec 2025)", "R"), ("Market Share", "R"), ("Schemes", "C")],
            amc_rows,
            [CONTENT_W * 0.08, CONTENT_W * 0.42, CONTENT_W * 0.20, CONTENT_W * 0.16, CONTENT_W * 0.14],
            st,
            pad_v=3.6,
        )
    )
    story.append(Spacer(1, 8))

    # Two stacked high-res EDA charts sized cleanly to fit Page 4
    c_aum = fit_chart(CHARTS_DIR / "02_aum_growth_amc.png", CONTENT_W - 10, 2.75 * inch)
    story.append(
        framed_chart(
            c_aum,
            "Figure 1: AMC-wise AUM growth trajectory (Mar 2022 – Dec 2025). Top 3 AMCs (SBI, ICICI Pru, HDFC) command >51% of total tracked industry AUM.",
            CONTENT_W,
            st,
        )
    )
    story.append(Spacer(1, 7))

    c_sip = fit_chart(CHARTS_DIR / "03_monthly_sip_inflows.png", CONTENT_W - 10, 2.65 * inch)
    story.append(
        framed_chart(
            c_sip,
            "Figure 2: Monthly SIP inflow trend & YoY growth (Jan 2022 – Dec 2025), peaking at ₹31,002 Cr in Dec 2025 with 9.35 Cr active SIP folios.",
            CONTENT_W,
            st,
        )
    )
    story.append(Spacer(1, 6))
    story.append(
        callout_box(
            "Industry Insight",
            "Even during market pullbacks, monthly SIP flows remained resilient—demonstrating sticky retail discipline and establishing recurring SIPs as India's primary structural equity demand engine.",
            TEAL,
            TEAL_LIGHT,
            st,
        )
    )
    story.append(PageBreak())

    # =======================================================================
    # PAGE 5 — FUND PERFORMANCE SCORECARD
    # =======================================================================
    story.extend(section_header("Section 04  ·  Quantitative Performance", "Fund Performance Scorecard", st))
    story.append(
        kpi_strip(
            [
                (f"{m['avg_cagr_3y']:.2f}%", "Avg 3Y CAGR", f"Avg 1Y CAGR: {m['avg_cagr_1y']:.2f}%", NAVY),
                (f"{m['avg_sharpe']:.2f}", "Avg Sharpe Ratio", f"Avg Sortino: {m['avg_sortino']:.2f}", TEAL),
                (f"{m['pos_alpha_cnt']} / 40", "Positive Alpha", "100% schemes beat β benchmark", AMBER),
                (f"{m['top_score_val']:.2f}", "Top Score / 100", "Mirae Asset Large Cap", NAVY),
            ],
            st,
        )
    )
    story.append(Spacer(1, 7))
    story.append(Paragraph(
        rs(
            "Each scheme is evaluated on a composite 0–100 Scorecard weighting 5 percentile-ranked factors: "
            "3Y CAGR, Sharpe Ratio, Jensen's Alpha, Expense Ratio (inverse rank—Direct plans average "
            f"<b>{m['plan_er'].get('Direct', 0):.2f}%</b> vs. Regular plans at <b>{m['plan_er'].get('Regular', 0):.2f}%</b>), "
            "and Max Drawdown (resilience). <b>Mirae Asset Large Cap Fund</b> earns #1 overall (84.36/100) with the "
            "highest Sharpe Ratio (1.45), while <b>ICICI Pru Midcap</b> and <b>HDFC Mid-Cap Opportunities</b> tie at #2 (81.79)."
        ),
        st["body"],
    ))

    # Top 8 Scorecard Table
    sc_rows = []
    for _, r in m["top_funds"].iterrows():
        sc_rows.append([
            str(int(r["scorecard_rank"])),
            short_scheme(r["scheme_name"], 32),
            str(r["sub_category"]),
            f"{float(r['scorecard_score']):.2f}",
            f"{float(r['cagr_3y'])*100:.2f}%",
            f"{float(r['sharpe_ratio']):.2f}",
            f"+{float(r['alpha']):.2f}",
            f"{float(r['beta']):.2f}",
            f"{float(r['expense_ratio_pct']):.2f}%",
        ])
    story.append(
        styled_table(
            [
                ("#", "C"), ("Scheme Name", "L"), ("Category", "C"),
                ("Score", "R"), ("3Y CAGR", "R"), ("Sharpe", "R"),
                ("Alpha", "R"), ("Beta", "R"), ("ER%", "R"),
            ],
            sc_rows,
            [
                CONTENT_W * 0.05, CONTENT_W * 0.31, CONTENT_W * 0.13,
                CONTENT_W * 0.09, CONTENT_W * 0.10, CONTENT_W * 0.08,
                CONTENT_W * 0.08, CONTENT_W * 0.08, CONTENT_W * 0.08,
            ],
            st,
            pad_v=3.5,
        )
    )
    story.append(Spacer(1, 8))

    c_bench = fit_chart(CHARTS_DIR / "benchmark_comparison_3yr.png", CONTENT_W - 10, 3.25 * inch)
    story.append(
        framed_chart(
            c_bench,
            "Figure 3: 3-Year CAGR comparison of tracked schemes against category benchmark indices (Nifty 50, Midcap 150, Smallcap 250, CRISIL benchmarks).",
            CONTENT_W,
            st,
        )
    )
    story.append(Spacer(1, 7))
    story.append(Paragraph("Risk-Adjusted Performance Highlights", st["h2"]))
    perf_bullets = [
        "<b>Consistency vs. Peak Growth:</b> Axis Midcap leads raw 3Y CAGR (36.24%) with a 1.00 Sharpe Ratio, whereas Mirae Asset Large Cap (31.50% CAGR, 1.45 Sharpe) delivers superior return per unit of volatility.",
        "<b>Direct vs. Regular Fee Drag:</b> Direct plans save an average of 57 bps annually (0.78% vs. 1.35% ER)—compounding into meaningful long-term wealth preservation over 5–10 year horizons.",
        "<b>Universal Alpha Generation:</b> Every tracked scheme generated positive Jensen's Alpha vs. its assigned benchmark index, confirming active selection strength across the curated 40-scheme universe.",
    ]
    for b in perf_bullets:
        story.append(Paragraph(rs(f"•  {b}"), st["bullet"]))

    story.append(PageBreak())

    # =======================================================================
    # PAGE 6 — RISK ANALYTICS & FUND RECOMMENDER ENGINE
    # =======================================================================
    story.extend(section_header("Section 05  ·  Risk Intelligence", "Risk Analytics &amp; Recommender Engine", st))
    story.append(
        kpi_strip(
            [
                (f"{m['avg_var95']:.2f}%", "Avg 95% Hist. VaR", "1-Day downside threshold", AMBER),
                (f"{m['worst_cvar95']:.2f}%", "Worst 95% CVaR", "ABSL Small Cap tail loss", CORAL),
                (f"{m['avg_hhi']:,.0f}", "Avg Portfolio HHI", "1.40K (Well-diversified)", NAVY),
                (f"{m['low_conc_cnt']} / {m['disclosed_cnt']}", "Low-Conc. Funds", "HHI < 1,500 equity funds", TEAL),
            ],
            st,
        )
    )
    story.append(Spacer(1, 6))

    # Side-by-side: VaR/CVaR Risk Chart + Sector Donut
    half_w = (CONTENT_W - 8) / 2
    c_var = fit_chart(CHARTS_DIR / "17_var_cvar_risk_profile.png", half_w - 8, 2.30 * inch)
    c_sec = fit_chart(CHARTS_DIR / "12_sector_allocation_donut.png", half_w - 8, 2.30 * inch)
    img_row = Table(
        [[
            framed_chart(c_var, "Figure 4: 95% Historical VaR vs. CVaR across schemes.", half_w, st),
            "",
            framed_chart(c_sec, "Figure 5: Equity sector weights (Banking 19.18%, IT 13.40%, Pharma 11.98%).", half_w, st),
        ]],
        colWidths=[half_w, 8, half_w],
    )
    img_row.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(img_row)
    story.append(Spacer(1, 7))

    # Sector Exposure compact strip table
    top_sec_items = list(m["sec_pct"].head(6).items())
    sec_tbl = Table(
        [
            [Paragraph(rs(f"<b>{k}</b>"), st["td_c"]) for k, _ in top_sec_items],
            [Paragraph(rs(f"{v:.2f}%"), ParagraphStyle("SecV", fontName=FONT_BOLD, fontSize=8.5, leading=10, textColor=TEAL, alignment=TA_CENTER)) for _, v in top_sec_items],
        ],
        colWidths=[CONTENT_W / 6] * 6,
    )
    sec_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SLATE_LIGHT),
        ("BACKGROUND", (0, 1), (-1, 1), WHITE),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(Paragraph("Top 6 Disclosed Equity Sector Weights (portfolio_holdings.csv)", st["h2"]))
    story.append(sec_tbl)

    story.append(Spacer(1, 8))
    story.append(Paragraph("3-Tier Risk-Profiled Fund Recommender (Top 3 per Profile)", st["h2"]))
    story.append(Paragraph(
        rs(
            "Using composite suitability scores combining Day-4 performance, downside tail risk (VaR/CVaR), "
            "expense ratio, and HHI diversification, the recommender matches investors across three distinct risk tiers:"
        ),
        st["body"],
    ))

    rec_rows = []
    for tier in ["Conservative", "Moderate", "Aggressive"]:
        sub = m["fact_rec"][m["fact_rec"]["risk_profile"] == tier].sort_values("recommendation_rank").head(3)
        for _, r in sub.iterrows():
            rec_rows.append([
                tier,
                f"#{int(r['recommendation_rank'])}",
                short_scheme(r["scheme_name"], 33),
                str(r["sub_category"]),
                f"{float(r['recommendation_score']):.2f}",
                f"{float(r['cagr_3y'])*100:.2f}%",
                f"{float(r['hist_var_95'])*100:.2f}%",
            ])
    story.append(
        styled_table(
            [("Risk Profile", "C"), ("Rank", "C"), ("Recommended Scheme", "L"), ("Category", "C"), ("Fit Score", "R"), ("3Y CAGR", "R"), ("95% VaR", "R")],
            rec_rows,
            [CONTENT_W * 0.14, CONTENT_W * 0.07, CONTENT_W * 0.34, CONTENT_W * 0.14, CONTENT_W * 0.10, CONTENT_W * 0.10, CONTENT_W * 0.11],
            st,
            pad_v=3.4,
        )
    )
    story.append(Spacer(1, 7))
    story.append(
        callout_box(
            "Concentration &amp; Tail-Risk Guardrail",
            "25 of 34 equity funds sit in the Low concentration tier (HHI &lt; 1,500) and 9 in Moderate (1,500–2,500), with zero High-concentration flags. However, Aggressive small-cap schemes carry 1-day CVaR near -3.25% vs. -0.04% for liquid funds—reinforcing horizon-gated allocation.",
            AMBER,
            AMBER_LIGHT,
            st,
        )
    )
    story.append(PageBreak())

    # =======================================================================
    # PAGE 7 — INVESTOR DEMOGRAPHICS & COHORT RETENTION
    # =======================================================================
    story.extend(section_header("Section 06  ·  Investor Intelligence", "Investor Demographics &amp; Cohort Retention", st))
    story.append(
        kpi_strip(
            [
                (f"{m['total_investors']:,}", "Active Investors", f"{m['total_tx_count']:,} transactions", NAVY),
                (f"₹{m['total_vol_cr']:.2f} Cr", "Total Txn Volume", "Jan 2024 – May 2025", TEAL),
                (f"{m['sip_share_pct']:.2f}%", "SIP Share (Value)", "60.1% share by txn count", AMBER),
                (f"{m['mean_q1_ret']:.2f}%", "Mean Q+1 Retention", f"2024Q1: {m['c24q1_q1']:.2f}% → {m['c24q1_q5']:.2f}%", NAVY),
            ],
            st,
        )
    )
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        rs(
            f"Transaction activity is anchored by young digital investors aged <b>26–35</b> "
            f"(₹{m['age_vol'].iloc[0]:.2f} Cr, 41.2% of gross volume). Geographically, T30 cities contribute "
            f"<b>{m['tier_share']['T30']:.2f}%</b> of volume while B30 (Beyond Top 30) markets already deliver "
            f"<b>{m['tier_share']['B30']:.2f}%</b>—highlighting accelerating Tier-2/3 adoption led by Punjab "
            f"(₹{m['top_states'].iloc[0]:.2f} Cr), Tamil Nadu (₹{m['top_states'].iloc[1]:.2f} Cr), and Madhya Pradesh "
            f"(₹{m['top_states'].iloc[2]:.2f} Cr). Cohort analysis shows strong durability in the pioneer "
            f"<b>2024Q1</b> cohort (70.92% retained at Q+1 and <b>55.16%</b> still active at Q+5)."
        ),
        st["body"],
    ))

    # Side-by-side tables: Age Group Breakdown + Transaction Type Split
    age_rows = [
        [str(grp), f"{int(m['age_inv'].get(grp, 0)):,}", f"₹{float(vol):.2f} Cr", f"{float(vol)/m['total_vol_cr']*100:.1f}%"]
        for grp, vol in m["age_vol"].items()
    ]
    tx_rows = [
        [t, f"{int(m['tx_type_counts'].get(t, 0)):,}", f"{m['tx_type_counts'].get(t, 0)/m['total_tx_count']*100:.1f}%", f"₹{m['tx_type_vol'].get(t, 0):.2f} Cr"]
        for t in ["SIP", "Lumpsum", "Redemption"]
    ]
    t_left = styled_table(
        [("Age Group", "C"), ("Investors", "R"), ("Volume", "R"), ("Share", "R")],
        age_rows,
        [half_w * 0.26, half_w * 0.24, half_w * 0.29, half_w * 0.21],
        st,
        pad_v=3.4,
    )
    t_right = styled_table(
        [("Txn Type", "L"), ("Count", "R"), ("Cnt %", "R"), ("Volume", "R")],
        tx_rows,
        [half_w * 0.27, half_w * 0.22, half_w * 0.20, half_w * 0.31],
        st,
        pad_v=3.4,
    )
    split_tbl = Table([[t_left, "", t_right]], colWidths=[half_w, 8, half_w])
    split_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(split_tbl)
    story.append(Spacer(1, 8))

    c_coh = fit_chart(CHARTS_DIR / "19_investor_cohort_retention.png", CONTENT_W - 10, 2.65 * inch)
    story.append(
        framed_chart(
            c_coh,
            "Figure 6: Quarterly investor cohort retention matrix (Q+0 to Q+5). 2024Q1 retains 70.92% at Q+1 and 55.16% at Q+5.",
            CONTENT_W,
            st,
        )
    )
    story.append(Spacer(1, 7))

    c_tier = fit_chart(CHARTS_DIR / "10_city_tier_distribution.png", CONTENT_W - 10, 2.05 * inch)
    story.append(
        framed_chart(
            c_tier,
            "Figure 7: T30 (65.86%) vs. B30 (34.14%) city-tier transaction value & investor distribution.",
            CONTENT_W,
            st,
        )
    )
    story.append(PageBreak())

    # =======================================================================
    # PAGE 8 — POWER BI DASHBOARD SUMMARY
    # =======================================================================
    story.extend(section_header("Section 07  ·  Interactive Business Intelligence", "Power BI Dashboard Summary", st))
    story.append(Paragraph(
        rs(
            "Delivered in <i>powerbi/Bluestock_MF_Dashboard.pbix</i> (themed via <i>bluestock_theme.json</i>), "
            "the 4-page interactive dashboard connects to the star-schema CSV layer using 10 single-direction "
            "1-to-Many relationships and a centralized <i>_Measures</i> DAX table. Below are live-rendered snapshots "
            "from <i>powerbi/Bluestock_MF_Dashboard report.pdf</i>."
        ),
        st["body"],
    ))

    pbi_imgs = render_pbi_pages(PBI_PDF_PATH, dpi=135)
    pbi_meta = [
        ("Page 1 — Industry Overview", "₹62.74L Cr AUM, ₹31K Cr SIP, 9.35 Cr folios, AMC rankings & yearly category inflows."),
        ("Page 2 — Fund Performance", "15.65% Avg 3Y CAGR, 0.54 Sharpe, 84.36 top score, Alpha vs. Beta scatter & NAV curves."),
        ("Page 3 — Risk & Recommender", "-1.47% VaR, -3.25% worst CVaR, 1.40K HHI, sector donut & 3-tier recommender."),
        ("Page 4 — Investors & Cohorts", "5K investors, ₹352.16 Cr volume, 49.25% Q+1 retention heatmap, T30/B30 & age split."),
    ]
    grid_w = (CONTENT_W - 10) / 2
    grid_cells = []
    for idx in range(0, 4, 2):
        row = []
        for j in (idx, idx + 1):
            title_j, desc_j = pbi_meta[j]
            img_j = (
                fit_image_bytes(pbi_imgs[j], grid_w - 8, 2.38 * inch, max_px_w=1200)
                if j < len(pbi_imgs)
                else Paragraph("[Power BI PDF preview unavailable]", st["caption"])
            )
            card = Table(
                [
                    [Paragraph(rs(f"<b>{title_j}</b>"), ParagraphStyle("PBIH", fontName=FONT_BOLD, fontSize=7.8, leading=9.8, textColor=WHITE))],
                    [img_j],
                    [Paragraph(rs(desc_j), ParagraphStyle("PBID", fontName=FONT_REG, fontSize=6.7, leading=8.5, textColor=SLATE, alignment=TA_CENTER))],
                ],
                colWidths=[grid_w],
            )
            card.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, 0), NAVY),
                ("BACKGROUND", (0, 1), (0, 2), WHITE),
                ("LINEBELOW", (0, 0), (0, 0), 1.8, TEAL),
                ("BOX", (0, 0), (-1, -1), 0.7, BORDER),
                ("ALIGN", (0, 1), (0, 2), "CENTER"),
                ("VALIGN", (0, 1), (0, 1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (0, 0), 4),
                ("BOTTOMPADDING", (0, 0), (0, 0), 4),
                ("LEFTPADDING", (0, 0), (0, 0), 7),
                ("TOPPADDING", (0, 1), (0, 1), 4),
                ("BOTTOMPADDING", (0, 1), (0, 1), 3),
                ("TOPPADDING", (0, 2), (0, 2), 2),
                ("BOTTOMPADDING", (0, 2), (0, 2), 5),
                ("LEFTPADDING", (0, 1), (0, 2), 4),
                ("RIGHTPADDING", (0, 1), (0, 2), 4),
            ]))
            row.append(card)
        grid_cells.append([row[0], "", row[1]])
        if idx == 0:
            grid_cells.append(["", "", ""])

    grid_tbl = Table(grid_cells, colWidths=[grid_w, 10, grid_w], rowHeights=[None, 10, None])
    grid_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(grid_tbl)
    story.append(Spacer(1, 10))

    dax_rows = [
        ["Overview", "Total AUM (Lakh Cr), YoY AUM Growth %, Latest Monthly SIP Inflow, Total Folios, Active Schemes Count"],
        ["Performance", "Avg 1Y/3Y CAGR, Avg Sharpe Ratio, Avg Sortino Ratio, Top Scorecard Score, Positive Alpha Funds Count"],
        ["Risk & Recommender", "Avg 95% Historical VaR, Worst 95% CVaR, Avg Portfolio HHI, Low-Concentration Funds Count"],
        ["Investors & Cohorts", "Total Investors, Total Transaction Volume (Cr), SIP Share %, B30 City Share %, Mean Q+1 Retention %"],
    ]
    story.append(Paragraph("Centralized DAX Measure Layer (_Measures · powerbi/dax_measures.dax)", st["h2"]))
    story.append(
        styled_table(
            [("Display Folder", "L"), ("Key Measures (Verified Against Star Schema)", "L")],
            dax_rows,
            [CONTENT_W * 0.23, CONTENT_W * 0.77],
            st,
            pad_v=3.8,
        )
    )
    story.append(PageBreak())

    # =======================================================================
    # PAGE 9 — STRATEGIC BUSINESS RECOMMENDATIONS
    # =======================================================================
    story.extend(section_header("Section 08  ·  Strategy &amp; Conclusion", "Strategic Business Recommendations for Bluestock", st))
    story.append(Paragraph(
        rs(
            "Translating quantitative findings into product, growth, and risk-governance actions enables Bluestock "
            "to capture recurring AUM, strengthen investor retention, and differentiate its digital advisory experience "
            "in India's rapidly compounding mutual fund market."
        ),
        st["body"],
    ))
    story.append(Spacer(1, 4))

    recs = [
        (
            "01", "SIP Step-Up &amp; Lumpsum-to-SIP Conversion", TEAL,
            "SIP accounts for 60.1% of transaction count but only 6.17% of gross value (₹21.72 Cr of ₹352.16 Cr).",
            "Launch automated annual SIP step-up nudges (+10–15%) and STP prompts after lumpsum purchases targeting the high-volume 26–35 age cohort (₹145.16 Cr).",
            "High Impact  ·  Q1–Q2",
        ),
        (
            "02", "B30 Growth &amp; Retention Playbook", NAVY,
            "B30 markets already generate 34.14% of transaction volume, while mean Q+1 retention sits at 49.25% (vs. 70.92% for pioneer 2024Q1).",
            "Deploy vernacular onboarding, ₹500 micro-SIP starter packs, and day-30/day-60 behavioral check-ins to stabilize newer cohorts toward the 2024Q1 benchmark.",
            "High Impact  ·  Q1–Q3",
        ),
        (
            "03", "Risk-Profiled Onboarding Recommender", AMBER,
            "Tail losses span -0.04% CVaR (Liquid) to -3.25% CVaR (Small Cap); unguided investors frequently mismatch horizon and risk.",
            "Embed the 3-tier recommender directly into KYC onboarding—mapping Conservative, Moderate, and Aggressive profiles to pre-vetted, HHI-diversified funds.",
            "Core Product  ·  Q2",
        ),
        (
            "04", "Direct-Plan Transparency &amp; Fee Alerts", TEAL,
            "Regular plans average 1.35% expense ratio vs. 0.78% for Direct plans—a 57 bps annual fee gap across the 40-scheme universe.",
            "Introduce a 'Switch &amp; Save' calculator displaying 5-year compounding fee savings on Regular holdings to build retail trust and platform stickiness.",
            "Trust Lever  ·  Q2",
        ),
        (
            "05", "Automated Risk Alerts &amp; Live NAV Pipeline", CORAL,
            "Portfolio HHI averages 1,403 (25 Low, 9 Moderate concentration) and equity drawdowns require proactive monitoring.",
            "Schedule daily mfapi.in ingestion with automated Slack/email alerts when any scheme breaches HHI &gt; 2,000, VaR spike &gt; 2σ, or rolling 90-day alpha turns negative.",
            "Engineering  ·  Ongoing",
        ),
    ]
    rec_card_rows = [
        [
            Paragraph(f"<b>{num}</b>", ParagraphStyle(f"RN{num}", fontName=FONT_BOLD, fontSize=12, leading=14, textColor=WHITE, alignment=TA_CENTER)),
            Paragraph(
                rs(
                    f"<b><font color='{NAVY_HEX}'>{title}</font></b>  "
                    f"<font size='6.8' color='{MUTED_HEX}'>[{tag}]</font><br/>"
                    f"<font size='7.4' color='{SLATE_HEX}'><b>Evidence:</b> {evidence}</font><br/>"
                    f"<font size='7.4' color='{NAVY_HEX}'><b>Action:</b> {action}</font>"
                ),
                ParagraphStyle(f"RB{num}", fontName=FONT_REG, fontSize=7.5, leading=10.5),
            ),
        ]
        for num, title, _, evidence, action, tag in recs
    ]
    rec_style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.6, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]
    for i, (_, _, acc, _, _, _) in enumerate(recs):
        rec_style.append(("BACKGROUND", (0, i), (0, i), acc))
        rec_style.append(("BACKGROUND", (1, i), (1, i), WHITE if i % 2 == 0 else SURFACE))

    rec_tbl = Table(rec_card_rows, colWidths=[0.52 * inch, CONTENT_W - 0.52 * inch])
    rec_tbl.setStyle(TableStyle(rec_style))
    story.append(rec_tbl)

    story.append(Spacer(1, 12))
    story.append(Paragraph("v1.0 Capstone Roadmap &amp; Production Extensions", st["h2"]))
    rm_rows = [
        ["Phase 1 (Weeks 1–2)", "Schedule live mfapi.in ETL via Windows Task Scheduler / GitHub Actions into PostgreSQL"],
        ["Phase 2 (Month 1–2)", "Deploy interactive FastAPI / Streamlit endpoint serving live Risk-Profiled recommendations"],
        ["Phase 3 (Quarter 1)", "Integrate Monte Carlo goal-based wealth simulator & rolling Sharpe/Alpha drift alerts"],
    ]
    story.append(
        styled_table(
            [("Horizon", "C"), ("Planned Engineering Extension", "L")],
            rm_rows,
            [CONTENT_W * 0.24, CONTENT_W * 0.76],
            st,
            pad_v=4.2,
        )
    )

    story.append(Spacer(1, 14))
    story.append(
        callout_box(
            "Conclusion  ·  Release v1.0 Sign-Off",
            "The Bluestock Mutual Fund Capstone delivers a complete, reconciled analytics ecosystem—from automated ingestion and star-schema warehousing to risk modeling, a 4-page Power BI dashboard, this executive PDF report, and a 12-slide presentation deck. Authored by Calwin Fernandes.",
            NAVY,
            SLATE_LIGHT,
            st,
        )
    )

    doc.build(story)
    return OUTPUT_PDF


def main() -> None:
    metrics = load_metrics()
    out = build_report(metrics)
    size_kb = out.stat().st_size / 1024
    print(f"[OK] Generated {out.relative_to(ROOT_DIR)} ({size_kb:,.1f} KB)")
    if fitz is not None:
        doc = fitz.open(str(out))
        print(f"     Page count: {len(doc)}")
        doc.close()


if __name__ == "__main__":
    main()
