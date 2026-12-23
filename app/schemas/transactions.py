"""Public transaction contracts and pagination."""

from datetime import date as DateValue
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.money import MoneyOut, PositiveMoney

OperationType = Literal["INCOME", "EXPENSE", "TRANSFER"]
PositiveId = Annotated[int, Field(gt=0, strict=True)]
Comment = Annotated[str, StringConstraints(max_length=1000)]


class TransactionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: OperationType
    account_id: PositiveId
    amount: PositiveMoney
    date: DateValue
    destination_account_id: PositiveId | None = None
    category_id: PositiveId | None = None
    counterparty_id: PositiveId | None = None
    comment: Comment | None = None


class TransactionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: OperationType | None = None
    account_id: PositiveId | None = None
    amount: PositiveMoney | None = None
    date: DateValue | None = None
    destination_account_id: PositiveId | None = None
    category_id: PositiveId | None = None
    counterparty_id: PositiveId | None = None
    comment: Comment | None = None

    @model_validator(mode="after")
    def check_patch(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        for field in ("account_id", "amount", "date", "type"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    household_id: int
    user_id: int
    type: OperationType
    account_id: int
    amount: MoneyOut
    date: DateValue
    destination_account_id: int | None = None
    category_id: int | None = None
    counterparty_id: int | None = None
    comment: str | None = None
    recurring_payment_id: int | None = None
    planned_date: DateValue | None = None


class TransactionPage(BaseModel):
    items: list[TransactionResponse]
    total: int
    limit: int
    offset: int
