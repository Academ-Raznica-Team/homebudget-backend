"""FR-04, FR-05 and FR-12: financial directory business logic."""

from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Account, Category, Counterparty
from app.repositories.ledger import LedgerRepository
from app.schemas.ledger import (
    AccountCreate, AccountPatch, AccountResponse, CategoryCreate, CategoryPatch, CategoryResponse,
    CounterpartyCreate, CounterpartyPatch, CounterpartyResponse,
)
from app.services.household_access import require_household_access


class DirectoryService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = LedgerRepository(db)

    def authorize(self, household_id: int, user_id: int, *, write: bool = False):
        return require_household_access(
            self.db, household_id, user_id, owner_only=write, for_update=write
        )

    def ensure_unique(
        self, model, household_id: int, name: str,
        *, exclude_id: int | None = None, category_type: str | None = None,
    ) -> None:
        if self.repo.name_exists(
            model, household_id, name, exclude_id=exclude_id, category_type=category_type
        ):
            raise ApiError(409, "NAME_ALREADY_EXISTS", "Запись с таким названием уже существует")

    def commit(self) -> None:
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            sqlstate = getattr(exc.orig, "sqlstate", None)
            if sqlstate == "23505":
                raise ApiError(409, "NAME_ALREADY_EXISTS", "Запись уже существует") from exc
            if sqlstate == "23503":
                raise ApiError(409, "RESOURCE_IN_USE", "Запись используется другими данными") from exc
            raise


class AccountService(DirectoryService):
    def _get_model(self, household_id: int, account_id: int) -> Account:
        account = self.repo.get(Account, household_id, account_id)
        if account is None:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден")
        return account

    @staticmethod
    def _response(account: Account, balance: Decimal) -> AccountResponse:
        return AccountResponse(
            id=account.id, household_id=account.household_id, name=account.name,
            type=account.type, initial_balance=account.initial_balance, balance=balance,
            is_archived=account.is_archived,
        )

    def _with_balance(self, household_id: int, account_id: int) -> AccountResponse:
        rows = self.repo.account_balances(household_id, account_ids=[account_id])
        if not rows:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден")
        return self._response(*rows[0])

    def list(self, household_id: int, user_id: int, include_archived: bool) -> list[AccountResponse]:
        self.authorize(household_id, user_id)
        return [
            self._response(account, balance)
            for account, balance in self.repo.account_balances(
                household_id, include_archived=include_archived
            )
        ]

    def get(self, household_id: int, account_id: int, user_id: int) -> AccountResponse:
        self.authorize(household_id, user_id)
        return self._with_balance(household_id, account_id)

    def create(self, household_id: int, user_id: int, data: AccountCreate) -> AccountResponse:
        self.authorize(household_id, user_id, write=True)
        self.ensure_unique(Account, household_id, data.name)
        account = Account(
            household_id=household_id, name=data.name, type=data.type,
            initial_balance=data.initial_balance, is_archived=False,
        )
        self.repo.add(account)
        self.commit()
        self.db.refresh(account)
        return self._response(account, account.initial_balance)

    def update(
        self, household_id: int, account_id: int, user_id: int, data: AccountPatch
    ) -> AccountResponse:
        self.authorize(household_id, user_id, write=True)
        account = self._get_model(household_id, account_id)
        changes = data.model_dump(exclude_unset=True)

        if "name" in changes:
            self.ensure_unique(Account, household_id, changes["name"], exclude_id=account.id)
        if (
            "initial_balance" in changes and changes["initial_balance"] != account.initial_balance
            and self.repo.account_has_history(household_id, account.id)
        ):
            raise ApiError(
                409, "ACCOUNT_HAS_HISTORY", "Начальный остаток нельзя менять после появления операций"
            )
        if (
            "type" in changes and changes["type"] != account.type and changes["type"] != "SAVINGS"
            and self.repo.account_has_goal(household_id, account.id)
        ):
            raise ApiError(409, "RESOURCE_IN_USE", "Счёт связан с финансовой целью")
        if changes.get("is_archived") is True and not account.is_archived:
            if self.repo.account_has_goal(household_id, account.id, active_only=True):
                raise ApiError(409, "RESOURCE_IN_USE", "Счёт используется активной финансовой целью")
            if self.repo.has_recurring_payment(household_id, account_id=account.id, active_only=True):
                raise ApiError(409, "RESOURCE_IN_USE", "Счёт используется регулярным платежом")

        for key, value in changes.items():
            setattr(account, key, value)
        self.commit()
        return self._with_balance(household_id, account.id)


class CategoryService(DirectoryService):
    def _get_model(self, household_id: int, category_id: int) -> Category:
        category = self.repo.get(Category, household_id, category_id)
        if category is None:
            raise ApiError(404, "CATEGORY_NOT_FOUND", "Категория не найдена")
        return category

    def list(
        self, household_id: int, user_id: int, include_archived: bool, category_type: str | None,
    ) -> list[CategoryResponse]:
        self.authorize(household_id, user_id)
        return [
            CategoryResponse.model_validate(category)
            for category in self.repo.list(Category, household_id)
            if (include_archived or not category.is_archived)
            and (category_type is None or category.type == category_type)
        ]

    def get(self, household_id: int, category_id: int, user_id: int) -> CategoryResponse:
        self.authorize(household_id, user_id)
        return CategoryResponse.model_validate(self._get_model(household_id, category_id))

    def create(self, household_id: int, user_id: int, data: CategoryCreate) -> CategoryResponse:
        self.authorize(household_id, user_id, write=True)
        self.ensure_unique(Category, household_id, data.name, category_type=data.type)
        category = Category(
            household_id=household_id, name=data.name, type=data.type, is_archived=False
        )
        self.repo.add(category)
        self.commit()
        self.db.refresh(category)
        return CategoryResponse.model_validate(category)

    def update(
        self, household_id: int, category_id: int, user_id: int, data: CategoryPatch
    ) -> CategoryResponse:
        self.authorize(household_id, user_id, write=True)
        category = self._get_model(household_id, category_id)
        changes = data.model_dump(exclude_unset=True)
        next_name = changes.get("name", category.name)
        next_type = changes.get("type", category.type)

        self.ensure_unique(
            Category, household_id, next_name, exclude_id=category.id, category_type=next_type
        )
        if next_type != category.type and self.repo.category_has_dependencies(household_id, category.id):
            raise ApiError(409, "RESOURCE_IN_USE", "Тип используемой категории менять нельзя")
        if changes.get("is_archived") is True and not category.is_archived:
            if self.repo.has_recurring_payment(household_id, category_id=category.id, active_only=True):
                raise ApiError(409, "RESOURCE_IN_USE", "Категория используется регулярным платежом")

        for key, value in changes.items():
            setattr(category, key, value)
        self.commit()
        self.db.refresh(category)
        return CategoryResponse.model_validate(category)


class CounterpartyService(DirectoryService):
    def _get_model(self, household_id: int, counterparty_id: int) -> Counterparty:
        counterparty = self.repo.get(Counterparty, household_id, counterparty_id)
        if counterparty is None:
            raise ApiError(404, "COUNTERPARTY_NOT_FOUND", "Контрагент не найден")
        return counterparty

    def list(self, household_id: int, user_id: int) -> list[CounterpartyResponse]:
        self.authorize(household_id, user_id)
        return [
            CounterpartyResponse.model_validate(entity)
            for entity in self.repo.list(Counterparty, household_id)
        ]

    def get(self, household_id: int, counterparty_id: int, user_id: int) -> CounterpartyResponse:
        self.authorize(household_id, user_id)
        return CounterpartyResponse.model_validate(self._get_model(household_id, counterparty_id))

    def create(self, household_id: int, user_id: int, data: CounterpartyCreate) -> CounterpartyResponse:
        self.authorize(household_id, user_id, write=True)
        self.ensure_unique(Counterparty, household_id, data.name)
        counterparty = Counterparty(
            household_id=household_id, name=data.name, description=data.description
        )
        self.repo.add(counterparty)
        self.commit()
        self.db.refresh(counterparty)
        return CounterpartyResponse.model_validate(counterparty)

    def update(
        self, household_id: int, counterparty_id: int, user_id: int, data: CounterpartyPatch
    ) -> CounterpartyResponse:
        self.authorize(household_id, user_id, write=True)
        counterparty = self._get_model(household_id, counterparty_id)
        changes = data.model_dump(exclude_unset=True)
        if "name" in changes:
            self.ensure_unique(Counterparty, household_id, changes["name"], exclude_id=counterparty.id)
        for key, value in changes.items():
            setattr(counterparty, key, value)
        self.commit()
        self.db.refresh(counterparty)
        return CounterpartyResponse.model_validate(counterparty)

    def delete(self, household_id: int, counterparty_id: int, user_id: int) -> None:
        self.authorize(household_id, user_id, write=True)
        counterparty = self._get_model(household_id, counterparty_id)
        if self.repo.counterparty_has_history(household_id, counterparty.id):
            raise ApiError(409, "RESOURCE_IN_USE", "Контрагент используется в истории операций")
        self.repo.delete(counterparty)
        self.commit()
