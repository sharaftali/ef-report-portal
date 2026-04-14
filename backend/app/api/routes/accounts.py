from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services import account_service
from app.services.account_service import AccountNotFoundError, LiabilityNotFoundError

router = APIRouter(prefix="/api", tags=["accounts"])


@router.delete(
    "/accounts/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an account",
)
def delete_account(
    account_id: UUID,
    db: Session = Depends(get_db),
) -> None:
    try:
        account_service.delete_account(db, account_id)
    except AccountNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id} not found",
        )


@router.delete(
    "/liabilities/{liability_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a liability",
)
def delete_liability(
    liability_id: UUID,
    db: Session = Depends(get_db),
) -> None:
    try:
        account_service.delete_liability(db, liability_id)
    except LiabilityNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Liability {liability_id} not found",
        )
