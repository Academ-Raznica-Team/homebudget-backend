"""Pure unit tests for the polymorphic operation policies."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from unittest import TestCase

from app.domain.operations import Operation, OperationValidationError, balance_changes, policy_for


class OperationPolicyTests(TestCase):
    def operation(self, type, **changes):
        values = {
            "type": type, "account_id": 1, "amount": Decimal("12.34"),
            "date": date.today(), "category_id": 9,
        }
        values.update(changes)
        return Operation(**values)

    def test_income_expense_and_transfer_polymorphism(self):
        income = self.operation("INCOME")
        expense = self.operation("EXPENSE")
        transfer = self.operation("TRANSFER", category_id=None, destination_account_id=2)
        for operation, expected in (
            (income, {1:Decimal("12.34")}),
            (expense, {1:Decimal("-12.34")}),
            (transfer, {1:Decimal("-12.34"),2:Decimal("12.34")}),
        ):
            policy=policy_for(operation.type)
            policy.validate(operation)
            self.assertEqual(policy.calculate_deltas(operation),expected)
        self.assertEqual(sum(policy_for("TRANSFER").calculate_deltas(transfer).values()),0)

    def test_invalid_operation_shapes_amounts_and_dates(self):
        samples = [
            self.operation("EXPENSE",category_id=None),
            self.operation("TRANSFER",category_id=None,destination_account_id=1),
            self.operation("TRANSFER",destination_account_id=2),
            self.operation("INCOME",destination_account_id=2),
            self.operation("EXPENSE",amount=Decimal("0.00")),
            self.operation("EXPENSE",amount=Decimal("NaN")),
            self.operation("EXPENSE",amount=Decimal("1.001")),
            self.operation("EXPENSE",date=date.today()+timedelta(days=1)),
        ]
        for operation in samples:
            with self.subTest(operation=operation):
                with self.assertRaises(OperationValidationError):
                    policy_for(operation.type).validate(operation)

    def test_edit_and_delete_reverse_old_deltas(self):
        old=self.operation("TRANSFER",category_id=None,destination_account_id=2)
        new=replace(old,destination_account_id=3,amount=Decimal("20.00"))
        self.assertEqual(balance_changes(old,new),{
            1:Decimal("-7.66"),2:Decimal("-12.34"),3:Decimal("20.00"),
        })
        self.assertEqual(balance_changes(old,None),{1:Decimal("12.34"),2:Decimal("-12.34")})
