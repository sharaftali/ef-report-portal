from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class QuarterlyReportCreate(BaseModel):
    """Body for POST /api/clients/{client_id}/quarterly-reports."""

    report_quarter: int = Field(..., ge=1, le=4)
    report_year: int = Field(..., ge=2000, le=2100)
    # Optional initial balances — both sections default to empty (filled later via PUT)
    sacs: dict[str, Decimal | None] = Field(
        default_factory=dict,
        description="SACS field values keyed by field_id",
    )
    tcc: dict[str, Decimal | None] = Field(
        default_factory=dict,
        description="TCC field values keyed by acc_<uuid> or liab_<uuid>",
    )

    @field_validator("report_year")
    @classmethod
    def year_not_too_far_future(cls, v: int) -> int:
        from datetime import date

        if v > date.today().year + 1:
            raise ValueError("report_year cannot be more than 1 year in the future")
        return v


class BalanceSectionUpdate(BaseModel):
    """Body for PUT /api/quarterly-reports/{report_id}/balances — partial update."""

    sacs: dict[str, Decimal | None] = Field(
        default_factory=dict,
        description="SACS field overrides — only fields included are updated",
    )
    tcc: dict[str, Decimal | None] = Field(
        default_factory=dict,
        description="TCC field overrides — only fields included are updated",
    )


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class QuarterlyReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    report_quarter: int
    report_year: int
    report_date: date
    status: str
    snapshot_data: dict[str, Any] | None
    sacs_pdf_path: str | None
    tcc_pdf_path: str | None
    created_at: datetime


class ReportFormField(BaseModel):
    """Single field descriptor returned in the form-generation endpoint."""

    field_id: str
    label: str
    section: str
    is_required: bool
    input_type: str
    last_known_value: str | None = None    # Decimal as string from previous quarter
    default_value: str | None = None       # Pre-filled from client profile


class ReportFormResponse(BaseModel):
    """Structured form definition returned to the frontend before data entry."""

    client_id: UUID
    client_name: str
    suggested_quarter: int
    suggested_year: int
    sacs_fields: list[ReportFormField]
    tcc_fields: list[ReportFormField]


class PreviousQuarterValuesResponse(BaseModel):
    """Raw balances from the most recent completed report."""

    client_id: UUID
    source_report_id: UUID | None = None
    source_quarter: int | None = None
    source_year: int | None = None
    sacs: dict[str, str | None] = Field(default_factory=dict)
    tcc: dict[str, str | None] = Field(default_factory=dict)


class ValidationResponse(BaseModel):
    """Field-level completion status plus auto-calculated financial values."""

    report_id: UUID
    report_status: str
    is_complete: bool
    missing_required_fields: list[str]         # field_ids that are required but null
    field_statuses: dict[str, bool]            # field_id → is_complete
    calculated_values: dict[str, str]          # Decimal strings to preserve precision


class SubmitReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    report_quarter: int
    report_year: int
    status: str
    submitted_at: datetime = Field(alias="created_at")   # surfaced for audit trail


# ---------------------------------------------------------------------------
# Report history list (GET /api/clients/{id}/reports)
# ---------------------------------------------------------------------------

class ReportListItem(BaseModel):
    """Summary row for the report history list — no snapshot_data payload."""

    id: UUID
    report_quarter: int
    report_year: int
    report_date: date
    status: str
    created_at: datetime
    # Pre-built download URL paths (relative, no host)
    download_sacs_url: str
    download_tcc_url: str
    download_both_url: str


class ReportListResponse(BaseModel):
    """Paginated report history for a single client."""

    data: list[ReportListItem]
    # Reuse the same pagination envelope as the client list
    meta: dict  # PaginationMeta fields inlined to avoid cross-schema import overhead
