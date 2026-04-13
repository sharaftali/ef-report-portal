from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.liability import LiabilityType


class LiabilityCreate(BaseModel):
    liability_type: LiabilityType
    balance: Decimal = Field(..., gt=Decimal("0"))
    interest_rate: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100")
    )
    institution: str | None = Field(default=None, max_length=200, strip_whitespace=True)

    @field_validator("interest_rate")
    @classmethod
    def rate_max_two_decimals(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v.as_tuple().exponent < -2:
            raise ValueError("interest_rate supports at most 2 decimal places")
        return v


class LiabilityUpdate(BaseModel):
    balance: Decimal | None = Field(default=None, gt=Decimal("0"))
    interest_rate: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100")
    )
    institution: str | None = Field(default=None, max_length=200)


class LiabilityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    liability_type: LiabilityType
    balance: Decimal
    interest_rate: Decimal | None
    institution: str | None
