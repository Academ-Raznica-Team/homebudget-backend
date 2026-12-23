"""Queries for financial directories, dependencies and computed balances."""

from __future__ import annotations

from decimal import Decimal
from typing import TypeVar

from sqlalchemy import case, func, or_, select, union_all
from sqlalchemy.orm import Session

from app.models import Account, BudgetLimit, Category, Counterparty, FinancialGoal, RecurringPayment, Transaction

DirectoryModel = TypeVar("DirectoryModel", Account, Category, Counterparty)


class LedgerRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, model: type[DirectoryModel], household_id: int, object_id: int) -> DirectoryModel | None:
        return self.db.scalar(
            select(model)
            .where(model.household_id == household_id, model.id == object_id)
            .execution_options(populate_existing=True)
        )

    def list(self, model: type[DirectoryModel], household_id: int):
        return list(self.db.scalars(
            select(model).where(model.household_id == household_id).order_by(model.name, model.id)
        ))

    def name_exists(
        self, model: type[DirectoryModel], household_id: int, name: str,
        *, exclude_id: int | None = None, category_type: str | None = None,
    ) -> bool:
        query = select(model.id).where(
            model.household_id == household_id, func.lower(model.name) == func.lower(name)
        )
        if exclude_id is not None:
            query = query.where(model.id != exclude_id)
        if category_type is not None:
            query = query.where(Category.type == category_type)
        return self.db.scalar(query.limit(1)) is not None

    def add(self, entity: Account | Category | Counterparty) -> None:
        self.db.add(entity)

    def delete(self, entity: Counterparty) -> None:
        self.db.delete(entity)

    def _exists(self, model, household_id: int, *conditions) -> bool:
        query = select(model.id).where(model.household_id == household_id, *conditions)
        return self.db.scalar(query.limit(1)) is not None

    def account_has_history(self, household_id: int, account_id: int) -> bool:
        return self._exists(
            Transaction, household_id,
            or_(Transaction.account_id == account_id, Transaction.destination_account_id == account_id),
        )

    def account_has_goal(
        self, household_id: int, account_id: int, *, active_only: bool = False
    ) -> bool:
        conditions = [FinancialGoal.account_id == account_id]
        if active_only:
            conditions.append(FinancialGoal.status == "ACTIVE")
        return self._exists(FinancialGoal, household_id, *conditions)

    def has_recurring_payment(
        self, household_id: int, *, account_id: int | None = None,
        category_id: int | None = None, active_only: bool = False,
    ) -> bool:
        conditions = []
        if account_id is not None:
            conditions.append(RecurringPayment.account_id == account_id)
        if category_id is not None:
            conditions.append(RecurringPayment.category_id == category_id)
        if active_only:
            conditions.append(RecurringPayment.is_active.is_(True))
        return self._exists(RecurringPayment, household_id, *conditions)

    def category_has_dependencies(self, household_id: int, category_id: int) -> bool:
        return (
            self._exists(Transaction, household_id, Transaction.category_id == category_id)
            or self._exists(BudgetLimit, household_id, BudgetLimit.category_id == category_id)
            or self.has_recurring_payment(household_id, category_id=category_id)
        )

    def counterparty_has_history(self, household_id: int, counterparty_id: int) -> bool:
        return self._exists(
            Transaction, household_id, Transaction.counterparty_id == counterparty_id
        )

    def account_balances(
        self, household_id: int, *, account_ids: list[int] | None = None,
        include_archived: bool = True,
    ) -> list[tuple[Account, Decimal]]:
        """Compute each current balance with one aggregate SQL statement."""
        primary_legs = select(
            Transaction.account_id.label("account_id"),
            case(
                (Transaction.type == "INCOME", Transaction.amount),
                else_=-Transaction.amount,
            ).label("delta"),
        ).where(Transaction.household_id == household_id)

        incoming_legs = select(
            Transaction.destination_account_id.label("account_id"),
            Transaction.amount.label("delta"),
        ).where(
            Transaction.household_id == household_id,
            Transaction.type == "TRANSFER",
            Transaction.destination_account_id.is_not(None),
        )

        if account_ids is not None:
            primary_legs = primary_legs.where(Transaction.account_id.in_(account_ids))
            incoming_legs = incoming_legs.where(Transaction.destination_account_id.in_(account_ids))

        legs = union_all(primary_legs, incoming_legs).subquery()
        totals = (
            select(legs.c.account_id, func.sum(legs.c.delta).label("total"))
            .group_by(legs.c.account_id)
            .subquery()
        )

        query = (
            select(
                Account,
                (Account.initial_balance + func.coalesce(totals.c.total, Decimal("0.00"))).label("balance"),
            )
            .outerjoin(totals, totals.c.account_id == Account.id)
            .where(Account.household_id == household_id)
            .order_by(Account.name, Account.id)
        )
        if account_ids is not None:
            query = query.where(Account.id.in_(account_ids))
        if not include_archived:
            query = query.where(Account.is_archived.is_(False))

        return [(account, balance) for account, balance in self.db.execute(query).all()]
