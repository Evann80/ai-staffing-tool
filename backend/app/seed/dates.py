"""Small date helpers shared by the generator and the planted scenarios."""

from datetime import UTC, date, datetime, time, timedelta


def month_start(day: date, offset: int = 0) -> date:
    """Return the first day of a month, counted from the month of `day`.

    Args:
        day: Any day of the reference month.
        offset: Months to move by: 0 is the same month, 1 the next, -2 two before.

    Returns:
        The first day of that month.
    """
    months = day.year * 12 + (day.month - 1) + offset
    return date(months // 12, months % 12 + 1, 1)


def monday_on_or_after(day: date) -> date:
    """Return `day` if it is a Monday, the next Monday otherwise.

    Args:
        day: The earliest acceptable day.

    Returns:
        The first Monday on or after `day`.
    """
    return day + timedelta(days=(7 - day.weekday()) % 7)


def weekdays_between(start: date, end: date) -> int:
    """Count the Monday-to-Friday days of a period.

    Public holidays are not removed: this is the count the KPIs use.

    Args:
        start: First day of the period, included.
        end: Last day of the period, included.

    Returns:
        The number of weekdays, 0 when `end` is before `start`.
    """
    days = (end - start).days + 1
    return sum((start + timedelta(days=n)).weekday() < 5 for n in range(days))


def at_ten(day: date) -> datetime:
    """Return 10:00 UTC on a given day.

    Seeded requests need a creation time. A fixed hour keeps the dataset the same
    from one run to the next.

    Args:
        day: The day the request was made.

    Returns:
        A timestamp with its time zone.
    """
    return datetime.combine(day, time(10, 0), tzinfo=UTC)
