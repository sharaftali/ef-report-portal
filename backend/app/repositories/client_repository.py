from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.account import Account
from app.models.client import Client
from app.models.liability import Liability


class ClientRepository:
    """All database operations for Client; never calls db.commit() — let the caller own the transaction."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, client: Client) -> Client:
        self.db.add(client)
        self.db.flush()
        self.db.refresh(client)
        return client

    def get_by_id(self, client_id: UUID) -> Client | None:
        return self.db.get(Client, client_id)

    def get_with_relations(self, client_id: UUID) -> Client | None:
        """Eagerly loads accounts and liabilities to avoid N+1 queries."""
        stmt = (
            select(Client)
            .where(Client.id == client_id)
            .options(
                selectinload(Client.accounts),
                selectinload(Client.liabilities),
            )
        )
        return self.db.scalars(stmt).first()

    def get_all(self, skip: int = 0, limit: int = 100) -> list[Client]:
        stmt = (
            select(Client)
            .order_by(Client.last_name, Client.first_name)
            .offset(skip)
            .limit(limit)
        )
        return list(self.db.scalars(stmt))

    def update(self, client: Client, updates: dict) -> Client:
        """Apply updates dict as-is — caller must pass only the fields to change."""
        for field, value in updates.items():
            setattr(client, field, value)
        self.db.flush()
        self.db.refresh(client)
        return client

    def delete(self, client: Client) -> None:
        self.db.delete(client)
        self.db.flush()

    def exists(self, client_id: UUID) -> bool:
        return self.db.get(Client, client_id) is not None
