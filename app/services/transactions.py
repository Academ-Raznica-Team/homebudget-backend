"""FR-06, FR-07 and FR-08: atomic operations and access-controlled history."""

from dataclasses import asdict, replace
from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.domain.operations import (
    Operation, OperationValidationError, balance_changes, policy_for,
)
from app.models import Account, Category, Counterparty, Transaction
from app.repositories.ledger import LedgerRepository
from app.repositories.transactions import TransactionFilter, TransactionRepository
from app.schemas.transactions import TransactionCreate, TransactionPatch, TransactionPage, TransactionResponse
from app.services.household_access import require_household_access


def as_operation(transaction: Transaction) -> Operation:
    return Operation(
        type=transaction.type, account_id=transaction.account_id, amount=transaction.amount,
        date=transaction.date, destination_account_id=transaction.destination_account_id,
        category_id=transaction.category_id, counterparty_id=transaction.counterparty_id,
        comment=transaction.comment,
    )


class TransactionService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = TransactionRepository(db)
        self.ledger = LedgerRepository(db)

    def _get(self, household_id: int, transaction_id: int) -> Transaction:
        transaction = self.repo.get(household_id, transaction_id)
        if transaction is None:
            raise ApiError(404, "TRANSACTION_NOT_FOUND", "Операция не найдена")
        return transaction

    @staticmethod
    def _assert_author(transaction: Transaction, actor_id: int, role: str) -> None:
        if role != "OWNER" and transaction.user_id != actor_id:
            raise ApiError(403, "AUTHOR_REQUIRED", "Можно изменять только собственные операции")

    def _validate_operation(
        self, household_id: int, operation: Operation, accounts: dict[int, Account],
        previous: Operation | None = None,
    ) -> None:
        # Domain rules were checked before the account locks were acquired.
        for account_id, previous_id in (
            (operation.account_id, previous.account_id if previous else None),
            (operation.destination_account_id, previous.destination_account_id if previous else None),
        ):
            if account_id is None:
                continue
            account = accounts[account_id]
            if account.is_archived and account_id != previous_id:
                raise ApiError(409, "ACCOUNT_ARCHIVED", "Архивный счёт недоступен для новой операции")

        if operation.category_id is not None:
            category = self.ledger.get(Category, household_id, operation.category_id)
            if category is None:
                raise ApiError(404, "CATEGORY_NOT_FOUND", "Категория не найдена")
            if category.type != operation.type:
                raise ApiError(400, "CATEGORY_TYPE_MISMATCH", "Тип категории не соответствует операции")
            if category.is_archived and (previous is None or previous.category_id != category.id):
                raise ApiError(409, "CATEGORY_ARCHIVED", "Архивная категория недоступна для новой операции")

        if operation.counterparty_id is not None:
            if self.ledger.get(Counterparty, household_id, operation.counterparty_id) is None:
                raise ApiError(404, "COUNTERPARTY_NOT_FOUND", "Контрагент не найден")

    def _lock_and_validate(
        self, household_id: int, old: Operation | None, new: Operation | None,
    ) -> None:
        # Validate before deriving the legs of a possibly malformed operation.
        if new is not None:
            try:
                policy_for(new.type).validate(new)
            except OperationValidationError as exc:
                raise ApiError(400, "INVALID_OPERATION", str(exc)) from exc

        changes = balance_changes(old, new)
        account_ids = set(changes)
        accounts = {
            account.id: account for account in self.repo.lock_accounts(household_id, account_ids)
        }
        if set(accounts) != account_ids:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден")

        if new is not None:
            self._validate_operation(household_id, new, accounts, previous=old)

        # Account and household locks are already held. Stored balances are not duplicated.
        balances = {
            account.id: balance for account, balance in self.ledger.account_balances(
                household_id, account_ids=sorted(account_ids),
            )
        }
        if set(balances) != account_ids:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден")
        for account_id, change in changes.items():
            if balances[account_id] + change < Decimal("0.00"):
                raise ApiError(409, "INSUFFICIENT_FUNDS", "Недостаточно средств на счёте")

    def stage_create(
        self, household_id: int, user_id: int, operation: Operation, *,
        recurring_payment_id: int | None = None, planned_date: date | None = None,
    ) -> Transaction:
        """Stage a row without committing. Caller must hold authorized household lock.

        This also lets recurring payment confirmation create the transaction and
        advance its schedule atomically in the same database transaction.
        """
        if (recurring_payment_id is None) != (planned_date is None):
            raise ApiError(400, "INVALID_RECURRING_PAYMENT", "Не указана плановая дата платежа")
        if recurring_payment_id is not None and operation.type == "TRANSFER":
            raise ApiError(400, "INVALID_RECURRING_PAYMENT", "Регулярный перевод не поддерживается")
        self._lock_and_validate(household_id, None, operation)
        transaction = Transaction(
            household_id=household_id, user_id=user_id, **asdict(operation),
            recurring_payment_id=recurring_payment_id, planned_date=planned_date,
        )
        self.repo.save(transaction)
        return transaction

    def commit(self) -> None:
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            sqlstate = getattr(exc.orig, "sqlstate", None)
            if sqlstate == "23505":
                raise ApiError(409, "TRANSACTION_CONFLICT", "Такая операция уже зарегистрирована") from exc
            if sqlstate == "23503":
                raise ApiError(409, "RESOURCE_IN_USE", "Связанные данные были изменены") from exc
            if sqlstate == "23514":
                raise ApiError(400, "INVALID_OPERATION", "Нарушены правила финансовой операции") from exc
            raise

    def create(self, household_id: int, user_id: int, data: TransactionCreate) -> TransactionResponse:
        require_household_access(self.db, household_id, user_id, for_update=True)
        transaction = self.stage_create(household_id, user_id, Operation(**data.model_dump()))
        self.commit()
        self.db.refresh(transaction)
        return TransactionResponse.model_validate(transaction)

    def get(self, household_id: int, transaction_id: int, user_id: int) -> TransactionResponse:
        require_household_access(self.db, household_id, user_id)
        return TransactionResponse.model_validate(self._get(household_id, transaction_id))

    def update(
        self, household_id: int, transaction_id: int, user_id: int, data: TransactionPatch
    ) -> TransactionResponse:
        access = require_household_access(self.db, household_id, user_id, for_update=True)
        transaction = self._get(household_id, transaction_id)
        self._assert_author(transaction, user_id, access.role)
        old = as_operation(transaction)
        new = replace(old, **data.model_dump(exclude_unset=True))
        if transaction.recurring_payment_id is not None and new.type != old.type:
            raise ApiError(409, "RECURRING_OPERATION", "Тип подтверждённого регулярного платежа менять нельзя")
        self._lock_and_validate(household_id, old, new)
        for key, value in asdict(new).items():
            setattr(transaction, key, value)
        self.commit()
        self.db.refresh(transaction)
        return TransactionResponse.model_validate(transaction)

    def delete(self, household_id: int, transaction_id: int, user_id: int) -> None:
        access = require_household_access(self.db, household_id, user_id, for_update=True)
        transaction = self._get(household_id, transaction_id)
        self._assert_author(transaction, user_id, access.role)
        if transaction.recurring_payment_id is not None:
            raise ApiError(
                409, "RECURRING_OPERATION",
                "Подтверждённый регулярный платёж нельзя удалить; скорректируйте запись",
            )
        self._lock_and_validate(household_id, as_operation(transaction), None)
        self.repo.delete(transaction)
        self.commit()

    def list(
        self, household_id: int, user_id: int, filters: TransactionFilter, *,
        sort_by: str, sort_order: str, limit: int, offset: int,
    ) -> TransactionPage:
        require_household_access(self.db, household_id, user_id)
        if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
            raise ApiError(400, "INVALID_DATE_RANGE", "Начальная дата позже конечной")
        rows, total = self.repo.page(
            household_id, filters, sort_by=sort_by, sort_order=sort_order, limit=limit, offset=offset
        )
        return TransactionPage(
            items=[TransactionResponse.model_validate(row) for row in rows],
            total=total, limit=limit, offset=offset,
        )
