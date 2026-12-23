"""Household-scoped planning queries and actual expense aggregates."""
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Budget, BudgetLimit, FinancialGoal, Transaction


class PlanningRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _budgets(household_id: int):
        return (
            select(Budget).where(Budget.household_id == household_id)
            .options(selectinload(Budget.limits))
            .execution_options(populate_existing=True)
        )

    def budgets(self, household_id: int) -> list[Budget]:
        return list(self.db.scalars(self._budgets(household_id).order_by(Budget.month.desc())))

    def budget(self, household_id: int, month: date) -> Budget | None:
        return self.db.scalar(self._budgets(household_id).where(Budget.month == month))

    def expense_totals(
        self, household_id: int, months: list[date],
    ) -> dict[date, dict[int, Decimal]]:
        if not months:
            return {}
        month = cast(func.date_trunc("month", Transaction.date), Date)
        rows = self.db.execute(
            select(month, Transaction.category_id, func.sum(Transaction.amount))
            .where(
                Transaction.household_id == household_id,
                Transaction.type == "EXPENSE", month.in_(months),
            )
            .group_by(month, Transaction.category_id)
        ).all()
        result: dict[date, dict[int, Decimal]] = {}
        for month_value, category_id, amount in rows:
            result.setdefault(month_value, {})[category_id] = amount
        return result

    def replace_limits(self, budget: Budget, limits: dict[int, Decimal]) -> None:
        existing = {limit.category_id: limit for limit in budget.limits}
        for category_id, old in existing.items():
            if category_id not in limits:
                self.db.delete(old)
            else:
                old.amount = limits[category_id]
        for category_id, amount in limits.items():
            if category_id not in existing:
                self.db.add(BudgetLimit(
                    household_id=budget.household_id, budget_id=budget.id,
                    category_id=category_id, amount=amount,
                ))

    def goals(self, household_id: int, status: str | None) -> list[FinancialGoal]:
        query = select(FinancialGoal).where(FinancialGoal.household_id == household_id)
        if status is not None:
            query = query.where(FinancialGoal.status == status)
        return list(self.db.scalars(query.order_by(FinancialGoal.id).execution_options(populate_existing=True)))

    def goal(self, household_id: int, goal_id: int) -> FinancialGoal | None:
        return self.db.scalar(
            select(FinancialGoal).where(
                FinancialGoal.household_id == household_id, FinancialGoal.id == goal_id,
            ).execution_options(populate_existing=True)
        )

    def account_used(self, household_id: int, account_id: int, exclude_id: int | None = None) -> bool:
        query = select(FinancialGoal.id).where(
            FinancialGoal.household_id == household_id, FinancialGoal.account_id == account_id,
        )
        if exclude_id is not None:
            query = query.where(FinancialGoal.id != exclude_id)
        return self.db.scalar(query.limit(1)) is not None
