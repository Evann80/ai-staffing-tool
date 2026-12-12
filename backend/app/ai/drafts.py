"""Turn Mistral's reading of a staffing request into editable lines and field changes."""

import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, LiteralString

from fastapi import HTTPException
from psycopg import Connection, Error
from pydantic import field_validator

from app.ai.client import Output, completion
from app.api import schemas as s
from app.request_dates import ContractPeriod, RequestDates

EFFORT = """
Give effort per person in the stated unit. Use 1 fte for full time, 0.5 fte for half time,
and null for unquantified part time. Part time alone never implies half time.
For each non-null effort copy the exact allocation phrase into quote, including the amount.
Keep original units: 60% means 60 percent, three days a week means 3 days_per_week,
and a one-hour workshop means amount 1 with unit hours.
Use ISO dates. Copy any explicit year into the date and keep it in the source quote.
For month/day alone use a valid placeholder year. The server resolves omitted years.
Never fill missing dates from the contract or today.
Use only listed region codes. Remote means other staffing regions are explicitly acceptable.
"""

ANALYZE = (
    """Extract a short project title and one line per distinct staffing need, in order.
Separate phases with different dates or staffing. Carry a shared project region across phases
unless another is stated. Copy the exact explicit location words (city, country,
or region) into location_quote. A customer name is never location evidence.
Without an explicit location both location_quote and region_code MUST be null.
NA means North America, not "not applicable". "Someone" or "somebody" means headcount 1.
Relative ordering alone gives no dates. Use null for unknowns. Do not invent dates or skills.
Default remote_ok to false. Keep source_quote specific to this line,
including its effort and scheduling words.
Both effort.quote and period_quote must be contiguous substrings of source_quote.
Copy exact date or duration words into period_quote. Never borrow another phase's
dates. If only ordering is given (before/after another phase), or scheduling is unspecified,
leave period_quote, start_date, end_date and duration null. Never estimate a duration.
For a single event on one day, repeat the date. For an explicit duration from a start date,
put its stated amount and unit in duration and leave end_date null. Otherwise duration is null.
Map each phase to its own skills based on the work that phase entails.
Use the catalog descriptions and quote the words specific to that phase in matched_from.
Do not transfer specialist delivery skills to preparatory discovery unless explicitly requested.
Never infer language or industry skills from a location. A language skill requires an
explicit request for that language. Cite the language itself in matched_from.
Use required=false for preferences. Levels: 1 working, 2 experienced, 3 expert. Default to 1.
Copy a contiguous, exact source_quote from raw_text for each line and exact matched_from
words from raw_text for each skill, without ellipses or added punctuation.
Return no lines if there is no staffing need.
"""
    + EFFORT
)

CHANGE = (
    """Extract only the requested edits, once per affected line_id. Use the current lines
as the source of truth. Leave unchanged fields null. An explicit whole-request change
affects all its lines. Respect exclusions and distinguish delivery from preparatory work.
If the target or change is unclear or unsupported, return an empty edits list.
Use shift to move the whole period, including a delayed start unless the end is fixed.
For shift, give the signed offset or the new start date. Leave start_date and end_date null.
Use end_date alone for an extension or a shorter engagement. Use start_date alone for
a change to the start with a fixed end. A boundary can be an ISO date or a signed offset.
Keep relative amounts in the original units: two weeks later is {"amount":2,"unit":"weeks"},
one week earlier is {"amount":-1,"unit":"weeks"}. Never compute a resulting date.
Use headcount for a new total, headcount_delta for people added or removed.
Use effort only for an explicitly specified new allocation per person.
"""
    + EFFORT
)

FIELDS = ("start_date", "end_date", "fte", "headcount", "region_code", "remote_ok")


class Effort(Output):
    """Allocation expressed in the requester's original unit."""

    amount: float
    unit: Literal["fte", "percent", "days_per_week", "hours_per_week", "hours", "minutes"]
    quote: str

    def fte(self, text: str) -> float | None:
        """Convert to a fraction of a five-day week or an eight-hour day.

        Args:
            text: Original request or change message containing the allocation.

        Returns:
            Allocation at database precision, or null without an explicit amount.

        Raises:
            ValueError: If the allocation exceeds one person's capacity or rounds to zero.
        """
        if not self.quote.strip() or self.quote not in text:
            return None
        # A headcount or a date next to "part time" does not quantify the allocation.
        if not re.search(
            r"\b(?:full|half)[\s‐‑-]*time\b|\d\s*(?:%|percent|fte)|^0?\.\d+$|"
            r"\b(?:\d+|one|two|three|four|five|six|seven|eight)[\s-]*"
            r"(?:days?\s*(?:per|a|/)\s*week|h(?:ours?|rs?)?|min(?:ute)?s?)\b",
            self.quote,
            re.I,
        ):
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


class Offset(Output):
    """A signed calendar interval, before converting weeks to days."""

    amount: int
    unit: Literal["days", "weeks"]

    def delta(self) -> timedelta:
        """Return the interval as a calendar duration."""
        return timedelta(days=self.amount * (7 if self.unit == "weeks" else 1))


class SkillMatch(Output):
    """Link the requester's actual words to one catalog entry."""

    skill_id: int
    matched_from: str
    required: bool
    min_level: Literal[1, 2, 3]


class Need(Output):
    """Information present or missing in one part of the original request."""

    label: str
    headcount: int | None
    effort: Effort | None
    location_quote: str | None
    period_quote: str | None
    start_date: date | None
    end_date: date | None
    duration: Offset | None
    region_code: str | None
    remote_ok: bool
    skills: list[SkillMatch]
    source_quote: str


class Extraction(Output):
    """All staffing needs found in a single message."""

    title: str
    lines: list[Need]


class Edit(Output):
    """An intent affecting an existing line. Null leaves a field unchanged."""

    line_id: int
    shift: Offset | date | None
    start_date: Offset | date | None
    end_date: Offset | date | None
    effort: Effort | None
    headcount: int | None
    headcount_delta: int | None
    region_code: str | None
    remote_ok: bool | None

    @field_validator("shift", "start_date", "end_date", mode="before")
    @classmethod
    def parse_iso_date(cls, value: object) -> object:
        """Convert date strings decoded by the SDK before strict Python validation.

        Args:
            value: A date, relative offset or null from the proposed edit.

        Returns:
            A calendar date for YYYY-MM-DD strings. Other types pass through unchanged.

        Raises:
            ValueError: If a string is not a valid date in the requested format.
        """
        if not isinstance(value, str):
            return value
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Expected YYYY-MM-DD")
        return parsed


class Plan(Output):
    """Only the lines affected by the new instruction."""

    edits: list[Edit]


def _reference_rows(conn: Connection, query: LiteralString) -> list[tuple]:
    """Read the staffing catalog before making a paid call.

    Args:
        conn: Request connection.
        query: Fixed skill or region lookup.

    Returns:
        Reference rows in catalog order.

    Raises:
        HTTPException: If Postgres cannot supply the catalog.
    """
    try:
        return list(conn.execute(query))
    except Error:
        raise HTTPException(503, "Could not load staffing reference data. Please retry.") from None


def _regions(conn: Connection) -> dict[str, str]:
    """Return region names indexed by their database codes."""
    return dict(_reference_rows(conn, "SELECT region_code, name FROM regions ORDER BY region_code"))


def _check_line(line: s.LineIn, regions: dict[str, str]) -> None:
    """Check cross-field constraints before showing an editable draft."""
    if not line.label.strip() or (line.region_code is not None and line.region_code not in regions):
        raise ValueError("Invalid label or region")
    if line.start_date and line.end_date and line.start_date > line.end_date:
        raise HTTPException(422, "The end precedes the start. Please clarify the dates.")


def _question(label: str, missing: list[str]) -> str | None:
    """Ask about exactly the fields reported by the submission rules."""
    if not missing:
        return None
    names = {"fte": "allocation", "region_code": "region", "headcount": "number of people"}
    fields = [names.get(field.lower(), field.lower().replace("_", " ")) for field in missing]
    subject = fields[0] if len(fields) == 1 else f"{', '.join(fields[:-1])} and {fields[-1]}"
    return f"Could you confirm the {subject} for {label}?"


def _period(need: Need, dates: RequestDates, raw_text: str) -> tuple[date | None, date | None]:
    """Ground both boundaries and any duration in the same line's source.

    Args:
        need: One phase, with the model's proposed dates and source quotes.
        dates: Reference day and optional delivery contract boundaries.
        raw_text: Original request, including any year just beyond the quoted text.

    Returns:
        Supported boundaries only. Unscheduled work stays undated.
    """
    quote = need.period_quote
    if not quote or quote not in need.source_quote:
        return None, None
    # A model may stop its quote at the day just before a shared trailing year.
    offset = raw_text.index(need.source_quote) + need.source_quote.index(quote) + len(quote)
    trailing_year = re.match(r",?\s+\d{4}\b", raw_text[offset:])
    if trailing_year:
        quote += trailing_year[0]
    start, end = dates.resolve(need.start_date, need.end_date, quote)
    duration = need.duration
    if not start or end or not duration or duration.amount <= 0:
        return start, end

    words = "zero one two three four five six seven eight nine ten eleven twelve".split()
    amount = str(duration.amount)
    if duration.amount < len(words):
        amount += "|" + words[duration.amount]
    unit = duration.unit.removesuffix("s")
    if not re.search(rf"\b(?:{amount})[\s-]+{unit}s?\b", quote, re.I):
        return start, None
    end = start + duration.delta() - timedelta(days=1)
    # A Monday start for N staffing weeks runs through the final Friday.
    if duration.unit == "weeks" and start.weekday() == 0:
        end -= timedelta(days=2)
    return start, end


def _draft(
    need: Need,
    raw_text: str,
    skills: dict[int, s.Skill],
    regions: dict[str, str],
    dates: RequestDates,
) -> s.DraftLine:
    """Check quotes and catalog references, then run the same checks as submission.

    Args:
        need: Extracted facts about a line.
        raw_text: Source of the quotes.
        skills: Official catalog entries by database id.
        regions: Allowed staffing regions.
        dates: Calendar for resolving and checking the proposed period.

    Returns:
        An editable line, including a question only when information is missing.
    """
    from app.requests_data import missing_fields

    if not need.source_quote.strip() or need.source_quote not in raw_text:
        raise ValueError("Invalid source quote")
    matches = []
    seen = set()
    for match in need.skills:
        skill = skills[match.skill_id]
        if skill.category == "language" and (
            match.matched_from not in raw_text
            or not re.search(rf"\b{re.escape(skill.name)}\b", match.matched_from, re.I)
        ):
            continue
        if not match.matched_from.strip() or match.matched_from not in raw_text:
            raise ValueError("Invalid skill quote")
        if match.matched_from not in need.source_quote:
            continue
        if match.skill_id in seen:
            raise ValueError("Duplicate skill")
        seen.add(match.skill_id)
        matches.append(s.DraftSkill(name=skill.name, **match.model_dump()))

    start, end = _period(need, dates, raw_text)
    location = need.location_quote
    region = need.region_code if location and location.strip() and location in raw_text else None
    headcount = need.headcount
    if headcount is None and re.search(r"\b(?:someone|somebody)\b", need.source_quote, re.I):
        headcount = 1
    line = s.LineIn(
        label=need.label.strip(),
        headcount=headcount,
        fte=need.effort.fte(need.source_quote) if need.effort else None,
        start_date=start,
        end_date=end,
        region_code=region,
        remote_ok=need.remote_ok,
        skills=[s.LineSkillIn.model_validate(match.model_dump()) for match in matches],
    )
    _check_line(line, regions)
    missing = missing_fields(line)
    return s.DraftLine(
        **line.model_dump(exclude={"skills"}),
        skills=matches,
        source_quote=need.source_quote,
        missing_fields=missing,
        question=_question(line.label, missing),
        warning=dates.warning(start, end),
    )


def analyze(
    conn: Connection, body: s.AnalyzeIn, today: date, contract: ContractPeriod | None = None
) -> s.Analysis:
    """Extract editable staffing needs without creating a request.

    Args:
        conn: Read connection for the skill and region catalogs.
        body: Authorized request text and engagement context.
        today: Reference date shown in the application.
        contract: Inclusive bounds of the selected contract, absent for pre-sales.

    Returns:
        The title, grounded draft lines and model attribution.

    Raises:
        HTTPException: If the message is unclear or generation fails.
    """
    regions = _regions(conn)
    catalog = [
        {"skill_id": skill_id, "name": name, "category": category, "description": description}
        for skill_id, name, category, description in _reference_rows(
            conn, "SELECT skill_id, name, category, description FROM skills ORDER BY skill_id"
        )
    ]
    skills = {item["skill_id"]: s.Skill.model_validate(item) for item in catalog}
    schema = Extraction.model_json_schema()
    if skills:
        schema["$defs"]["SkillMatch"]["properties"]["skill_id"]["enum"] = list(skills)
    data = {
        "today": today.isoformat(),
        "contract_period": [day.isoformat() for day in contract] if contract else None,
        "engagement_type": body.engagement_type,
        "raw_text": body.raw_text,
        "regions": regions,
        "skills": catalog,
    }
    with completion("analyze_request", None, ANALYZE, data, Extraction, schema=schema) as (
        draft,
        ai,
    ):
        if not draft.lines or not draft.title.strip():
            raise HTTPException(422, "Describe the staffing need and try again.")
        dates = RequestDates(today, contract)
        lines = [_draft(need, body.raw_text, skills, regions, dates) for need in draft.lines]
        return s.Analysis(title=draft.title.strip(), lines=lines, ai=ai)


def _move(current: date | None, change: Offset | date | None) -> date | None:
    """Apply one absolute date or signed interval to a boundary.

    Args:
        current: Date stored on the line.
        change: Extracted edit, if any.

    Returns:
        The proposed boundary.

    Raises:
        HTTPException: If a relative edit has no reference date.
    """
    if change is None:
        return current
    if isinstance(change, date):
        return change
    if current is None:
        raise HTTPException(422, "Give an explicit date for a missing boundary.")
    return current + change.delta()


def _diff(
    line: s.RequestLine, edit: Edit, regions: dict[str, str], text: str, dates: RequestDates
) -> list[s.FieldChange]:
    """Compute one line's changes from the current values, never from model-supplied totals.

    Args:
        line: Current request line.
        edit: Requested operations on that line.
        regions: Allowed staffing regions.
        text: User instructions supporting the proposed changes.
        dates: Calendar for absolute dates in the change request.

    Returns:
        The changed fields only, with ISO dates and lowercase booleans.

    Raises:
        HTTPException: If the change is ambiguous or infeasible.
    """
    first = edit.shift if edit.shift is not None else edit.start_date
    last = edit.end_date
    absolute_start = first if isinstance(first, date) else None
    absolute_end = last if isinstance(last, date) else None
    if absolute_start or absolute_end:
        start, end = dates.resolve(absolute_start, absolute_end, text)
        if (absolute_start and not start) or (absolute_end and not end):
            raise HTTPException(422, "Give the exact dates for the change or enter them manually.")
        first, last = start or first, end or last

    if edit.shift is not None:
        if edit.start_date is not None or edit.end_date is not None:
            raise HTTPException(422, "Clarify whether to move the period or change its dates.")
        if line.start_date is None or line.end_date is None:
            raise HTTPException(422, "Set both dates before shifting a period.")
        start = _move(line.start_date, first)
        end = start + (line.end_date - line.start_date)
    else:
        start = _move(line.start_date, first)
        end = _move(line.end_date, last)

    count = edit.headcount if edit.headcount is not None else line.headcount
    if edit.headcount_delta is not None:
        if edit.headcount is not None or line.headcount is None:
            raise HTTPException(422, "Specify the new total number of people.")
        count = line.headcount + edit.headcount_delta

    fte = edit.effort.fte(text) if edit.effort else line.fte
    if edit.effort and fte is None:
        raise HTTPException(422, "Specify the new allocation per person.")
    proposed = s.LineIn(
        label=line.label,
        start_date=start,
        end_date=end,
        fte=fte,
        headcount=count,
        region_code=edit.region_code if edit.region_code is not None else line.region_code,
        remote_ok=edit.remote_ok if edit.remote_ok is not None else line.remote_ok,
        skills=[],
    )
    _check_line(proposed, regions)
    changes = []
    for field in FIELDS:
        before = getattr(line, field)
        after = getattr(proposed, field)
        if before != after:
            changes.append(
                s.FieldChange(
                    line_id=line.line_id,
                    line_label=line.label,
                    field=field,
                    before=_display(before),
                    after=_display(after),
                )
            )
    return changes


def _display(value: date | float | int | str | None) -> str | None:
    """Serialize a diff value without adding JSON quotes around strings or dates."""
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def plan_change(
    conn: Connection,
    detail: s.RequestDetail,
    text: str,
    today: date,
    contract: ContractPeriod | None = None,
) -> tuple[list[s.FieldChange], s.AiMeta]:
    """Propose changes to the current request without touching assignments.

    Args:
        conn: Read connection for valid region codes.
        detail: Current authorized request, including any previous edits.
        text: Change requested by the account lead.
        today: Reference date shown in the application.
        contract: Inclusive bounds of the selected contract, absent for pre-sales.

    Returns:
        A reviewable set of changes and its model attribution.

    Raises:
        HTTPException: If no unambiguous change can be drafted.
    """
    regions = _regions(conn)
    lines = {line.line_id: line for line in detail.lines}
    data = {
        "today": today.isoformat(),
        "contract_period": [day.isoformat() for day in contract] if contract else None,
        "change": text,
        "title": detail.title,
        "regions": regions,
        "lines": [
            line.model_dump(mode="json", include={"line_id", "label", "skills", *FIELDS})
            for line in detail.lines
        ],
    }
    with completion("plan_change", detail.request_id, CHANGE, data, Plan) as (plan, ai):
        dates = RequestDates(today, contract)
        changes = []
        for edit in plan.edits:
            # Popping also rejects two incompatible edits to the same line.
            line = lines.pop(edit.line_id)
            changes.extend(_diff(line, edit, regions, text, dates))
        if not changes:
            raise HTTPException(422, "Specify which line should change and give its new values.")
        return changes, ai
