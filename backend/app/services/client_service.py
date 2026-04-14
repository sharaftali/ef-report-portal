from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.account import Account, AccountCategory
from app.models.client import Client
from app.models.liability import Liability
from app.models.report import QuarterlyReport
from app.repositories.account_repository import AccountRepository
from app.repositories.client_repository import ClientRepository
from app.repositories.liability_repository import LiabilityRepository
from app.repositories.report_repository import ReportRepository
from app.schemas.account import AccountResponse, AccountsByCategory
from app.schemas.client import (
    ClientCreate,
    ClientDetailResponse,
    ClientListItem,
    ClientListResponse,
    ClientResponse,
    ClientUpdate,
    PaginationMeta,
    ReportSummary,
)
from app.schemas.liability import LiabilityResponse

logger = logging.getLogger(__name__)


class ClientNotFoundError(Exception):
    def __init__(self, client_id: UUID) -> None:
        self.client_id = client_id
        super().__init__(f"Client {client_id} not found")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_or_raise(db: Session, client_id: UUID) -> Client:
    client = db.get(Client, client_id)
    if client is None:
        raise ClientNotFoundError(client_id)
    return client


def _build_detail_response(client: Client, reports: list[QuarterlyReport]) -> ClientDetailResponse:
    """Assemble a ClientDetailResponse from already-loaded ORM objects."""
    retirement = [AccountResponse.model_validate(a) for a in client.accounts if a.account_category == AccountCategory.retirement]
    non_retirement = [AccountResponse.model_validate(a) for a in client.accounts if a.account_category == AccountCategory.non_retirement]
    trust = [AccountResponse.model_validate(a) for a in client.accounts if a.account_category == AccountCategory.trust]

    return ClientDetailResponse(
        id=client.id,
        first_name=client.first_name,
        last_name=client.last_name,
        dob=client.dob,
        ssn_last4=client.ssn_last4,
        age=client.age,
        is_married=client.is_married,
        spouse_first_name=client.spouse_first_name,
        spouse_last_name=client.spouse_last_name,
        spouse_dob=client.spouse_dob,
        monthly_salary=client.monthly_salary,
        monthly_expense_budget=client.monthly_expense_budget,
        private_reserve_target=client.private_reserve_target,
        created_at=client.created_at,
        updated_at=client.updated_at,
        accounts_by_category=AccountsByCategory(
            retirement=retirement,
            non_retirement=non_retirement,
            trust=trust,
        ),
        liabilities=[LiabilityResponse.model_validate(l) for l in client.liabilities],
        last_reports=[ReportSummary.model_validate(r) for r in reports],
    )


def _load_client_with_relations(db: Session, client_id: UUID) -> Client:
    stmt = (
        select(Client)
        .where(Client.id == client_id)
        .options(
            selectinload(Client.accounts),
            selectinload(Client.liabilities),
        )
    )
    client = db.scalars(stmt).first()
    if client is None:
        raise ClientNotFoundError(client_id)
    return client


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------

def list_clients(
    db: Session, page: int, per_page: int, search: str | None
) -> ClientListResponse:
    """Return a paginated, optionally-searched list of clients with last_report_date."""
    last_report_sq = (
        select(func.max(QuarterlyReport.report_date))
        .where(QuarterlyReport.client_id == Client.id)
        .correlate(Client)
        .scalar_subquery()
    )

    base_stmt = select(Client)
    count_stmt = select(func.count()).select_from(Client)

    if search:
        term = f"%{search.strip()}%"
        search_filter = or_(
            Client.first_name.ilike(term),
            Client.last_name.ilike(term),
            (Client.first_name + " " + Client.last_name).ilike(term),
        )
        base_stmt = base_stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

    total: int = db.scalar(count_stmt) or 0
    offset = (page - 1) * per_page

    rows = db.execute(
        base_stmt
        .add_columns(last_report_sq.label("last_report_date"))
        .order_by(Client.last_name, Client.first_name)
        .offset(offset)
        .limit(per_page)
    ).all()

    items: list[ClientListItem] = []
    for row in rows:
        client_obj, last_report_date = row[0], row[1]
        base = ClientListItem.model_validate(client_obj)
        items.append(base.model_copy(update={"last_report_date": last_report_date}))

    total_pages = max(1, (total + per_page - 1) // per_page)

    return ClientListResponse(
        data=items,
        meta=PaginationMeta(
            total=total,
            page=page,
            per_page=per_page,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_previous=page > 1,
        ),
    )


def create_client(db: Session, data: ClientCreate) -> ClientDetailResponse:
    """Create a client with optional accounts and liabilities in a single flush."""
    # Exclude nested lists before building the ORM model
    client_dict = data.model_dump(exclude={"accounts", "liabilities"})
    client = Client(**client_dict)

    client_repo = ClientRepository(db)
    client = client_repo.create(client)

    account_repo = AccountRepository(db)
    for acc in data.accounts:
        account_repo.create(Account(client_id=client.id, **acc.model_dump()))

    liability_repo = LiabilityRepository(db)
    for liab in data.liabilities:
        liability_repo.create(Liability(client_id=client.id, **liab.model_dump()))

    # Reload with relations so the detail response is complete
    client = _load_client_with_relations(db, client.id)
    logger.info("Created client %s — %s %s", client.id, client.first_name, client.last_name)
    return _build_detail_response(client, reports=[])


def get_client_detail(db: Session, client_id: UUID) -> ClientDetailResponse:
    """Load a full client profile including last 3 quarterly reports."""
    client = _load_client_with_relations(db, client_id)
    reports = ReportRepository(db).get_by_client(client_id, limit=3)
    return _build_detail_response(client, reports)


def update_client(db: Session, client_id: UUID, data: ClientUpdate) -> ClientResponse:
    """Partial update — only fields present in the request body are written."""
    client = _get_or_raise(db, client_id)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return ClientResponse.model_validate(client)

    # When unmarrying, clear spouse fields automatically
    if updates.get("is_married") is False:
        updates.setdefault("spouse_first_name", None)
        updates.setdefault("spouse_last_name", None)
        updates.setdefault("spouse_dob", None)

    ClientRepository(db).update(client, updates)
    logger.info("Updated client %s — fields: %s", client_id, sorted(updates))
    return ClientResponse.model_validate(client)


def delete_client(db: Session, client_id: UUID) -> None:
    """Hard delete — cascade removes accounts, liabilities, and reports."""
    client = _get_or_raise(db, client_id)
    ClientRepository(db).delete(client)
    logger.info("Deleted client %s", client_id)
