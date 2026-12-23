from datetime import date
from decimal import Decimal as D
from unittest import TestCase
import csv
import io

from app.domain.alerts import alert_type, budget_key, payment_key
from app.domain.reporting import daily_series, render_csv, resolve_period


class ReportingDomainTests(TestCase):
    def test_default_and_invalid_periods(self):
        today = date(2026,12,23)
        self.assertEqual(resolve_period(None,None,today),(date(2026,12,1),today))
        self.assertEqual(resolve_period(None,date(2024,2,29)),(date(2024,2,1),date(2024,2,29)))
        with self.assertRaises(ValueError):
            resolve_period(today,date(2026,12,1))
        with self.assertRaises(ValueError):
            resolve_period(date(2024,1,1),today)

    def test_daily_balances_and_transfers(self):
        rows = daily_series(date(2026,12,1),date(2026,12,3),D("100.00"),{
            date(2026,12,1):{"INCOME":D("30.10"),"TRANSFER":D("999")},
            date(2026,12,3):{"EXPENSE":D("5.20")},
        })
        self.assertEqual([row.balance for row in rows],[D("130.10"),D("130.10"),D("124.90")])
        self.assertEqual(rows[1].income,D("0.00"))

    def test_csv_cyrillic_quotes_formula_safety(self):
        result = render_csv(["Имя","Комментарий"],[["Продукты", '=1+2'],['Кавычки "да";', "строка\nвторая"]])
        self.assertTrue(result.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(result.decode("utf-8-sig")),delimiter=";"))
        self.assertEqual(rows,[["Имя","Комментарий"],["Продукты","'=1+2"],['Кавычки "да";',"строка\nвторая"]])

    def test_alert_keys_stable_and_distinct(self):
        month = date(2026,12,1)
        self.assertEqual(alert_type(budget_key(month)), "BUDGET_EXCEEDED")
        self.assertEqual(alert_type(budget_key(month,1)), "LIMIT_EXCEEDED")
        self.assertNotEqual(budget_key(month,1),budget_key(month,2))
        self.assertNotEqual(payment_key(1,month),payment_key(1,date(2026,12,2)))
        self.assertLessEqual(len(budget_key(month,2147483647)),50)
