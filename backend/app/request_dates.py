"""Resolve partial dates using the staffing calendar."""

from calendar import month_name, monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

type ContractPeriod = tuple[date, date]
type CalendarUnit = Literal["days", "weeks", "months"]


def display_day(day: date) -> str:
    """Format a calendar date like the English request screens."""
    return f"{day.day} {day:%b %Y}"


def contract_warning(
    contract: ContractPeriod | None, start: date | None, end: date | None
) -> str | None:
    """Compare known need dates with the inclusive bounds of the current contract.

    Args:
        contract: First and last contract days, absent for pre-sales.
        start: First requested day, if known.
        end: Last requested day, if known.

    Returns:
        An advisory for each boundary crossed, or None when no date is outside.
    """
    if not contract:
        return None
    first, last = contract
    messages = []
    if (early := start or end) and early < first:
        messages.append(
            f"{display_day(early)} is outside the contract (before {display_day(first)})."
        )
    if (late := end or start) and late > last:
        messages.append(
            f"{display_day(late)} is outside the contract (after {display_day(last)})."
        )
    return " ".join(messages) or None


def move_date(day: date, amount: int, unit: CalendarUnit, *, inclusive_end: bool = False) -> date:
    """Move a boundary by whole calendar units, clipping to the last available day.

    Args:
        day: Anchor date before the change.
        amount: Signed count in the original unit.
        unit: Calendar unit, keeping variable-length months distinct from weeks.
        inclusive_end: A change measured from a month-end deadline keeps it at month end.

    Returns:
        The shifted date. January 31 plus one month lands on the last day of February.
    """
    if unit == "months":
        year, month = divmod(day.year * 12 + day.month - 1 + amount, 12)
        last_day = monthrange(year, month + 1)[1]
        if inclusive_end and day.day == monthrange(day.year, day.month)[1]:
            return date(year, month + 1, last_day)
        return date(year, month + 1, min(day.day, last_day))
    return day + timedelta(days=amount * (7 if unit == "weeks" else 1))


def duration_end(start: date, amount: int, unit: CalendarUnit) -> date:
    """Return the inclusive end of a new staffing period.

    Args:
        start: The first day on the staffing request.
        amount: Positive number of units from that day.
        unit: Original calendar unit.

    Returns:
        The day before the next period, including the last day of shorter months.
        Whole staffing weeks starting on Monday end on Friday.
    """
    boundary = move_date(start, amount, unit)
    if unit == "months" and boundary.day < start.day:
        return boundary
    return boundary - timedelta(days=3 if unit == "weeks" and start.weekday() == 0 else 1)


@dataclass(frozen=True)
class CalendarDay:
    """A calendar mention. A missing day can inform a question but never a date."""

    month: int
    day: int | None
    year: int | None = None

    def month_label(self) -> str:
        """Describe a partial date without inventing a day or an unstated year."""
        month = month_name[self.month]
        return f"{month} {self.year}" if self.year is not None else month

    def in_year(self, year: int) -> date | None:
        """Return the exact calendar date, leaving impossible dates unresolved."""
        if self.day is None:
            return None
        try:
            return date(year, self.month, self.day)
        except ValueError:
            return None

    def next_occurrence(self, earliest: date) -> date | None:
        """Find the next occurrence, including leap days after a skipped century."""
        # Eight years is the longest gap between leap days in the Gregorian calendar.
        for year in range(earliest.year, min(earliest.year + 8, date.max.year) + 1):
            candidate = self.in_year(year)
            if candidate and candidate >= earliest:
                return candidate
        return None


@dataclass(frozen=True)
class RequestDates:
    """Calendar context shared by intake and changes to an existing plan.

    Attributes:
        today: Reference date shown in the application.
        contract: Inclusive contract boundaries, absent for pre-sales work.
    """

    today: date
    contract: ContractPeriod | None = None

    def _upcoming(self, day: CalendarDay) -> date | None:
        """Prefer a future occurrence inside the contract, if one exists.

        Args:
            day: Month and day to schedule.

        Returns:
            The first matching contract date or the next occurrence from today.
            A preparatory phase may legitimately precede the contract.
        """
        if self.contract:
            first, last = self.contract
            candidate = day.next_occurrence(max(first, self.today))
            if candidate and candidate <= last:
                return candidate
        return day.next_occurrence(self.today)

    def resolve(
        self, start: CalendarDay | None, end: CalendarDay | None
    ) -> tuple[date | None, date | None]:
        """Resolve omitted years for a single period, keeping written years intact.

        Args:
            start: First day, if specified.
            end: Last day, if specified.

        Returns:
            A year on either boundary anchors the other. Without one, prefer
            the contract and roll a December-to-January period into the next year.
        """
        first = last = None
        if start and start.day is not None:
            if start.year is not None:
                first = start.in_year(start.year)
            elif end and end.year is not None:
                first = start.in_year(end.year - int(start.month > end.month))
            else:
                first = self._upcoming(start)
        if end and end.day is not None:
            if end.year is not None:
                last = end.in_year(end.year)
            elif first:
                last = end.in_year(first.year + int(end.month < first.month))
            elif start and start.day is None and start.year is not None:
                last = end.in_year(start.year + int(end.month < start.month))
            else:
                last = self._upcoming(end)
        return first, last

    def warning(self, start: date | None, end: date | None) -> str | None:
        """Flag dates that need human review without changing the requested period.

        Args:
            start: Proposed first day, if known.
            end: Proposed last day, if known.

        Returns:
            A review message for past or out-of-contract dates, otherwise None.
        """
        known = [day for day in (start, end) if day is not None]
        messages = []
        if any(day < self.today for day in known):
            messages.append(f"Dates in the past (before {display_day(self.today)}).")
        if warning := contract_warning(self.contract, start, end):
            messages.append(warning)
        return " ".join(messages) or None
