"""FR-11: manually confirmed recurring income and expenses."""
from datetime import date

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.domain.operations import Operation
from app.domain.recurring import next_occurrence
from app.models import Account, Category, RecurringPayment
from app.repositories.ledger import LedgerRepository
from app.repositories.recurring import RecurringRepository
from app.schemas.recurring import RecurringConfirm, RecurringCreate, RecurringPatch, RecurringResponse
from app.schemas.transactions import TransactionResponse
from app.services.household_access import require_household_access
from app.services.transactions import TransactionService


class RecurringPaymentService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = RecurringRepository(db)
        self.ledger = LedgerRepository(db)

    def authorize(self, household_id: int, user_id: int, *, write: bool = False):
        # The same lock order is used by transaction, account and planning mutations.
        require_household_access(
            self.db, household_id, user_id, owner_only=write, for_update=write,
        )

    def _get(self, household_id: int, payment_id: int) -> RecurringPayment:
        entity = self.repo.get(household_id, payment_id)
        if entity is None:
            raise ApiError(404, "RECURRING_PAYMENT_NOT_FOUND", "Регулярный платёж не найден")
        return entity

    @staticmethod
    def _response(row: RecurringPayment) -> RecurringResponse:
        return RecurringResponse(
            id=row.id, household_id=row.household_id, name=row.name, type=row.type,
            account_id=row.account_id, category_id=row.category_id, amount=row.amount,
            frequency=row.frequency, next_date=row.next_date, is_active=row.is_active,
            is_due=row.is_active and row.next_date <= date.today(),
        )

    def _validate_links(
        self, household_id: int, *, account_id: int, category_id: int, type: str,
        is_active: bool, previous: RecurringPayment | None = None,
    ):
        account = self.ledger.get(Account, household_id, account_id)
        if account is None:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден")
        if account.is_archived and (is_active or previous is None or account.id != previous.account_id):
            raise ApiError(409, "ACCOUNT_ARCHIVED", "Архивный счёт недоступен для платежа")
        category = self.ledger.get(Category, household_id, category_id)
        if category is None:
            raise ApiError(404, "CATEGORY_NOT_FOUND", "Категория не найдена")
        if category.type != type:
            raise ApiError(400, "CATEGORY_TYPE_MISMATCH", "Тип категории не соответствует платежу")
        if category.is_archived and (is_active or previous is None or category.id != previous.category_id):
            raise ApiError(409, "CATEGORY_ARCHIVED", "Архивная категория недоступна для платежа")

    @staticmethod
    def _advance(planned_date: date, frequency: str) -> date:
        try:
            return next_occurrence(planned_date, frequency)
        except (OverflowError, ValueError) as exc:
            raise ApiError(400, "INVALID_SCHEDULE", "Нельзя вычислить следующую дату платежа") from exc

    def _commit(self):
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            if getattr(exc.orig, "sqlstate", None) in {"23503", "23505", "23514"}:
                raise ApiError(409, "RECURRING_CONFLICT", "Связанные данные были изменены") from exc
            raise

    def list(
        self, household_id: int, user_id: int, *, include_inactive: bool, due_only: bool,
    ) -> list[RecurringResponse]:
        self.authorize(household_id, user_id)
        return [self._response(row) for row in self.repo.list(
            household_id, include_inactive=include_inactive, due_only=due_only,
        )]

    def get(self, household_id: int, payment_id: int, user_id: int) -> RecurringResponse:
        self.authorize(household_id, user_id)
        return self._response(self._get(household_id, payment_id))

    def create(self, household_id: int, user_id: int, data: RecurringCreate) -> RecurringResponse:
        self.authorize(household_id, user_id, write=True)
        self._validate_links(
            household_id, account_id=data.account_id, category_id=data.category_id,
            type=data.type, is_active=data.is_active,
        )
        self._advance(data.next_date, data.frequency)
        entity = RecurringPayment(household_id=household_id, **data.model_dump())
        self.db.add(entity)
        self._commit()
        self.db.refresh(entity)
        return self._response(entity)

    def update(
        self, household_id: int, payment_id: int, user_id: int, data: RecurringPatch,
    ) -> RecurringResponse:
        self.authorize(household_id, user_id, write=True)
        entity = self._get(household_id, payment_id)
        changes = data.model_dump(exclude_unset=True)
        self._validate_links(
            household_id, account_id=changes.get("account_id", entity.account_id),
            category_id=changes.get("category_id", entity.category_id),
            type=changes.get("type", entity.type), is_active=changes.get("is_active", entity.is_active),
            previous=entity,
        )
        new_date = changes.get("next_date", entity.next_date)
        self._advance(new_date, changes.get("frequency", entity.frequency))
        latest = self.repo.latest_confirmed(household_id, entity.id)
        if latest is not None and new_date <= latest:
            raise ApiError(409, "SCHEDULE_ALREADY_PASSED", "Следующая дата должна быть позже последнего подтверждённого платежа")
        for key, value in changes.items():
            setattr(entity, key, value)
        self._commit()
        self.db.refresh(entity)
        return self._response(entity)

    def delete(self, household_id: int, payment_id: int, user_id: int) -> None:
        self.authorize(household_id, user_id, write=True)
        entity = self._get(household_id, payment_id)
        if self.repo.latest_confirmed(household_id, payment_id) is not None:
            raise ApiError(409, "RECURRING_HAS_HISTORY", "Платёж с историей нельзя удалить; отключите его")
        self.db.delete(entity)
        self._commit()

    def confirm(
        self, household_id: int, payment_id: int, user_id: int, data: RecurringConfirm,
    ) -> TransactionResponse:
        self.authorize(household_id, user_id, write=True)
        entity = self._get(household_id, payment_id)
        planned = data.planned_date
        if self.repo.occurrence_exists(household_id, payment_id, planned):
            raise ApiError(409, "PAYMENT_ALREADY_CONFIRMED", "Этот платёж уже подтверждён")
        if not entity.is_active:
            raise ApiError(409, "PAYMENT_INACTIVE", "Регулярный платёж отключён")
        if planned != entity.next_date:
            raise ApiError(409, "SCHEDULE_DATE_MISMATCH", "Дата не соответствует следующему платежу")
        today = date.today()
        if planned > today:
            raise ApiError(400, "PAYMENT_NOT_DUE", "Срок платежа ещё не наступил")
        following = self._advance(planned, entity.frequency)

        # No automatic withdrawals. The existing transaction service validates
        # funds and tenant references, then stages one operation without committing.
        transactions = TransactionService(self.db)
        operation = Operation(
            type=entity.type, account_id=entity.account_id, category_id=entity.category_id,
            amount=entity.amount, date=today, comment=entity.name,
        )
        transaction = transactions.stage_create(
            household_id, user_id, operation, recurring_payment_id=entity.id, planned_date=planned,
        )
        entity.next_date = following
        # The new transaction and the schedule update either both persist or both roll back.
        transactions.commit()
        self.db.refresh(transaction)
        return TransactionResponse.model_validate(transaction)
