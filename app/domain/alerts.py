"""Stable deduplication keys for alerts without changing the existing table."""
from datetime import date


def budget_key(month: date, category_id: int | None = None) -> str:
    suffix = f"{month.year:04d}-{month.month:02d}"
    return f"BUDGET_EXCEEDED:{suffix}" if category_id is None else f"LIMIT_EXCEEDED:{suffix}:{category_id}"


def payment_key(payment_id: int, planned: date) -> str:
    return f"PAYMENT_DUE:{payment_id}:{planned.isoformat()}"


def alert_type(key: str) -> str:
    return key.split(":", 1)[0]
