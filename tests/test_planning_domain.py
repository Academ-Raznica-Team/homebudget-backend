from datetime import date
from decimal import Decimal as D
from unittest import TestCase

from app.domain.planning import BudgetUsage, GoalProgress, parse_month, validate_limits


class PlanningDomainTests(TestCase):
    def test_calendar_month_and_limits(self):
        self.assertEqual(parse_month("2026-02"), date(2026, 2, 1))
        for month in ("2026-2", "2026-13", "0000-01", "2026-02-01"):
            with self.assertRaises(ValueError):
                parse_month(month)
        validate_limits(D("100.00"), [(1, D("40")), (2, D("60"))])
        validate_limits(D("0"), [])
        for limits in ([(1, D("101"))], [(1, D("10")), (1, D("10"))], [(1, D("-1"))]):
            with self.assertRaises(ValueError):
                validate_limits(D("100"), limits)

    def test_budget_usage(self):
        self.assertEqual(BudgetUsage(D("100"), D("120.25")).remaining, D("-20.25"))
        self.assertTrue(BudgetUsage(D("100"), D("120.25")).exceeded)
        self.assertFalse(BudgetUsage(D("100"), D("100")).exceeded)

    def test_goal_progress(self):
        goal = GoalProgress(D("300"), D("100"))
        self.assertEqual(goal.percent, D("33.33"))
        self.assertEqual(goal.remaining, D("200"))
        self.assertFalse(goal.reached)
        goal = GoalProgress(D("100"), D("120"))
        self.assertTrue(goal.reached)
        self.assertEqual(goal.remaining, D("0"))
        self.assertEqual(goal.percent, D("120.00"))
