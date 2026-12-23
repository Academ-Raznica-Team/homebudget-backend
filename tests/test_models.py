"""Metadata checks; no PostgreSQL connection or test data required."""

import unittest

from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from app.database.base import Base
import app.models  # Register all models.


class ModelTests(unittest.TestCase):
    def test_exactly_thirteen_domain_tables(self):
        self.assertEqual(
            set(Base.metadata.tables),
            {
                "users", "households", "household_members", "invitations",
                "accounts", "categories", "transactions", "budgets",
                "budget_limits", "financial_goals", "recurring_payments",
                "counterparties", "notifications",
            },
        )

    def test_relationships_are_configurable(self):
        configure_mappers()

    def test_postgresql_schema_compiles(self):
        dialect = postgresql.dialect()
        for table in Base.metadata.sorted_tables:
            with self.subTest(table=table.name):
                for foreign_key in table.foreign_keys:
                    self.assertIsNotNone(foreign_key.column)
                self.assertIn("CREATE TABLE", str(CreateTable(table).compile(dialect=dialect)))
                for index in table.indexes:
                    self.assertIn("CREATE", str(CreateIndex(index).compile(dialect=dialect)))

    def test_money_columns_are_decimal(self):
        fields = {
            "accounts": ["initial_balance"],
            "transactions": ["amount"],
            "budgets": ["total_amount"],
            "budget_limits": ["amount"],
            "financial_goals": ["target_amount"],
            "recurring_payments": ["amount"],
        }
        for table_name, names in fields.items():
            for name in names:
                with self.subTest(table=table_name, column=name):
                    column = Base.metadata.tables[table_name].c[name]
                    self.assertEqual((column.type.precision, column.type.scale), (14, 2))
                    self.assertTrue(column.type.asdecimal)
