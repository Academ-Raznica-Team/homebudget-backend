from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.users import router as users_router
from app.core.errors import install_error_handlers

app = FastAPI(
    title="HomeBudget API",
    description="API приложения домашней бухгалтерии",
    version="0.2.0",
)

install_error_handlers(app)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")


@app.get("/")
def root():
    return {"message": "Welcome to HomeBudget API"}


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}
