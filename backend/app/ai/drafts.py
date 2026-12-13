"""Turn Mistral's reading of a staffing request into editable lines and field changes."""

import re
from datetime import date
from typing import LiteralString

from fastapi import HTTPException
from psycopg import Connection, Error

from app.ai.client import completion
from app.ai.intents import (
    DateChange,
    DateMention,
    Edit,
    Extraction,
    Need,
    NewPeriod,
    Offset,
    Plan,
    RelativeDay,
    quoted,
    with_trailing_year,
)
from app.api import schemas as s
from app.request_dates import CalendarDay, ContractPeriod, RequestDates, duration_end, move_date

EXTRACTION_RULES = """
For each affected line copy a contiguous source_quote from the current user message.
Include its staffing and scheduling words. Each date, duration, offset and effort must
cite its own short, exact quote inside that line's source_quote. Never cite reference
data or another phase. Use null for missing or ambiguous values.

Extract Gregorian month and day. Copy the day alone to day_quote if written in words
(including numerals like 五). Otherwise day_quote is null. For an approximate
date or a month alone, keep the month and year but set day and day_quote to null.
Ordering alone ("before delivery") gives no date. Never infer a day from the contract.
Copy an explicit year or relative year phrase to year_quote. Use an integer for a
written year and previous, current or next for a relative calendar year. Interpret
these words in the user's language. Never calculate a year. Without a stated year,
both year and year_quote must be null. Keep the year phrase in the date quote.
Example: "12 mai" gives {"quote":"12 mai","month":5,"day":12,"day_quote":null,
"year":null,"year_quote":null}, even when today and the contract are in the same year.
Example: "early June next year" gives {"quote":"early June next year","month":6,
"day":null,"day_quote":null,"year":"next","year_quote":"next year"}.
For a range with a shared month, use its month number for BOTH dates but copy
each endpoint literally. Never expand a quote with missing words. Examples:
"du 3 au 20 mai 2028": start quote="3", month=5, day=3, year=null.
End quote="20 mai 2028", month=5, day=20, year=2028.
"June 7–18, 2027": start quote="June 7", end quote="18, 2027", both month=6.
Do not guess ambiguous numeric dates such as 03/04.

For effort per person, distinguish full_time, half_time and unquantified part_time.
For these named units leave amount null. Unquantified part time never implies half time.
Quote just the allocation, excluding dates and headcount. Keep the original amount and unit:
60% means 60 percent, three days a week means 3 days_per_week, a one-hour workshop
means 1 hours. Use fte only for explicitly stated FTE fractions.
Use only listed region codes. Remote means other staffing regions are explicitly acceptable.
"""

ANALYZE = (
    """Extract a short project title and one line per distinct staffing need, in order.
Summarize the project and each line in English. Return no lines if there is no
staffing need. Separate phases with different dates or staffing.
A request for a single person, including a singular indefinite pronoun, has headcount 1.
Leave genuinely unspecified headcounts null.
Start source_quote at the beginning of each task clause, including a leading
"For <task>," or "Pour <task>," before the staffing details.
Carry a shared project region across phases unless another is stated. Copy the exact
location words (city, country, region) from raw_text into location_quote. A customer
name is never location evidence. Without a location both location_quote and region_code
must be null. NA means North America. Default remote_ok to false.
Repeat the start date as end_date only for a single-day event. For a duration
from a known start, use duration and leave end_date null. A week of work starting
on a given Monday lasts one week. Quote the number and its unit together. Keep
days, weeks and months in their ORIGINAL unit, never convert or calculate dates.
"deux mois" -> {"quote":"deux mois","amount":2,"unit":"months"}.
Do not estimate vague durations ('a few weeks', 'quelques semaines') or treat days
per week as a duration. Use null unless one exact duration is given.
Use symbolic anchors for relative dates. Quote the original words, never a calculated
date. "today" -> {"quote":"today","anchor":"today"}, "lundi prochain" ->
{"quote":"lundi prochain","anchor":"next_monday"}. Examples:
- Two weeks from next Tuesday: start_date uses next_tuesday, duration is two weeks,
  end_date is null. A one-hour workshop next Tuesday uses next_tuesday for BOTH dates.
- For work spanning next week, set BOTH dates to
  {"quote":"next week","anchor":"next_workweek"} and duration to null.
- An unspecified day ("sometime next week", "midweek", "un jour à préciser")
  leaves both dates null. Ignore scheduling discussions and bare weekdays.
Map each distinct task to the most specific catalog skill. Do not add related
skills unless the text separately requests that work. For each skill,
first copy the entire supporting clause verbatim from source_quote into context_quote.
Include the words leading into the skill and the words that follow it. Then select
a shorter substring of this clause for matched_from. Keep attached prepositions,
articles, inflections and punctuation. Never translate or rephrase either excerpt.
Example for "Necesitamos dos personas para impartir formación en Madrid.":
label="Training delivery",
context_quote="Necesitamos dos personas para impartir formación en Madrid.",
matched_from="impartir formación".
Do not transfer specialist delivery skills to preparatory discovery unless explicitly
requested. Never infer language or industry skills from a location or the language of
the message. A language skill requires an explicit proficiency request. Cite the
language itself in matched_from, separately from any location.
Use required=false for preferences. Levels: 1 working, 2 experienced, 3 expert. Default to 1.
"""
    + EXTRACTION_RULES
)

CHANGE = (
    """Extract only the requested edits from change, once per affected line_id.
The change can be in a different language from the stored lines. Match the target by
meaning. Leave unchanged fields null. An explicit whole-request change affects all
lines. When several lines share an instruction, repeat the same verbatim source_quote
for each edit with all names and conjunctions intact. For a named phase, only edit
that phase. Omit lines mentioned solely to exclude them or leave them unchanged.
Match discovery, scoping or cadrage to preparatory work, separate from delivery.
Keep an approximate month as a date with day=null so the reviewer can clarify it.
For other unclear targets or unsupported changes return an empty edits list.
Do not estimate vague quantities. Return no edits for ambiguous or conflicting
instructions. Never silently drop part of a requested change.
For each phase, read all sentences, including any deadline. Match a reference to
implementation or delivery to the main work when the other phase is preparatory.
Use dates=null when the schedule does not change. Otherwise choose ONE operation:
- Two new boundaries ALWAYS use start_date and end_date together, without action.
  Dates describing the original period are not new boundaries.
- For one new date or offset, use action and target. Read any constraint first:
  Preserving DURATION always means move_period, even with a staffing change.
  Keep both the new staffing and the new start in that edit.
  Preserving the END of this phase means start_only.
  A new deadline, extension, shortening or change of finish means end_only.
  Otherwise a new start or moving a phase earlier or later means move_period.
  "Démarrer le 5 mai. On garde l'échéance." -> start_only.
  "Démarrer le 5 mai. On garde la durée." -> move_period.
  "Move delivery earlier" -> move_period, "finish earlier" -> end_only.
  "Avancer la réalisation" -> move_period, "finir plus tôt" -> end_only.
  "Start one week later, same deadline" -> start_only.
  Preserving another phase or the contract never fixes this phase's end.
Use DateMention for a target day and month. Never convert a target date to an offset.
For any relative change use Offset. Copy the count and unit including adjacent
direction words. Never compute the new date. Keep the original days, weeks or months.
Use a POSITIVE amount. For postponing, moving back by a duration or extending,
direction is "later". For bringing forward or shortening it is "earlier".
For an ambiguous direction return no edits.
Examples of dates:
"reschedule for 4–18 May" -> {
  "start_date":{"quote":"4","month":5,"day":4,"day_quote":null,"year":null,"year_quote":null},
  "end_date":{"quote":"18 May","month":5,"day":18,"day_quote":null,"year":null,"year_quote":null}}
"start June 5 next year, same duration" ->
{"action":"move_period","target":{"quote":"June 5 next year",
"month":6,"day":5,"day_quote":null,"year":"next","year_quote":"next year"}}
"one week later" -> {"action":"move_period","target":{"quote":"one week later",
"amount":1,"unit":"weeks","direction":"later"}}
"push back by two weeks" -> {"action":"move_period","target":{"quote":"back by two weeks",
"amount":2,"unit":"weeks","direction":"later"}}
Use headcount for a new total, headcount_delta for people added or removed.
Use effort only for an explicitly specified new allocation per person.
"""
    + EXTRACTION_RULES
)

FIELDS = ("start_date", "end_date", "fte", "headcount", "region_code", "remote_ok")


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


def _question(
    label: str, missing: list[str], first: CalendarDay | None, last: CalendarDay | None
) -> str | None:
    """Ask about exactly the fields reported by the submission rules."""
    if not missing:
        return None
    names = {"fte": "allocation", "region_code": "region", "headcount": "number of people"}
    for boundary, mention in (("start", first), ("end", last)):
        if mention and mention.day is None:
            names[f"{boundary} date"] = f"exact {boundary} day in {mention.month_label()}"
    fields = [names.get(field.lower(), field.lower().replace("_", " ")) for field in missing]
    subject = fields[0] if len(fields) == 1 else f"{', '.join(fields[:-1])} and {fields[-1]}"
    return f"Could you confirm the {subject} for {label}?"


def _date_mentions(
    first: DateMention | RelativeDay | Offset | None,
    last: DateMention | RelativeDay | Offset | None,
    source: str,
    today: date,
) -> tuple[CalendarDay | None, CalendarDay | None]:
    """Read both date citations before resolving shared years and durations."""
    mentions = (DateMention, RelativeDay)
    start = first.read(source, today) if isinstance(first, mentions) else None
    end = last.read(source, today, last=True) if isinstance(last, mentions) else None
    # In "22 au 26 février", the model may expand "22" into a non-verbatim "22 février".
    # Require both literal days side by side and the other endpoint's verified month.
    if not isinstance(first, DateMention) or not isinstance(last, DateMention):
        return start, end
    if first.month != last.month or not first.day or not last.day or bool(start) == bool(end):
        return start, end
    days = re.search(
        rf"(?<![\d/.-])(0?{first.day}(?:er|st|nd|rd|th)?)\s*(?:au|to|through|[-–—])\s*"
        rf"(0?{last.day})(?![\d/-])",
        source,
        re.IGNORECASE,
    )
    if days:
        # Drop only the other day and separator, so "2 to 4 people" cannot supply a month.
        if not start:
            start = first.read(source[: days.end(1)] + source[days.end() :], today)
        else:
            end = last.read(source[: days.start()] + source[days.start(2) :], today, last=True)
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

    if not quoted(need.source_quote, raw_text):
        raise ValueError("Invalid source quote")
    matches = []
    seen = set()
    for match in need.skills:
        skill = skills[match.skill_id]
        # A broader quote cannot override a phrase borrowed from another phase.
        if quoted(match.matched_from, raw_text) and match.matched_from not in need.source_quote:
            continue
        # A broader fallback clause may describe only the country of the project.
        if skill.category == "language":
            phrase = match.matched_from
            location = need.location_quote or ""
            if (
                not quoted(phrase, need.source_quote)
                or phrase in location
                or location in phrase.split()
            ):
                continue
        evidence = match.evidence(need.source_quote)
        if evidence is None:
            raise ValueError("Invalid skill quote")
        if match.skill_id in seen:
            raise ValueError("Duplicate skill")
        seen.add(match.skill_id)
        matches.append(
            s.DraftSkill(
                skill_id=skill.skill_id,
                name=skill.name,
                required=match.required,
                min_level=match.min_level,
                matched_from=evidence,
            )
        )

    source = with_trailing_year(need.source_quote, raw_text)
    first, last = _date_mentions(need.start_date, need.end_date, source, dates.today)
    # A one-hour event sometime next week must not consume one hour on all five days.
    whole_week = any(
        isinstance(bound, RelativeDay) and bound.anchor == "next_workweek"
        for bound in (need.start_date, need.end_date)
    )
    if whole_week and need.effort and need.effort.unit in ("hours", "minutes"):
        first = last = None
    start, end = dates.resolve(first, last)
    if start and need.end_date is None and need.duration and need.duration.supported(source):
        end = duration_end(start, need.duration.amount, need.duration.unit)
    region = need.region_code if quoted(need.location_quote, raw_text) else None
    line = s.LineIn(
        label=need.label.strip(),
        headcount=need.headcount,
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
        source_quote=source,
        missing_fields=missing,
        question=_question(line.label, missing, first, last),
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


def _move(
    current: date | None, change: Offset | DateMention | None, absolute: date | None, source: str
) -> date | None:
    """Apply one verified boundary edit. An unsupported change blocks the whole proposal."""
    if change is None:
        return current
    if isinstance(change, DateMention):
        if absolute is None:
            raise HTTPException(422, "Give the exact dates for the change or enter them manually.")
        return absolute
    if not change.supported(source):
        raise HTTPException(422, "Specify how much earlier or later, in days, weeks or months.")
    if current is None:
        raise HTTPException(422, "Give an explicit date for a missing boundary.")
    amount = change.amount if change.direction == "later" else -change.amount
    return move_date(current, amount, change.unit)


def _changed_period(
    line: s.RequestLine, edit: Edit, dates: RequestDates, source: str
) -> tuple[date | None, date | None]:
    """A shift preserves the stored duration. Otherwise either endpoint can move."""
    if edit.dates is None:
        return line.start_date, line.end_date
    change = edit.dates
    if isinstance(change, NewPeriod):
        first, last = change.start_date, change.end_date
    elif change.action == "end_only":
        first, last = None, change.target
    else:
        first, last = change.target, None
    start_day, end_day = _date_mentions(first, last, source, dates.today)
    for mention in (start_day, end_day):
        if mention and mention.day is None:
            raise HTTPException(422, f"Specify the exact day in {mention.month_label()}.")
    start, end = dates.resolve(start_day, end_day)
    start = _move(line.start_date, first, start, source)
    if isinstance(change, DateChange) and change.action == "move_period":
        if start is None or line.start_date is None or line.end_date is None:
            raise HTTPException(422, "Set both dates before shifting a period.")
        return start, start + (line.end_date - line.start_date)
    return start, _move(line.end_date, last, end, source)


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
    source = edit.source_quote
    if not quoted(source, text):
        raise ValueError("Invalid change quote")
    start, end = _changed_period(line, edit, dates, with_trailing_year(source, text))

    count = edit.headcount if edit.headcount is not None else line.headcount
    if edit.headcount_delta is not None:
        if edit.headcount is not None or line.headcount is None:
            raise HTTPException(422, "Specify the new total number of people.")
        count = line.headcount + edit.headcount_delta

    fte = edit.effort.fte(source) if edit.effort else line.fte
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
