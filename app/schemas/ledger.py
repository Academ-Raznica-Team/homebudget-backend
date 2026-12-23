"""Request and response models for accounts, categories and counterparties."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.schemas.money import MoneyOut, NonnegativeMoney

AccountType = Literal["CASH", "BANK", "CARD", "SAVINGS"]
CategoryType = Literal["INCOME", "EXPENSE"]
Name120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Name160 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PatchInput(InputModel):
    @model_validator(mode="after")
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        for field in self.model_fields_set:
            if field != "description" and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class AccountCreate(InputModel):
    name: Name120
    type: AccountType
    initial_balance: NonnegativeMoney = Decimal("0.00")


class AccountPatch(PatchInput):
    name: Name120 | None = None
    type: AccountType | None = None
    initial_balance: NonnegativeMoney | None = None
    is_archived: bool | None = None


class AccountResponse(BaseModel):
    id: int
    household_id: int
    name: str
    type: AccountType
    initial_balance: MoneyOut
    balance: MoneyOut
    is_archived: bool


class CategoryCreate(InputModel):
    name: Name120
    type: CategoryType


class CategoryPatch(PatchInput):
    name: Name120 | None = None
    type: CategoryType | None = None
    is_archived: bool | None = None


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    household_id: int
    name: str
    type: CategoryType
    is_archived: bool


class CounterpartyCreate(InputModel):
    name: Name160
    description: Description | None = None


class CounterpartyPatch(PatchInput):
    name: Name160 | None = None
    description: Description | None = None


class CounterpartyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    household_id: int
    name: str
    description: str | None
