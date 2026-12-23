"""Household-scoped payment templates and occurrence history."""
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import RecurringPayment, Transaction


class RecurringRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, household_id: int, payment_id: int) -> RecurringPayment | None:
        return self.db.scalar(
            select(RecurringPayment).where(
                RecurringPayment.household_id == household_id, RecurringPayment.id == payment_id,
            ).execution_options(populate_existing=True)
        )

    def list(
        self, household_id: int, *, include_inactive: bool = False, due_only: bool = False,
    ) -> list[RecurringPayment]:
        query = select(RecurringPayment).where(RecurringPayment.household_id == household_id)
        if not include_inactive or due_only:
            query = query.where(RecurringPayment.is_active.is_(True))
        if due_only:
            query = query.where(RecurringPayment.next_date <= date.today())
        return list(self.db.scalars(
            query.order_by(RecurringPayment.next_date, RecurringPayment.id)
            .execution_options(populate_existing=True)
        ))

    def latest_confirmed(self, household_id: int, payment_id: int) -> date | None:
        return self.db.scalar(
            select(func.max(Transaction.planned_date)).where(
                Transaction.household_id == household_id, Transaction.recurring_payment_id == payment_id,
            )
        )

    def occurrence_exists(self, household_id: int, payment_id: int, planned_date: date) -> bool:
        return self.db.scalar(
            select(Transaction.id).where(
                Transaction.household_id == household_id,
                Transaction.recurring_payment_id == payment_id,
                Transaction.planned_date == planned_date,
            ).limit(1)
        ) is not None
