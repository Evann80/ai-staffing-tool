"""Structured Mistral outputs shared by request intake and plan changes."""

import re
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import Field

from app.ai.client import Output
from app.request_dates import CalendarDay

# Match Unicode decimal digits only. Words and unit names are never parsed here.
NUMBERS = re.compile(r"\d+")
NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,4})\s*[-./]\s*(\d{1,2})(?:\s*[-./]\s*(\d{1,4}))?(?!\d)")


def quoted(quote: str | None, source: str) -> bool:
    """Check verbatim evidence without translating or normalizing the source."""
    return bool(quote and quote.strip() and quote in source)


class DateMention(Output):
    """One absolute date as stated, before resolving a missing year."""

    quote: str
    month: int
    day: int
    year: int | None
    year_quote: str | None

    def read(self, source: str) -> CalendarDay | None:
        """Check the cited span and reject ambiguous or contradictory numeric dates.

        Month names, ordinals and numbers written in words belong to the model.
        Numeric dates must not depend on the language or locale of the server.
        """
        if not quoted(self.quote, source):
            return None
        numbers = NUMBERS.findall(self.quote)
        if not self._consistent(numbers):
            return None

        # A model may stop just before the shared year at the end of a range.
        after = source.partition(self.quote)[2]
        suffix = re.match(r",?\s+(\d{4})(?!\d)", after)
        years = [int(n) for n in numbers if len(n) == 4]
        if years:
            year = years[0]
        elif suffix:
            year = int(suffix[1])
        elif quoted(self.year_quote, self.quote):
            year = self.year
        else:
            year = None
        return CalendarDay(self.month, self.day, year)

    def _consistent(self, numbers: list[str]) -> bool:
        """Check numeric components without assuming a regional day/month order."""
        numeric = NUMERIC_DATE.search(self.quote)
        if numeric:
            first, second, third = numeric.groups()
            if len(first) == 4:
                # A year-first numeric date uses ISO order.
                return third is not None and (int(second), int(third)) == (self.month, self.day)
            a, b = int(first), int(second)
            if a != b and max(a, b) <= 12:
                return False
            return sorted((a, b)) == sorted((self.month, self.day))

        # In a named date the day can be an ordinal or entirely written in words.
        parts = [int(n) for n in numbers if len(n) <= 2]
        return not parts or self.day in parts


class Offset(Output):
    """A quoted duration or signed shift in the original calendar unit."""

    quote: str
    amount: int
    unit: Literal["days", "weeks"]

    def supported(self, source: str) -> bool:
        """Require a local citation and agreement with any literal count."""
        if not quoted(self.quote, source):
            return False
        numbers = NUMBERS.findall(self.quote)
        return not numbers or abs(self.amount) in map(int, numbers)

    def delta(self) -> timedelta:
        """Convert whole calendar weeks and days to a signed interval."""
        return timedelta(days=self.amount * (7 if self.unit == "weeks" else 1))


class Effort(Output):
    """Allocation per person, distinguishing named commitments from measurements."""

    quote: str
    unit: Literal[
        "full_time",
        "half_time",
        "part_time",
        "fte",
        "percent",
        "days_per_week",
        "hours_per_week",
        "hours",
        "minutes",
    ]
    amount: float | None

    def fte(self, source: str) -> float | None:
        """Convert explicit quantities using a five-day week and eight-hour day.

        Unquantified part time stays unknown even if the model guesses an amount.
        """
        if not quoted(self.quote, source) or self.unit == "part_time":
            return None
        if self.unit == "full_time":
            return 1.0
        if self.unit == "half_time":
            return 0.5
        if self.amount is None:
            return None
        full_time = {
            "fte": 1,
            "percent": 100,
            "days_per_week": 5,
            "hours_per_week": 40,
            "hours": 8,
            "minutes": 480,
        }
        fraction = Decimal(str(self.amount)) / full_time[self.unit]
        if not 0 < fraction <= 1:
            raise ValueError("Invalid allocation")
        rounded = fraction.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        if not rounded:
            raise ValueError("Allocation too small")
        return float(rounded)


class SkillMatch(Output):
    """Link the requester's actual words to one catalog entry."""

    skill_id: int
    context_quote: str = Field(
        description="Copy the full original clause including words before and after the skill."
    )
    matched_from: str = Field(description="Exact short phrase from context_quote, untranslated.")
    required: bool
    min_level: Literal[1, 2, 3]

    def evidence(self, source: str) -> str | None:
        """Prefer the precise phrase, falling back to an exact clause after inflection.

        The model can restore a dictionary form when extracting a word in isolation.
        Only display text copied literally from this phase, never the normalized form.
        """
        if not self.matched_from.strip():
            return None
        if quoted(self.matched_from, source):
            return self.matched_from
        if quoted(self.context_quote, source):
            return self.context_quote
        return None


class Need(Output):
    """Information present or missing in one part of the original request."""

    source_quote: str
    label: str = Field(description="Short English description of the work for this line.")
    headcount: int | None
    effort: Effort | None
    location_quote: str | None
    start_date: DateMention | None
    end_date: DateMention | None
    duration: Offset | None
    region_code: str | None
    remote_ok: bool
    skills: list[SkillMatch]


class Extraction(Output):
    """All staffing needs found in a single message."""

    title: str = Field(description="Short project title in English.")
    lines: list[Need]


class Edit(Output):
    """An intent affecting an existing line. Null leaves a field unchanged."""

    line_id: int
    source_quote: str
    shift: Offset | DateMention | None
    start_date: Offset | DateMention | None
    end_date: Offset | DateMention | None
    effort: Effort | None
    headcount: int | None
    headcount_delta: int | None
    region_code: str | None
    remote_ok: bool | None


class Plan(Output):
    """Only the lines affected by the new instruction."""

    edits: list[Edit]
