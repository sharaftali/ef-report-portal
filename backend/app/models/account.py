from __future__ import annotations

import enum
import uuid
from decimal import Decimal

from sqlalchemy import Enum as SAEnum, ForeignKey, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class AccountCategory(str, enum.Enum):
    retirement = "retirement"
    non_retirement = "non_retirement"
    trust = "trust"


class AccountType(str, enum.Enum):
    IRA = "IRA"
    roth_ira = "Roth IRA"
    four01k = "401K"
    pension = "pension"
    brokerage = "brokerage"
    joint = "joint"
    trust = "trust"


class BelongsTo(str, enum.Enum):
    client1 = "client1"
    client2 = "client2"
    joint = "joint"


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("clients.id"), nullable=False, index=True
    )
    account_category: Mapped[AccountCategory] = mapped_column(
        SAEnum(AccountCategory, name="accountcategory"), nullable=False
    )
    account_type: Mapped[AccountType] = mapped_column(
        SAEnum(AccountType, name="accounttype"), nullable=False
    )
    account_name: Mapped[str] = mapped_column(String(200), nullable=False)
    balance: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), default=Decimal("0.00"), nullable=False
    )
    last_four: Mapped[str | None] = mapped_column(String(4), nullable=True)
    cash_balance: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    belongs_to_client: Mapped[BelongsTo] = mapped_column(
        SAEnum(BelongsTo, name="belongsto"), nullable=False
    )

    client: Mapped[Client] = relationship("Client", back_populates="accounts")

    def __repr__(self) -> str:
        return f"<Account id={self.id} name={self.account_name} balance={self.balance}>"
