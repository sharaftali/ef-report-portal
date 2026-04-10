from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Date, DateTime, Enum as SAEnum, ForeignKey, Integer, JSON, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class ReportStatus(str, enum.Enum):
    draft = "draft"
    completed = "completed"


class QuarterlyReport(Base):
    __tablename__ = "quarterly_reports"
    __table_args__ = (
        UniqueConstraint(
            "client_id", "report_year", "report_quarter",
            name="uq_quarterly_reports_client_year_quarter",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("clients.id"), nullable=False, index=True
    )
    report_date: Mapped[date] = mapped_column(Date, nullable=False)
    report_quarter: Mapped[int] = mapped_column(Integer, nullable=False)
    report_year: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        SAEnum(ReportStatus, name="reportstatus"),
        default=ReportStatus.draft,
        server_default="draft",
        nullable=False,
    )
    snapshot_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    sacs_pdf_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tcc_pdf_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    client: Mapped[Client] = relationship("Client", back_populates="quarterly_reports")

    def __repr__(self) -> str:
        return f"<QuarterlyReport id={self.id} Q{self.report_quarter}/{self.report_year} [{self.status.value}]>"
