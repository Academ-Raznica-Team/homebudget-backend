"""Recurring-payment setup and confirmation routes."""
from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.recurring import RecurringConfirm, RecurringCreate, RecurringPatch, RecurringResponse
from app.schemas.transactions import TransactionResponse
from app.services.recurring import RecurringPaymentService

router = APIRouter(
    prefix="/households/{household_id}/recurring-payments", tags=["Регулярные платежи"],
)


@router.get("", response_model=list[RecurringResponse])
def list_payments(
    household_id: int, user: CurrentUser, db: DbSession,
    include_inactive: bool = False, due_only: bool = False,
):
    return RecurringPaymentService(db).list(
        household_id, user.id, include_inactive=include_inactive, due_only=due_only,
    )


@router.post("", response_model=RecurringResponse, status_code=status.HTTP_201_CREATED)
def create_payment(household_id: int, data: RecurringCreate, user: WriteUser, db: DbSession):
    return RecurringPaymentService(db).create(household_id, user.id, data)


@router.get("/{payment_id}", response_model=RecurringResponse)
def get_payment(household_id: int, payment_id: int, user: CurrentUser, db: DbSession):
    return RecurringPaymentService(db).get(household_id, payment_id, user.id)


@router.patch("/{payment_id}", response_model=RecurringResponse)
def update_payment(
    household_id: int, payment_id: int, data: RecurringPatch, user: WriteUser, db: DbSession,
):
    return RecurringPaymentService(db).update(household_id, payment_id, user.id, data)


@router.delete("/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(household_id: int, payment_id: int, user: WriteUser, db: DbSession) -> Response:
    RecurringPaymentService(db).delete(household_id, payment_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{payment_id}/confirm", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def confirm_payment(
    household_id: int, payment_id: int, data: RecurringConfirm, user: WriteUser, db: DbSession,
):
    return RecurringPaymentService(db).confirm(household_id, payment_id, user.id, data)
