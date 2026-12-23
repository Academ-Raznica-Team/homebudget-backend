"""Pure financial planning rules, independent of persistence and HTTP."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re

ZERO = Decimal("0.00")


def parse_month(value: str) -> date:
    if re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value) is None:
        raise ValueError("Месяц должен иметь формат YYYY-MM")
    return date(int(value[:4]), int(value[5:]), 1)


def validate_limits(total: Decimal, limits: list[tuple[int, Decimal]]) -> None:
    if not total.is_finite() or total < ZERO:
        raise ValueError("Бюджет не может быть отрицательным")
    if len({category for category, _ in limits}) != len(limits):
        raise ValueError("Категории лимитов не должны повторяться")
    if any(not amount.is_finite() or amount < ZERO for _, amount in limits):
        raise ValueError("Лимит не может быть отрицательным")
    if sum((amount for _, amount in limits), ZERO) > total:
        raise ValueError("Сумма лимитов превышает общий бюджет")


@dataclass(frozen=True)
class BudgetUsage:
    planned: Decimal
    spent: Decimal

    @property
    def remaining(self) -> Decimal:
        return self.planned - self.spent

    @property
    def exceeded(self) -> bool:
        return self.spent > self.planned


@dataclass(frozen=True)
class GoalProgress:
    target: Decimal
    balance: Decimal

    @property
    def remaining(self) -> Decimal:
        return max(ZERO, self.target - self.balance)

    @property
    def percent(self) -> Decimal:
        return (self.balance * Decimal(100) / self.target).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    @property
    def reached(self) -> bool:
        return self.balance >= self.target
