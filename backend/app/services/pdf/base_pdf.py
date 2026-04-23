"""Shared PDF utilities for EF Financial Portal report generation.

Coordinate system
-----------------
ReportLab places (0, 0) at the **bottom-left** of the page.
x increases rightward; y increases upward.
All layout constants below are in points (72 pt = 1 inch).

Letter page: 612 × 792 pt  →  8.5" × 11"

Never use raw literals inside a generator module — always reference a constant
defined here so that layout changes have a single point of control.
"""
from __future__ import annotations

import io
import math
from decimal import Decimal, ROUND_HALF_UP

from reportlab.lib.colors import HexColor, Color, white, black
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen.canvas import Canvas

# ---------------------------------------------------------------------------
# Page geometry
# ---------------------------------------------------------------------------
PAGE_W, PAGE_H = LETTER          # 612.0 × 792.0
H_MARGIN = 54.0                  # horizontal margin (left & right)  – 0.75 in
V_MARGIN_TOP = 45.0              # top margin                         – 0.625 in
V_MARGIN_BOT = 45.0              # bottom margin                      – 0.625 in

# Header band (blue background, spans page width inside margins)
HEADER_BAND_H = 70.0
HEADER_BAND_Y = PAGE_H - V_MARGIN_TOP - HEADER_BAND_H   # 677.0  (bottom y)

# Footer band
FOOTER_LINE_Y = V_MARGIN_BOT + 20.0                      # 65.0   (y of rule)
FOOTER_TEXT_Y = V_MARGIN_BOT + 4.0                       # 49.0   (y of text)

# Usable content area
CONTENT_Y_TOP = HEADER_BAND_Y - 18.0                     # 659.0
CONTENT_Y_BOT = V_MARGIN_BOT + 36.0                      # 81.0

# ---------------------------------------------------------------------------
# SACS Page 1 — bubble diagram geometry
# ---------------------------------------------------------------------------
BUBBLE_W    = 188.0    # INFLOW / OUTFLOW bubble width
BUBBLE_H    = 112.0    # INFLOW / OUTFLOW bubble height
BUBBLE_R    = 16.0     # corner radius

BUBBLE_PR_W = 252.0    # PRIVATE RESERVE bubble (wider for longer title)
BUBBLE_PR_H = 112.0
BUBBLE_PR_R = 16.0

# Row 1 (INFLOW + OUTFLOW) — positioned in upper third of content area
ROW1_Y_BOT    = CONTENT_Y_TOP - 70.0 - BUBBLE_H          # 477.0
ROW1_Y_TOP    = ROW1_Y_BOT + BUBBLE_H                     # 589.0
ROW1_CENTER_Y = ROW1_Y_BOT + BUBBLE_H / 2.0               # 533.0

INFLOW_X = H_MARGIN                                        # 54.0
INFLOW_Y = ROW1_Y_BOT                                      # 477.0

OUTFLOW_X = PAGE_W - H_MARGIN - BUBBLE_W                  # 370.0  (612-54-188)
OUTFLOW_Y = ROW1_Y_BOT                                     # 477.0

# INFLOW right edge:  54 + 188 = 242  |  OUTFLOW left edge: 370  → 128pt gap

# Row 2 (PRIVATE RESERVE) — centered, below row 1
ROW2_GAP   = 90.0
PR_Y       = ROW1_Y_BOT - ROW2_GAP - BUBBLE_PR_H          # 275.0
PR_Y_TOP   = PR_Y + BUBBLE_PR_H                            # 387.0
PR_X       = (PAGE_W - BUBBLE_PR_W) / 2.0                 # 180.0  ((612-252)/2)
PR_CENTER_X = PR_X + BUBBLE_PR_W / 2.0                    # 306.0

# Arrow endpoints (connecting bubble edges)
ARROW1_FROM = (INFLOW_X + BUBBLE_W,    ROW1_CENTER_Y)     # (242, 533)  INFLOW  right-mid
ARROW1_TO   = (OUTFLOW_X,              ROW1_CENTER_Y)     # (370, 533)  OUTFLOW left-mid

ARROW2_FROM = (OUTFLOW_X + BUBBLE_W / 2.0, OUTFLOW_Y)     # (464, 477)  OUTFLOW bottom-mid
ARROW2_TO   = (PR_CENTER_X,             PR_Y_TOP)          # (306, 387)  PR      top-mid

# ---------------------------------------------------------------------------
# Typography
# ---------------------------------------------------------------------------
FONT_REGULAR = "Helvetica"
FONT_BOLD    = "Helvetica-Bold"
FONT_ITALIC  = "Helvetica-Oblique"

# ---------------------------------------------------------------------------
# Brand colours
# ---------------------------------------------------------------------------
COLOR_BRAND_BLUE     = HexColor("#1565C0")
COLOR_BRAND_BLUE_DK  = HexColor("#0D47A1")

COLOR_INFLOW_BORDER  = HexColor("#2E7D32")    # dark green
COLOR_INFLOW_FILL    = HexColor("#A5D6A7")    # medium-light green  (was #E8F5E9 — too pale)
COLOR_OUTFLOW_BORDER = HexColor("#C62828")    # dark red
COLOR_OUTFLOW_FILL   = HexColor("#EF9A9A")    # medium-light red    (was #FFEBEE — too pale)
COLOR_PR_BORDER      = HexColor("#1565C0")    # company blue
COLOR_PR_FILL        = HexColor("#90CAF9")    # medium-light blue   (was #E3F2FD — too pale)

COLOR_ARROW          = HexColor("#37474F")    # blue-grey
COLOR_BODY_TEXT      = HexColor("#212121")    # near-black
COLOR_LABEL_TEXT     = HexColor("#546E7A")    # secondary grey
COLOR_DIVIDER        = HexColor("#CFD8DC")    # light grey rule
COLOR_SUCCESS        = HexColor("#2E7D32")    # on-target indicator
COLOR_WARNING        = HexColor("#E65100")    # below-target indicator
COLOR_ROW_ALT        = HexColor("#F5F7FA")    # alternating row shade

# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def fmt_usd(amount: Decimal) -> str:
    """Format a Decimal as USD string without float arithmetic.

    Examples:
        fmt_usd(Decimal("1234567.89"))  →  "$1,234,567.89"
        fmt_usd(Decimal("-500"))        →  "-$500.00"
        fmt_usd(Decimal("0"))           →  "$0.00"
    """
    q = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = q < Decimal("0")
    abs_q = abs(q)
    s = f"{abs_q:.2f}"
    int_p, frac_p = s.split(".")
    int_with_commas = f"{int(int_p):,}"
    sign = "-" if negative else ""
    return f"{sign}${int_with_commas}.{frac_p}"


def fmt_quarter(quarter: int, year: int) -> str:
    return f"Q{quarter} {year}"


# ---------------------------------------------------------------------------
# Canvas factory
# ---------------------------------------------------------------------------

def make_canvas(buf: io.BytesIO, *, title: str, subject: str = "") -> Canvas:
    """Create a ReportLab Canvas with EF Portal metadata embedded."""
    c = Canvas(buf, pagesize=LETTER)
    c.setTitle(title)
    c.setAuthor("EF Financial Portal")
    c.setCreator("EF Financial Portal v1.0")
    c.setSubject(subject or title)
    return c


# ---------------------------------------------------------------------------
# Shared page furniture — header and footer
# ---------------------------------------------------------------------------

def draw_header(
    c: Canvas,
    client_name: str,
    subtitle: str,
    right_label: str,
) -> None:
    """Draw the full-width blue header band with client name, subtitle, date."""
    bx = H_MARGIN / 2.0
    bw = PAGE_W - H_MARGIN

    # Blue background
    c.setFillColor(COLOR_BRAND_BLUE)
    c.rect(bx, HEADER_BAND_Y, bw, HEADER_BAND_H, fill=1, stroke=0)

    # Thin darker top-edge rule for depth
    c.setFillColor(COLOR_BRAND_BLUE_DK)
    c.rect(bx, HEADER_BAND_Y + HEADER_BAND_H - 2, bw, 2, fill=1, stroke=0)

    # Client name (bold, white, left)
    c.setFillColor(white)
    c.setFont(FONT_BOLD, 15)
    c.drawString(H_MARGIN, HEADER_BAND_Y + 42, client_name)

    # Subtitle (regular, white, left)
    c.setFont(FONT_REGULAR, 10)
    c.drawString(H_MARGIN, HEADER_BAND_Y + 24, subtitle)

    # Right label (date / quarter, italic, white)
    c.setFont(FONT_ITALIC, 10)
    c.drawRightString(PAGE_W - H_MARGIN, HEADER_BAND_Y + 42, right_label)


def draw_footer(c: Canvas, page_num: int, total_pages: int) -> None:
    """Draw the horizontal rule and page-number footer."""
    c.setStrokeColor(COLOR_DIVIDER)
    c.setLineWidth(0.5)
    c.line(H_MARGIN, FOOTER_LINE_Y, PAGE_W - H_MARGIN, FOOTER_LINE_Y)

    c.setFillColor(COLOR_LABEL_TEXT)
    c.setFont(FONT_ITALIC, 7.5)
    c.drawString(H_MARGIN, FOOTER_TEXT_Y, "EF Financial Planning Portal — Confidential")
    c.drawRightString(PAGE_W - H_MARGIN, FOOTER_TEXT_Y, f"Page {page_num} of {total_pages}")


# ---------------------------------------------------------------------------
# Shared drawing primitives used across multiple generators
# ---------------------------------------------------------------------------

def draw_arrow(
    c: Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: Color = None,
    line_width: float = 2.0,
    arrow_size: float = 11.0,
) -> None:
    """Draw a solid line with a filled triangle arrowhead pointing at (x2, y2).

    Args:
        c:           ReportLab canvas.
        x1, y1:     Arrow start point.
        x2, y2:     Arrow tip point.
        color:       Stroke/fill colour (defaults to COLOR_ARROW).
        line_width:  Stroke width in points.
        arrow_size:  Length of the arrowhead in points.
    """
    if color is None:
        color = COLOR_ARROW
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 0.001:
        return

    ux, uy = dx / length, dy / length          # unit vector along arrow
    px, py = -uy, ux                            # perpendicular unit vector

    # Draw the shaft (leave room for arrowhead)
    shaft_end_x = x2 - ux * arrow_size * 0.75
    shaft_end_y = y2 - uy * arrow_size * 0.75

    c.setStrokeColor(color)
    c.setLineWidth(line_width)
    c.line(x1, y1, shaft_end_x, shaft_end_y)

    # Filled equilateral-ish arrowhead
    half = arrow_size * 0.45
    lx = x2 - ux * arrow_size + px * half
    ly = y2 - uy * arrow_size + py * half
    rx = x2 - ux * arrow_size - px * half
    ry = y2 - uy * arrow_size - py * half

    c.setFillColor(color)
    path = c.beginPath()
    path.moveTo(x2, y2)
    path.lineTo(lx, ly)
    path.lineTo(rx, ry)
    path.close()
    c.drawPath(path, fill=1, stroke=0)


def draw_h_rule(
    c: Canvas,
    x: float,
    y: float,
    width: float,
    color: Color = None,
    line_width: float = 0.75,
) -> None:
    """Draw a horizontal rule."""
    c.setStrokeColor(color or COLOR_DIVIDER)
    c.setLineWidth(line_width)
    c.line(x, y, x + width, y)


def section_title(
    c: Canvas,
    x: float,
    y: float,
    text: str,
    width: float,
) -> float:
    """Draw a section label + underline; return y below the underline."""
    c.setFillColor(COLOR_BRAND_BLUE)
    c.setFont(FONT_BOLD, 10)
    c.drawString(x, y, text.upper())

    rule_y = y - 6
    draw_h_rule(c, x, rule_y, width, color=COLOR_BRAND_BLUE, line_width=1.0)
    return rule_y - 10  # first content line starts here


def label_value_row(
    c: Canvas,
    x: float,
    y: float,
    label: str,
    value_str: str,
    col_width: float,
    *,
    label_font_size: float = 10,
    value_font_size: float = 10,
    bold_value: bool = False,
    shade: bool = False,
    row_height: float = 20.0,
) -> float:
    """Draw a label + right-aligned value row; return y of next row."""
    if shade:
        c.setFillColor(COLOR_ROW_ALT)
        c.rect(x - 4, y - 4, col_width + 8, row_height, fill=1, stroke=0)

    c.setFillColor(COLOR_BODY_TEXT)
    c.setFont(FONT_REGULAR, label_font_size)
    c.drawString(x, y, label)

    c.setFont(FONT_BOLD if bold_value else FONT_REGULAR, value_font_size)
    c.drawRightString(x + col_width, y, value_str)

    return y - row_height
