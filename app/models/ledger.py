"""Accounts, transaction categories, counterparties and financial operations."""

from __future__ import annotations

from datetime import date as DateValue
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, ForeignKey, ForeignKeyConstraint, Index,
    Integer, Numeric, String, Text, UniqueConstraint, false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("household_id", "id", name="uq_accounts_household_id"),
        UniqueConstraint("household_id", "name", name="uq_accounts_household_name"),
        CheckConstraint(
            "type IN ('CASH', 'BANK', 'CARD', 'SAVINGS')", name="ck_accounts_type"
        ),
        CheckConstraint(
            "initial_balance >= 0 AND initial_balance <> 'NaN'::numeric",
            name="ck_accounts_initial_balance",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    initial_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default="0.00", nullable=False
    )
    is_archived: Mapped[bool] = mapped_column(Boolean, server_default=false(), nullable=False)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("household_id", "id", name="uq_categories_household_id"),
        UniqueConstraint("household_id", "id", "type", name="uq_categories_household_id_type"),
        UniqueConstraint("household_id", "type", "name", name="uq_categories_household_type_name"),
        CheckConstraint("type IN ('INCOME', 'EXPENSE')", name="ck_categories_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, server_default=false(), nullable=False)


class Counterparty(Base):
    __tablename__ = "counterparties"
    __table_args__ = (
        UniqueConstraint("household_id", "id", name="uq_counterparties_household_id"),
        UniqueConstraint("household_id", "name", name="uq_counterparties_household_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["household_id", "user_id"],
            ["household_members.household_id", "household_members.user_id"],
            name="fk_transactions_author_membership",
        ),
        ForeignKeyConstraint(
            ["household_id", "account_id"],
            ["accounts.household_id", "accounts.id"],
            name="fk_transactions_account_same_household",
        ),
        ForeignKeyConstraint(
            ["household_id", "destination_account_id"],
            ["accounts.household_id", "accounts.id"],
            name="fk_transactions_destination_same_household",
        ),
        ForeignKeyConstraint(
            ["household_id", "category_id", "type"],
            ["categories.household_id", "categories.id", "categories.type"],
            name="fk_transactions_category_same_household_and_type",
        ),
        ForeignKeyConstraint(
            ["household_id", "counterparty_id"],
            ["counterparties.household_id", "counterparties.id"],
            name="fk_transactions_counterparty_same_household",
        ),
        ForeignKeyConstraint(
            ["household_id", "recurring_payment_id"],
            ["recurring_payments.household_id", "recurring_payments.id"],
            name="fk_transactions_recurring_payment_same_household",
        ),
        UniqueConstraint(
            "recurring_payment_id", "planned_date", name="uq_transactions_recurring_occurrence"
        ),
        CheckConstraint("type IN ('INCOME', 'EXPENSE', 'TRANSFER')", name="ck_transactions_type"),
        CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name="ck_transactions_amount"
        ),
        CheckConstraint(
            "(type IN ('INCOME', 'EXPENSE') AND category_id IS NOT NULL "
            "AND destination_account_id IS NULL) OR "
            "(type = 'TRANSFER' AND destination_account_id IS NOT NULL "
            "AND destination_account_id <> account_id "
            "AND category_id IS NULL AND counterparty_id IS NULL)",
            name="ck_transactions_fields_by_type",
        ),
        CheckConstraint(
            "(recurring_payment_id IS NULL AND planned_date IS NULL) OR "
            "(recurring_payment_id IS NOT NULL AND planned_date IS NOT NULL "
            "AND type IN ('INCOME', 'EXPENSE'))",
            name="ck_transactions_recurring_fields",
        ),
        Index("ix_transactions_household_date", "household_id", "date"),
        Index("ix_transactions_account_id", "account_id"),
        Index("ix_transactions_destination_account_id", "destination_account_id"),
        Index("ix_transactions_category_id", "category_id"),
        Index("ix_transactions_counterparty_id", "counterparty_id"),
        Index("ix_transactions_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    destination_account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counterparty_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    date: Mapped[DateValue] = mapped_column(Date, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    # A unique schedule occurrence prevents confirming the same planned date twice.
    recurring_payment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    planned_date: Mapped[DateValue | None] = mapped_column(Date, nullable=True)
