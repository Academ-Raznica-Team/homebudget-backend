"""API contracts for monthly budgets and saving goals."""
from datetime import date as DateValue
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.ledger import Name160
from app.schemas.money import MoneyOut, NonnegativeMoney, PositiveMoney

PositiveId = Annotated[int, Field(gt=0, strict=True)]
GoalStatus = Literal["ACTIVE", "COMPLETED", "ARCHIVED"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BudgetLimitInput(InputModel):
    category_id: PositiveId
    amount: NonnegativeMoney


class BudgetPut(InputModel):
    total_amount: NonnegativeMoney
    limits: list[BudgetLimitInput] = Field(max_length=1000)


class BudgetLimitResponse(BaseModel):
    id: int
    category_id: int
    amount: MoneyOut
    spent: MoneyOut
    remaining: MoneyOut
    exceeded: bool


class BudgetResponse(BaseModel):
    id: int
    household_id: int
    month: str
    total_amount: MoneyOut
    spent: MoneyOut
    remaining: MoneyOut
    exceeded: bool
    limits: list[BudgetLimitResponse]


class GoalCreate(InputModel):
    name: Name160
    account_id: PositiveId
    target_amount: PositiveMoney
    target_date: DateValue | None = None


class GoalPatch(InputModel):
    name: Name160 | None = None
    account_id: PositiveId | None = None
    target_amount: PositiveMoney | None = None
    target_date: DateValue | None = None
    status: GoalStatus | None = None

    @model_validator(mode="after")
    def check_patch(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        for field in self.model_fields_set - {"target_date"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class GoalResponse(BaseModel):
    id: int
    household_id: int
    name: str
    account_id: int
    target_amount: MoneyOut
    target_date: DateValue | None
    status: GoalStatus
    current_amount: MoneyOut
    remaining: MoneyOut
    progress_percent: MoneyOut
    reached: bool
