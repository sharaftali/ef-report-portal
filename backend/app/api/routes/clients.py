from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.account import AccountCreate, AccountResponse, AccountsByCategory
from app.schemas.client import (
    ClientCreate,
    ClientDetailResponse,
    ClientListResponse,
    ClientResponse,
    ClientUpdate,
)
from app.schemas.liability import LiabilityCreate, LiabilityResponse
from app.services import account_service, client_service
from app.services.account_service import ClientNotFoundError as AccSvcClientNotFound
from app.services.client_service import ClientNotFoundError

router = APIRouter(prefix="/api/clients", tags=["clients"])


def _client_404(client_id: UUID) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Client {client_id} not found",
    )


# ---------------------------------------------------------------------------
# Client CRUD
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=ClientListResponse,
    summary="List clients (paginated)",
)
def list_clients(
    page: int = Query(default=1, ge=1, description="1-based page number"),
    per_page: int = Query(default=10, ge=1, le=100, description="Results per page (max 100)"),
    search: str | None = Query(default=None, max_length=100, description="Search by first or last name"),
    db: Session = Depends(get_db),
) -> ClientListResponse:
    return client_service.list_clients(db, page=page, per_page=per_page, search=search or None)


@router.post(
    "",
    response_model=ClientDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new client",
)
def create_client(
    data: ClientCreate,
    db: Session = Depends(get_db),
) -> ClientDetailResponse:
    return client_service.create_client(db, data)


@router.get(
    "/{client_id}",
    response_model=ClientDetailResponse,
    summary="Get full client profile",
)
def get_client(
    client_id: UUID,
    db: Session = Depends(get_db),
) -> ClientDetailResponse:
    try:
        return client_service.get_client_detail(db, client_id)
    except ClientNotFoundError:
        raise _client_404(client_id)


@router.put(
    "/{client_id}",
    response_model=ClientResponse,
    summary="Partially update a client",
)
def update_client(
    client_id: UUID,
    data: ClientUpdate,
    db: Session = Depends(get_db),
) -> ClientResponse:
    try:
        return client_service.update_client(db, client_id, data)
    except ClientNotFoundError:
        raise _client_404(client_id)


@router.delete(
    "/{client_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a client (hard delete — cascades to accounts, liabilities, reports)",
)
def delete_client(
    client_id: UUID,
    db: Session = Depends(get_db),
) -> None:
    try:
        client_service.delete_client(db, client_id)
    except ClientNotFoundError:
        raise _client_404(client_id)


# ---------------------------------------------------------------------------
# Account sub-resources
# ---------------------------------------------------------------------------

@router.get(
    "/{client_id}/accounts",
    response_model=AccountsByCategory,
    summary="List client accounts grouped by category",
)
def list_accounts(
    client_id: UUID,
    db: Session = Depends(get_db),
) -> AccountsByCategory:
    try:
        return account_service.get_client_accounts(db, client_id)
    except AccSvcClientNotFound:
        raise _client_404(client_id)


@router.post(
    "/{client_id}/accounts",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add an account to a client",
)
def create_account(
    client_id: UUID,
    data: AccountCreate,
    db: Session = Depends(get_db),
) -> AccountResponse:
    try:
        return account_service.create_account(db, client_id, data)
    except AccSvcClientNotFound:
        raise _client_404(client_id)


# ---------------------------------------------------------------------------
# Liability sub-resources
# ---------------------------------------------------------------------------

@router.post(
    "/{client_id}/liabilities",
    response_model=LiabilityResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a liability to a client",
)
def create_liability(
    client_id: UUID,
    data: LiabilityCreate,
    db: Session = Depends(get_db),
) -> LiabilityResponse:
    try:
        return account_service.create_liability(db, client_id, data)
    except AccSvcClientNotFound:
        raise _client_404(client_id)
