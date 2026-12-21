from fastapi import FastAPI

app = FastAPI(
    title="HomeBudget API",
    description="API приложения домашней бухгалтерии",
    version="0.1.0"
)


@app.get("/")
def root():
    return {"message": "Welcome to HomeBudget API"}


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}