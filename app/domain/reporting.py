"""Calendar, exact money and safe CSV rules independent of the database."""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import csv
import io

ZERO = Decimal("0.00")
MAX_DAYS = 366


def resolve_period(start: date | None, end: date | None, today: date | None = None) -> tuple[date, date]:
    end = end or today or date.today()
    start = start or end.replace(day=1)
    if start > end:
        raise ValueError("Начальная дата позже конечной")
    if (end-start).days >= MAX_DAYS:
        raise ValueError("Выберите период не более 366 дней")
    return start, end


@dataclass(frozen=True)
class DailyBalance:
    day: date
    income: Decimal
    expense: Decimal
    balance: Decimal


def daily_series(
    start: date, end: date, opening: Decimal, totals: dict[date, dict[str, Decimal]],
) -> list[DailyBalance]:
    result = []
    balance = opening
    for index in range((end-start).days+1):
        day = start + timedelta(days=index)
        income = totals.get(day, {}).get("INCOME", ZERO)
        expense = totals.get(day, {}).get("EXPENSE", ZERO)
        balance += income - expense
        result.append(DailyBalance(day, income, expense, balance))
    return result


def safe_csv_cell(value: object) -> str:
    """Prevent spreadsheet formula execution in exported user-controlled names/comments."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def render_csv(header: list[str], rows: list[list[object]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";", lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_csv_cell(value) for value in row])
    return stream.getvalue().encode("utf-8-sig")
