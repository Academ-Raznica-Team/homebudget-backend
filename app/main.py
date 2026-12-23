from fastapi import FastAPI, Request

from app.api.auth import router as auth_router
from app.api.users import router as users_router
from app.api.households import router as households_router
from app.api.invitations import router as invitations_router
from app.api.ledger import accounts_router, categories_router, counterparties_router
from app.api.transactions import router as transactions_router
from app.api.planning import budgets_router, goals_router
from app.api.recurring import router as recurring_router
from app.api.reporting import notifications_router, analytics_router
from app.core.errors import install_error_handlers

app = FastAPI(
    title="HomeBudget API",
    description="API приложения домашней бухгалтерии",
    version="1.0.0",
)

install_error_handlers(app)


@app.middleware("http")
async def disable_api_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(households_router, prefix="/api/v1")
app.include_router(invitations_router, prefix="/api/v1")
app.include_router(accounts_router, prefix="/api/v1")
app.include_router(categories_router, prefix="/api/v1")
app.include_router(counterparties_router, prefix="/api/v1")
app.include_router(transactions_router, prefix="/api/v1")
app.include_router(budgets_router, prefix="/api/v1")
app.include_router(goals_router, prefix="/api/v1")
app.include_router(recurring_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")


@app.get("/")
def root():
    return {"message": "Welcome to HomeBudget API"}


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}

