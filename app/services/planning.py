"""FR-09 and FR-10: budget and savings-goal business services."""
from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.domain.planning import BudgetUsage, GoalProgress, ZERO, parse_month, validate_limits
from app.models import Account, Budget, Category, FinancialGoal
from app.repositories.ledger import LedgerRepository
from app.repositories.planning import PlanningRepository
from app.schemas.planning import (
    BudgetLimitResponse, BudgetPut, BudgetResponse, GoalCreate, GoalPatch, GoalResponse,
)
from app.services.household_access import require_household_access


class PlanningService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PlanningRepository(db)
        self.ledger = LedgerRepository(db)

    def authorize(self, household_id: int, user_id: int, *, write: bool = False):
        require_household_access(
            self.db, household_id, user_id, owner_only=write, for_update=write,
        )

    def commit(self):
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            if getattr(exc.orig, "sqlstate", None) in {"23503", "23505", "23514"}:
                raise ApiError(409, "PLANNING_CONFLICT", "Связанные данные изменились или уже существуют") from exc
            raise


class BudgetService(PlanningService):
    @staticmethod
    def _month(text: str) -> date:
        try:
            return parse_month(text)
        except ValueError as exc:
            raise ApiError(400, "INVALID_MONTH", "Месяц должен иметь формат YYYY-MM") from exc

    def _get(self, household_id: int, month: date) -> Budget:
        entity = self.repo.budget(household_id, month)
        if entity is None:
            raise ApiError(404, "BUDGET_NOT_FOUND", "Бюджет на этот месяц не задан")
        return entity

    @staticmethod
    def _response(budget: Budget, expenses: dict[int, Decimal]) -> BudgetResponse:
        overall = BudgetUsage(budget.total_amount, sum(expenses.values(), ZERO))
        limits = []
        for limit in sorted(budget.limits, key=lambda row: row.category_id):
            usage = BudgetUsage(limit.amount, expenses.get(limit.category_id, ZERO))
            limits.append(BudgetLimitResponse(
                id=limit.id, category_id=limit.category_id, amount=limit.amount,
                spent=usage.spent, remaining=usage.remaining, exceeded=usage.exceeded,
            ))
        return BudgetResponse(
            id=budget.id, household_id=budget.household_id,
            month=f"{budget.month.year:04d}-{budget.month.month:02d}", total_amount=overall.planned,
            spent=overall.spent, remaining=overall.remaining, exceeded=overall.exceeded, limits=limits,
        )

    def list(self, household_id: int, user_id: int) -> list[BudgetResponse]:
        self.authorize(household_id, user_id)
        budgets = self.repo.budgets(household_id)
        totals = self.repo.expense_totals(household_id, [budget.month for budget in budgets])
        return [self._response(budget, totals.get(budget.month, {})) for budget in budgets]

    def get(self, household_id: int, user_id: int, month_text: str) -> BudgetResponse:
        self.authorize(household_id, user_id)
        month = self._month(month_text)
        entity = self._get(household_id, month)
        totals = self.repo.expense_totals(household_id, [month])
        return self._response(entity, totals.get(month, {}))

    def put(self, household_id: int, user_id: int, month_text: str, data: BudgetPut) -> BudgetResponse:
        self.authorize(household_id, user_id, write=True)
        month = self._month(month_text)
        try:
            validate_limits(data.total_amount, [(row.category_id, row.amount) for row in data.limits])
        except ValueError as exc:
            raise ApiError(400, "INVALID_BUDGET_LIMITS", str(exc)) from exc

        budget = self.repo.budget(household_id, month)
        previous = {row.category_id for row in budget.limits} if budget is not None else set()
        for row in data.limits:
            category = self.ledger.get(Category, household_id, row.category_id)
            if category is None:
                raise ApiError(404, "CATEGORY_NOT_FOUND", "Категория не найдена")
            if category.type != "EXPENSE":
                raise ApiError(400, "CATEGORY_TYPE_MISMATCH", "Лимит возможен только для расходов")
            if category.is_archived and category.id not in previous:
                raise ApiError(409, "CATEGORY_ARCHIVED", "Архивная категория недоступна для нового лимита")

        if budget is None:
            budget = Budget(household_id=household_id, month=month, total_amount=data.total_amount)
            self.db.add(budget)
            self.db.flush()
        else:
            budget.total_amount = data.total_amount
        self.repo.replace_limits(budget, {row.category_id: row.amount for row in data.limits})
        self.commit()
        return self.get(household_id, user_id, month_text)


class GoalService(PlanningService):
    def _get(self, household_id: int, goal_id: int) -> FinancialGoal:
        entity = self.repo.goal(household_id, goal_id)
        if entity is None:
            raise ApiError(404, "GOAL_NOT_FOUND", "Финансовая цель не найдена")
        return entity

    def _validate_account(
        self, household_id: int, account_id: int, *, goal_id: int | None = None,
        require_active: bool = True,
    ) -> None:
        account = self.ledger.get(Account, household_id, account_id)
        if account is None:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Счёт не найден")
        if account.type != "SAVINGS":
            raise ApiError(400, "SAVINGS_ACCOUNT_REQUIRED", "Для цели нужен накопительный счёт")
        if require_active and account.is_archived:
            raise ApiError(409, "ACCOUNT_ARCHIVED", "Нельзя использовать архивный счёт")
        if self.repo.account_used(household_id, account_id, exclude_id=goal_id):
            raise ApiError(409, "ACCOUNT_ALREADY_HAS_GOAL", "Счёт уже связан с финансовой целью")

    def _balances(self, household_id: int, account_ids: list[int]) -> dict[int, Decimal]:
        return {
            account.id: balance for account, balance in self.ledger.account_balances(
                household_id, account_ids=account_ids,
            )
        } if account_ids else {}

    @staticmethod
    def _response(goal: FinancialGoal, balance: Decimal) -> GoalResponse:
        progress = GoalProgress(goal.target_amount, balance)
        return GoalResponse(
            id=goal.id, household_id=goal.household_id, account_id=goal.account_id,
            name=goal.name, target_amount=goal.target_amount, target_date=goal.target_date,
            status=goal.status, current_amount=balance, remaining=progress.remaining,
            progress_percent=progress.percent, reached=progress.reached,
        )

    def list(self, household_id: int, user_id: int, status: str | None) -> list[GoalResponse]:
        self.authorize(household_id, user_id)
        goals = self.repo.goals(household_id, status)
        balances = self._balances(household_id, [goal.account_id for goal in goals])
        return [self._response(goal, balances[goal.account_id]) for goal in goals]

    def get(self, household_id: int, user_id: int, goal_id: int) -> GoalResponse:
        self.authorize(household_id, user_id)
        goal = self._get(household_id, goal_id)
        return self._response(goal, self._balances(household_id, [goal.account_id])[goal.account_id])

    def create(self, household_id: int, user_id: int, data: GoalCreate) -> GoalResponse:
        self.authorize(household_id, user_id, write=True)
        self._validate_account(household_id, data.account_id)
        goal = FinancialGoal(household_id=household_id, status="ACTIVE", **data.model_dump())
        self.db.add(goal)
        self.commit()
        return self.get(household_id, user_id, goal.id)

    def update(self, household_id: int, user_id: int, goal_id: int, data: GoalPatch) -> GoalResponse:
        self.authorize(household_id, user_id, write=True)
        goal = self._get(household_id, goal_id)
        changes = data.model_dump(exclude_unset=True)
        account_id = changes.get("account_id", goal.account_id)
        status = changes.get("status", goal.status)
        target = changes.get("target_amount", goal.target_amount)
        self._validate_account(
            household_id, account_id, goal_id=goal.id,
            require_active=(status == "ACTIVE" or account_id != goal.account_id),
        )
        # Completion is an explicit owner's action. Later withdrawals can change live progress.
        if changes.get("status") == "COMPLETED":
            balance = self._balances(household_id, [account_id])[account_id]
            if balance < target:
                raise ApiError(409, "GOAL_NOT_REACHED", "Целевая сумма ещё не накоплена")
        for key, value in changes.items():
            setattr(goal, key, value)
        self.commit()
        return self.get(household_id, user_id, goal_id)
