"""Regular-payment API contracts."""
from datetime import date as DateValue
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.ledger import Name160
from app.schemas.money import MoneyOut, PositiveMoney

PaymentType = Literal["INCOME", "EXPENSE"]
Frequency = Literal["DAILY", "WEEKLY", "MONTHLY", "YEARLY"]
PositiveId = Annotated[int, Field(gt=0, strict=True)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecurringCreate(InputModel):
    name: Name160
    type: PaymentType
    account_id: PositiveId
    category_id: PositiveId
    amount: PositiveMoney
    frequency: Frequency
    next_date: DateValue
    is_active: bool = True


class RecurringPatch(InputModel):
    name: Name160 | None = None
    type: PaymentType | None = None
    account_id: PositiveId | None = None
    category_id: PositiveId | None = None
    amount: PositiveMoney | None = None
    frequency: Frequency | None = None
    next_date: DateValue | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def check_patch(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class RecurringConfirm(InputModel):
    planned_date: DateValue


class RecurringResponse(BaseModel):
    id: int
    household_id: int
    name: str
    type: PaymentType
    account_id: int
    category_id: int
    amount: MoneyOut
    frequency: Frequency
    next_date: DateValue
    is_active: bool
    is_due: bool
