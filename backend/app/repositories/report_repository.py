from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.report import QuarterlyReport, ReportStatus


class ReportRepository:
    """All database operations for QuarterlyReport; never calls db.commit() — let the caller own the transaction."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, report: QuarterlyReport) -> QuarterlyReport:
        self.db.add(report)
        self.db.flush()
        self.db.refresh(report)
        return report

    def get_by_id(self, report_id: UUID) -> QuarterlyReport | None:
        return self.db.get(QuarterlyReport, report_id)

    def get_by_client(
        self, client_id: UUID, skip: int = 0, limit: int = 20
    ) -> list[QuarterlyReport]:
        stmt = (
            select(QuarterlyReport)
            .where(QuarterlyReport.client_id == client_id)
            .order_by(
                QuarterlyReport.report_year.desc(),
                QuarterlyReport.report_quarter.desc(),
            )
            .offset(skip)
            .limit(limit)
        )
        return list(self.db.scalars(stmt))

    def get_by_quarter(
        self, client_id: UUID, year: int, quarter: int
    ) -> QuarterlyReport | None:
        stmt = select(QuarterlyReport).where(
            QuarterlyReport.client_id == client_id,
            QuarterlyReport.report_year == year,
            QuarterlyReport.report_quarter == quarter,
        )
        return self.db.scalars(stmt).first()

    def update(self, report: QuarterlyReport, updates: dict) -> QuarterlyReport:
        for field, value in updates.items():
            setattr(report, field, value)
        self.db.flush()
        self.db.refresh(report)
        return report

    def get_latest_completed(self, client_id: UUID) -> QuarterlyReport | None:
        """Return the most recent submitted (completed) report for the client."""
        stmt = (
            select(QuarterlyReport)
            .where(
                QuarterlyReport.client_id == client_id,
                QuarterlyReport.status == ReportStatus.completed,
            )
            .order_by(
                QuarterlyReport.report_year.desc(),
                QuarterlyReport.report_quarter.desc(),
            )
            .limit(1)
        )
        return self.db.scalars(stmt).first()

    def delete(self, report: QuarterlyReport) -> None:
        self.db.delete(report)
        self.db.flush()
