from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.account import AccountCreate, AccountResponse, AccountsByCategory
from app.schemas.liability import LiabilityCreate, LiabilityResponse


# ---------------------------------------------------------------------------
# Report summary — used inside the client detail response
# ---------------------------------------------------------------------------

class ReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    report_quarter: int
    report_year: int
    report_date: date
    created_at: datetime


# ---------------------------------------------------------------------------
# Shared validation base
# ---------------------------------------------------------------------------

class ClientBase(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100, strip_whitespace=True)
    last_name: str = Field(..., min_length=1, max_length=100, strip_whitespace=True)
    dob: date
    ssn_last4: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")
    is_married: bool = False
    spouse_first_name: str | None = Field(default=None, max_length=100)
    spouse_last_name: str | None = Field(default=None, max_length=100)
    spouse_dob: date | None = None
    monthly_salary: Decimal = Field(..., gt=Decimal("0"), lt=Decimal("10_000_000"))
    monthly_expense_budget: Decimal = Field(..., gt=Decimal("0"), lt=Decimal("10_000_000"))
    private_reserve_target: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("dob")
    @classmethod
    def dob_valid(cls, v: date) -> date:
        today = date.today()
        if v >= today:
            raise ValueError("Date of birth must be in the past")
        min_dob = today.replace(year=today.year - 120)
        if v < min_dob:
            raise ValueError("Date of birth cannot be more than 120 years ago")
        return v

    @field_validator("spouse_dob")
    @classmethod
    def spouse_dob_valid(cls, v: date | None) -> date | None:
        if v is not None and v >= date.today():
            raise ValueError("Spouse date of birth must be in the past")
        return v

    @model_validator(mode="after")
    def validate_spouse_fields(self) -> ClientBase:
        if self.is_married:
            if not self.spouse_first_name or not self.spouse_last_name:
                raise ValueError(
                    "spouse_first_name and spouse_last_name are required when is_married is True"
                )
        else:
            self.spouse_first_name = None
            self.spouse_last_name = None
            self.spouse_dob = None
        return self


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class ClientCreate(ClientBase):
    """Full client creation payload — accounts and liabilities created atomically."""

    accounts: list[AccountCreate] = Field(default_factory=list)
    liabilities: list[LiabilityCreate] = Field(default_factory=list)


class ClientUpdate(BaseModel):
    """Partial update — only provided fields are written; uses exclude_unset at service layer."""

    first_name: str | None = Field(default=None, min_length=1, max_length=100, strip_whitespace=True)
    last_name: str | None = Field(default=None, min_length=1, max_length=100, strip_whitespace=True)
    dob: date | None = None
    ssn_last4: str | None = Field(default=None, min_length=4, max_length=4, pattern=r"^\d{4}$")
    is_married: bool | None = None
    spouse_first_name: str | None = None
    spouse_last_name: str | None = None
    spouse_dob: date | None = None
    monthly_salary: Decimal | None = Field(default=None, gt=Decimal("0"), lt=Decimal("10_000_000"))
    monthly_expense_budget: Decimal | None = Field(default=None, gt=Decimal("0"), lt=Decimal("10_000_000"))
    private_reserve_target: Decimal | None = None

    @field_validator("dob")
    @classmethod
    def dob_valid(cls, v: date | None) -> date | None:
        if v is None:
            return v
        today = date.today()
        if v >= today:
            raise ValueError("Date of birth must be in the past")
        if v < today.replace(year=today.year - 120):
            raise ValueError("Date of birth cannot be more than 120 years ago")
        return v


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class ClientResponse(ClientBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    age: int
    created_at: datetime
    updated_at: datetime


class ClientListItem(BaseModel):
    """Lightweight projection used in paginated list — no nested relations."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    first_name: str
    last_name: str
    age: int
    is_married: bool
    monthly_salary: Decimal
    monthly_expense_budget: Decimal
    created_at: datetime
    last_report_date: date | None = None


class PaginationMeta(BaseModel):
    total: int
    page: int
    per_page: int
    total_pages: int
    has_next: bool
    has_previous: bool


class ClientListResponse(BaseModel):
    data: list[ClientListItem]
    meta: PaginationMeta


class ClientDetailResponse(BaseModel):
    """Full client profile — built explicitly in the service, not via ORM model_validate."""

    # Core client fields (mirrors ClientResponse)
    id: UUID
    first_name: str
    last_name: str
    dob: date
    ssn_last4: str
    age: int
    is_married: bool
    spouse_first_name: str | None
    spouse_last_name: str | None
    spouse_dob: date | None
    monthly_salary: Decimal
    monthly_expense_budget: Decimal
    private_reserve_target: Decimal | None
    created_at: datetime
    updated_at: datetime

    # Nested relations
    accounts_by_category: AccountsByCategory = Field(default_factory=AccountsByCategory)
    liabilities: list[LiabilityResponse] = []
    last_reports: list[ReportSummary] = []
