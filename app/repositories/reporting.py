"""Household-level analytics, reports and private notification persistence."""
from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from app.models import Account, Category, Counterparty, Notification, Transaction


class ReportingRepository:
    def __init__(self, db: Session):
        self.db = db

    def opening_balance(self, household_id: int, start: date) -> Decimal:
        initial = self.db.scalar(select(func.sum(Account.initial_balance)).where(
            Account.household_id == household_id,
        )) or Decimal("0.00")
        prior = self.db.scalar(
            select(func.sum(case(
                (Transaction.type == "INCOME", Transaction.amount),
                (Transaction.type == "EXPENSE", -Transaction.amount),
                else_=Decimal("0.00"),
            ))).where(Transaction.household_id == household_id, Transaction.date < start)
        ) or Decimal("0.00")
        return initial + prior

    def daily_totals(self, household_id: int, start: date, end: date) -> dict[date, dict[str, Decimal]]:
        rows = self.db.execute(
            select(Transaction.date, Transaction.type, func.sum(Transaction.amount))
            .where(
                Transaction.household_id == household_id, Transaction.date.between(start, end),
                Transaction.type.in_(("INCOME", "EXPENSE")),
            ).group_by(Transaction.date, Transaction.type)
        ).all()
        totals: dict[date, dict[str, Decimal]] = {}
        for day, kind, amount in rows:
            totals.setdefault(day, {})[kind] = amount
        return totals

    def category_totals(self, household_id: int, start: date, end: date):
        return self.db.execute(
            select(Category.id, Category.name, Transaction.type, func.sum(Transaction.amount))
            .select_from(Transaction)
            .join(Category, (Category.id == Transaction.category_id) & (Category.household_id == Transaction.household_id))
            .where(
                Transaction.household_id == household_id, Transaction.date.between(start, end),
                Transaction.type.in_(("INCOME", "EXPENSE")),
            )
            .group_by(Category.id, Category.name, Transaction.type)
            .order_by(Transaction.type, func.sum(Transaction.amount).desc(), Category.id)
        ).all()

    def export_rows(self, household_id: int, start: date, end: date):
        source, destination = aliased(Account), aliased(Account)
        return self.db.execute(
            select(Transaction, source.name, destination.name, Category.name, Counterparty.name)
            .select_from(Transaction)
            .join(source, (source.id == Transaction.account_id) & (source.household_id == Transaction.household_id))
            .outerjoin(destination, (destination.id == Transaction.destination_account_id) & (destination.household_id == Transaction.household_id))
            .outerjoin(Category, (Category.id == Transaction.category_id) & (Category.household_id == Transaction.household_id))
            .outerjoin(Counterparty, (Counterparty.id == Transaction.counterparty_id) & (Counterparty.household_id == Transaction.household_id))
            .where(Transaction.household_id == household_id, Transaction.date.between(start, end))
            .order_by(Transaction.date, Transaction.id)
        ).all()


class NotificationRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _scope(household_id: int, user_id: int):
        return (Notification.household_id == household_id, Notification.user_id == user_id)

    def keys(self, household_id: int, user_id: int, keys: list[str]) -> set[str]:
        if not keys:
            return set()
        return set(self.db.scalars(select(Notification.type).where(
            *self._scope(household_id,user_id), Notification.type.in_(keys),
        )))

    def get(self, household_id: int, user_id: int, notification_id: int) -> Notification | None:
        return self.db.scalar(select(Notification).where(
            *self._scope(household_id,user_id), Notification.id == notification_id,
        ).execution_options(populate_existing=True))

    def page(self, household_id: int, user_id: int, unread_only: bool, limit: int, offset: int):
        scope = self._scope(household_id, user_id)
        unread = self.db.scalar(select(func.count(Notification.id)).where(
            *scope, Notification.is_read.is_(False),
        )) or 0
        filtered = scope + ((Notification.is_read.is_(False),) if unread_only else ())
        total = self.db.scalar(select(func.count(Notification.id)).where(*filtered)) or 0
        rows = list(self.db.scalars(select(Notification).where(*filtered).order_by(
            Notification.created_at.desc(), Notification.id.desc(),
        ).limit(limit).offset(offset)))
        return rows, total, unread
