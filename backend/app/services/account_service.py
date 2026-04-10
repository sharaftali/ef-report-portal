from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.account import Account, AccountCategory
from app.models.liability import Liability
from app.repositories.account_repository import AccountRepository
from app.repositories.client_repository import ClientRepository
from app.repositories.liability_repository import LiabilityRepository
from app.schemas.account import AccountCreate, AccountResponse, AccountsByCategory
from app.schemas.liability import LiabilityCreate, LiabilityResponse

logger = logging.getLogger(__name__)


class AccountNotFoundError(Exception):
    def __init__(self, account_id: UUID) -> None:
        self.account_id = account_id
        super().__init__(f"Account {account_id} not found")


class LiabilityNotFoundError(Exception):
    def __init__(self, liability_id: UUID) -> None:
        self.liability_id = liability_id
        super().__init__(f"Liability {liability_id} not found")


class ClientNotFoundError(Exception):
    def __init__(self, client_id: UUID) -> None:
        self.client_id = client_id
        super().__init__(f"Client {client_id} not found")


# ---------------------------------------------------------------------------
# Account operations
# ---------------------------------------------------------------------------

def get_client_accounts(db: Session, client_id: UUID) -> AccountsByCategory:
    """Return all accounts for a client grouped by category."""
    if not ClientRepository(db).exists(client_id):
        raise ClientNotFoundError(client_id)

    accounts = AccountRepository(db).get_by_client(client_id)

    return AccountsByCategory(
        retirement=[
            AccountResponse.model_validate(a)
            for a in accounts
            if a.account_category == AccountCategory.retirement
        ],
        non_retirement=[
            AccountResponse.model_validate(a)
            for a in accounts
            if a.account_category == AccountCategory.non_retirement
        ],
        trust=[
            AccountResponse.model_validate(a)
            for a in accounts
            if a.account_category == AccountCategory.trust
        ],
    )


def create_account(db: Session, client_id: UUID, data: AccountCreate) -> AccountResponse:
    """Add an account to an existing client."""
    if not ClientRepository(db).exists(client_id):
        raise ClientNotFoundError(client_id)

    account = Account(client_id=client_id, **data.model_dump())
    created = AccountRepository(db).create(account)

    logger.info(
        "Created account %s (%s / %s) for client %s",
        created.id, created.account_category.value, created.account_type.value, client_id,
    )
    return AccountResponse.model_validate(created)


def delete_account(db: Session, account_id: UUID) -> None:
    """Remove an account."""
    account = AccountRepository(db).get_by_id(account_id)
    if account is None:
        raise AccountNotFoundError(account_id)

    client_id = account.client_id
    AccountRepository(db).delete(account)
    logger.info("Deleted account %s (client %s)", account_id, client_id)


# ---------------------------------------------------------------------------
# Liability operations
# ---------------------------------------------------------------------------

def create_liability(db: Session, client_id: UUID, data: LiabilityCreate) -> LiabilityResponse:
    """Add a liability to an existing client."""
    if not ClientRepository(db).exists(client_id):
        raise ClientNotFoundError(client_id)

    liability = Liability(client_id=client_id, **data.model_dump())
    created = LiabilityRepository(db).create(liability)

    logger.info(
        "Created liability %s (%s) for client %s",
        created.id, created.liability_type.value, client_id,
    )
    return LiabilityResponse.model_validate(created)


def delete_liability(db: Session, liability_id: UUID) -> None:
    """Remove a liability."""
    liability = LiabilityRepository(db).get_by_id(liability_id)
    if liability is None:
        raise LiabilityNotFoundError(liability_id)

    client_id = liability.client_id
    LiabilityRepository(db).delete(liability)
    logger.info("Deleted liability %s (client %s)", liability_id, client_id)
