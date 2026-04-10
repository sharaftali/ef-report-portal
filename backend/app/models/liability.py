from __future__ import annotations

import enum
import uuid
from decimal import Decimal

from sqlalchemy import Enum as SAEnum, ForeignKey, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class LiabilityType(str, enum.Enum):
    mortgage = "mortgage"
    auto_loan = "auto_loan"
    personal_loan = "personal_loan"
    credit_card = "credit_card"
    other = "other"


class Liability(Base):
    __tablename__ = "liabilities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("clients.id"), nullable=False, index=True
    )
    liability_type: Mapped[LiabilityType] = mapped_column(
        SAEnum(LiabilityType, name="liabilitytype"), nullable=False
    )
    balance: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    interest_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    institution: Mapped[str | None] = mapped_column(String(200), nullable=True)

    client: Mapped[Client] = relationship("Client", back_populates="liabilities")

    def __repr__(self) -> str:
        return f"<Liability id={self.id} type={self.liability_type} balance={self.balance}>"
