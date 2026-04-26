"""TCC (Total Client Chart) PDF generator.

Pixel-faithful reproduction of the client's sample chart.

Single-page layout (Letter portrait, 612 × 792 pt):

  ┌──────────────────────────────────────────────────────────┐  ← green border
  │  NAME / DATE        [GRAND TOTAL]     liabilities info   │
  │  [C1 Ret Only]   ◯ CLIENT 1 ◯   ◯ CLIENT 2 ◯ [C2 Ret]  │
  ├─────── RETIREMENT (left) ─────│───── RETIREMENT (right) ─┤
  │  ◯ ◯   retirement accts C1    │  retirement accts C2 ◯ ◯ │
  │  ◯ ◯                          │                      ◯ ◯ │
  ├──────────────────────────────────────────────────────────┤  ← green divider
  │  NON-RETIREMENT (left)  │ TRUST ◯ │  NON-RETIREMENT (rt) │
  │  ◯ ◯  non-ret accts C1  │[Liabs]  │  non-ret accts C2  ◯ │
  │  ◯ ◯                    │         │                    ◯  │
  │              [NON-RETIREMENT TOTAL]                       │
  └──────────────────────────────────────────────────────────┘

All account bubbles are CIRCLES (per client sample).
Client info uses GREEN OVALS (ellipses).
"""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from decimal import Decimal
from datetime import datetime

from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen.canvas import Canvas

from app.services.pdf.base_pdf import (
    PAGE_W, PAGE_H,
    FONT_BOLD, FONT_REGULAR, FONT_ITALIC,
    fmt_usd, fmt_quarter,
)

logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════════════════════════
# Colours
# ═══════════════════════════════════════════════════════════════════════════════
_C_GREEN_DK    = HexColor("#2E7D32")   # page border, oval border
_C_GREEN_OVAL  = HexColor("#4CAF50")   # client oval fill (medium green)
_C_DARK_BOX    = HexColor("#37474F")   # grand total / NR total box
_C_RET_BOX     = HexColor("#616161")   # "Retirement Only" summary boxes
_C_CIRCLE_BOR  = HexColor("#9E9E9E")   # account circle border
_C_TRUST_BOR   = HexColor("#F9A825")   # trust oval border (amber)
_C_TRUST_FILL  = HexColor("#FFFDE7")   # trust oval fill
_C_LIAB_BOR    = HexColor("#90A4AE")
_C_LIAB_FILL   = HexColor("#ECEFF1")
_C_LIAB_HDR    = HexColor("#546E7A")   # liabilities header background
_C_TEXT        = HexColor("#212121")
_C_TEXT_MED    = HexColor("#546E7A")
_C_DIVIDER     = HexColor("#2E7D32")   # horizontal divider line (green)

# ═══════════════════════════════════════════════════════════════════════════════
# Layout constants  (all in ReportLab points; origin = bottom-left)
# ═══════════════════════════════════════════════════════════════════════════════

BORDER      = 18.0          # green border inset from page edge
BORDER_W    = 2.5           # stroke width of the green border

# ── Section Y boundaries ───────────────────────────────────────────────────
Y_TOP       = PAGE_H - BORDER   # 774   top inner edge
Y_TOP_BOT   = 706.0             # bottom of "top info" band
Y_CLI_BOT   = 638.0             # bottom of client-oval band
Y_DIVIDER   = 420.0             # horizontal divider (retirement ↔ non-ret)
Y_NR_BOT    = 78.0              # bottom of non-retirement section
Y_BOT       = BORDER            # 18   bottom inner edge

# ── Horizontal boundaries ──────────────────────────────────────────────────
X_L         = BORDER + 5        # 23   left content edge
X_R         = PAGE_W - BORDER - 5  # 589  right content edge
X_CENTER    = PAGE_W / 2.0      # 306  vertical centre

# ── Retirement circles ─────────────────────────────────────────────────────
RET_R       = 30.0
RET_CASH_R  = 12.0
RET_ROW_GAP = 84.0              # vertical gap between retirement circle rows

# Retirement C1 column x-centres  (left half: X_L=23 to X_CENTER-13=293)
_RL_W = 293.0 - 23.0            # 270 pt
RET_C1_CX = [23.0 + _RL_W / 4, 23.0 + _RL_W * 3 / 4]   # [90.5, 225.5]

# Retirement C2 column x-centres  (right half: X_CENTER+13=319 to X_R=589)
_RR_W = 589.0 - 319.0           # 270 pt
RET_C2_CX = [319.0 + _RR_W / 4, 319.0 + _RR_W * 3 / 4] # [386.5, 521.5]

# First retirement circle row (just below client-oval band)
RET_ROW0_CY = Y_CLI_BOT - RET_R - 8.0    # 638 - 30 - 8 = 600

# ── Non-retirement circles ─────────────────────────────────────────────────
NR_R        = 29.0
NR_ROW_GAP  = 80.0

# C1 non-ret  (far left: 23 → 195, 2 columns)
_NL_W = 195.0 - 23.0
NR_C1_CX = [23.0 + _NL_W / 4, 23.0 + _NL_W * 3 / 4]    # [66, 152]

# C2 non-ret  (far right: 415 → 589, 1 column)
NR_C2_CX = [(415.0 + 589.0) / 2.0]                       # [502]

# First non-ret circle row.
# Must be below the "NON / RETIREMENT" label pair which sits at y≈402–412.
# Circle top = NR_ROW0_CY + NR_R; keep that below 402 → NR_ROW0_CY < 373.
NR_ROW0_CY = Y_DIVIDER - NR_R - 38.0   # 420 - 29 - 38 = 353  (label gap: 402-382=20pt)

# ── Trust oval ─────────────────────────────────────────────────────────────
TRUST_CX  = X_CENTER         # 306
TRUST_CY  = 300.0
TRUST_W   = 136.0
TRUST_H   = 96.0

# ── Liabilities table ──────────────────────────────────────────────────────
LIAB_X    = X_CENTER - 88.0  # 218
LIAB_W    = 176.0
LIAB_LINE = 11.5


# ═══════════════════════════════════════════════════════════════════════════════
# Data value objects  (unchanged from previous version)
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class ClientInfo:
    name:      str
    age:       int
    dob_str:   str   # "MM/DD/YYYY"
    ssn_last4: str


@dataclass(frozen=True)
class AccountBubble:
    account_name:  str
    account_type:  str
    balance:       Decimal
    last_four:     str | None
    cash_balance:  Decimal | None
    belongs_to:    str = "joint"   # "client1" | "client2" | "joint"


@dataclass(frozen=True)
class TrustBubble:
    trust_name:   str
    market_value: Decimal


@dataclass(frozen=True)
class LiabilityRow:
    label:         str
    liability_type: str
    balance:       Decimal
    interest_rate: Decimal | None


@dataclass(frozen=True)
class SummaryTotals:
    client1_retirement:   Decimal
    client2_retirement:   Decimal
    non_retirement:       Decimal
    trust_total:          Decimal
    grand_total_net_worth: Decimal
    liabilities_total:    Decimal


@dataclass(frozen=True)
class TccData:
    client_name:     str
    report_date_str: str
    report_quarter:  int
    report_year:     int
    client1:         ClientInfo
    client2:         ClientInfo | None
    retirement_c1:   list[AccountBubble]
    retirement_c2:   list[AccountBubble]
    non_retirement:  list[AccountBubble]
    trusts:          list[TrustBubble]
    liabilities:     list[LiabilityRow]
    totals:          SummaryTotals


# ═══════════════════════════════════════════════════════════════════════════════
# Low-level drawing helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _fit(c: Canvas, text: str, font: str, max_sz: float, min_sz: float, max_w: float) -> float:
    sz = max_sz
    while sz > min_sz and c.stringWidth(text, font, sz) > max_w:
        sz -= 0.5
    return max(sz, min_sz)


def _short_date(date_str: str) -> str:
    """Convert 'June 30, 2026'  →  '06/30/26'."""
    try:
        d = datetime.strptime(date_str, "%B %d, %Y")
        return d.strftime("%m/%d/%y")
    except Exception:
        return date_str


def _compact_usd(amount: Decimal) -> str:
    """'$11,162.47'  —  full precision, no truncation."""
    return fmt_usd(amount)


def _draw_circle_with_text(
    c: Canvas,
    cx: float, cy: float, r: float,
    lines: list[tuple[str, str, float]],  # (text, font, max_size)
    border_color=_C_CIRCLE_BOR,
    fill_color=white,
    text_color=_C_TEXT,
) -> None:
    """Draw a circle and render text lines centred inside it.

    Args:
        lines: list of (text, font_name, max_font_size) — auto-shrunk to fit.
    """
    c.setFillColor(fill_color)
    c.setStrokeColor(border_color)
    c.setLineWidth(1.5)
    c.circle(cx, cy, r, fill=1, stroke=1)

    if not lines:
        return

    inner_w = r * 1.65       # usable text width inside circle
    line_gap = 1.8

    # Fit each line to width, compute actual heights
    fitted: list[tuple[str, str, float]] = []
    for text, font, max_sz in lines:
        actual_sz = _fit(c, text, font, max_sz, 4.5, inner_w)
        fitted.append((text, font, actual_sz))

    total_h = sum(sz for _, _, sz in fitted) + (len(fitted) - 1) * line_gap

    # Draw from top to bottom, centred on cy
    y = cy + total_h / 2.0
    for text, font, sz in fitted:
        c.setFont(font, sz)
        c.setFillColor(text_color)
        c.drawCentredString(cx, y - sz, text)
        y -= sz + line_gap


def _draw_account_circle(
    c: Canvas,
    cx: float, cy: float, r: float,
    acc: AccountBubble,
    ao_date: str,
) -> None:
    """Draw a circular account bubble with ACCT#, type, balance, a/o date.

    If the account has a cash_balance > 0, a small cash indicator circle
    is drawn overlapping the bottom of the main circle.
    """
    logger.debug(
        "_draw_account_circle: %r %r bal=%s at (%.0f,%.0f) r=%.0f",
        acc.account_type, acc.last_four, acc.balance, cx, cy, r,
    )

    acct_label = f"ACCT # {acc.last_four}" if acc.last_four else "ACCT #"
    lines = [
        (acct_label,           FONT_BOLD,    7.0),
        (acc.account_type,     FONT_BOLD,    8.5),
        (_compact_usd(acc.balance), FONT_BOLD, 9.0),
        (f"a/o {ao_date}",     FONT_REGULAR, 6.5),
    ]
    _draw_circle_with_text(c, cx, cy, r, lines)

    # Cash indicator  (small circle below, slightly overlapping)
    has_cash = acc.cash_balance and acc.cash_balance > 0
    if has_cash:
        cash_cy = cy - r - RET_CASH_R + 4   # slight overlap
        c.setFillColor(white)
        c.setStrokeColor(_C_CIRCLE_BOR)
        c.setLineWidth(1.0)
        c.circle(cx, cash_cy, RET_CASH_R, fill=1, stroke=1)

        cash_str = _compact_usd(acc.cash_balance)
        c.setFont(FONT_BOLD, _fit(c, cash_str, FONT_BOLD, 6.5, 4.5, RET_CASH_R * 1.7))
        c.setFillColor(_C_TEXT)
        c.drawCentredString(cx, cash_cy + 1.5, cash_str)

        c.setFont(FONT_REGULAR, 5.5)
        c.setFillColor(_C_TEXT_MED)
        c.drawCentredString(cx, cash_cy - 6, "Cash")


def _circle_positions(
    cx_cols: list[float],
    row0_cy: float,
    n: int,
    row_gap: float,
    include_cash: list[bool] | None = None,
) -> list[tuple[float, float]]:
    """Return (cx, cy) positions for n circles arranged in a column grid.

    Accounts for extra vertical space when an account has a cash circle.
    """
    positions = []
    row_offsets: list[float] = [0.0]   # cumulative y-offset for each row start
    for i in range(n):
        col = i % len(cx_cols)
        row = i // len(cx_cols)
        # Build cumulative row offset (rows may be taller when cash circles present)
        while len(row_offsets) <= row:
            # Previous row height: standard row_gap, but add 20pt if any account in
            # that row has cash balance (to avoid overlapping the next row)
            prev_row = len(row_offsets) - 1
            extra = 0.0
            if include_cash:
                for j in range(len(cx_cols)):
                    idx = prev_row * len(cx_cols) + j
                    if idx < len(include_cash) and include_cash[idx]:
                        extra = 20.0
                        break
            row_offsets.append(row_offsets[-1] + row_gap + extra)
        cy = row0_cy - row_offsets[row]
        positions.append((cx_cols[col], cy))
    return positions


# ═══════════════════════════════════════════════════════════════════════════════
# Section drawing functions
# ═══════════════════════════════════════════════════════════════════════════════

def _draw_page_border(c: Canvas) -> None:
    """Draw the green border rectangle around the entire page."""
    c.setStrokeColor(_C_GREEN_DK)
    c.setLineWidth(BORDER_W)
    c.rect(BORDER, BORDER, PAGE_W - 2 * BORDER, PAGE_H - 2 * BORDER, fill=0, stroke=1)
    logger.debug("_draw_page_border: done")


def _draw_top_info(c: Canvas, data: TccData) -> None:
    """Draw Name, Date, Grand Total box in the top band."""
    logger.debug("_draw_top_info: client=%r date=%r", data.client_name, data.report_date_str)

    # NAME / DATE  (top-left)
    c.setFont(FONT_BOLD, 9)
    c.setFillColor(_C_TEXT)
    c.drawString(X_L + 4, Y_TOP - 18, f"NAME:   {data.client_name}")
    c.setFont(FONT_REGULAR, 9)
    c.drawString(X_L + 4, Y_TOP - 30, f"DATE:    {data.report_date_str}")

    # GRAND TOTAL box  (centre-top)
    gt_w, gt_h = 128.0, 36.0
    gt_x = X_CENTER - gt_w / 2
    gt_y = Y_TOP - gt_h - 4

    c.setFillColor(_C_DARK_BOX)
    c.roundRect(gt_x, gt_y, gt_w, gt_h, 4, fill=1, stroke=0)

    c.setFont(FONT_BOLD, 8)
    c.setFillColor(white)
    c.drawCentredString(X_CENTER, gt_y + gt_h - 13, "GRAND TOTAL")

    gt_str = fmt_usd(data.totals.grand_total_net_worth)
    fs = _fit(c, gt_str, FONT_BOLD, 13, 7, gt_w - 8)
    c.setFont(FONT_BOLD, fs)
    c.drawCentredString(X_CENTER, gt_y + 5, gt_str)

    # Liabilities summary  (right of grand total)
    liab_x = gt_x + gt_w + 10
    liab_str = f"Liabilities: {fmt_usd(data.totals.liabilities_total)}"
    fs2 = _fit(c, liab_str, FONT_REGULAR, 7.5, 5.5, X_R - liab_x - 4)
    c.setFont(FONT_REGULAR, fs2)
    c.setFillColor(_C_TEXT_MED)
    c.drawString(liab_x, gt_y + gt_h - 12, liab_str)
    c.setFont(FONT_ITALIC, 6.5)
    c.drawString(liab_x, gt_y + gt_h - 22, f"a/o {_short_date(data.report_date_str)}")


def _draw_client_ovals(c: Canvas, data: TccData) -> None:
    """Draw the green client-profile ovals and the grey retirement-only total boxes."""
    logger.debug("_draw_client_ovals: married=%s", data.client2 is not None)

    ao = _short_date(data.report_date_str)
    oval_cy = (Y_CLI_BOT + Y_TOP_BOT) / 2.0   # vertical centre of the band  ≈ 672
    ow, oh = 90.0, 54.0                         # oval width, height

    married = data.client2 is not None
    c1_cx = 226.0 if married else X_CENTER
    c2_cx = 386.0

    def _oval(cx: float, info: ClientInfo, label: str) -> None:
        x1, y1 = cx - ow / 2, oval_cy - oh / 2
        x2, y2 = cx + ow / 2, oval_cy + oh / 2
        c.setFillColor(_C_GREEN_OVAL)
        c.setStrokeColor(_C_GREEN_DK)
        c.setLineWidth(2.5)
        c.ellipse(x1, y1, x2, y2, fill=1, stroke=1)

        c.setFont(FONT_BOLD, 9.5)
        c.setFillColor(white)
        c.drawCentredString(cx, oval_cy + 16, label)

        c.setFont(FONT_REGULAR, 7)
        c.setFillColor(white)
        c.drawCentredString(cx, oval_cy + 5,  f"Age: {info.age}")
        c.drawCentredString(cx, oval_cy - 5,  f"DOB: {info.dob_str}")
        c.drawCentredString(cx, oval_cy - 15, f"SSN: ****{info.ssn_last4}")

    # Draw oval(s)
    _oval(c1_cx, data.client1, "Client 1")
    if married and data.client2:
        _oval(c2_cx, data.client2, "Client 2")

    # ── "Retirement Only" total boxes ──────────────────────────────────────
    rb_w, rb_h = 122.0, 46.0
    rb_y = oval_cy - rb_h / 2

    def _ret_box(x: float, title: str, amount: Decimal) -> None:
        c.setFillColor(_C_RET_BOX)
        c.roundRect(x, rb_y, rb_w, rb_h, 4, fill=1, stroke=0)
        c.setFont(FONT_BOLD, 7)
        c.setFillColor(white)
        title_fs = _fit(c, title, FONT_BOLD, 7, 5, rb_w - 6)
        c.setFont(FONT_BOLD, title_fs)
        c.drawCentredString(x + rb_w / 2, rb_y + rb_h - 13, title)
        val_str = fmt_usd(amount)
        val_fs = _fit(c, val_str, FONT_BOLD, 11, 7, rb_w - 8)
        c.setFont(FONT_BOLD, val_fs)
        c.drawCentredString(x + rb_w / 2, rb_y + 5, val_str)

    _ret_box(X_L, "Client 1 Retirement Only", data.totals.client1_retirement)
    if married:
        _ret_box(X_R - rb_w, "Client 2 Retirement Only", data.totals.client2_retirement)


def _draw_retirement_section(c: Canvas, data: TccData) -> None:
    """Draw retirement account circles, column headers, and a centre divider."""
    logger.debug(
        "_draw_retirement_section: c1=%d accts, c2=%d accts",
        len(data.retirement_c1), len(data.retirement_c2),
    )

    ao = _short_date(data.report_date_str)
    married = data.client2 is not None

    # Column header labels
    c.setFont(FONT_BOLD, 7.5)
    c.setFillColor(_C_TEXT_MED)
    c1_label = data.client1.name.split()[0] + " Retirement"
    c.drawCentredString((X_L + X_CENTER) / 2, Y_CLI_BOT - 6, c1_label)
    if married and data.client2:
        c2_label = data.client2.name.split()[0] + " Retirement"
        c.drawCentredString((X_CENTER + X_R) / 2, Y_CLI_BOT - 6, c2_label)

    # Centre vertical divider
    if married:
        c.setStrokeColor(_C_DIVIDER)
        c.setLineWidth(0.75)
        c.line(X_CENTER, Y_DIVIDER + 4, X_CENTER, Y_CLI_BOT - 20)

    # ── C1 retirement circles ──────────────────────────────────────────────
    if data.retirement_c1:
        has_cash = [bool(a.cash_balance and a.cash_balance > 0) for a in data.retirement_c1]
        positions = _circle_positions(RET_C1_CX, RET_ROW0_CY, len(data.retirement_c1),
                                      RET_ROW_GAP, has_cash)
        for acc, (cx, cy) in zip(data.retirement_c1, positions):
            _draw_account_circle(c, cx, cy, RET_R, acc, ao)
    else:
        c.setFont(FONT_ITALIC, 8)
        c.setFillColor(_C_TEXT_MED)
        c.drawCentredString((X_L + X_CENTER) / 2, (Y_DIVIDER + Y_CLI_BOT) / 2, "No retirement accounts")

    # ── C2 retirement circles ──────────────────────────────────────────────
    if married:
        if data.retirement_c2:
            has_cash2 = [bool(a.cash_balance and a.cash_balance > 0) for a in data.retirement_c2]
            positions2 = _circle_positions(RET_C2_CX, RET_ROW0_CY, len(data.retirement_c2),
                                           RET_ROW_GAP, has_cash2)
            for acc, (cx, cy) in zip(data.retirement_c2, positions2):
                _draw_account_circle(c, cx, cy, RET_R, acc, ao)
        else:
            c.setFont(FONT_ITALIC, 8)
            c.setFillColor(_C_TEXT_MED)
            c.drawCentredString((X_CENTER + X_R) / 2, (Y_DIVIDER + Y_CLI_BOT) / 2, "No retirement accounts")

    # ── "RETIREMENT" section labels (bottom of section) ───────────────────
    c.setFont(FONT_BOLD, 7)
    c.setFillColor(_C_TEXT_MED)
    c.drawString(X_L + 4, Y_DIVIDER + 5, "RETIREMENT")
    if married:
        c.drawRightString(X_R - 4, Y_DIVIDER + 5, "RETIREMENT")


def _draw_divider(c: Canvas) -> None:
    """Draw the green horizontal line separating retirement from non-retirement."""
    c.setStrokeColor(_C_DIVIDER)
    c.setLineWidth(1.5)
    c.line(BORDER, Y_DIVIDER, PAGE_W - BORDER, Y_DIVIDER)
    logger.debug("_draw_divider: at y=%.0f", Y_DIVIDER)


def _draw_non_ret_section(c: Canvas, data: TccData) -> None:
    """Draw non-retirement circles (each side), trust oval, and liabilities table."""
    logger.debug(
        "_draw_non_ret_section: nr=%d trust=%d liab=%d",
        len(data.non_retirement), len(data.trusts), len(data.liabilities),
    )

    ao = _short_date(data.report_date_str)
    married = data.client2 is not None

    # ── "NON RETIREMENT" labels — placed close to the divider line so they
    #    sit in the narrow band between the divider and the first circle row.
    #    Labels at y≈412 and 402; first circle top at y≈382 — 20pt gap.
    c.setFont(FONT_BOLD, 7)
    c.setFillColor(_C_TEXT_MED)
    c.drawString(X_L + 4, Y_DIVIDER - 8,  "NON")
    c.drawString(X_L + 4, Y_DIVIDER - 18, "RETIREMENT")
    if married:
        c.drawRightString(X_R - 4, Y_DIVIDER - 8,  "NON")
        c.drawRightString(X_R - 4, Y_DIVIDER - 18, "RETIREMENT")

    # ── Separate non-retirement into C1 and C2 ────────────────────────────
    # Accounts owned by client1/joint → left column(s)
    # Accounts owned by client2        → right column
    nr_left  = [a for a in data.non_retirement
                if not _is_c2_account(a, data)]   # simple heuristic
    nr_right = [a for a in data.non_retirement
                if _is_c2_account(a, data)]

    # C1 non-ret circles (left side, 2-column grid)
    if nr_left:
        has_cash = [bool(a.cash_balance and a.cash_balance > 0) for a in nr_left]
        positions = _circle_positions(NR_C1_CX, NR_ROW0_CY, len(nr_left), NR_ROW_GAP, has_cash)
        for acc, (cx, cy) in zip(nr_left, positions):
            _draw_account_circle(c, cx, cy, NR_R, acc, ao)

    # C2 non-ret circles (right side, 1-column grid)
    if nr_right and married:
        has_cash2 = [bool(a.cash_balance and a.cash_balance > 0) for a in nr_right]
        positions2 = _circle_positions(NR_C2_CX, NR_ROW0_CY, len(nr_right), NR_ROW_GAP, has_cash2)
        for acc, (cx, cy) in zip(nr_right, positions2):
            _draw_account_circle(c, cx, cy, NR_R, acc, ao)

    # ── Trust oval (centre) ───────────────────────────────────────────────
    if data.trusts:
        trust = data.trusts[0]
        _draw_trust_oval(c, trust, ao)

    # ── Liabilities table (below trust / centre) ──────────────────────────
    if data.liabilities:
        _draw_liabilities_table(c, data.liabilities, data.totals.liabilities_total)


def _is_c2_account(acc: AccountBubble, data: TccData) -> bool:
    """Use the authoritative belongs_to field stored in snapshot metadata.

    Placement rules:
      "client2"  → right column  (C2 side)
      "client1"  → left column   (C1 side)
      "joint"    → left column   (treated as shared, shown under C1)

    The old name-matching heuristic was unreliable when account names contained
    the spouse's first name (e.g. an account literally named "bob savings" would
    be misrouted to the C2 column even if owned jointly).
    """
    if data.client2 is None:
        return False
    return acc.belongs_to == "client2"


def _draw_trust_oval(c: Canvas, trust: TrustBubble, ao_date: str) -> None:
    """Draw the centre trust ellipse."""
    logger.debug("_draw_trust_oval: %r val=%s", trust.trust_name, trust.market_value)

    cx, cy = TRUST_CX, TRUST_CY
    w, h = TRUST_W, TRUST_H
    x1, y1 = cx - w / 2, cy - h / 2
    x2, y2 = cx + w / 2, cy + h / 2

    c.setFillColor(_C_TRUST_FILL)
    c.setStrokeColor(_C_TRUST_BOR)
    c.setLineWidth(2.0)
    c.ellipse(x1, y1, x2, y2, fill=1, stroke=1)

    inner_w = w * 0.82
    lines = [
        (trust.trust_name,                  FONT_BOLD,    8.5),
        (fmt_usd(trust.market_value),       FONT_BOLD,    9.5),
        (f"a/o {ao_date}",                  FONT_REGULAR, 7.0),
    ]
    total_h = 8.5 + 9.5 + 7.0 + 2 * 2.0
    y = cy + total_h / 2

    for text, font, max_sz in lines:
        fs = _fit(c, text, font, max_sz, 5.0, inner_w)
        c.setFont(font, fs)
        c.setFillColor(_C_TEXT)
        c.drawCentredString(cx, y - fs, text)
        y -= fs + 2.0


def _draw_liabilities_table(
    c: Canvas, liabilities: list[LiabilityRow], total: Decimal
) -> None:
    """Draw a compact table of liabilities below the trust oval."""
    logger.debug("_draw_liabilities_table: %d items total=%s", len(liabilities), total)

    header_h = 14.0
    n_rows    = len(liabilities)
    body_h    = n_rows * LIAB_LINE
    total_h   = header_h + body_h + 14.0   # 14 for total row
    table_h   = total_h + 6

    # Position the table below the trust oval
    table_top = TRUST_CY - TRUST_H / 2 - 8
    table_bot = table_top - table_h
    table_x   = LIAB_X

    # Background
    c.setFillColor(_C_LIAB_FILL)
    c.setStrokeColor(_C_LIAB_BOR)
    c.setLineWidth(0.8)
    c.roundRect(table_x, table_bot, LIAB_W, table_h, 3, fill=1, stroke=1)

    # Header
    c.setFillColor(_C_LIAB_HDR)
    c.roundRect(table_x, table_top - header_h, LIAB_W, header_h, 3, fill=1, stroke=0)
    c.setFont(FONT_BOLD, 7.5)
    c.setFillColor(white)
    c.drawCentredString(table_x + LIAB_W / 2, table_top - header_h + 3.5, "Liabilities:")

    # Liability rows
    y = table_top - header_h
    for liab in liabilities:
        y -= LIAB_LINE
        label = liab.label[:32] + "…" if len(liab.label) > 32 else liab.label
        c.setFont(FONT_REGULAR, 7)
        c.setFillColor(_C_TEXT)
        c.drawString(table_x + 4, y + 2, label)
        bal_str = fmt_usd(liab.balance)
        fs = _fit(c, bal_str, FONT_BOLD, 7, 5, 62)
        c.setFont(FONT_BOLD, fs)
        c.drawRightString(table_x + LIAB_W - 4, y + 2, bal_str)

    # Total row
    c.setStrokeColor(_C_LIAB_BOR)
    c.setLineWidth(0.5)
    c.line(table_x + 3, y, table_x + LIAB_W - 3, y)
    y -= 12
    c.setFont(FONT_BOLD, 7.5)
    c.setFillColor(_C_TEXT)
    c.drawString(table_x + 4, y + 2, "Total")
    total_str = fmt_usd(total)
    fs = _fit(c, total_str, FONT_BOLD, 7.5, 5.5, 68)
    c.setFont(FONT_BOLD, fs)
    c.drawRightString(table_x + LIAB_W - 4, y + 2, total_str)


def _draw_nr_total(c: Canvas, data: TccData) -> None:
    """Draw the NON RETIREMENT TOTAL dark box at the bottom of the page."""
    logger.debug("_draw_nr_total: %s", data.totals.non_retirement)

    box_w, box_h = 190.0, 44.0
    box_x = X_CENTER - box_w / 2
    box_y = Y_NR_BOT

    c.setFillColor(_C_DARK_BOX)
    c.roundRect(box_x, box_y, box_w, box_h, 4, fill=1, stroke=0)

    c.setFont(FONT_BOLD, 8)
    c.setFillColor(white)
    c.drawCentredString(X_CENTER, box_y + box_h - 13, "NON RETIREMENT TOTAL")

    val_str = fmt_usd(data.totals.non_retirement)
    fs = _fit(c, val_str, FONT_BOLD, 14, 8, box_w - 10)
    c.setFont(FONT_BOLD, fs)
    c.drawCentredString(X_CENTER, box_y + 5, val_str)


def _draw_disclaimer(c: Canvas) -> None:
    """Draw the standard disclaimer at the bottom-right of the chart."""
    c.setFont(FONT_ITALIC, 6)
    c.setFillColor(_C_TEXT_MED)
    c.drawRightString(X_R - 4, Y_BOT + 6, "* Indicates we do not have up to date information")


# ═══════════════════════════════════════════════════════════════════════════════
# TccGenerator
# ═══════════════════════════════════════════════════════════════════════════════

class TccGenerator:
    """Single-page TCC PDF generator matching the client sample chart layout."""

    @staticmethod
    def generate(data: TccData) -> bytes:
        """Render the TCC chart and return raw PDF bytes."""
        logger.info(
            "TccGenerator.generate: client=%r q=%d/%d "
            "ret_c1=%d ret_c2=%d nr=%d trust=%d liab=%d",
            data.client_name, data.report_quarter, data.report_year,
            len(data.retirement_c1), len(data.retirement_c2),
            len(data.non_retirement), len(data.trusts), len(data.liabilities),
        )

        buf = io.BytesIO()
        c   = Canvas(buf, pagesize=(PAGE_W, PAGE_H))
        c.setTitle(
            f"TCC — {data.client_name} "
            f"{fmt_quarter(data.report_quarter, data.report_year)}"
        )

        # ── Draw every section ─────────────────────────────────────────────
        _draw_page_border(c)
        _draw_top_info(c, data)
        _draw_client_ovals(c, data)
        _draw_retirement_section(c, data)
        _draw_divider(c)
        _draw_non_ret_section(c, data)
        _draw_nr_total(c, data)
        _draw_disclaimer(c)

        c.showPage()
        c.save()

        pdf_bytes = buf.getvalue()
        logger.info("TccGenerator.generate: %d bytes", len(pdf_bytes))
        return pdf_bytes

    # ──────────────────────────────────────────────────────────────────────────
    # build_from_report  (unchanged logic — extracts data from ORM + snapshot)
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def build_from_report(report: object, client: object) -> TccData:
        """Extract all TCC data from ORM objects and snapshot_data."""
        from app.services.calculation_engine import (
            CalculationEngine, FullReportData,
            SacsInput, PrivateReserveInputs,
            AccountBalance, LiabilityBalance, coerce_decimal,
        )

        sd         = report.snapshot_data or {}
        sacs_raw   = sd.get("sacs", {})
        tcc        = sd.get("tcc", {})
        meta       = sd.get("field_metadata", {})

        retirement_c1: list[AccountBubble] = []
        retirement_c2: list[AccountBubble] = []
        non_retirement: list[AccountBubble] = []
        trusts:    list[TrustBubble]  = []
        liabilities: list[LiabilityRow] = []

        engine_accounts:   list[AccountBalance]   = []
        engine_trust       = Decimal("0")
        engine_liabilities: list[LiabilityBalance] = []

        for fid, raw in tcc.items():
            m      = meta.get(fid, {})
            amount = coerce_decimal(raw, fid)

            if m.get("type") == "account":
                cat   = m.get("account_category", "non_retirement")
                owner = m.get("belongs_to_client", "joint")
                cb_r  = m.get("cash_balance")
                bubble = AccountBubble(
                    account_name = m.get("account_name", m.get("label", fid)),
                    account_type = m.get("account_type", ""),
                    balance      = amount,
                    last_four    = m.get("last_four"),
                    cash_balance = coerce_decimal(cb_r, "cash") if cb_r else None,
                    belongs_to   = owner,   # "client1" | "client2" | "joint"
                )
                if cat == "trust":
                    engine_trust += amount
                    trusts.append(TrustBubble(
                        trust_name   = m.get("account_name", "Family Trust"),
                        market_value = amount,
                    ))
                elif cat == "retirement":
                    engine_accounts.append(
                        AccountBalance(balance=amount, category="retirement",
                                       belongs_to_client=owner)
                    )
                    (retirement_c2 if owner == "client2" else retirement_c1).append(bubble)
                else:
                    engine_accounts.append(
                        AccountBalance(balance=amount, category="non_retirement",
                                       belongs_to_client=owner)
                    )
                    non_retirement.append(bubble)

            elif m.get("type") == "liability":
                ir_r = m.get("interest_rate")
                engine_liabilities.append(LiabilityBalance(balance=amount, label=m.get("label", "")))
                liabilities.append(LiabilityRow(
                    label          = m.get("label", fid),
                    liability_type = m.get("liability_type", ""),
                    balance        = amount,
                    interest_rate  = coerce_decimal(ir_r, "ir") if ir_r else None,
                ))

        # Calculation engine for totals
        inflow  = coerce_decimal(sacs_raw.get("inflow_amount"))  or coerce_decimal(client.monthly_salary)
        outflow = coerce_decimal(sacs_raw.get("outflow_amount")) or coerce_decimal(client.monthly_expense_budget)
        insur   = coerce_decimal(sacs_raw.get("insurance_deductibles_total") or "0")

        calc = CalculationEngine.calculate_all(FullReportData(
            sacs=SacsInput(inflow=inflow, outflow=outflow),
            private_reserve_inputs=PrivateReserveInputs(
                monthly_expenses=coerce_decimal(client.monthly_expense_budget),
                insurance_deductibles=insur,
            ),
            accounts=engine_accounts,
            trust_value=engine_trust,
            liabilities=engine_liabilities,
        ))

        from datetime import date as _date
        def _age(dob) -> int:
            if not dob: return 0
            t = _date.today()
            return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))

        client1 = ClientInfo(
            name      = f"{client.first_name} {client.last_name}",
            age       = _age(client.dob),
            dob_str   = client.dob.strftime("%m/%d/%Y") if client.dob else "N/A",
            ssn_last4 = client.ssn_last4,
        )
        client2 = None
        if client.is_married and client.spouse_first_name:
            client2 = ClientInfo(
                name      = f"{client.spouse_first_name} {client.spouse_last_name or ''}".strip(),
                age       = _age(client.spouse_dob),
                dob_str   = client.spouse_dob.strftime("%m/%d/%Y") if client.spouse_dob else "N/A",
                ssn_last4 = "N/A",
            )

        return TccData(
            client_name     = f"{client.first_name} {client.last_name}",
            report_date_str = report.report_date.strftime("%B %d, %Y"),
            report_quarter  = report.report_quarter,
            report_year     = report.report_year,
            client1         = client1,
            client2         = client2,
            retirement_c1   = retirement_c1,
            retirement_c2   = retirement_c2,
            non_retirement  = non_retirement,
            trusts          = trusts,
            liabilities     = liabilities,
            totals          = SummaryTotals(
                client1_retirement    = calc.client1_retirement_total,
                client2_retirement    = calc.client2_retirement_total,
                non_retirement        = calc.non_retirement_total,
                trust_total           = calc.trust_total,
                grand_total_net_worth = calc.grand_total_net_worth,
                liabilities_total     = calc.liabilities_total,
            ),
        )
