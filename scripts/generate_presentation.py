"""
Day 7: Generate Executive PowerPoint Presentation (12 Slides, 16:9)
==================================================================
Outputs: reports/Bluestock_MF_Presentation.pptx

Matches the Bluestock custom theme (`powerbi/bluestock_theme.json`):
  - Deep Navy: #0B1F3A
  - Teal:      #0D9488
  - Slate:     #475569
  - Amber:     #D97706
  - Coral:     #DC2626
  - Canvas:    #F8FAFC
  - Cards:     #FFFFFF
  - Font:      Segoe UI

Pulls exact KPIs dynamically from powerbi/data/*.csv, embeds high-resolution
charts from reports/charts/, generates a crisp Bluestock-styled Alpha vs. Beta
scatter plot for Slide 6, and renders all 4 Power BI pages from
powerbi/Bluestock_MF_Dashboard report.pdf for Slide 11.
"""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from PIL import Image as PILImage
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None


# ---------------------------------------------------------------------------
# Paths & Theme Palette
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
PBI_DATA_DIR = ROOT_DIR / "powerbi" / "data"
PBI_PDF_PATH = ROOT_DIR / "powerbi" / "Bluestock_MF_Dashboard report.pdf"
CHARTS_DIR = ROOT_DIR / "reports" / "charts"
OUTPUT_PPTX = ROOT_DIR / "reports" / "Bluestock_MF_Presentation.pptx"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
FONT = "Segoe UI"

NAVY = RGBColor(0x0B, 0x1F, 0x3A)
NAVY_SOFT = RGBColor(0x16, 0x32, 0x5C)
TEAL = RGBColor(0x0D, 0x94, 0x88)
TEAL_LIGHT = RGBColor(0xCC, 0xFB, 0xF1)
SLATE = RGBColor(0x47, 0x55, 0x69)
MUTED = RGBColor(0x64, 0x74, 0x8B)
AMBER = RGBColor(0xD9, 0x77, 0x06)
CORAL = RGBColor(0xDC, 0x26, 0x26)
CANVAS = RGBColor(0xF8, 0xFA, 0xFC)
BORDER = RGBColor(0xE2, 0xE8, 0xF0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

TOTAL_SLIDES = 12


def short_scheme(name: str, max_len: int = 30) -> str:
    s = (
        str(name)
        .replace(" - Regular Plan - Growth", "")
        .replace(" - Regular - Growth", "")
        .replace(" - Direct Plan - Growth", " (Dir)")
        .replace(" - Direct - Growth", " (Dir)")
    )
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


# ---------------------------------------------------------------------------
# Data Loading
# ---------------------------------------------------------------------------
def load_data() -> dict:
    dim_fund = pd.read_csv(PBI_DATA_DIR / "dim_fund.csv")
    fact_aum = pd.read_csv(PBI_DATA_DIR / "fact_aum.csv")
    fact_sip = pd.read_csv(PBI_DATA_DIR / "fact_sip_industry.csv").sort_values("date")
    fact_tx = pd.read_csv(PBI_DATA_DIR / "fact_transactions.csv")
    fact_hold = pd.read_csv(PBI_DATA_DIR / "fact_holdings.csv")
    fact_coh = pd.read_csv(PBI_DATA_DIR / "fact_cohort_retention.csv")
    fact_rec = pd.read_csv(PBI_DATA_DIR / "fact_recommendations.csv")

    latest_aum_date = fact_aum["date"].max()
    aum_latest = (
        fact_aum[fact_aum["date"] == latest_aum_date]
        .sort_values("aum_lakh_cr", ascending=False)
        .reset_index(drop=True)
    )
    latest_sip = fact_sip.iloc[-1]
    sec_w = fact_hold.groupby("sector")["weight_pct"].sum()
    sec_pct = (sec_w / sec_w.sum() * 100).sort_values(ascending=False)

    total_vol_cr = float(fact_tx["amount_inr"].sum() / 1e7)
    sip_vol_cr = float(fact_tx.loc[fact_tx["transaction_type"] == "SIP", "amount_inr"].sum() / 1e7)
    tier_pct = (
        fact_tx.groupby("city_tier")["amount_inr"].sum() / fact_tx["amount_inr"].sum() * 100
    ).to_dict()
    age_vol = (fact_tx.groupby("age_group")["amount_inr"].sum() / 1e7).sort_values(ascending=False)

    return {
        "dim_fund": dim_fund,
        "aum_latest": aum_latest,
        "total_aum_lakh_cr": float(aum_latest["aum_lakh_cr"].sum()),
        "latest_sip_cr": float(latest_sip["sip_inflow_cr"]),
        "total_folios_cr": float(latest_sip["active_sip_accounts_cr"]),
        "active_schemes": int(dim_fund["scheme_code"].nunique()),
        "avg_cagr_3y": float(dim_fund["cagr_3y"].mean() * 100),
        "avg_sharpe": float(dim_fund["sharpe_ratio"].mean()),
        "avg_sortino": float(dim_fund["sortino_ratio"].mean()),
        "pos_alpha_cnt": int((dim_fund["alpha"] > 0).sum()),
        "top_funds": dim_fund.sort_values("scorecard_rank").head(5).reset_index(drop=True),
        "avg_var95": float(dim_fund["hist_var_95"].mean() * 100),
        "worst_cvar95": float(dim_fund["hist_cvar_95"].min() * 100),
        "avg_hhi": float(dim_fund["hhi"].mean()),
        "low_conc_cnt": int((dim_fund["concentration_tier"] == "Low").sum()),
        "sec_pct": sec_pct,
        "fact_rec": fact_rec,
        "total_investors": int(fact_tx["investor_id"].nunique()),
        "total_vol_cr": total_vol_cr,
        "sip_share_pct": sip_vol_cr / total_vol_cr * 100,
        "tier_pct": tier_pct,
        "top_age": str(age_vol.index[0]),
        "top_age_vol": float(age_vol.iloc[0]),
        "mean_q1_ret": float(
            fact_coh.loc[fact_coh["period_offset"] == 1, "retention_rate_pct"].mean()
        ),
        "c24q1_q1": float(
            fact_coh.loc[
                (fact_coh["cohort_quarter"] == "2024Q1") & (fact_coh["period_offset"] == 1),
                "retention_rate_pct",
            ].iloc[0]
        ),
        "c24q1_q5": float(
            fact_coh.loc[
                (fact_coh["cohort_quarter"] == "2024Q1") & (fact_coh["period_offset"] == 5),
                "retention_rate_pct",
            ].iloc[0]
        ),
    }


# ---------------------------------------------------------------------------
# Shape & Visual Helpers
# ---------------------------------------------------------------------------
def set_slide_bg(slide, color: RGBColor):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_rect(slide, x, y, w, h, fill_color=WHITE, border_color=None, border_pt=0.75, rounded=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, x, y, w, h)
    if rounded:
        shp.adjustments[0] = 0.04
    if fill_color is not None:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill_color
    else:
        shp.fill.background()
    if border_color is not None:
        shp.line.color.rgb = border_color
        shp.line.width = Pt(border_pt)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def add_text(
    slide, x, y, w, h, text: str,
    size=12, bold=False, italic=False, color=NAVY,
    align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP, line_spacing=1.15,
):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Pt(2)
    tf.margin_right = Pt(2)
    tf.margin_top = Pt(1)
    tf.margin_bottom = Pt(1)
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    run = p.add_run()
    run.text = text
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    return tb


def add_bullets(slide, x, y, w, h, items: list[str], size=11.5, color=SLATE, space_after=6):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(3)
    tf.margin_right = Pt(3)
    tf.margin_top = Pt(2)
    tf.margin_bottom = Pt(2)
    for i, text in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.18
        r_dot = p.add_run()
        r_dot.text = "▸  "
        r_dot.font.name = FONT
        r_dot.font.size = Pt(size)
        r_dot.font.bold = True
        r_dot.font.color.rgb = TEAL
        if ":" in text:
            head, tail = text.split(":", 1)
            r_h = p.add_run()
            r_h.text = head + ":"
            r_h.font.name = FONT
            r_h.font.size = Pt(size)
            r_h.font.bold = True
            r_h.font.color.rgb = NAVY
            r_t = p.add_run()
            r_t.text = tail
            r_t.font.name = FONT
            r_t.font.size = Pt(size)
            r_t.font.color.rgb = color
        else:
            r_t = p.add_run()
            r_t.text = text
            r_t.font.name = FONT
            r_t.font.size = Pt(size)
            r_t.font.color.rgb = color
    return tb


def add_chrome(slide, slide_num: int, eyebrow: str, title: str):
    """Consistent Navy top header band, Teal rule, and clean footer."""
    set_slide_bg(slide, CANVAS)
    # Top band
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, Inches(0.88), fill_color=NAVY)
    add_rect(slide, Inches(0), Inches(0.88), SLIDE_W, Inches(0.05), fill_color=TEAL)
    add_text(
        slide, Inches(0.55), Inches(0.11), Inches(9.5), Inches(0.24),
        eyebrow.upper(), size=8.5, bold=True, color=RGBColor(0x5E, 0xEA, 0xD4),
    )
    add_text(
        slide, Inches(0.55), Inches(0.30), Inches(11.3), Inches(0.50),
        title, size=22, bold=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE,
    )
    add_text(
        slide, Inches(11.2), Inches(0.28), Inches(1.65), Inches(0.35),
        "BLUESTOCK", size=10, bold=True, color=RGBColor(0xCB, 0xD5, 0xE1), align=PP_ALIGN.RIGHT,
    )

    # Footer
    add_rect(slide, Inches(0.55), Inches(7.04), Inches(12.23), Inches(0.015), fill_color=BORDER)
    add_text(
        slide, Inches(0.55), Inches(7.09), Inches(8.5), Inches(0.28),
        "Bluestock Mutual Fund Capstone  |  Calwin Fernandes  |  Release v1.0",
        size=8.5, color=MUTED,
    )
    add_text(
        slide, Inches(11.3), Inches(7.09), Inches(1.48), Inches(0.28),
        f"Slide {slide_num} / {TOTAL_SLIDES}",
        size=8.5, bold=True, color=NAVY, align=PP_ALIGN.RIGHT,
    )


def add_kpi_card(slide, x, y, w, h, val: str, label: str, sub: str, accent=TEAL):
    add_rect(slide, x, y, w, h, fill_color=WHITE, border_color=BORDER, border_pt=0.8)
    add_rect(slide, x, y, w, Inches(0.07), fill_color=accent)
    add_text(slide, x + Inches(0.10), y + Inches(0.18), w - Inches(0.20), Inches(0.48), val, size=23, bold=True, color=accent, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
    add_text(slide, x + Inches(0.10), y + Inches(0.68), w - Inches(0.20), Inches(0.26), label.upper(), size=8.5, bold=True, color=NAVY, align=PP_ALIGN.CENTER)
    add_text(slide, x + Inches(0.10), y + Inches(0.92), w - Inches(0.20), Inches(0.24), sub, size=8.0, color=MUTED, align=PP_ALIGN.CENTER)


def add_picture_fit(slide, img_bytes: bytes, x, y, box_w, box_h, frame=True, caption: str | None = None):
    """Fit image inside (box_w, box_h) preserving aspect ratio with zero distortion."""
    pad = Inches(0.08) if frame else Inches(0)
    cap_h = Inches(0.26) if caption else Inches(0)
    if frame:
        add_rect(slide, x, y, box_w, box_h, fill_color=WHITE, border_color=BORDER, border_pt=0.75)

    avail_w = box_w - 2 * pad
    avail_h = box_h - 2 * pad - cap_h

    with PILImage.open(io.BytesIO(img_bytes)) as im:
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        elif im.mode == "RGBA":
            bg = PILImage.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[3])
            im = bg
        if im.width > 1600:
            nh = max(1, int(im.height * (1600 / im.width)))
            im = im.resize((1600, nh), PILImage.Resampling.LANCZOS)
        w_px, h_px = im.size
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        buf.seek(0)

    scale = min(float(avail_w) / w_px, float(avail_h) / h_px)
    draw_w = int(w_px * scale)
    draw_h = int(h_px * scale)
    draw_x = int(x + pad + (avail_w - draw_w) / 2)
    draw_y = int(y + pad + (avail_h - draw_h) / 2)
    slide.shapes.add_picture(buf, draw_x, draw_y, width=draw_w, height=draw_h)

    if caption:
        add_text(
            slide, x + Inches(0.08), y + box_h - cap_h - Inches(0.02),
            box_w - Inches(0.16), cap_h,
            caption, size=7.8, italic=True, color=MUTED, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
        )


def add_chart_file(slide, path: Path, x, y, box_w, box_h, caption: str | None = None):
    if path.exists():
        add_picture_fit(slide, path.read_bytes(), x, y, box_w, box_h, frame=True, caption=caption)
    else:
        add_rect(slide, x, y, box_w, box_h, fill_color=WHITE, border_color=BORDER)
        add_text(slide, x, y + box_h / 2 - Inches(0.15), box_w, Inches(0.3), f"[Missing chart: {path.name}]", size=10, color=MUTED, align=PP_ALIGN.CENTER)


def add_styled_table(slide, x, y, w, h, headers, rows, col_fracs, aligns=None, font_size=9.0):
    n_rows = len(rows) + 1
    n_cols = len(headers)
    shape = slide.shapes.add_table(n_rows, n_cols, x, y, w, h)
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = True
    for ci, frac in enumerate(col_fracs):
        tbl.columns[ci].width = int(w * frac)

    for ci, text in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Pt(6)
        cell.margin_right = Pt(6)
        cell.margin_top = Pt(4)
        cell.margin_bottom = Pt(4)
        p = cell.text_frame.paragraphs[0]
        p.alignment = aligns[ci] if aligns else PP_ALIGN.LEFT
        r = p.add_run()
        r.text = text
        r.font.name = FONT
        r.font.size = Pt(font_size)
        r.font.bold = True
        r.font.color.rgb = WHITE

    for ri, row in enumerate(rows, start=1):
        bg = WHITE if ri % 2 == 1 else CANVAS
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Pt(6)
            cell.margin_right = Pt(6)
            cell.margin_top = Pt(3)
            cell.margin_bottom = Pt(3)
            p = cell.text_frame.paragraphs[0]
            p.alignment = aligns[ci] if aligns else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            r.font.name = FONT
            r.font.size = Pt(font_size - 0.3)
            r.font.color.rgb = NAVY
    return tbl


def make_alpha_beta_png(dim_fund: pd.DataFrame) -> bytes:
    """Create a crisp Bluestock-themed Alpha vs. Beta scatter plot (sized by Sharpe)."""
    plt.rcParams["font.family"] = "Segoe UI"
    fig, ax = plt.subplots(figsize=(7.6, 4.6), dpi=180)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#F8FAFC")

    cat_colors = {
        "Large Cap": "#0B1F3A",
        "Mid Cap": "#0D9488",
        "Small Cap": "#DC2626",
        "Flexi Cap": "#D97706",
        "Liquid": "#64748B",
        "Gilt": "#94A3B8",
        "Short Duration": "#475569",
    }
    for sub, grp in dim_fund.groupby("sub_category"):
        col = cat_colors.get(sub, "#334155")
        sizes = (grp["sharpe_ratio"].clip(lower=0.05) * 180) + 35
        ax.scatter(
            grp["beta"], grp["alpha"],
            s=sizes, c=col, alpha=0.82, edgecolors="#FFFFFF", linewidth=0.9,
            label=sub if sub in cat_colors else None,
        )

    # Annotate top 3 notable schemes
    top3 = dim_fund.sort_values("scorecard_rank").head(3)
    offsets = [(10, -14), (-85, 10), (8, 8)]
    for (_, row), (dx, dy) in zip(top3.iterrows(), offsets):
        ax.annotate(
            short_scheme(row["scheme_name"], 22),
            (row["beta"], row["alpha"]),
            xytext=(dx, dy), textcoords="offset points",
            fontsize=7.6, fontweight="bold", color="#0B1F3A",
            arrowprops=dict(arrowstyle="-", color="#94A3B8", lw=0.7),
        )

    ax.axhline(0, color="#DC2626", linestyle="--", linewidth=0.9, alpha=0.6)
    ax.axvline(1.0, color="#475569", linestyle=":", linewidth=0.9, alpha=0.7)
    ax.text(1.01, ax.get_ylim()[0] + 0.012, "β = 1.0 (Market)", fontsize=7.2, color="#475569")

    ax.set_title("Jensen's Alpha vs. Market Beta (Bubble Size = Sharpe Ratio)", fontsize=11.5, fontweight="bold", color="#0B1F3A", pad=10)
    ax.set_xlabel("Market Beta (β)", fontsize=9.5, color="#475569", fontweight="bold")
    ax.set_ylabel("Annualized Jensen's Alpha (α)", fontsize=9.5, color="#475569", fontweight="bold")
    ax.grid(True, linestyle="--", alpha=0.45, color="#CBD5E1")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.legend(loc="lower right", frameon=True, facecolor="#FFFFFF", edgecolor="#E2E8F0", fontsize=7.5, ncol=2)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180, facecolor="#FFFFFF")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def render_pbi_pages(pdf_path: Path, dpi: int = 140) -> list[bytes]:
    if fitz is None or not pdf_path.exists():
        return []
    out: list[bytes] = []
    doc = fitz.open(str(pdf_path))
    try:
        mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
        for page in doc:
            out.append(page.get_pixmap(matrix=mat, alpha=False).tobytes("png"))
    finally:
        doc.close()
    return out


# ---------------------------------------------------------------------------
# Build All 12 Slides
# ---------------------------------------------------------------------------
def build_presentation(d: dict) -> Path:
    OUTPUT_PPTX.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank = prs.slide_layouts[6]

    # -----------------------------------------------------------------------
    # SLIDE 1 — TITLE SLIDE
    # -----------------------------------------------------------------------
    s1 = prs.slides.add_slide(blank)
    set_slide_bg(s1, NAVY)
    add_rect(s1, Inches(0), Inches(0), Inches(0.18), SLIDE_H, fill_color=TEAL)
    add_rect(s1, Inches(10.6), Inches(0), Inches(2.733), SLIDE_H, fill_color=NAVY_SOFT)
    add_rect(s1, Inches(11.9), Inches(0), Inches(1.433), SLIDE_H, fill_color=RGBColor(0x0F, 0x2D, 0x52))

    # Pill tag
    pill = add_rect(s1, Inches(0.85), Inches(1.15), Inches(3.25), Inches(0.40), fill_color=TEAL, rounded=True)
    add_text(s1, Inches(0.85), Inches(1.15), Inches(3.25), Inches(0.40), "CAPSTONE FINAL DECK  ·  RELEASE v1.0", size=9.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)

    add_text(
        s1, Inches(0.85), Inches(1.85), Inches(9.4), Inches(2.15),
        "Bluestock Mutual Fund\nAnalytics & Risk Intelligence\nCapstone",
        size=42, bold=True, color=WHITE, line_spacing=1.08,
    )
    add_rect(s1, Inches(0.85), Inches(4.22), Inches(1.65), Inches(0.07), fill_color=TEAL)
    add_text(
        s1, Inches(0.85), Inches(4.48), Inches(9.1), Inches(0.75),
        "End-to-End Data Engineering  ·  Quantitative Performance & VaR/CVaR Risk Modeling\nInvestor Cohort Retention  ·  4-Page Interactive Power BI Dashboard",
        size=14, color=RGBColor(0xCB, 0xD5, 0xE1), line_spacing=1.35,
    )
    add_text(
        s1, Inches(0.85), Inches(6.20), Inches(6.5), Inches(0.55),
        f"Authored by Calwin Fernandes   |   {datetime.now().strftime('%B %Y')}",
        size=12.5, bold=True, color=RGBColor(0x5E, 0xEA, 0xD4),
    )

    # 4 Headline Stat Pills on right panel
    stat_pills = [
        (f"₹{d['total_aum_lakh_cr']:.2f}L Cr", "Total Industry AUM"),
        (f"₹{d['latest_sip_cr']/1000:.0f}K Cr", "Latest Monthly SIP"),
        (f"{d['avg_cagr_3y']:.2f}%", "Avg 3Y Fund CAGR"),
        (f"{d['total_investors']:,}", "Active Investors"),
    ]
    for i, (sv, sl) in enumerate(stat_pills):
        py = Inches(1.35 + i * 1.25)
        add_rect(s1, Inches(10.88), py, Inches(2.10), Inches(0.95), fill_color=NAVY, border_color=TEAL, border_pt=1.2, rounded=True)
        add_text(s1, Inches(10.88), py + Inches(0.12), Inches(2.10), Inches(0.45), sv, size=18, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s1, Inches(10.88), py + Inches(0.57), Inches(2.10), Inches(0.28), sl, size=8.5, color=RGBColor(0x99, 0xF6, 0xE4), align=PP_ALIGN.CENTER)

    # -----------------------------------------------------------------------
    # SLIDE 2 — PROJECT SCOPE & END-TO-END ARCHITECTURE
    # -----------------------------------------------------------------------
    s2 = prs.slides.add_slide(blank)
    add_chrome(s2, 2, "01 · Architecture & Scope", "Project Scope & End-to-End Pipeline (Days 1–7)")

    stages = [
        ("DAY 1", "Ingestion &\nLive NAV", "10 raw CSVs,\nAMFI checks,\nmfapi.in live", NAVY),
        ("DAY 2", "ETL & SQLite\nWarehouse", "64.3K NAV rows,\n11 tables,\n10 SQL queries", TEAL),
        ("DAY 3", "Exploratory\nAnalysis", "16 PNG charts,\n10 core industry\ninsights", NAVY),
        ("DAY 4", "Performance\nScorecard", "CAGR, Sharpe,\nAlpha/Beta,\n0–100 rank", TEAL),
        ("DAY 5", "Risk & Cohort\nAnalytics", "VaR/CVaR, HHI,\ncohorts, 3-tier\nrecommender", AMBER),
        ("DAY 6", "Power BI\nDashboard", "Star schema,\n_Measures DAX,\n4-page PBIX", NAVY),
        ("DAY 7", "Executive\nRelease v1.0", "9-pg PDF report,\n12-slide PPTX,\nGit tag v1.0", CORAL),
    ]
    cw = Inches(1.62)
    gap = Inches(0.15)
    sx = Inches(0.55)
    for i, (day, title, desc, acc) in enumerate(stages):
        x = sx + i * (cw + gap)
        add_rect(s2, x, Inches(1.30), cw, Inches(2.05), fill_color=WHITE, border_color=BORDER, border_pt=0.9)
        add_rect(s2, x, Inches(1.30), cw, Inches(0.40), fill_color=acc)
        add_text(s2, x, Inches(1.30), cw, Inches(0.40), day, size=10.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s2, x + Inches(0.08), Inches(1.80), cw - Inches(0.16), Inches(0.58), title, size=11, bold=True, color=NAVY, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s2, x + Inches(0.08), Inches(2.42), cw - Inches(0.16), Inches(0.80), desc, size=8.8, color=SLATE, align=PP_ALIGN.CENTER)
        if i < len(stages) - 1:
            add_text(s2, x + cw, Inches(2.12), gap, Inches(0.4), "›", size=18, bold=True, color=TEAL, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)

    # Bottom: 2 Star-Schema summary boxes
    add_rect(s2, Inches(0.55), Inches(3.75), Inches(6.0), Inches(2.90), fill_color=WHITE, border_color=BORDER, border_pt=0.9)
    add_rect(s2, Inches(0.55), Inches(3.75), Inches(6.0), Inches(0.07), fill_color=NAVY)
    add_text(s2, Inches(0.80), Inches(3.92), Inches(5.5), Inches(0.35), "Star-Schema Data Model (Zero M:M Joins)", size=14, bold=True, color=NAVY)
    add_bullets(s2, Inches(0.80), Inches(4.35), Inches(5.5), Inches(2.10), [
        "dim_fund (40 rows × 73 cols): PK scheme_code with merged Day 4/5 static KPIs.",
        "dim_date (1,608 rows × 6 cols): Complete calendar (2022-01-03 → 2026-05-29).",
        "8 Fact Tables: NAV (64,320), Transactions (32,778), Holdings (322), AUM (90), SIP (48), Category Flows (144), Cohorts (21), Recommendations (15).",
        "Single-Direction 1:* Links: Zero duplicate PKs, zero orphan foreign keys.",
    ], size=10.5, space_after=8)

    add_rect(s2, Inches(6.78), Inches(3.75), Inches(6.0), Inches(2.90), fill_color=WHITE, border_color=BORDER, border_pt=0.9)
    add_rect(s2, Inches(6.78), Inches(3.75), Inches(6.0), Inches(0.07), fill_color=TEAL)
    add_text(s2, Inches(7.03), Inches(3.92), Inches(5.5), Inches(0.35), "Technology Stack & Deliverables", size=14, bold=True, color=NAVY)
    add_bullets(s2, Inches(7.03), Inches(4.35), Inches(5.5), Inches(2.10), [
        "Data & Analytics: Python 3.14, Pandas, NumPy, SciPy, SQLite, mfapi.in API.",
        "Visualization: Matplotlib, Seaborn, Plotly & Power BI Desktop (DAX + JSON Theme).",
        "Reporting Suite: ReportLab (9-pg PDF) & python-pptx (12-slide 16:9 deck).",
        "Reproducibility: Version-controlled scripts, ETL logs & data dictionary.",
    ], size=10.5, space_after=8)

    # -----------------------------------------------------------------------
    # SLIDE 3 — INDUSTRY OVERVIEW & HEADLINE KPIS
    # -----------------------------------------------------------------------
    s3 = prs.slides.add_slide(blank)
    add_chrome(s3, 3, "02 · Industry Overview", "Indian Mutual Fund Scale & SIP Momentum")

    kw = Inches(2.90)
    kg = Inches(0.21)
    k_items = [
        (f"₹{d['total_aum_lakh_cr']:.2f} Lakh Cr", "Total Industry AUM", "Dec 2025 snapshot across AMCs", NAVY),
        (f"₹{d['latest_sip_cr']/1000:.0f}K Cr", "Latest Monthly SIP", "₹31,002 Cr (2.7× vs Jan 2022)", TEAL),
        (f"{d['total_folios_cr']:.2f} Cr", "Active SIP Folios", "Broadening retail participation", AMBER),
        (f"{d['active_schemes']}", "Active Schemes", "34 Equity · 6 Debt tracked", NAVY),
    ]
    for i, (v, l, sub, acc) in enumerate(k_items):
        add_kpi_card(s3, Inches(0.55) + i * (kw + kg), Inches(1.22), kw, Inches(1.28), v, l, sub, acc)

    add_chart_file(
        s3, CHARTS_DIR / "03_monthly_sip_inflows.png",
        Inches(0.55), Inches(2.75), Inches(8.15), Inches(4.05),
        caption="Monthly SIP Inflows & YoY Growth (Jan 2022 – Dec 2025)",
    )
    add_rect(s3, Inches(8.92), Inches(2.75), Inches(3.86), Inches(4.05), fill_color=WHITE, border_color=BORDER, border_pt=0.8)
    add_rect(s3, Inches(8.92), Inches(2.75), Inches(3.86), Inches(0.07), fill_color=TEAL)
    add_text(s3, Inches(9.18), Inches(2.98), Inches(3.35), Inches(0.35), "Key Industry Takeaways", size=14, bold=True, color=NAVY)
    add_bullets(s3, Inches(9.18), Inches(3.45), Inches(3.35), Inches(3.10), [
        "Structural Demand: Monthly SIPs climbed steadily from ₹11.5K Cr to ₹31.0K Cr over 4 years.",
        "Folio Expansion: 9.35 Cr active SIP folios anchor resilient domestic liquidity.",
        "Semi-Additive Tracking: Power BI isolates the latest AUM snapshot to avoid double-counting.",
        "Live Refresh Ready: Daily NAV feeds integrate cleanly via mfapi.in endpoints.",
    ], size=10.8, space_after=10)

    # -----------------------------------------------------------------------
    # SLIDE 4 — AMC DOMINANCE & CATEGORY NET INFLOWS
    # -----------------------------------------------------------------------
    s4 = prs.slides.add_slide(blank)
    add_chrome(s4, 4, "03 · Market Structure", "AMC Dominance & Category Net Inflows")

    add_chart_file(
        s4, CHARTS_DIR / "02_aum_growth_amc.png",
        Inches(0.55), Inches(1.22), Inches(6.0), Inches(3.55),
        caption="AMC-wise AUM Growth Trajectory (Mar 2022 – Dec 2025)",
    )
    add_chart_file(
        s4, CHARTS_DIR / "04_category_inflow_heatmap.png",
        Inches(6.78), Inches(1.22), Inches(6.0), Inches(3.55),
        caption="Monthly Net Inflows Heatmap by SEBI Category (Apr 2024 – Mar 2025)",
    )

    # Top 5 AMCs table + Category highlight box
    amc_rows = [
        [str(i + 1), str(r["fund_house"]), f"₹{r['aum_lakh_cr']:.2f} L Cr", f"{r['aum_lakh_cr']/d['total_aum_lakh_cr']*100:.1f}%", str(int(r["num_schemes"]))]
        for i, r in d["aum_latest"].head(5).iterrows()
    ]
    add_styled_table(
        s4, Inches(0.55), Inches(4.95), Inches(7.2), Inches(1.90),
        ["#", "Top Asset Management Company", "AUM (Dec 25)", "Share", "Schemes"],
        amc_rows,
        [0.08, 0.43, 0.21, 0.14, 0.14],
        [PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.CENTER],
        font_size=9.5,
    )
    add_rect(s4, Inches(7.98), Inches(4.95), Inches(4.80), Inches(1.90), fill_color=WHITE, border_color=BORDER, border_pt=0.8)
    add_rect(s4, Inches(7.98), Inches(4.95), Inches(0.08), Inches(1.90), fill_color=NAVY)
    add_text(s4, Inches(8.22), Inches(5.08), Inches(4.4), Inches(0.32), "Concentration & Flow Highlights", size=12.5, bold=True, color=NAVY)
    add_bullets(s4, Inches(8.22), Inches(5.43), Inches(4.38), Inches(1.30), [
        "Top 3 AMCs (SBI, ICICI Pru, HDFC): Hold ₹32.54L Cr (>51% of total).",
        "Net Inflow Leaders: Liquid, Sectoral/Thematic & Flexi Cap lead FY25 inflows.",
    ], size=10.0, space_after=6)

    # -----------------------------------------------------------------------
    # SLIDE 5 — FUND PERFORMANCE SCORECARD
    # -----------------------------------------------------------------------
    s5 = prs.slides.add_slide(blank)
    add_chrome(s5, 5, "04 · Performance Analytics", "Fund Performance Scorecard (0–100 Composite Rank)")

    p_kpis = [
        (f"{d['avg_cagr_3y']:.2f}%", "Avg 3Y CAGR", "Strong equity compounding", NAVY),
        ("84.36 / 100", "Top Scorecard Score", "Mirae Asset Large Cap", TEAL),
        (f"{d['pos_alpha_cnt']} / 40", "Positive Alpha Funds", "Outperformed β benchmark", AMBER),
    ]
    for i, (v, l, sub, acc) in enumerate(p_kpis):
        add_kpi_card(s5, Inches(0.55) + i * Inches(4.15), Inches(1.18), Inches(3.93), Inches(1.15), v, l, sub, acc)

    tf_rows = [
        [
            f"#{int(r['scorecard_rank'])}",
            short_scheme(r["scheme_name"], 26),
            str(r["sub_category"]),
            f"{r['scorecard_score']:.2f}",
            f"{r['cagr_3y']*100:.1f}%",
            f"{r['sharpe_ratio']:.2f}",
        ]
        for _, r in d["top_funds"].iterrows()
    ]
    add_styled_table(
        s5, Inches(0.55), Inches(2.58), Inches(5.95), Inches(2.85),
        ["Rank", "Scheme Name", "Category", "Score", "3Y CAGR", "Sharpe"],
        tf_rows,
        [0.09, 0.41, 0.16, 0.11, 0.12, 0.11],
        [PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT],
        font_size=9.2,
    )
    add_rect(s5, Inches(0.55), Inches(5.60), Inches(5.95), Inches(1.22), fill_color=TEAL_LIGHT, border_color=TEAL, border_pt=0.8)
    add_text(
        s5, Inches(0.75), Inches(5.72), Inches(5.55), Inches(0.98),
        "Scorecard Formula (Day 4): Equal-weight percentile ranking across 3Y CAGR, Sharpe Ratio, "
        "Jensen's Alpha, Expense Ratio (inverse), and Max Drawdown. ICICI Pru Midcap and HDFC "
        "Mid-Cap Opportunities tie for #2 at 81.79 / 100.",
        size=10.0, color=NAVY, valign=MSO_ANCHOR.MIDDLE, line_spacing=1.28,
    )

    add_chart_file(
        s5, CHARTS_DIR / "benchmark_comparison_3yr.png",
        Inches(6.72), Inches(2.58), Inches(6.06), Inches(4.24),
        caption="3-Year Fund CAGR vs. Assigned Market Benchmarks",
    )

    # -----------------------------------------------------------------------
    # SLIDE 6 — RISK-ADJUSTED RETURN ANALYSIS (ALPHA vs BETA & SHARPE)
    # -----------------------------------------------------------------------
    s6 = prs.slides.add_slide(blank)
    add_chrome(s6, 6, "05 · Risk-Adjusted Returns", "Alpha vs. Beta Frontier & Sharpe Efficiency")

    ab_bytes = make_alpha_beta_png(d["dim_fund"])
    add_picture_fit(
        s6, ab_bytes,
        Inches(0.55), Inches(1.25), Inches(8.15), Inches(5.52),
        frame=True, caption="Custom Bluestock Scatter — All 40 schemes deliver positive Jensen's Alpha",
    )

    add_kpi_card(s6, Inches(8.92), Inches(1.25), Inches(3.86), Inches(1.22), f"{d['avg_sharpe']:.2f}", "Avg Sharpe Ratio", "Best: Mirae Large Cap (1.45)", TEAL)
    add_kpi_card(s6, Inches(8.92), Inches(2.62), Inches(3.86), Inches(1.22), f"{d['avg_sortino']:.2f}", "Avg Sortino Ratio", "Downside-adjusted efficiency", NAVY)

    add_rect(s6, Inches(8.92), Inches(4.02), Inches(3.86), Inches(2.75), fill_color=WHITE, border_color=BORDER, border_pt=0.8)
    add_rect(s6, Inches(8.92), Inches(4.02), Inches(3.86), Inches(0.07), fill_color=AMBER)
    add_text(s6, Inches(9.16), Inches(4.20), Inches(3.38), Inches(0.32), "Portfolio Implications", size=13, bold=True, color=NAVY)
    add_bullets(s6, Inches(9.16), Inches(4.58), Inches(3.38), Inches(2.05), [
        "100% Positive Alpha: Active selection beats benchmarks across equity & debt.",
        "Large Cap Sweet Spot: Lower beta with strong Sharpe efficiency (1.03–1.45).",
        "Direct Fee Edge: Direct plans save ~57 bps/yr (0.78% vs 1.35% ER).",
    ], size=10.2, space_after=8)

    # -----------------------------------------------------------------------
    # SLIDE 7 — TAIL RISK ASSESSMENT (VaR / CVaR)
    # -----------------------------------------------------------------------
    s7 = prs.slides.add_slide(blank)
    add_chrome(s7, 7, "06 · Tail Risk Modeling", "Downside Risk: 95% Historical VaR vs. CVaR")

    add_kpi_card(s7, Inches(0.55), Inches(1.22), Inches(3.85), Inches(1.25), f"{d['avg_var95']:.2f}%", "Avg 95% Historical VaR", "Typical 1-day worst loss (95% CI)", AMBER)
    add_kpi_card(s7, Inches(4.62), Inches(1.22), Inches(3.85), Inches(1.25), f"{d['worst_cvar95']:.2f}%", "Worst 95% CVaR", "ABSL Small Cap expected shortfall", CORAL)
    add_kpi_card(s7, Inches(8.69), Inches(1.22), Inches(4.09), Inches(1.25), "-0.04%", "Lowest Risk CVaR (Liquid)", "Ideal capital-preservation anchor", TEAL)

    add_chart_file(
        s7, CHARTS_DIR / "17_var_cvar_risk_profile.png",
        Inches(0.55), Inches(2.70), Inches(12.23), Inches(3.55),
        caption="1-Day 95% Historical VaR & Conditional VaR (Expected Shortfall) across all 40 tracked schemes",
    )
    add_rect(s7, Inches(0.55), Inches(6.35), Inches(12.23), Inches(0.53), fill_color=WHITE, border_color=CORAL, border_pt=0.9)
    add_text(
        s7, Inches(0.75), Inches(6.35), Inches(11.83), Inches(0.53),
        "Risk Governance Takeaway:  Small-cap funds exhibit >2× higher tail losses than large-cap funds and >80× higher tail losses than liquid funds — necessitating strict investment-horizon gating during investor onboarding.",
        size=9.8, bold=True, color=NAVY, valign=MSO_ANCHOR.MIDDLE,
    )

    # -----------------------------------------------------------------------
    # SLIDE 8 — PORTFOLIO CONCENTRATION (HHI) & SECTOR ALLOCATION
    # -----------------------------------------------------------------------
    s8 = prs.slides.add_slide(blank)
    add_chrome(s8, 8, "07 · Portfolio Structure", "Concentration (HHI) & Equity Sector Allocation")

    add_kpi_card(s8, Inches(0.55), Inches(1.18), Inches(2.90), Inches(1.12), f"{d['avg_hhi']/1000:.2f}K", "Avg Portfolio HHI", f"Exact: {d['avg_hhi']:,.0f} (Diversified)", NAVY)
    add_kpi_card(s8, Inches(3.66), Inches(1.18), Inches(2.90), Inches(1.12), f"{d['low_conc_cnt']} / 34", "Low-Conc. Funds", "HHI < 1,500 threshold", TEAL)
    add_kpi_card(s8, Inches(6.77), Inches(1.18), Inches(2.90), Inches(1.12), "19.18%", "Top Sector: Banking", "Financial services anchor", AMBER)
    add_kpi_card(s8, Inches(9.88), Inches(1.18), Inches(2.90), Inches(1.12), "13.40% / 11.98%", "IT & Pharma Weights", "Auto 9.52% · Utilities 7.81%", NAVY)

    add_chart_file(
        s8, CHARTS_DIR / "18_portfolio_hhi_concentration.png",
        Inches(0.55), Inches(2.52), Inches(6.35), Inches(4.30),
        caption="Herfindahl-Hirschman Index (HHI) by Equity Scheme (Low < 1,500)",
    )
    add_chart_file(
        s8, CHARTS_DIR / "12_sector_allocation_donut.png",
        Inches(7.12), Inches(2.52), Inches(5.66), Inches(4.30),
        caption="Aggregate Disclosed Equity Sector Allocation (322 Holdings)",
    )

    # -----------------------------------------------------------------------
    # SLIDE 9 — RISK-PROFILED FUND RECOMMENDER ENGINE
    # -----------------------------------------------------------------------
    s9 = prs.slides.add_slide(blank)
    add_chrome(s9, 9, "08 · Advisory Engine", "3-Tier Risk-Profiled Fund Recommender")

    add_text(
        s9, Inches(0.55), Inches(1.08), Inches(12.23), Inches(0.42),
        "Ranks optimal schemes per risk tolerance using composite performance, tail-risk (VaR/CVaR), expense ratio, and HHI diversification scores:",
        size=11.5, color=SLATE, valign=MSO_ANCHOR.MIDDLE,
    )

    tiers = [
        ("Conservative", "Low Risk  ·  1–3 Yr Horizon\nCapital Preservation & Liquidity", SLATE, TEAL),
        ("Moderate", "Balanced Risk  ·  3–5 Yr Horizon\nLarge & Flexi Cap Core Wealth", NAVY, NAVY),
        ("Aggressive", "High Growth  ·  5+ Yr Horizon\nMid & Small Cap Alpha Compounding", AMBER, CORAL),
    ]
    tw = Inches(3.88)
    tg = Inches(0.295)
    for i, (tier, desc, hdr_col, badge_col) in enumerate(tiers):
        tx = Inches(0.55) + i * (tw + tg)
        add_rect(s9, tx, Inches(1.62), tw, Inches(5.05), fill_color=WHITE, border_color=BORDER, border_pt=1.0)
        add_rect(s9, tx, Inches(1.62), tw, Inches(0.92), fill_color=hdr_col)
        add_rect(s9, tx, Inches(2.54), tw, Inches(0.06), fill_color=badge_col)
        add_text(s9, tx + Inches(0.18), Inches(1.69), tw - Inches(0.36), Inches(0.36), tier.upper(), size=16, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        add_text(s9, tx + Inches(0.18), Inches(2.05), tw - Inches(0.36), Inches(0.44), desc, size=8.8, color=RGBColor(0xE2, 0xE8, 0xF0), align=PP_ALIGN.CENTER)

        sub = d["fact_rec"][d["fact_rec"]["risk_profile"] == tier].sort_values("recommendation_rank").head(3)
        for j, (_, r) in enumerate(sub.iterrows()):
            ry = Inches(2.78 + j * 1.24)
            add_rect(s9, tx + Inches(0.18), ry, tw - Inches(0.36), Inches(1.08), fill_color=CANVAS, border_color=BORDER, border_pt=0.7)
            add_text(
                s9, tx + Inches(0.30), ry + Inches(0.10), tw - Inches(0.60), Inches(0.40),
                f"#{int(r['recommendation_rank'])}  {short_scheme(r['scheme_name'], 27)}",
                size=10.5, bold=True, color=NAVY,
            )
            add_text(
                s9, tx + Inches(0.30), ry + Inches(0.47), tw - Inches(0.60), Inches(0.24),
                f"{r['sub_category']}   ·   Fit Score: {r['recommendation_score']:.2f}/100",
                size=8.8, bold=True, color=badge_col,
            )
            add_text(
                s9, tx + Inches(0.30), ry + Inches(0.73), tw - Inches(0.60), Inches(0.24),
                f"3Y CAGR: {r['cagr_3y']*100:.2f}%   |   95% VaR: {r['hist_var_95']*100:.2f}%",
                size=8.5, color=SLATE,
            )

    # -----------------------------------------------------------------------
    # SLIDE 10 — INVESTOR DEMOGRAPHICS & COHORT RETENTION
    # -----------------------------------------------------------------------
    s10 = prs.slides.add_slide(blank)
    add_chrome(s10, 10, "09 · Investor Intelligence", "Investor Demographics & Cohort Retention")

    inv_kpis = [
        (f"{d['total_investors']:,}", "Active Investors", "32,778 transactions", NAVY),
        (f"₹{d['total_vol_cr']:.2f} Cr", "Transaction Volume", "Jan 2024 – May 2025", TEAL),
        (f"{d['sip_share_pct']:.2f}%", "SIP Share (Value)", "60.1% share by count", AMBER),
        (f"{d['mean_q1_ret']:.2f}%", "Mean Q+1 Retention", f"2024Q1: {d['c24q1_q1']:.1f}% → {d['c24q1_q5']:.1f}% Q+5", NAVY),
    ]
    for i, (v, l, sub, acc) in enumerate(inv_kpis):
        add_kpi_card(s10, Inches(0.55) + i * (kw + kg), Inches(1.18), kw, Inches(1.18), v, l, sub, acc)

    add_chart_file(
        s10, CHARTS_DIR / "19_investor_cohort_retention.png",
        Inches(0.55), Inches(2.58), Inches(6.95), Inches(4.24),
        caption="Quarterly Cohort Retention Matrix (Q+0 to Q+5) — 2024Q1 sustains 55.16% at Q+5",
    )
    add_chart_file(
        s10, CHARTS_DIR / "10_city_tier_distribution.png",
        Inches(7.72), Inches(2.58), Inches(5.06), Inches(2.75),
        caption="T30 (65.86%) vs. B30 (34.14%) Volume Split",
    )
    add_rect(s10, Inches(7.72), Inches(5.48), Inches(5.06), Inches(1.34), fill_color=WHITE, border_color=BORDER, border_pt=0.8)
    add_rect(s10, Inches(7.72), Inches(5.48), Inches(0.08), Inches(1.34), fill_color=TEAL)
    add_bullets(s10, Inches(7.92), Inches(5.58), Inches(4.72), Inches(1.15), [
        f"Leading Age Group: {d['top_age']} drives ₹{d['top_age_vol']:.2f} Cr (41.2%).",
        "Top States: Punjab, Tamil Nadu & Madhya Pradesh.",
        "Retention Gap: 2024Q1 outperforms newer cohorts by +21 pts.",
    ], size=9.6, space_after=5)

    # -----------------------------------------------------------------------
    # SLIDE 11 — INTERACTIVE 4-PAGE POWER BI DASHBOARD SHOWCASE
    # -----------------------------------------------------------------------
    s11 = prs.slides.add_slide(blank)
    add_chrome(s11, 11, "10 · Business Intelligence", "Interactive 4-Page Power BI Dashboard Showcase")

    pbi_imgs = render_pbi_pages(PBI_PDF_PATH, dpi=140)
    pbi_titles = [
        ("Page 1 · Overview", NAVY),
        ("Page 2 · Performance", TEAL),
        ("Page 3 · Risk & Recommender", AMBER),
        ("Page 4 · Investors & Cohorts", NAVY),
    ]
    gw = Inches(5.98)
    gh = Inches(2.72)
    gx_gap = Inches(0.27)
    gy_gap = Inches(0.20)
    for idx, (pt_title, hdr_col) in enumerate(pbi_titles):
        col = idx % 2
        row = idx // 2
        px = Inches(0.55) + col * (gw + gx_gap)
        py = Inches(1.18) + row * (gh + gy_gap)
        add_rect(s11, px, py, gw, gh, fill_color=WHITE, border_color=BORDER, border_pt=0.9)
        add_rect(s11, px, py, gw, Inches(0.32), fill_color=hdr_col)
        add_text(s11, px + Inches(0.14), py, gw - Inches(0.28), Inches(0.32), pt_title, size=10.5, bold=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE)
        if idx < len(pbi_imgs):
            add_picture_fit(s11, pbi_imgs[idx], px + Inches(0.06), py + Inches(0.35), gw - Inches(0.12), gh - Inches(0.41), frame=False)
        else:
            add_text(s11, px, py + gh / 2, gw, Inches(0.3), "Preview PDF not found", size=10, color=MUTED, align=PP_ALIGN.CENTER)

    # -----------------------------------------------------------------------
    # SLIDE 12 — STRATEGIC RECOMMENDATIONS & NEXT STEPS
    # -----------------------------------------------------------------------
    s12 = prs.slides.add_slide(blank)
    add_chrome(s12, 12, "11 · Strategy & Roadmap", "Strategic Recommendations & Next Steps for Bluestock")

    actions = [
        ("01", "Convert Lumpsum to SIPs", "Target 26–35 age cohort (41.2% volume) with automated +10–15% annual SIP step-up nudges to lift SIP value share above 6.17%.", TEAL),
        ("02", "Accelerate B30 Retention", "Scale vernacular onboarding & ₹500 micro-SIPs in B30 cities (34.14% share) to lift Q+1 retention from 49.25% toward 2024Q1's 70.92%.", NAVY),
        ("03", "Embed Risk Recommender", "Deploy the 3-tier recommender inside KYC flows to match Conservative, Moderate & Aggressive users away from tail-risk mismatches.", AMBER),
        ("04", "Champion Direct Plans", "Highlight the 57 bps/yr fee advantage (0.78% Direct vs. 1.35% Regular ER) via a transparent 5-year Switch & Save calculator.", TEAL),
        ("05", "Automate Risk & NAV Ops", "Schedule daily mfapi.in refreshes with real-time alerts for HHI > 2,000, VaR spikes, or rolling negative alpha drift.", CORAL),
    ]
    ax_left = Inches(0.55)
    for i, (num, title, body, acc) in enumerate(actions):
        ay = Inches(1.22 + i * 0.94)
        add_rect(s12, ax_left, ay, Inches(12.23), Inches(0.80), fill_color=WHITE, border_color=BORDER, border_pt=0.8)
        add_rect(s12, ax_left, ay, Inches(0.75), Inches(0.80), fill_color=acc)
        add_text(s12, ax_left, ay, Inches(0.75), Inches(0.80), num, size=18, bold=True, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s12, ax_left + Inches(0.95), ay + Inches(0.08), Inches(3.25), Inches(0.64), title, size=13.5, bold=True, color=NAVY, valign=MSO_ANCHOR.MIDDLE)
        add_text(s12, ax_left + Inches(4.30), ay + Inches(0.08), Inches(7.70), Inches(0.64), body, size=11.0, color=SLATE, valign=MSO_ANCHOR.MIDDLE, line_spacing=1.2)

    # Closing Banner
    add_rect(s12, Inches(0.55), Inches(6.08), Inches(12.23), Inches(0.78), fill_color=NAVY)
    add_rect(s12, Inches(0.55), Inches(6.08), Inches(0.14), Inches(0.78), fill_color=TEAL)
    add_text(
        s12, Inches(0.92), Inches(6.08), Inches(8.6), Inches(0.78),
        "Thank You  ·  Bluestock Mutual Fund Analytics Capstone (Release v1.0)\nNext: Automated Cloud ETL  ·  Live Recommendation API  ·  Monte Carlo Goal Simulator",
        size=11.5, bold=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE, line_spacing=1.25,
    )
    add_text(
        s12, Inches(9.5), Inches(6.08), Inches(3.05), Inches(0.78),
        "Calwin Fernandes\ngithub.com/calwin2499",
        size=10.5, bold=True, color=RGBColor(0x5E, 0xEA, 0xD4), align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE,
    )

    prs.save(str(OUTPUT_PPTX))
    return OUTPUT_PPTX


def main() -> None:
    data = load_data()
    out = build_presentation(data)
    size_kb = out.stat().st_size / 1024
    prs = Presentation(str(out))
    print(f"[OK] Generated {out.relative_to(ROOT_DIR)} ({size_kb:,.1f} KB)")
    print(f"     Slide count: {len(prs.slides)}")


if __name__ == "__main__":
    main()
