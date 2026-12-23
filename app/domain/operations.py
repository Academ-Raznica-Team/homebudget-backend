"""Domain rules independent of FastAPI, SQLAlchemy and PostgreSQL."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


class OperationValidationError(ValueError):
    pass


@dataclass(frozen=True)
class Operation:
    type: str
    account_id: int
    amount: Decimal
    date: date
    destination_account_id: int | None = None
    category_id: int | None = None
    counterparty_id: int | None = None
    comment: str | None = None


class OperationPolicy(ABC):
    """Common contract: subclasses encapsulate rules for each operation type."""

    def validate(self, operation: Operation) -> None:
        if (
            not operation.amount.is_finite()
            or operation.amount <= 0
            or operation.amount > Decimal("999999999999.99")
            or operation.amount != operation.amount.quantize(Decimal("0.01"))
        ):
            raise OperationValidationError("Укажите положительную сумму с точностью до копейки")
        if operation.account_id <= 0:
            raise OperationValidationError("Укажите корректный счёт")
        if operation.date > date.today():
            raise OperationValidationError("Дата проведённой операции не может быть в будущем")
        self._validate_fields(operation)

    @abstractmethod
    def _validate_fields(self, operation: Operation) -> None:
        raise NotImplementedError

    @abstractmethod
    def calculate_deltas(self, operation: Operation) -> dict[int, Decimal]:
        raise NotImplementedError

    @staticmethod
    def _validate_categorized(operation: Operation) -> None:
        if operation.category_id is None or operation.category_id <= 0:
            raise OperationValidationError("Для дохода или расхода обязательна категория")
        if operation.destination_account_id is not None:
            raise OperationValidationError("Счёт назначения используется только при переводе")


class IncomePolicy(OperationPolicy):
    def _validate_fields(self, operation: Operation) -> None:
        self._validate_categorized(operation)

    def calculate_deltas(self, operation: Operation) -> dict[int, Decimal]:
        return {operation.account_id: operation.amount}


class ExpensePolicy(OperationPolicy):
    def _validate_fields(self, operation: Operation) -> None:
        self._validate_categorized(operation)

    def calculate_deltas(self, operation: Operation) -> dict[int, Decimal]:
        return {operation.account_id: -operation.amount}


class TransferPolicy(OperationPolicy):
    def _validate_fields(self, operation: Operation) -> None:
        if operation.destination_account_id is None or operation.destination_account_id <= 0:
            raise OperationValidationError("Укажите счёт назначения")
        if operation.destination_account_id == operation.account_id:
            raise OperationValidationError("Нельзя переводить средства на тот же счёт")
        if operation.category_id is not None or operation.counterparty_id is not None:
            raise OperationValidationError("У перевода нет категории дохода/расхода и контрагента")

    def calculate_deltas(self, operation: Operation) -> dict[int, Decimal]:
        if operation.destination_account_id is None:
            raise OperationValidationError("Укажите счёт назначения")
        return {
            operation.account_id: -operation.amount,
            operation.destination_account_id: operation.amount,
        }


_POLICIES: dict[str, OperationPolicy] = {
    "INCOME": IncomePolicy(),
    "EXPENSE": ExpensePolicy(),
    "TRANSFER": TransferPolicy(),
}


def policy_for(operation_type: str) -> OperationPolicy:
    try:
        return _POLICIES[operation_type]
    except KeyError as exc:
        raise OperationValidationError("Неизвестный тип операции") from exc


def balance_changes(old: Operation | None, new: Operation | None) -> dict[int, Decimal]:
    """Reverse old legs before applying new ones to current balances."""
    result: dict[int, Decimal] = {}
    if old is not None:
        for account_id, delta in policy_for(old.type).calculate_deltas(old).items():
            result[account_id] = result.get(account_id, Decimal("0.00")) - delta
    if new is not None:
        for account_id, delta in policy_for(new.type).calculate_deltas(new).items():
            result[account_id] = result.get(account_id, Decimal("0.00")) + delta
    return result
