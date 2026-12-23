"""Routes for accounts, categories and counterparties."""

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.ledger import (
    AccountCreate, AccountPatch, AccountResponse, CategoryCreate, CategoryPatch, CategoryResponse,
    CategoryType, CounterpartyCreate, CounterpartyPatch, CounterpartyResponse,
)
from app.services.ledger import AccountService, CategoryService, CounterpartyService

accounts_router = APIRouter(prefix="/households/{household_id}/accounts", tags=["Счета"])
categories_router = APIRouter(prefix="/households/{household_id}/categories", tags=["Категории"])
counterparties_router = APIRouter(prefix="/households/{household_id}/counterparties", tags=["Контрагенты"])


@accounts_router.get("", response_model=list[AccountResponse])
def list_accounts(household_id: int, user: CurrentUser, db: DbSession, include_archived: bool = False):
    return AccountService(db).list(household_id, user.id, include_archived)


@accounts_router.post("", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
def create_account(household_id: int, data: AccountCreate, user: WriteUser, db: DbSession):
    return AccountService(db).create(household_id, user.id, data)


@accounts_router.get("/{account_id}", response_model=AccountResponse)
def get_account(household_id: int, account_id: int, user: CurrentUser, db: DbSession):
    return AccountService(db).get(household_id, account_id, user.id)


@accounts_router.patch("/{account_id}", response_model=AccountResponse)
def update_account(household_id: int, account_id: int, data: AccountPatch, user: WriteUser, db: DbSession):
    return AccountService(db).update(household_id, account_id, user.id, data)


@categories_router.get("", response_model=list[CategoryResponse])
def list_categories(
    household_id: int, user: CurrentUser, db: DbSession,
    include_archived: bool = False, type: CategoryType | None = None,
):
    return CategoryService(db).list(household_id, user.id, include_archived, type)


@categories_router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(household_id: int, data: CategoryCreate, user: WriteUser, db: DbSession):
    return CategoryService(db).create(household_id, user.id, data)


@categories_router.get("/{category_id}", response_model=CategoryResponse)
def get_category(household_id: int, category_id: int, user: CurrentUser, db: DbSession):
    return CategoryService(db).get(household_id, category_id, user.id)


@categories_router.patch("/{category_id}", response_model=CategoryResponse)
def update_category(
    household_id: int, category_id: int, data: CategoryPatch, user: WriteUser, db: DbSession
):
    return CategoryService(db).update(household_id, category_id, user.id, data)


@counterparties_router.get("", response_model=list[CounterpartyResponse])
def list_counterparties(household_id: int, user: CurrentUser, db: DbSession):
    return CounterpartyService(db).list(household_id, user.id)


@counterparties_router.post("", response_model=CounterpartyResponse, status_code=status.HTTP_201_CREATED)
def create_counterparty(household_id: int, data: CounterpartyCreate, user: WriteUser, db: DbSession):
    return CounterpartyService(db).create(household_id, user.id, data)


@counterparties_router.get("/{counterparty_id}", response_model=CounterpartyResponse)
def get_counterparty(household_id: int, counterparty_id: int, user: CurrentUser, db: DbSession):
    return CounterpartyService(db).get(household_id, counterparty_id, user.id)


@counterparties_router.patch("/{counterparty_id}", response_model=CounterpartyResponse)
def update_counterparty(
    household_id: int, counterparty_id: int, data: CounterpartyPatch, user: WriteUser, db: DbSession
):
    return CounterpartyService(db).update(household_id, counterparty_id, user.id, data)


@counterparties_router.delete("/{counterparty_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_counterparty(household_id: int, counterparty_id: int, user: WriteUser, db: DbSession) -> Response:
    CounterpartyService(db).delete(household_id, counterparty_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
