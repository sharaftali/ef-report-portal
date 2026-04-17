"""Central definition of all report fields.

All field IDs are string constants — keep them stable; changing them breaks
existing snapshot_data JSON stored in the database.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class InputType(str, Enum):
    currency = "currency"
    percentage = "percentage"


@dataclass(frozen=True)
class FieldDefinition:
    """Immutable descriptor for a single report input field."""

    field_id: str
    label: str
    is_required: bool
    input_type: InputType
    # Attribute name on the Client ORM model to use as a pre-fill default.
    # None means the user must enter the value manually.
    client_default_attr: str | None = None


# ---------------------------------------------------------------------------
# SACS section — fixed fields, same for every client
# ---------------------------------------------------------------------------

SACS_FIELDS: tuple[FieldDefinition, ...] = (
    FieldDefinition(
        field_id="inflow_amount",
        label="Monthly Inflow",
        is_required=True,
        input_type=InputType.currency,
        client_default_attr="monthly_salary",
    ),
    FieldDefinition(
        field_id="outflow_amount",
        label="Monthly Outflow",
        is_required=True,
        input_type=InputType.currency,
        client_default_attr="monthly_expense_budget",
    ),
    FieldDefinition(
        field_id="private_reserve_balance",
        label="Private Reserve Balance",
        is_required=True,
        input_type=InputType.currency,
    ),
    FieldDefinition(
        field_id="schwab_investment_balance",
        label="Schwab Investment Balance",
        is_required=True,
        input_type=InputType.currency,
    ),
    FieldDefinition(
        field_id="insurance_deductibles_total",
        label="Total Insurance Deductibles",
        is_required=True,
        input_type=InputType.currency,
    ),
)

SACS_FIELD_IDS: frozenset[str] = frozenset(f.field_id for f in SACS_FIELDS)

# ---------------------------------------------------------------------------
# TCC section — dynamic per client (accounts and liabilities)
# Field IDs use stable prefixes so the service can distinguish types:
#   acc_<uuid>   → investment/retirement/trust account balance
#   liab_<uuid>  → liability current balance
# ---------------------------------------------------------------------------

ACCOUNT_FIELD_PREFIX = "acc_"
LIABILITY_FIELD_PREFIX = "liab_"


def account_field_id(account_id: object) -> str:
    return f"{ACCOUNT_FIELD_PREFIX}{account_id}"


def liability_field_id(liability_id: object) -> str:
    return f"{LIABILITY_FIELD_PREFIX}{liability_id}"


# ---------------------------------------------------------------------------
# End-of-quarter dates used when creating report records
# ---------------------------------------------------------------------------

_QUARTER_END: dict[int, tuple[int, int]] = {
    1: (3, 31),
    2: (6, 30),
    3: (9, 30),
    4: (12, 31),
}


def quarter_end_date(year: int, quarter: int):
    from datetime import date

    month, day = _QUARTER_END[quarter]
    return date(year, month, day)


def previous_quarter(year: int, quarter: int) -> tuple[int, int]:
    """Return (year, quarter) for the quarter immediately before the given one."""
    if quarter == 1:
        return year - 1, 4
    return year, quarter - 1


def current_quarter():
    """Return (year, quarter) for today's date."""
    from datetime import date

    today = date.today()
    return today.year, (today.month - 1) // 3 + 1
