from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.liability import Liability


class LiabilityRepository:
    """All database operations for Liability; never calls db.commit()."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, liability: Liability) -> Liability:
        self.db.add(liability)
        self.db.flush()
        self.db.refresh(liability)
        return liability

    def get_by_id(self, liability_id: UUID) -> Liability | None:
        return self.db.get(Liability, liability_id)

    def get_by_client(self, client_id: UUID) -> list[Liability]:
        stmt = (
            select(Liability)
            .where(Liability.client_id == client_id)
            .order_by(Liability.liability_type)
        )
        return list(self.db.scalars(stmt))

    def delete(self, liability: Liability) -> None:
        self.db.delete(liability)
        self.db.flush()
