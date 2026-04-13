from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.account import AccountCategory, AccountType, BelongsTo

# Business rule: which account types belong to each category
CATEGORY_TYPE_MAP: dict[AccountCategory, set[AccountType]] = {
    AccountCategory.retirement: {
        AccountType.IRA,
        AccountType.roth_ira,
        AccountType.four01k,
        AccountType.pension,
    },
    AccountCategory.non_retirement: {
        AccountType.brokerage,
        AccountType.joint,
    },
    AccountCategory.trust: {
        AccountType.trust,
    },
}


class AccountCreate(BaseModel):
    account_category: AccountCategory
    account_type: AccountType
    account_name: str = Field(..., min_length=1, max_length=200, strip_whitespace=True)
    balance: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    last_four: str | None = Field(default=None, min_length=4, max_length=4, pattern=r"^\d{4}$")
    cash_balance: Decimal | None = Field(default=None, ge=Decimal("0"))
    belongs_to_client: BelongsTo

    @model_validator(mode="after")
    def validate_category_type_match(self) -> AccountCreate:
        valid_types = CATEGORY_TYPE_MAP.get(self.account_category, set())
        if self.account_type not in valid_types:
            valid_names = sorted(t.value for t in valid_types)
            raise ValueError(
                f"account_type '{self.account_type.value}' is not valid for "
                f"category '{self.account_category.value}'. "
                f"Allowed types: {valid_names}"
            )
        return self


class AccountUpdate(BaseModel):
    account_name: str | None = Field(default=None, min_length=1, max_length=200)
    balance: Decimal | None = Field(default=None, ge=Decimal("0"))
    cash_balance: Decimal | None = None
    last_four: str | None = Field(default=None, min_length=4, max_length=4, pattern=r"^\d{4}$")
    belongs_to_client: BelongsTo | None = None


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    account_category: AccountCategory
    account_type: AccountType
    account_name: str
    balance: Decimal
    last_four: str | None
    cash_balance: Decimal | None
    belongs_to_client: BelongsTo


class AccountsByCategory(BaseModel):
    """Accounts grouped by category for the client detail endpoint."""

    retirement: list[AccountResponse] = []
    non_retirement: list[AccountResponse] = []
    trust: list[AccountResponse] = []
