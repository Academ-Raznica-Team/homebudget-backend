"""FR-13–FR-15: notifications, analytics and CSV export."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.domain.alerts import alert_type, budget_key, payment_key
from app.domain.reporting import ZERO, daily_series, render_csv, resolve_period
from app.models import Category, Notification
from app.repositories.ledger import LedgerRepository
from app.repositories.planning import PlanningRepository
from app.repositories.recurring import RecurringRepository
from app.repositories.reporting import NotificationRepository, ReportingRepository
from app.schemas.reporting import (
    AnalyticsResponse, CategoryTotalResponse, DailyBalanceResponse,
    NotificationPage, NotificationRefresh, NotificationResponse,
)
from app.services.household_access import require_household_access


def valid_period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    try:
        return resolve_period(date_from, date_to)
    except ValueError as exc:
        raise ApiError(400, "INVALID_DATE_RANGE", str(exc)) from exc


class AnalyticsService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ReportingRepository(db)

    def get(self, household_id: int, user_id: int, date_from: date | None, date_to: date | None) -> AnalyticsResponse:
        # A consistent household view across the aggregate queries.
        require_household_access(self.db, household_id, user_id, for_update=True)
        start, end = valid_period(date_from, date_to)
        opening = self.repo.opening_balance(household_id, start)
        days = daily_series(start, end, opening, self.repo.daily_totals(household_id, start, end))
        income = sum((day.income for day in days), ZERO)
        expense = sum((day.expense for day in days), ZERO)
        categories = [
            CategoryTotalResponse(category_id=category, name=name, type=kind, amount=amount)
            for category, name, kind, amount in self.repo.category_totals(household_id,start,end)
        ]
        return AnalyticsResponse(
            date_from=start, date_to=end, income=income, expense=expense, net=income-expense,
            balance_start=opening, balance_end=days[-1].balance, categories=categories,
            daily=[DailyBalanceResponse(date=row.day,income=row.income,expense=row.expense,balance=row.balance) for row in days],
        )


class ReportService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ReportingRepository(db)

    def export(self, household_id: int, user_id: int, date_from: date | None, date_to: date | None) -> tuple[str, bytes]:
        require_household_access(self.db, household_id, user_id)
        start, end = valid_period(date_from,date_to)
        rows = []
        labels = {"INCOME":"Доход","EXPENSE":"Расход","TRANSFER":"Перевод"}
        for row, source, destination, category, counterparty in self.repo.export_rows(household_id,start,end):
            rows.append([
                row.id, row.date.isoformat(), labels[row.type], format(row.amount, ".2f"),
                source, destination, category, counterparty, row.user_id, row.comment,
                row.recurring_payment_id, row.planned_date,
            ])
        header = [
            "ID","Дата","Тип","Сумма (RUB)","Счёт","Счёт назначения","Категория",
            "Контрагент","ID автора","Комментарий","ID регулярного платежа","Плановая дата",
        ]
        return f"homebudget-{start.isoformat()}-{end.isoformat()}.csv", render_csv(header, rows)


class NotificationService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = NotificationRepository(db)
        self.planning = PlanningRepository(db)
        self.recurring = RecurringRepository(db)
        self.ledger = LedgerRepository(db)

    @staticmethod
    def _response(row: Notification) -> NotificationResponse:
        return NotificationResponse(
            id=row.id, household_id=row.household_id,user_id=row.user_id,
            type=alert_type(row.type),message=row.message,is_read=row.is_read,created_at=row.created_at,
        )

    def refresh(self, household_id: int, user_id: int) -> NotificationRefresh:
        # Refresh is a POST so GET remains safe. Shared lock serializes deduplication
        # and reads current expense/payment state consistently.
        require_household_access(self.db, household_id, user_id, for_update=True)
        today = date.today()
        month = today.replace(day=1)
        events: dict[str, str] = {}
        budget = self.planning.budget(household_id,month)
        if budget is not None:
            expenses = self.planning.expense_totals(household_id,[month]).get(month,{})
            if sum(expenses.values(),ZERO) > budget.total_amount:
                events[budget_key(month)] = f"Превышен общий бюджет за {month:%m.%Y}."
            for limit in budget.limits:
                if expenses.get(limit.category_id,ZERO) > limit.amount:
                    category = self.ledger.get(Category,household_id,limit.category_id)
                    name = category.name if category is not None else str(limit.category_id)
                    events[budget_key(month,limit.category_id)] = f"Превышен лимит категории «{name}» за {month:%m.%Y}."
        threshold = today + timedelta(days=7)
        for payment in self.recurring.list(household_id):
            if payment.next_date <= threshold:
                events[payment_key(payment.id,payment.next_date)] = (
                    f"Регулярный платёж «{payment.name}»: плановая дата {payment.next_date:%d.%m.%Y}."
                )
        known = self.repo.keys(household_id,user_id,list(events))
        fresh = [
            Notification(household_id=household_id,user_id=user_id,type=key,message=message,is_read=False)
            for key,message in events.items() if key not in known
        ]
        self.db.add_all(fresh)
        self.db.commit()
        return NotificationRefresh(created=len(fresh))

    def list(self, household_id: int, user_id: int, unread_only: bool, limit: int, offset: int) -> NotificationPage:
        require_household_access(self.db,household_id,user_id)
        rows,total,unread = self.repo.page(household_id,user_id,unread_only,limit,offset)
        return NotificationPage(items=[self._response(row) for row in rows],total=total,unread_count=unread,limit=limit,offset=offset)

    def update(self, household_id: int, user_id: int, notification_id: int, is_read: bool) -> NotificationResponse:
        require_household_access(self.db,household_id,user_id,for_update=True)
        row = self.repo.get(household_id,user_id,notification_id)
        if row is None:
            raise ApiError(404,"NOTIFICATION_NOT_FOUND","Уведомление не найдено")
        row.is_read = is_read
        self.db.commit()
        self.db.refresh(row)
        return self._response(row)
