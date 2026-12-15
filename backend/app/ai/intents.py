"""Structured Mistral outputs shared by request intake and plan changes."""

import re
from calendar import Day
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from app.ai.client import Output
from app.request_dates import CalendarDay, CalendarUnit, move_date

# Match Unicode decimal digits. The model interprets quantities written in words.
NUMBERS = re.compile(r"\d+")
RATIO = re.compile(r"(\d+)\s*/\s*(\d+)")
QUANTITY = re.compile(r"\d+(?:[.,٫]\d+)?|[.,٫]\d+")
NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,4})\s*[-./]\s*(\d{1,2})(?:\s*[-./]\s*(\d{1,4}))?(?!\d)")
SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")
YEAR_OFFSETS = {"previous": -1, "current": 0, "next": 1}


def single_spaced(text: str) -> str:
    """Turn line breaks, tabs and repeated spaces into single spaces.

    The model often copies a line break as a plain space. The message and the model's
    quotes both go through this function, so every check compares the same text.
    """
    return " ".join(text.split())


# An excerpt of the message, as returned by the model.
Excerpt = Annotated[str, AfterValidator(single_spaced)]


def quoted(quote: str | None, source: str) -> bool:
    """Check verbatim evidence. Both sides are already single-spaced, nothing else changes."""
    return bool(quote and quote.strip() and quote in source)


def sentences_quoted(quote: str, source: str) -> bool:
    """Check that each sentence of a quote is verbatim, even if the model skipped one between."""
    return all(quoted(sentence, source) for sentence in SENTENCE_END.split(quote))


def quoted_value(quote: str, source: str, *, calendar: bool = False) -> bool:
    """Keep the original numeric boundaries, e.g. no '5%' cut out of '35%'."""
    if not quoted(quote, source):
        return False
    left = right = ""
    if quote[0].isdecimal():
        # A dash can join two calendar dates. It must not split a range of quantities.
        left = r"(?<!\d)(?<!\d[.,٫/])"
        if not calendar:
            left += r"(?<!\d[–—-])"
    elif re.match(r"[.,٫]\d", quote):
        left = r"(?<!\d)"
    if quote[-1].isdecimal():
        right = r"(?!\d|[.,٫/]\d)"
    return re.search(left + re.escape(quote) + right, source) is not None


def _quantities(quote: str) -> list[Decimal]:
    """Read the digits in an excerpt, including decimal separators."""
    return [Decimal(n.replace(",", ".").replace("٫", ".")) for n in QUANTITY.findall(quote)]


def agrees_with_amount(quote: str, amount: float | Decimal | None) -> bool:
    """Compare a short measurement with its only numeric literal, if present.

    Args:
        quote: Original quantity and unit, excluding headcount and dates.
        amount: Magnitude in the original unit, absent for named commitments.

    Returns:
        Whether the digits agree. The model interprets quantities written in words.
    """
    numbers = _quantities(quote)
    return not numbers or (amount is not None and numbers == [Decimal(str(amount))])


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


def _share(amount: Decimal, capacity: int) -> float | None:
    """Keep the other draft fields if the stated rate cannot fit one person."""
    if not 0 < amount <= capacity:
        return None
    rounded = (amount / capacity).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    return float(rounded) if rounded else None


class WorkFraction(Output):
    """The stated parts of a full-time commitment, in digits or words."""

    numerator: int
    denominator: int
    basis_quote: Excerpt = Field(description="Exact time or workload words in the allocation.")

    def fte(self, quote: str) -> float | None:
        """Check the cited work unit and any written digits before dividing.

        Args:
            quote: The original allocation for one person.

        Returns:
            The stated share, or None when the evidence is missing or inconsistent.
        """
        if not 0 < self.numerator <= self.denominator:
            return None
        basis = self.basis_quote
        if not quoted(basis, quote) or not any(c.isalpha() for c in basis) or NUMBERS.search(basis):
            return None
        # A fraction can mix digits and words or use a ratio written without a slash.
        digits = [int(n) for n in NUMBERS.findall(quote)]
        if len(digits) > 1 and digits != [self.numerator, self.denominator]:
            return None
        if len(digits) == 1 and digits[0] not in (self.numerator, self.denominator):
            return None
        if not digits and not any(c.isalpha() for c in quote.replace(basis, "", 1)):
            return None
        return _share(Decimal(self.numerator), self.denominator)


class DateMention(Output):
    """A date or an incomplete month, keeping relative years symbolic."""

    quote: Excerpt
    month: int
    day_quote: Excerpt | None = Field(
        description="Copy the day exactly. Keep spelled-out words as words. Null if no day."
    )
    day: int | None
    year: int | Literal["previous", "current", "next"] | None
    year_quote: Excerpt | None

    def excerpt(self, source: str) -> str:
        """Allow the model to repeat a shared year on the first boundary of a range."""
        if quoted_value(self.quote, source, calendar=True):
            return self.quote
        return re.sub(r",?\s+\d{4}$", "", self.quote)

    def read(
        self, source: str, today: date, *, last: bool = False, shared_month: bool = False
    ) -> CalendarDay | None:
        """Check the cited span and anchor a relative year to the application clock.

        Args:
            source: The staffing phase or edit containing this mention.
            today: Reference date, independent of the contract and server clock.
            last: Whether this is the end of the range.
            shared_month: The other verified boundary supplies the same month.

        Returns:
            A supported calendar mention, or None for invalid evidence.
        """
        if not 1 <= self.month <= 12:
            return None
        quote = self.excerpt(source)
        if not quoted_value(quote, source, calendar=True):
            return None
        numbers = NUMBERS.findall(with_trailing_year(quote, source, last=last))
        if not self._consistent(numbers, shared_month):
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

    def _consistent(self, numbers: list[str], shared_month: bool) -> bool:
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
            if not shared_month and re.fullmatch(
                r"\d{1,2}(?:er|st|nd|rd|th)?(?:,?\s+\d{4})?", self.quote, re.IGNORECASE
            ):
                return False
            return self.day in parts
        return quoted(self.day_quote, self.quote) and (shared_month or self.day_quote != self.quote)


class RelativeDay(Output):
    """A day or workweek named relative to the date shown in the app."""

    quote: Excerpt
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
    """A stated count in the original unit, never rounded by the model."""

    quote: Excerpt = Field(
        description="Exact count and calendar unit together, in the user's language."
    )
    amount: float | None = Field(
        description="Exact positive count including any fractional part. Null for an estimate."
    )
    unit: CalendarUnit = Field(description="Unit stated by the user, including calendar months.")

    def whole_units(
        self, source: str, *, start_quote: str | None = None, start: date | None = None
    ) -> int | None:
        """Only whole, supported units can be applied to a calendar date."""
        if not self.amount or self.amount <= 0 or not self.amount.is_integer():
            return None
        if not quoted_value(self.quote, source):
            return None
        # A longer citation can include the verified start. Its digits are not the count.
        quantity = self.quote
        if start and start_quote == quantity:
            # A single excerpt can name both a period and its first day. Keep its words
            # and any count that does not belong to the verified date.
            quantity = NUMERIC_DATE.sub("", quantity, count=1)
            for part in (start.year, start.day):
                quantity = re.sub(rf"(?<!\d)0?{part}(?!\d)", "", quantity, count=1)
        elif start_quote and start_quote in quantity and source.count(start_quote) == 1:
            quantity = quantity.replace(with_trailing_year(start_quote, quantity), "", 1)
        # A citation of just the unit can omit its attached number.
        if self.quote.isalpha() and source.count(self.quote) == 1:
            before = source.partition(self.quote)[0]
            if count := re.search(r"(\d+(?:[.,٫]\d+)?)\s*$", before):
                quantity = count[1] + " " + quantity
        if not any(c.isalpha() for c in quantity) or not agrees_with_amount(quantity, self.amount):
            return None
        return int(self.amount)


class AfterToday(Output):
    """A wait from today until a date, independent of the current plan."""

    after_today: Duration

    def read(self, source: str, today: date, *, last: bool = False) -> CalendarDay | None:
        """Resolve the wait from the application clock for either boundary."""
        wait = self.after_today
        count = wait.whole_units(source)
        if count is None:
            return None
        day = move_date(today, count, wait.unit)
        return CalendarDay(day.month, day.day, day.year)


class Offset(Duration):
    """How an existing stored boundary moves, relative to its old date."""

    direction: Literal["earlier", "later"] = Field(
        description="Later for postponements (back on a project timeline), earlier for advances."
    )

    def signed_units(self, source: str) -> int | None:
        """Apply the model's direction once, after checking the magnitude."""
        count = self.whole_units(source)
        if count is None:
            return None
        return count if self.direction == "later" else -count


class Effort(Output):
    """Allocation per person, distinguishing named commitments from measurements."""

    quote: Excerpt
    unit: Literal[
        "full_time",
        "half_time",
        "part_time",
        "full_day",
        "half_day",
        "fte",
        "percent",
        "days_per_week",
        "half_days_per_week",
        "hours_per_week",
        "hours",
        "minutes",
    ]
    amount: float | WorkFraction | None

    @property
    def single_session(self) -> bool:
        """A single event needs a specific day, even if the week is known."""
        return self.unit in ("hours", "minutes", "half_day", "full_day")

    def _matches_time(self, amount: Decimal) -> bool:
        """Allow mixed days and clock times expressed with more than one component."""
        numbers = _quantities(self.quote)
        if not numbers or numbers == [amount]:
            return True
        if len(numbers) == 1 and self.unit in (
            "days_per_week",
            "half_days_per_week",
            "hours_per_week",
            "hours",
            "minutes",
        ):
            # Words can supply a fractional remainder or a count of half days.
            value = numbers[0]
            if self.unit in ("minutes", "half_days_per_week"):
                # Only an odd count of half days can express whole days plus a half.
                if self.unit == "half_days_per_week" and (not 0 < amount <= 10 or amount % 2 != 1):
                    return False
                amount /= 60 if self.unit == "minutes" else 2
                if amount == value:
                    return True
                # With only a numeral and one unit there is no separate fraction in words.
                if re.fullmatch(r"\s*\d+\s+[^\W\d_]+\s*", self.quote):
                    return False
            return value == int(value) and (
                value < amount < value + 1 or self.unit == "days_per_week" and 2 * amount == value
            )
        if len(numbers) == 2 and self.unit in ("hours", "minutes", "hours_per_week"):
            hours, minutes = numbers
            total = amount if self.unit == "minutes" else amount * 60
            return minutes < 60 and total == 60 * hours + minutes
        return False

    def fte(self, source: str) -> float | None:
        """Convert explicit quantities using a five-day week and eight-hour day.

        Unquantified part time stays unknown even if the model guesses an amount.
        """
        if not quoted_value(self.quote, source) or self.unit == "part_time":
            return None
        if self.unit != "percent" and any(symbol in self.quote for symbol in "%٪％"):
            # Accept a rate already expressed in FTE when it matches the cited percent.
            if self.unit == "fte" and isinstance(self.amount, float) and NUMBERS.search(self.quote):
                share = Decimal(str(self.amount))
                if agrees_with_amount(self.quote, share * 100):
                    return _share(share, 1)
            return None
        if isinstance(self.amount, WorkFraction):
            return self.amount.fte(self.quote) if self.unit == "fte" else None
        if self.unit in ("fte", "days_per_week") and (pair := RATIO.search(self.quote)):
            # The model can cite the fraction without returning both components. A bare
            # pair could be a date, so require a separate unit after any ordinal suffix.
            basis = re.fullmatch(r"[^\W\d_]*\s+([^\d]+)", self.quote[pair.end() :])
            if (
                not basis
                or not any(c.isalpha() for c in basis[1])
                or len(NUMBERS.findall(self.quote)) != 2
            ):
                return None
            ratio = _share(Decimal(pair[1]), int(pair[2]))
            if not ratio or self.amount not in (None, ratio):
                return None
            return _share(Decimal(str(ratio)), 5) if self.unit == "days_per_week" else ratio
        if self.unit in ("full_time", "full_day", "half_time", "half_day"):
            if not agrees_with_amount(self.quote, self.amount):
                return None
            return 1.0 if self.unit in ("full_time", "full_day") else 0.5
        if self.amount is None:
            return None
        amount = Decimal(str(self.amount))
        if not self._matches_time(amount):
            return None
        full_time = {
            "fte": 1,
            "percent": 100,
            "days_per_week": 5,
            "half_days_per_week": 10,
            "hours_per_week": 40,
            "hours": 8,
            "minutes": 480,
        }
        return _share(amount, full_time[self.unit])


class SkillMatch(Output):
    """Link the requester's actual words to one catalog entry."""

    skill_id: int
    context_quote: Excerpt = Field(
        description="Copy the full original clause including words before and after the skill."
    )
    matched_from: Excerpt = Field(
        description="Exact short phrase from context_quote, untranslated."
    )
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


type DayReference = DateMention | RelativeDay | AfterToday
type ChangeTarget = DayReference | Offset


class Need(Output):
    """Information present or missing in one part of the original request."""

    source_quote: Excerpt = Field(
        description="Full original clause including the task even when it precedes the headcount."
    )
    label: str = Field(description="Short English description of the work for this line.")
    headcount: int | None
    effort: Effort | None
    location_quote: Excerpt | None
    start_date: DayReference | None
    end_date: DayReference | None
    duration: Duration | None = Field(
        description="Calendar length in days, weeks or months. Hours or minutes go in effort."
    )
    region_code: str | None
    remote_ok: bool
    skills: list[SkillMatch]


class Extraction(Output):
    """All staffing needs found in a single message."""

    title: str = Field(description="Short project title in English.")
    lines: list[Need]


class DateChange(Output):
    """What to change and by how much, or on which date."""

    action: Literal["move_keep_duration", "finish_keep_duration", "start_keep_end", "end_only"] = (
        Field(
            description="Moving a phase to a date sets its start (move_keep_duration). "
            "A new finish or deadline sets its end and leaves its start (end_only), unless "
            "the text also asks to keep the length (finish_keep_duration)."
        )
    )
    target: ChangeTarget


class NewPeriod(Output):
    """Two explicitly requested boundaries for the same phase."""

    start_date: ChangeTarget
    end_date: ChangeTarget


class NewDuration(Output):
    """Set a total length, optionally from a revised start, without adding to the old length."""

    # Lead with the new quantity so each schedule operation has a distinct first key.
    total_duration: Duration = Field(
        description="A new, quantified length. For unchanged length use action and target."
    )
    start_date: ChangeTarget | None = Field(description="Null keeps the stored start.")


class Edit(Output):
    """An intent affecting an existing line. Null leaves a field unchanged."""

    line_id: int
    source_quote: Excerpt = Field(
        description="Verbatim change instruction including the new values."
    )
    dates: DateChange | NewPeriod | NewDuration | None
    effort: Effort | None
    headcount: int | None
    headcount_delta: int | None
    region_code: str | None
    remote_ok: bool | None


class Plan(Output):
    """Only the lines affected by the new instruction."""

    edits: list[Edit]


class SkillChange(Output):
    """A new requirement on a skill the line already lists. Code computes the resulting level."""

    skill_id: int
    target: Literal[
        "one_level_lower",
        "one_level_higher",
        "working",
        "advanced",
        "expert",
        "preferred",
        "required",
    ]


class ReplyEdit(Edit):
    """An edit confirmed by a reply, which can also relax or raise a listed skill."""

    skills: list[SkillChange]


class Reply(Output):
    """Changes confirmed by an account lead's reply, and whether the answer is still to come."""

    edits: list[ReplyEdit]
    needs_more_time: bool = Field(
        description="True only if the reply postpones the answer, for example to ask the client."
    )
