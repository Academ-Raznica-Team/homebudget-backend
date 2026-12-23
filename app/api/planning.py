"""Monthly budgets and financial goals matching the project API contract."""
from fastapi import APIRouter, status

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.planning import BudgetPut, BudgetResponse, GoalCreate, GoalPatch, GoalResponse, GoalStatus
from app.services.planning import BudgetService, GoalService

budgets_router = APIRouter(prefix="/households/{household_id}/budgets", tags=["Бюджеты"])
goals_router = APIRouter(prefix="/households/{household_id}/goals", tags=["Финансовые цели"])


@budgets_router.get("", response_model=list[BudgetResponse])
def list_budgets(household_id: int, user: CurrentUser, db: DbSession):
    return BudgetService(db).list(household_id, user.id)


@budgets_router.get("/{month}", response_model=BudgetResponse)
def get_budget(household_id: int, month: str, user: CurrentUser, db: DbSession):
    return BudgetService(db).get(household_id, user.id, month)


@budgets_router.put("/{month}", response_model=BudgetResponse)
def put_budget(household_id: int, month: str, data: BudgetPut, user: WriteUser, db: DbSession):
    return BudgetService(db).put(household_id, user.id, month, data)


@goals_router.get("", response_model=list[GoalResponse])
def list_goals(household_id: int, user: CurrentUser, db: DbSession, status: GoalStatus | None = None):
    return GoalService(db).list(household_id, user.id, status)


@goals_router.post("", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
def create_goal(household_id: int, data: GoalCreate, user: WriteUser, db: DbSession):
    return GoalService(db).create(household_id, user.id, data)


@goals_router.get("/{goal_id}", response_model=GoalResponse)
def get_goal(household_id: int, goal_id: int, user: CurrentUser, db: DbSession):
    return GoalService(db).get(household_id, user.id, goal_id)


@goals_router.patch("/{goal_id}", response_model=GoalResponse)
def update_goal(household_id: int, goal_id: int, data: GoalPatch, user: WriteUser, db: DbSession):
    return GoalService(db).update(household_id, user.id, goal_id, data)
