"""Transaction CRUD, search, filters and stable pagination."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.repositories.transactions import TransactionFilter
from app.schemas.transactions import (
    OperationType, TransactionCreate, TransactionPage, TransactionPatch, TransactionResponse,
)
from app.services.transactions import TransactionService

router = APIRouter(prefix="/households/{household_id}/transactions", tags=["Финансовые операции"])


@router.get("", response_model=TransactionPage)
def list_transactions(
    household_id: int, user: CurrentUser, db: DbSession,
    date_from: date | None = None,
    date_to: date | None = None,
    account_id: Annotated[int | None, Query(gt=0)] = None,
    category_id: Annotated[int | None, Query(gt=0)] = None,
    type: OperationType | None = None,
    counterparty_id: Annotated[int | None, Query(gt=0)] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    sort_by: Literal["date", "amount", "id"] = "date",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    filters = TransactionFilter(
        date_from=date_from, date_to=date_to, account_id=account_id,
        category_id=category_id, type=type, counterparty_id=counterparty_id, search=search,
    )
    return TransactionService(db).list(
        household_id, user.id, filters, sort_by=sort_by, sort_order=sort_order,
        limit=limit, offset=offset,
    )


@router.post("", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(household_id: int, data: TransactionCreate, user: WriteUser, db: DbSession):
    return TransactionService(db).create(household_id, user.id, data)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(household_id: int, transaction_id: int, user: CurrentUser, db: DbSession):
    return TransactionService(db).get(household_id, transaction_id, user.id)


@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction(
    household_id: int, transaction_id: int, data: TransactionPatch, user: WriteUser, db: DbSession,
):
    return TransactionService(db).update(household_id, transaction_id, user.id, data)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(household_id: int, transaction_id: int, user: WriteUser, db: DbSession) -> Response:
    TransactionService(db).delete(household_id, transaction_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
