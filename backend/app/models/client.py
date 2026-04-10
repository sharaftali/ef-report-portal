from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Numeric, String, Uuid
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    dob: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    ssn_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    is_married: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    spouse_first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    spouse_last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    spouse_dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    monthly_salary: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    monthly_expense_budget: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    private_reserve_target: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    accounts: Mapped[list[Account]] = relationship(
        "Account", back_populates="client", cascade="all, delete-orphan", lazy="select"
    )
    liabilities: Mapped[list[Liability]] = relationship(
        "Liability", back_populates="client", cascade="all, delete-orphan", lazy="select"
    )
    quarterly_reports: Mapped[list[QuarterlyReport]] = relationship(
        "QuarterlyReport", back_populates="client", cascade="all, delete-orphan", lazy="select"
    )

    @hybrid_property
    def age(self) -> int:
        """Computed from dob; never persisted to the database."""
        today = date.today()
        return (
            today.year
            - self.dob.year
            - ((today.month, today.day) < (self.dob.month, self.dob.day))
        )

    def __repr__(self) -> str:
        return f"<Client id={self.id} name={self.first_name} {self.last_name}>"
