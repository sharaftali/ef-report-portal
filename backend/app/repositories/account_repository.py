from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account


class AccountRepository:
    """All database operations for Account; never calls db.commit()."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, account: Account) -> Account:
        self.db.add(account)
        self.db.flush()
        self.db.refresh(account)
        return account

    def get_by_id(self, account_id: UUID) -> Account | None:
        return self.db.get(Account, account_id)

    def get_by_client(self, client_id: UUID) -> list[Account]:
        stmt = (
            select(Account)
            .where(Account.client_id == client_id)
            .order_by(Account.account_category, Account.account_name)
        )
        return list(self.db.scalars(stmt))

    def delete(self, account: Account) -> None:
        self.db.delete(account)
        self.db.flush()
