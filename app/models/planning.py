"""Monthly budgets, category limits, saving goals and recurring payments."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, ForeignKey, ForeignKeyConstraint, Integer,
    Numeric, String, UniqueConstraint, true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("household_id", "id", name="uq_budgets_household_id"),
        UniqueConstraint("household_id", "month", name="uq_budgets_household_month"),
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="ck_budgets_month_first_day"),
        CheckConstraint(
            "total_amount >= 0 AND total_amount <> 'NaN'::numeric", name="ck_budgets_total_amount"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    month: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    limits: Mapped[list[BudgetLimit]] = relationship(
        back_populates="budget", passive_deletes="all"
    )


class BudgetLimit(Base):
    __tablename__ = "budget_limits"
    __table_args__ = (
        ForeignKeyConstraint(
            ["household_id", "budget_id"],
            ["budgets.household_id", "budgets.id"],
            name="fk_limits_budget_same_household", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["household_id", "category_id"],
            ["categories.household_id", "categories.id"],
            name="fk_limits_category_same_household",
        ),
        UniqueConstraint("budget_id", "category_id", name="uq_limits_budget_category"),
        CheckConstraint(
            "amount >= 0 AND amount <> 'NaN'::numeric", name="ck_limits_amount"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Technical tenant key shared by both composite foreign keys.
    household_id: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_id: Mapped[int] = mapped_column(Integer, nullable=False)
    category_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    budget: Mapped[Budget] = relationship(back_populates="limits")


class FinancialGoal(Base):
    __tablename__ = "financial_goals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["household_id", "account_id"],
            ["accounts.household_id", "accounts.id"],
            name="fk_goals_account_same_household",
        ),
        UniqueConstraint("account_id", name="uq_goals_account"),
        CheckConstraint(
            "target_amount > 0 AND target_amount <> 'NaN'::numeric",
            name="ck_goals_target_amount",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'COMPLETED', 'ARCHIVED')", name="ck_goals_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), index=True, nullable=False
    )
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), server_default="ACTIVE", nullable=False)


class RecurringPayment(Base):
    __tablename__ = "recurring_payments"
    __table_args__ = (
        UniqueConstraint("household_id", "id", name="uq_recurring_household_id"),
        ForeignKeyConstraint(
            ["household_id", "account_id"],
            ["accounts.household_id", "accounts.id"],
            name="fk_recurring_account_same_household",
        ),
        ForeignKeyConstraint(
            ["household_id", "category_id", "type"],
            ["categories.household_id", "categories.id", "categories.type"],
            name="fk_recurring_category_same_household_and_type",
        ),
        CheckConstraint("type IN ('INCOME', 'EXPENSE')", name="ck_recurring_type"),
        CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name="ck_recurring_amount"
        ),
        CheckConstraint(
            "frequency IN ('DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY')",
            name="ck_recurring_frequency",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    category_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    frequency: Mapped[str] = mapped_column(String(16), nullable=False)
    next_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true(), nullable=False)
