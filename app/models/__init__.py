"""Register every ORM model on the shared SQLAlchemy metadata."""

from app.models.identity import Household, HouseholdMember, Invitation, User
from app.models.ledger import Account, Category, Counterparty, Transaction
from app.models.planning import Budget, BudgetLimit, FinancialGoal, RecurringPayment
from app.models.notifications import Notification

__all__ = [
    "User",
    "Household",
    "HouseholdMember",
    "Invitation",
    "Account",
    "Category",
    "Transaction",
    "Budget",
    "BudgetLimit",
    "FinancialGoal",
    "RecurringPayment",
    "Counterparty",
    "Notification",
]
