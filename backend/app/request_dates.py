"""Resolve calendar years from the user's words and the staffing calendar."""

import re
from dataclasses import dataclass
from datetime import date

type ContractPeriod = tuple[date, date]


def _in_year(day: date, year: int) -> date | None:
    """Place a month and day in a year without silently changing a leap day.

    Args:
        day: Date providing the month and day only.
        year: Target calendar year.

    Returns:
        The exact date, or None if that day does not exist in this year.
    """
    try:
        return day.replace(year=year)
    except ValueError:
        return None


def _stated_date(value: date | None, quote: str, *, last: bool = False) -> tuple[date | None, bool]:
    """Check that the source mentions this month and day, and recover any written year.

    Args:
        value: Candidate date extracted by the model.
        quote: Literal text about this line's schedule.
        last: Use the final occurrence when both bounds share a month and day.

    Returns:
        The supported date and whether the user supplied its year. An unmarked
        year is a placeholder and must be resolved before returning a draft.
    """
    if value is None:
        return None, False
    day = rf"0?{value.day}(?:st|nd|rd|th)?"
    month = rf"(?:{value:%B}|{value:%b}\.?)"
    written = rf"(?:{day}\s+{month}|{month}\s+{day})"
    iso = rf"(\d{{4}})-{value:%m-%d}"
    matches = re.findall(rf"\b(?:{iso}|{written}\b(?:,?\s+(\d{{4}})\b)?)\b", quote, re.I)
    if not matches:
        return None, False
    iso_year, written_year = matches[-1] if last else matches[0]
    year = iso_year or written_year
    return (_in_year(value, int(year)), True) if year else (value, False)


def _next_occurrence(day: date, earliest: date) -> date | None:
    """Find the first occurrence on or after the lower bound.

    Args:
        day: Month and day extracted from the request.
        earliest: First allowed date, inclusive.

    Returns:
        The next matching date, skipping non-leap years for February 29.
    """
    for year in range(earliest.year, date.max.year + 1):
        candidate = _in_year(day, year)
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

    def _upcoming(self, day: date) -> date | None:
        """Prefer a future occurrence inside the contract, if one exists.

        Args:
            day: Month and day to schedule.

        Returns:
            The first matching contract date or the next occurrence from today.
            A preparatory phase may legitimately precede the contract.
        """
        if self.contract:
            first, last = self.contract
            candidate = _next_occurrence(day, max(first, self.today))
            if candidate and candidate <= last:
                return candidate
        return _next_occurrence(day, self.today)

    def resolve(
        self, start: date | None, end: date | None, quote: str
    ) -> tuple[date | None, date | None]:
        """Resolve omitted years for a single period, keeping written years intact.

        Args:
            start: Model's candidate start, if any.
            end: Model's candidate end, if any.
            quote: Source phrase supporting these dates.

        Returns:
            The grounded dates. A year written on one boundary anchors the other.
            Missing dates stay unset for the account lead to complete.
        """
        start, start_fixed = _stated_date(start, quote)
        end, end_fixed = _stated_date(end, quote, last=True)
        if start and not start_fixed:
            if end and end_fixed:
                start = _in_year(start, end.year - int(start.month > end.month))
            else:
                start = self._upcoming(start)
        if end and not end_fixed:
            if start:
                end = _in_year(end, start.year + int(end.month < start.month))
            else:
                end = self._upcoming(end)
        return start, end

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
            messages.append(f"This period includes dates in the past (before {self.today}).")
        if self.contract:
            first, last = self.contract
            if any(day < first or day > last for day in known):
                messages.append(f"Dates outside the contract ({first} to {last}). Review the plan.")
        return " ".join(messages) or None
