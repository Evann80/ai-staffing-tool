"""Structured Mistral outputs shared by request intake and plan changes."""

import re
from calendar import Day
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import Field

from app.ai.client import Output
from app.request_dates import CalendarDay, CalendarUnit

# Match Unicode decimal digits only. Words and unit names are never parsed here.
NUMBERS = re.compile(r"\d+")
QUANTITY = re.compile(r"\d+(?:[.,٫]\d+)?|[.,٫]\d+")
NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,4})\s*[-./]\s*(\d{1,2})(?:\s*[-./]\s*(\d{1,4}))?(?!\d)")
YEAR_OFFSETS = {"previous": -1, "current": 0, "next": 1}


def quoted(quote: str | None, source: str) -> bool:
    """Check verbatim evidence without translating or normalizing the source."""
    return bool(quote and quote.strip() and quote in source)


def agrees_with_amount(quote: str, amount: float | None) -> bool:
    """Compare a short measurement with its only numeric literal, if present.

    Args:
        quote: Original quantity and unit, excluding headcount and dates.
        amount: Magnitude in the original unit, absent for named commitments.

    Returns:
        Whether the digits agree. The model interprets quantities written in words.
    """
    numbers = QUANTITY.findall(quote)
    if not numbers:
        return True
    if amount is None or len(numbers) != 1:
        return False
    literal = numbers[0].replace(",", ".").replace("٫", ".")
    return Decimal(literal) == Decimal(str(amount))


def with_trailing_year(quote: str, source: str, *, last: bool = False) -> str:
    """Recover a year immediately after a quoted line or date.

    Args:
        quote: Exact excerpt, possibly cut short before the year.
        source: Message or line containing that excerpt.
        last: Use the final occurrence for a repeated end date.

    Returns:
        The original excerpt extended only by an adjacent four-digit year.
    """
    after = source.rpartition(quote)[2] if last else source.partition(quote)[2]
    suffix = re.match(r",?\s+\d{4}(?!\d)", after)
    return quote + suffix[0] if suffix else quote


class DateMention(Output):
    """A date or an incomplete month, keeping relative years symbolic."""

    quote: str
    month: int
    day: int | None
    day_quote: str | None = Field(description="Exact day number in words, otherwise null.")
    year: int | Literal["previous", "current", "next"] | None
    year_quote: str | None

    def read(self, source: str, today: date, *, last: bool = False) -> CalendarDay | None:
        """Check the cited span and anchor a relative year to the application clock.

        Args:
            source: The staffing phase or edit containing this mention.
            today: Reference date, independent of the contract and server clock.
            last: Whether this is the end of the range.

        Returns:
            A supported calendar mention, or None for invalid evidence.
        """
        if not 1 <= self.month <= 12:
            return None
        quote = self.quote
        if not quoted(quote, source):
            # A model may repeat the range's shared year on the first boundary.
            quote = re.sub(r",?\s+\d{4}$", "", quote)
            if not quote.strip() or not re.search(rf"(?<!\d){re.escape(quote)}(?!\d)", source):
                return None
        numbers = NUMBERS.findall(with_trailing_year(quote, source, last=last))
        if not self._consistent(numbers):
            return None

        years = [int(n) for n in numbers if len(n) == 4]
        if len(set(years)) > 1:
            return None
        if years:
            year = years[0]
        elif isinstance(self.year, str) and quoted(self.year_quote, source):
            year = today.year + YEAR_OFFSETS[self.year]
        elif isinstance(self.year, int) and quoted(self.year_quote, quote):
            year = self.year
        else:
            # Discard an uncited year while preserving the verified month and day.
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
            if self.day is None or (third and len(third) != 4):
                return False
            a, b = int(first), int(second)
            if a != b and max(a, b) <= 12:
                return False
            return sorted((a, b)) == sorted((self.month, self.day))

        # A month without a day is useful for a question, never a booking.
        if self.day is None:
            return True
        parts = [int(n) for n in numbers if len(n) <= 2]
        if parts:
            return self.day in parts
        return quoted(self.day_quote, self.quote) and self.day_quote != self.quote


class RelativeDay(Output):
    """A day or workweek named relative to the date shown in the app."""

    quote: str
    anchor: Literal[
        "today",
        "tomorrow",
        "next_workweek",
        "next_monday",
        "next_tuesday",
        "next_wednesday",
        "next_thursday",
        "next_friday",
        "next_saturday",
        "next_sunday",
    ]

    def read(self, source: str, today: date, *, last: bool = False) -> CalendarDay | None:
        """Resolve a cited reference without borrowing dates from a contract.

        Args:
            source: The staffing phase containing the exact phrase.
            today: Reference date shown in the application.
            last: Use Friday for the end of a full staffing week.

        Returns:
            A fully dated boundary, or None for missing or numeric evidence.
        """
        if not quoted(self.quote, source) or NUMBERS.search(self.quote):
            return None
        if self.anchor == "today":
            days = 0
        elif self.anchor == "tomorrow":
            days = 1
        elif self.anchor == "next_workweek":
            days = 7 - today.weekday() + (4 if last else 0)
        else:
            target = Day[self.anchor.removeprefix("next_").upper()]
            days = (target - today.weekday()) % 7 or 7
        day = today + timedelta(days=days)
        return CalendarDay(day.month, day.day, day.year)


class Duration(Output):
    """A positive count in the original unit, never converted by the model."""

    quote: str
    amount: int = Field(description="Positive count in the unit used in the quote.")
    unit: CalendarUnit

    def supported(self, source: str) -> bool:
        """Check evidence, including explicit unit contradictions in English and French."""
        if self.amount <= 0 or not quoted(self.quote, source):
            return False
        if not agrees_with_amount(self.quote, self.amount):
            return False
        if re.search(r"\b(few|several|quelques|plusieurs|or|ou)\b", self.quote, re.IGNORECASE):
            return False
        # Other languages still use the model's interpretation of the original quote.
        markers = {"days": r"days?|jours?", "weeks": r"weeks?|semaines?", "months": r"months?|mois"}
        return all(
            unit == self.unit or not re.search(rf"\b(?:{words})\b", self.quote, re.IGNORECASE)
            for unit, words in markers.items()
        )


class Offset(Duration):
    """How an existing date moves, separating direction from magnitude."""

    direction: Literal["earlier", "later"]

    def supported(self, source: str) -> bool:
        """Reject a direction opposite to the one explicitly quoted."""
        opposite = r"earlier|plus tôt" if self.direction == "later" else r"later|plus tard"
        return super().supported(source) and not re.search(
            rf"\b(?:{opposite})\b", self.quote, re.IGNORECASE
        )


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
        if self.unit != "percent" and any(symbol in self.quote for symbol in "%٪％"):
            return None
        if not agrees_with_amount(self.quote, self.amount):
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

    source_quote: str = Field(
        description="Full original clause including the task even when it precedes the headcount."
    )
    label: str = Field(description="Short English description of the work for this line.")
    headcount: int | None
    effort: Effort | None
    location_quote: str | None
    start_date: DateMention | RelativeDay | None
    end_date: DateMention | RelativeDay | None
    duration: Duration | None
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
    source_quote: str = Field(description="Verbatim change instruction including the new values.")
    shift: DateMention | Offset | None = Field(
        description="Use only when BOTH dates move together. Null if either boundary stays fixed."
    )
    start_date: DateMention | Offset | None = Field(
        description="New start when the end is fixed or separately specified. Null for a shift."
    )
    end_date: DateMention | Offset | None = Field(
        description="New end for an extension, shortening or explicit range. Null for a shift."
    )
    effort: Effort | None
    headcount: int | None
    headcount_delta: int | None
    region_code: str | None
    remote_ok: bool | None


class Plan(Output):
    """Only the lines affected by the new instruction."""

    edits: list[Edit]
