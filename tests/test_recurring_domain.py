from datetime import date
from unittest import TestCase

from app.domain.recurring import next_occurrence


class RecurringDomainTests(TestCase):
    def test_daily_and_weekly(self):
        self.assertEqual(next_occurrence(date(2026, 12, 31), "DAILY"), date(2027, 1, 1))
        self.assertEqual(next_occurrence(date(2026, 12, 28), "WEEKLY"), date(2027, 1, 4))

    def test_month_end_and_yearly(self):
        self.assertEqual(next_occurrence(date(2024, 1, 31), "MONTHLY"), date(2024, 2, 29))
        self.assertEqual(next_occurrence(date(2026, 1, 31), "MONTHLY"), date(2026, 2, 28))
        self.assertEqual(next_occurrence(date(2026, 2, 28), "MONTHLY"), date(2026, 3, 28))
        self.assertEqual(next_occurrence(date(2026, 12, 31), "MONTHLY"), date(2027, 1, 31))
        self.assertEqual(next_occurrence(date(2024, 2, 29), "YEARLY"), date(2025, 2, 28))

    def test_invalid_frequency_and_date_boundary(self):
        with self.assertRaises(ValueError):
            next_occurrence(date(2026, 1, 1), "HOURLY")
        with self.assertRaises(OverflowError):
            next_occurrence(date.max, "DAILY")
