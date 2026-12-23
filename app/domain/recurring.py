"""Calendar recurrence, independent of persistence and HTTP."""
from calendar import monthrange
from datetime import date, timedelta


def next_occurrence(planned: date, frequency: str) -> date:
    """Advance the scheduled date, not the date of actual confirmation.

    If the target month lacks the scheduled day, clamp to its last day.
    The clamped day becomes the basis for the following occurrence.
    """
    if frequency == "DAILY":
        return planned + timedelta(days=1)
    if frequency == "WEEKLY":
        return planned + timedelta(weeks=1)
    if frequency == "MONTHLY":
        year = planned.year + (planned.month == 12)
        month = planned.month % 12 + 1
    elif frequency == "YEARLY":
        year, month = planned.year + 1, planned.month
    else:
        raise ValueError("Неизвестная периодичность")
    return date(year, month, min(planned.day, monthrange(year, month)[1]))
