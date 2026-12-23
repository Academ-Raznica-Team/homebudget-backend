"""Analytics and notification contracts."""
from datetime import date as DateValue, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.money import MoneyOut


class DailyBalanceResponse(BaseModel):
    date: DateValue
    income: MoneyOut
    expense: MoneyOut
    balance: MoneyOut


class CategoryTotalResponse(BaseModel):
    category_id: int
    name: str
    type: Literal["INCOME", "EXPENSE"]
    amount: MoneyOut


class AnalyticsResponse(BaseModel):
    date_from: DateValue
    date_to: DateValue
    income: MoneyOut
    expense: MoneyOut
    net: MoneyOut
    balance_start: MoneyOut
    balance_end: MoneyOut
    daily: list[DailyBalanceResponse]
    categories: list[CategoryTotalResponse]


class NotificationResponse(BaseModel):
    id: int
    household_id: int
    user_id: int
    type: str
    message: str
    is_read: bool
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
    limit: int
    offset: int


class NotificationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_read: bool


class NotificationRefresh(BaseModel):
    created: int
