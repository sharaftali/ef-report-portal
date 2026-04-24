"""SACS (Simple Automated Cash Flow System) PDF generator.

Matches the client's sample PDF exactly.

Page 1  Monthly Cashflow:
  - INFLOW (solid green circle) with amount in white box, $1,000 Floor
  - OUTFLOW (solid red circle) with amount in white box, $1,000 Floor
  - Thick red horizontal arrow: INFLOW → OUTFLOW, labelled "X = $/month"
  - L-shaped blue arrow into PRIVATE RESERVE (solid blue circle)
  - "MONTHLY CASHFLOW" footer label

Page 2  Long-Term Cashflow:
  - FICA ACCOUNT (light blue circle) — private reserve target
  - INVESTMENT ACCOUNT (dark navy circle) — Schwab / investment balance
  - Thick double-headed blue arrow between them
  - "6X Monthly Expenses + Deductibles" / "Remainder" labels
  - "LONG TERM CASHFLOW" + "(Magnified Private Reserve Cashflow)" footer
"""
from __future__ import annotations

import io
import logging
import math
from dataclasses import dataclass
from decimal import Decimal

from reportlab.lib.colors import HexColor, white, black
from reportlab.pdfgen.canvas import Canvas

from app.services.pdf.base_pdf import (
    PAGE_W, PAGE_H,
    FONT_BOLD, FONT_REGULAR, FONT_ITALIC,
    fmt_usd, fmt_quarter,
)

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════════════════
# Colours — matched to client sample
# ═══════════════════════════════════════════════════════════════════════════════
_C_INFLOW     = HexColor("#27AE60")   # solid green
_C_OUTFLOW    = HexColor("#E74C3C")   # solid red
_C_PR         = HexColor("#2E86C1")   # medium blue
_C_FICA       = HexColor("#AED6F1")   # light steel blue
_C_INVEST     = HexColor("#1A5276")   # dark navy
_C_INFLOW_ARR = HexColor("#E74C3C")   # red arrow (INFLOW → OUTFLOW)
_C_L_ARR      = HexColor("#85C1E9")   # light blue L-arrow (→ PR)
_C_DBL_ARR    = HexColor("#1A5276")   # dark navy double arrow (FICA ↔ INVEST)
_C_FLOOR      = white                 # floor label colour
_C_AMOUNT_TXT = HexColor("#1A237E")   # dark blue text inside white rectangle
_C_TITLE      = HexColor("#212121")   # page title
_C_MAGNIFIED  = HexColor("#2980B9")   # blue italic subtitle on page 2
_C_DASHED     = HexColor("#AED6F1")   # dashed centre line
_C_LABEL      = HexColor("#616161")   # below-circle labels

# ═══════════════════════════════════════════════════════════════════════════════
# Page 1 layout  (Letter: 612 × 792 pt)
# ═══════════════════════════════════════════════════════════════════════════════
# Circle dimensions
_R    = 90.0    # INFLOW / OUTFLOW / PR radius
_R2   = 95.0    # FICA / INVESTMENT radius (page 2, slightly larger)

# Page 1 circle centres
_IN_CX,  _IN_CY  = 175.0, 535.0    # INFLOW
_OUT_CX, _OUT_CY = 437.0, 535.0    # OUTFLOW
_PR_CX,  _PR_CY  = 306.0, 315.0    # PRIVATE RESERVE

# Page 1 arrows
_H_ARR_X1 = _IN_CX  + _R           # right edge of INFLOW
_H_ARR_X2 = _OUT_CX - _R           # left edge of OUTFLOW
_H_ARR_Y  = _IN_CY                  # same horizontal level

# L-arrow: vertical segment x, y-range; then horizontal to PR upper-left edge.
#
# CRITICAL: _L_VX must be < (_PR_CX - _R) = 216 to keep the vertical arm
# completely outside the PR circle.  265 caused it to pass through the circle.
#
#  PR circle geometry:  centre=(306,315), r=90
#    left edge at centre-y  : x = 306-90 = 216
#    upper-left tangent pt  : x ≈ 306-63 = 243, y ≈ 315+64 = 379  (45° quadrant)
#
_L_VX     = 192.0                   # well left of PR left edge (216)
_L_VTOP   = _IN_CY  - _R           # bottom of INFLOW/OUTFLOW circles  = 445
_L_VBOT   = _PR_CY  + 64.0         # upper-left tangent y of PR        ≈ 379
_L_HX_END = _PR_CX  - 63.0         # upper-left tangent x of PR        ≈ 243

# Page 2 circle centres
_FICA_CX, _FICA_CY   = 165.0, 390.0
_INV_CX,  _INV_CY    = 447.0, 390.0


# ═══════════════════════════════════════════════════════════════════════════════
# Domain exception / data model  (unchanged)
# ═══════════════════════════════════════════════════════════════════════════════

class MissingPdfDataError(Exception):
    def __init__(self, missing_fields: list[str]) -> None:
        self.missing_fields = missing_fields
        super().__init__("Cannot generate SACS PDF — missing: " + ", ".join(missing_fields))


@dataclass(frozen=True)
class SacsData:
    client_name:                str
    report_date_str:            str
    report_quarter:             int
    report_year:                int
    inflow:                     Decimal
    outflow:                    Decimal
    excess:                     Decimal
    is_negative_cash_flow:      bool
    private_reserve_balance:    Decimal
    schwab_investment_balance:  Decimal
    insurance_deductibles_total: Decimal
    monthly_expense_budget:     Decimal
    private_reserve_target:     Decimal


# ═══════════════════════════════════════════════════════════════════════════════
# Low-level drawing helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _fit(c: Canvas, text: str, font: str, max_sz: float, min_sz: float, max_w: float) -> float:
    sz = max_sz
    while sz > min_sz and c.stringWidth(text, font, sz) > max_w:
        sz -= 0.5
    return max(sz, min_sz)


def _draw_solid_circle(c: Canvas, cx: float, cy: float, r: float, color) -> None:
    """Draw a filled, borderless circle."""
    c.setFillColor(color)
    c.setStrokeColor(color)
    c.setLineWidth(0)
    c.circle(cx, cy, r, fill=1, stroke=0)


def _draw_amount_box(c: Canvas, cx: float, cy: float, w: float, h: float, text: str) -> None:
    """Draw the white rounded-rectangle amount box inside a circle."""
    x = cx - w / 2
    y = cy - h / 2
    c.setFillColor(white)
    c.setStrokeColor(HexColor("#CCCCCC"))
    c.setLineWidth(0.8)
    c.roundRect(x, y, w, h, 5, fill=1, stroke=1)
    fs = _fit(c, text, FONT_BOLD, 16, 8, w - 8)
    c.setFont(FONT_BOLD, fs)
    c.setFillColor(_C_AMOUNT_TXT)
    c.drawCentredString(cx, y + (h - fs) / 2 + 1, text)


def _draw_thick_arrow(
    c: Canvas, x1: float, y1: float, x2: float, y2: float,
    color, shaft_w: float = 10.0, head_len: float = 16.0, head_w: float = 18.0,
) -> None:
    """Draw a solid filled arrow from (x1,y1) to (x2,y2)."""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1:
        return
    ux, uy = dx / length, dy / length
    px, py = -uy, ux  # perpendicular unit

    hw  = shaft_w  / 2
    ahw = head_w   / 2

    shaft_end_x = x2 - ux * head_len
    shaft_end_y = y2 - uy * head_len

    path = c.beginPath()
    path.moveTo(x1 + px * hw,              y1 + py * hw)
    path.lineTo(shaft_end_x + px * hw,     shaft_end_y + py * hw)
    path.lineTo(shaft_end_x + px * ahw,    shaft_end_y + py * ahw)
    path.lineTo(x2,                         y2)
    path.lineTo(shaft_end_x - px * ahw,    shaft_end_y - py * ahw)
    path.lineTo(shaft_end_x - px * hw,     shaft_end_y - py * hw)
    path.lineTo(x1 - px * hw,              y1 - py * hw)
    path.close()
    c.setFillColor(color)
    c.drawPath(path, fill=1, stroke=0)


def _draw_double_headed_arrow(
    c: Canvas, x1: float, y: float, x2: float, color,
    shaft_w: float = 10.0, head_len: float = 18.0, head_w: float = 20.0,
) -> None:
    """Draw a ←→ double-headed horizontal arrow."""
    hw  = shaft_w / 2
    ahw = head_w  / 2

    lx = x1 + head_len
    rx = x2 - head_len

    path = c.beginPath()
    # Left arrowhead (points left)
    path.moveTo(x1, y)
    path.lineTo(lx,  y + ahw)
    path.lineTo(lx,  y + hw)
    # Shaft
    path.lineTo(rx,  y + hw)
    # Right arrowhead (points right)
    path.lineTo(rx,  y + ahw)
    path.lineTo(x2,  y)
    path.lineTo(rx,  y - ahw)
    path.lineTo(rx,  y - hw)
    # Shaft back
    path.lineTo(lx,  y - hw)
    path.lineTo(lx,  y - ahw)
    path.close()

    c.setFillColor(color)
    c.drawPath(path, fill=1, stroke=0)


def _draw_l_arrow(
    c: Canvas,
    vx: float, vtop: float, vbot: float,
    hx_end: float,
    color, shaft_w: float = 9.0, head_len: float = 14.0, head_w: float = 16.0,
) -> None:
    """Draw an L-shaped arrow: vertical segment down from (vx,vtop) to (vx,vbot),
    then horizontal to (hx_end, vbot) with the arrowhead at hx_end.
    """
    hw  = shaft_w / 2
    ahw = head_w  / 2

    # Determine horizontal direction
    going_left = hx_end < vx

    # Vertical segment (top to corner, no arrowhead)
    c.setFillColor(color)
    path = c.beginPath()
    path.moveTo(vx - hw, vtop)
    path.lineTo(vx + hw, vtop)
    path.lineTo(vx + hw, vbot)
    path.lineTo(vx - hw, vbot)
    path.close()
    c.drawPath(path, fill=1, stroke=0)

    # Horizontal arrow (corner to tip)
    if going_left:
        _draw_thick_arrow(c, vx, vbot, hx_end, vbot, color, shaft_w, head_len, head_w)
    else:
        _draw_thick_arrow(c, vx, vbot, hx_end, vbot, color, shaft_w, head_len, head_w)


def _draw_dashed_vline(
    c: Canvas, x: float, y_bot: float, y_top: float, color, dash: float = 6.0
) -> None:
    c.setStrokeColor(color)
    c.setLineWidth(1.2)
    c.setDash(dash, dash)
    c.line(x, y_bot, x, y_top)
    c.setDash([])


# ═══════════════════════════════════════════════════════════════════════════════
# Main circle drawing
# ═══════════════════════════════════════════════════════════════════════════════

def _draw_cashflow_circle(
    c: Canvas,
    cx: float, cy: float, r: float,
    color,
    label: str,           # e.g. "INFLOW" or "PRIVATE\nRESERVE"
    amount_str: str,      # e.g. "$15,000"
    floor_label: str | None = None,  # e.g. "$1,000 Floor"
) -> None:
    """Draw a large solid coloured circle with label, amount box, and optional floor text."""
    logger.debug(
        "_draw_cashflow_circle: %r at (%.0f,%.0f) r=%.0f amount=%s",
        label.replace("\n",""), cx, cy, r, amount_str,
    )

    _draw_solid_circle(c, cx, cy, r, color)

    # ── Label (bold white, upper portion) ─────────────────────────────────
    lines = label.split("\n")
    n     = len(lines)
    lfs   = 20 if n == 1 else 18
    gap   = 4

    # Position label above the amount box
    label_block_h = n * lfs + (n - 1) * gap
    label_cy_top  = cy + r * 0.30 + label_block_h / 2   # roughly upper third

    for i, line in enumerate(lines):
        fs = _fit(c, line, FONT_BOLD, lfs, 10, r * 1.6)
        c.setFont(FONT_BOLD, fs)
        c.setFillColor(white)
        c.drawCentredString(cx, label_cy_top - i * (fs + gap), line)

    # ── White amount rectangle (centre of circle) ──────────────────────────
    box_w = r * 1.35
    box_h = 24.0
    box_cy = cy - r * 0.10   # slightly below circle centre
    _draw_amount_box(c, cx, box_cy, box_w, box_h, amount_str)

    # ── Floor label (inside circle, near bottom) ───────────────────────────
    if floor_label:
        floor_y = cy - r * 0.62
        c.setFont(FONT_ITALIC, 9)
        c.setFillColor(_C_FLOOR)
        c.drawCentredString(cx, floor_y, floor_label)


# ═══════════════════════════════════════════════════════════════════════════════
# Page 1 — Monthly Cashflow
# ═══════════════════════════════════════════════════════════════════════════════

def _draw_page1(c: Canvas, data: SacsData) -> None:
    """Render the SACS Monthly Cashflow bubble diagram."""
    logger.info(
        "_draw_page1: inflow=%s outflow=%s excess=%s negative=%s",
        data.inflow, data.outflow, data.excess, data.is_negative_cash_flow,
    )

    # ── Title ──────────────────────────────────────────────────────────────
    c.setFont(FONT_BOLD, 18)
    c.setFillColor(_C_TITLE)
    c.drawCentredString(PAGE_W / 2, 748, "Simple Automated Cashflow System (SACS)")

    c.setFont(FONT_BOLD, 13)
    c.drawCentredString(PAGE_W / 2, 728, "Client Example")

    # Green "$" icon area  (top-left, matches sample)
    c.setFont(FONT_BOLD, 36)
    c.setFillColor(_C_INFLOW)
    c.drawString(54, 700, "$")

    # "X = Monthly Expenses" note  (top-right)
    c.setFont(FONT_REGULAR, 9)
    c.setFillColor(_C_LABEL)
    c.drawRightString(PAGE_W - 50, 715, "X = Monthly")
    c.drawRightString(PAGE_W - 50, 703, "Expenses")

    # ── INFLOW circle ──────────────────────────────────────────────────────
    logger.debug("_draw_page1: INFLOW at (%.0f,%.0f)", _IN_CX, _IN_CY)
    _draw_cashflow_circle(
        c, _IN_CX, _IN_CY, _R, _C_INFLOW,
        label="INFLOW",
        amount_str=fmt_usd(data.inflow),
        floor_label="$1,000 Floor",
    )

    # ── OUTFLOW circle ─────────────────────────────────────────────────────
    logger.debug("_draw_page1: OUTFLOW at (%.0f,%.0f)", _OUT_CX, _OUT_CY)
    _draw_cashflow_circle(
        c, _OUT_CX, _OUT_CY, _R, _C_OUTFLOW,
        label="OUTFLOW",
        amount_str=fmt_usd(data.outflow),
        floor_label="$1,000 Floor",
    )

    # ── PRIVATE RESERVE circle ─────────────────────────────────────────────
    logger.debug("_draw_page1: PRIVATE RESERVE at (%.0f,%.0f)", _PR_CX, _PR_CY)
    pr_amount = fmt_usd(data.excess) if not data.is_negative_cash_flow else f"({fmt_usd(abs(data.excess))})"
    _draw_cashflow_circle(
        c, _PR_CX, _PR_CY, _R, _C_PR,
        label="PRIVATE\nRESERVE",
        amount_str=pr_amount,
        floor_label=None,
    )

    # ── Horizontal arrow: INFLOW → OUTFLOW (red) ───────────────────────────
    logger.debug("_draw_page1: drawing INFLOW→OUTFLOW arrow")
    _draw_thick_arrow(
        c, _H_ARR_X1, _H_ARR_Y, _H_ARR_X2, _H_ARR_Y,
        _C_INFLOW_ARR, shaft_w=10, head_len=16, head_w=20,
    )

    # Arrow label (above and below)
    mid_x = (_H_ARR_X1 + _H_ARR_X2) / 2
    c.setFont(FONT_BOLD, 8.5)
    c.setFillColor(_C_OUTFLOW)
    arrow_label = f"X = {fmt_usd(data.outflow)}/month"
    c.drawCentredString(mid_x, _H_ARR_Y + 17, arrow_label)
    c.setFont(FONT_ITALIC, 7.5)
    c.setFillColor(_C_LABEL)
    c.drawCentredString(mid_x, _H_ARR_Y - 14, "Automated transfer on the 28th")

    # ── L-shaped arrow: excess flow → PRIVATE RESERVE (light blue) ─────────
    logger.debug(
        "_draw_page1: drawing L-arrow from (%.0f,%.0f→%.0f) to x=%.0f",
        _L_VX, _L_VTOP, _L_VBOT, _L_HX_END,
    )
    _draw_l_arrow(
        c, _L_VX, _L_VTOP, _L_VBOT, _L_HX_END,
        _C_L_ARR, shaft_w=9, head_len=14, head_w=18,
    )

    # L-arrow amount label — placed ABOVE the horizontal arm at its midpoint.
    # Verify it is outside the PR circle:
    #   PR centre (306,315) radius 90.
    #   Label point ≈ (217, _L_VBOT+14) ≈ (217, 393).
    #   Distance = sqrt((306-217)²+(315-393)²) = sqrt(89²+78²) ≈ 118 > 90  ✓
    lh_mid_x   = (_L_VX + _L_HX_END) / 2        # ≈ (192+243)/2 = 217.5
    excess_label = f"{fmt_usd(data.excess)}/mo"
    c.setFont(FONT_BOLD, 8.5)
    c.setFillColor(_C_L_ARR)
    c.drawCentredString(lh_mid_x, _L_VBOT + 14, excess_label)

    # ── "MONTHLY CASHFLOW" label ───────────────────────────────────────────
    footer_y = _PR_CY - _R - 22
    c.setFont(FONT_BOLD, 13)
    c.setFillColor(_C_TITLE)
    c.drawCentredString(PAGE_W / 2, footer_y, "MONTHLY CASHFLOW")

    # Dashed vertical centre line (visual divider, matches sample)
    _draw_dashed_vline(c, PAGE_W / 2, footer_y - 10, 690, _C_L_ARR, dash=5)

    logger.debug("_draw_page1: complete")


# ═══════════════════════════════════════════════════════════════════════════════
# Page 2 — Long-Term Cashflow
# ═══════════════════════════════════════════════════════════════════════════════

def _draw_page2(c: Canvas, data: SacsData) -> None:
    """Render the SACS Long-Term Cashflow (FICA ↔ Investment Account) diagram."""
    logger.info(
        "_draw_page2: pr_target=%s schwab=%s pr_balance=%s",
        data.private_reserve_target, data.schwab_investment_balance, data.private_reserve_balance,
    )

    # ── Title ──────────────────────────────────────────────────────────────
    c.setFont(FONT_BOLD, 18)
    c.setFillColor(_C_TITLE)
    c.drawCentredString(PAGE_W / 2, 748, "Simple Automated Cashflow System (SACS)")

    # Dashed vertical centre line
    _draw_dashed_vline(c, PAGE_W / 2, 155, 730, _C_DASHED, dash=6)

    # ── FICA ACCOUNT circle (light blue) ───────────────────────────────────
    logger.debug("_draw_page2: FICA at (%.0f,%.0f)", _FICA_CX, _FICA_CY)
    _draw_cashflow_circle(
        c, _FICA_CX, _FICA_CY, _R2, _C_FICA,
        label="FICA\nACCOUNT",
        amount_str=fmt_usd(data.private_reserve_target),
        floor_label=None,
    )

    # ── INVESTMENT ACCOUNT circle (dark navy) ──────────────────────────────
    logger.debug("_draw_page2: INVESTMENT at (%.0f,%.0f)", _INV_CX, _INV_CY)
    invest_balance = data.schwab_investment_balance
    invest_str = fmt_usd(invest_balance) + "+"
    _draw_cashflow_circle(
        c, _INV_CX, _INV_CY, _R2, _C_INVEST,
        label="INVESTMENT\nACCOUNT",
        amount_str=invest_str,
        floor_label=None,
    )

    # ── Double-headed arrow between circles ────────────────────────────────
    dbl_x1 = _FICA_CX + _R2 + 4
    dbl_x2 = _INV_CX  - _R2 - 4
    dbl_y  = (_FICA_CY + _INV_CY) / 2
    logger.debug("_draw_page2: double arrow from x=%.0f to x=%.0f at y=%.0f", dbl_x1, dbl_x2, dbl_y)
    _draw_double_headed_arrow(c, dbl_x1, dbl_y, dbl_x2, _C_DBL_ARR,
                               shaft_w=11, head_len=18, head_w=22)

    # ── Below-circle labels ────────────────────────────────────────────────
    label_y = _FICA_CY - _R2 - 18
    c.setFont(FONT_REGULAR, 9)
    c.setFillColor(_C_LABEL)
    c.drawCentredString(_FICA_CX, label_y, "6X Monthly Expenses + Deductibles")
    c.drawCentredString(_INV_CX,  label_y, "Remainder")

    # ── Footer ─────────────────────────────────────────────────────────────
    c.setFont(FONT_BOLD, 15)
    c.setFillColor(_C_TITLE)
    c.drawCentredString(PAGE_W / 2, 170, "LONG TERM  CASHFLOW")

    c.setFont(FONT_ITALIC, 11)
    c.setFillColor(_C_MAGNIFIED)
    c.drawCentredString(PAGE_W / 2, 148, "(Magnified Private Reserve Cashflow)")

    logger.debug("_draw_page2: complete")


# ═══════════════════════════════════════════════════════════════════════════════
# SacsGenerator
# ═══════════════════════════════════════════════════════════════════════════════

class SacsGenerator:
    """Deterministic SACS PDF generator — matches client sample layout."""

    @staticmethod
    def generate(data: SacsData) -> bytes:
        """Render the full 2-page SACS PDF and return bytes."""
        logger.info(
            "SacsGenerator.generate: client=%r q=%d/%d inflow=%s outflow=%s excess=%s",
            data.client_name, data.report_quarter, data.report_year,
            data.inflow, data.outflow, data.excess,
        )

        buf = io.BytesIO()
        c   = Canvas(buf, pagesize=(PAGE_W, PAGE_H))
        c.setTitle(
            f"SACS — {data.client_name} "
            f"{fmt_quarter(data.report_quarter, data.report_year)}"
        )

        # Page 1 — Monthly Cashflow
        logger.debug("SacsGenerator: drawing page 1")
        _draw_page1(c, data)
        c.showPage()

        # Page 2 — Long-Term Cashflow
        logger.debug("SacsGenerator: drawing page 2")
        _draw_page2(c, data)
        c.showPage()

        c.save()
        pdf_bytes = buf.getvalue()
        logger.info("SacsGenerator.generate: %d bytes produced", len(pdf_bytes))
        return pdf_bytes

    @staticmethod
    def build_from_report(report: object, client: object) -> SacsData:
        """Extract and validate SACS data from ORM objects.

        Raises:
            MissingPdfDataError: if private_reserve_balance, schwab_investment_balance,
                or insurance_deductibles_total are null in the snapshot.
        """
        from app.services.calculation_engine import (
            CalculationEngine, SacsInput, PrivateReserveInputs, coerce_decimal,
        )

        sd: dict       = report.snapshot_data or {}
        sacs_raw: dict = sd.get("sacs", {})

        def _get(key: str) -> Decimal | None:
            raw = sacs_raw.get(key)
            return coerce_decimal(raw, key) if raw is not None else None

        inflow  = _get("inflow_amount")  or coerce_decimal(client.monthly_salary,          "monthly_salary")
        outflow = _get("outflow_amount") or coerce_decimal(client.monthly_expense_budget,   "monthly_expense_budget")

        pr_balance  = _get("private_reserve_balance")
        schwab_bal  = _get("schwab_investment_balance")
        insurance   = _get("insurance_deductibles_total")

        missing = [
            name for name, val in (
                ("private_reserve_balance",     pr_balance),
                ("schwab_investment_balance",   schwab_bal),
                ("insurance_deductibles_total", insurance),
            )
            if val is None
        ]
        if missing:
            raise MissingPdfDataError(missing)

        sacs_out = CalculationEngine.calculate_sacs(SacsInput(inflow=inflow, outflow=outflow))
        target   = CalculationEngine.calculate_private_reserve_target(
            PrivateReserveInputs(
                monthly_expenses=coerce_decimal(client.monthly_expense_budget, "monthly_expense_budget"),
                insurance_deductibles=insurance,
            )
        )

        logger.info(
            "SacsGenerator.build_from_report: client=%s inflow=%s outflow=%s excess=%s target=%s",
            f"{client.first_name} {client.last_name}", inflow, outflow, sacs_out.excess, target,
        )

        return SacsData(
            client_name                 = f"{client.first_name} {client.last_name}",
            report_date_str             = report.report_date.strftime("%B %d, %Y"),
            report_quarter              = report.report_quarter,
            report_year                 = report.report_year,
            inflow                      = inflow,
            outflow                     = outflow,
            excess                      = sacs_out.excess,
            is_negative_cash_flow       = sacs_out.is_negative_cash_flow,
            private_reserve_balance     = pr_balance,
            schwab_investment_balance   = schwab_bal,
            insurance_deductibles_total = insurance,
            monthly_expense_budget      = coerce_decimal(client.monthly_expense_budget, "monthly_expense_budget"),
            private_reserve_target      = target,
        )
