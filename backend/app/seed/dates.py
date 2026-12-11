"""Small date helpers shared by the generator and the planted scenarios."""

from datetime import UTC, date, datetime, time, timedelta


def month_start(day: date, offset: int = 0) -> date:
    """First day of the month that is `offset` months away from `day`."""
    months = day.year * 12 + (day.month - 1) + offset
    return date(months // 12, months % 12 + 1, 1)


def monday_on_or_after(day: date) -> date:
    return day + timedelta(days=(7 - day.weekday()) % 7)


def weekdays_between(start: date, end: date) -> int:
    """Number of Monday-to-Friday days from `start` to `end`, both included."""
    days = (end - start).days + 1
    return sum((start + timedelta(days=n)).weekday() < 5 for n in range(days))


def at_ten(day: date) -> datetime:
    """A timestamp on `day`, used for the creation time of seeded requests."""
    return datetime.combine(day, time(10, 0), tzinfo=UTC)
