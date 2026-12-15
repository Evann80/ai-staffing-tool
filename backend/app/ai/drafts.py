"""Turn Mistral's reading of a staffing request into editable lines and field changes."""

import re
from datetime import date
from typing import LiteralString

from fastapi import HTTPException
from psycopg import Connection, Error

from app import flow
from app.ai.client import completion
from app.ai.draft_prompts import ANALYZE, ANSWER, CHANGE
from app.ai.intents import (
    AfterToday,
    ChangeTarget,
    DateChange,
    DateMention,
    Edit,
    Extraction,
    Need,
    NewDuration,
    NewPeriod,
    Offset,
    Plan,
    RelativeDay,
    Reply,
    SkillChange,
    quoted,
    sentences_quoted,
    single_spaced,
    with_trailing_year,
)
from app.api import schemas as s
from app.request_dates import CalendarDay, ContractPeriod, RequestDates, duration_end, move_date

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


def _day_pattern(mention: DateMention) -> str:
    """Match the literal word for a day or its numeric form inside a compact range."""
    if mention.day_quote and not any(c.isdecimal() for c in mention.day_quote):
        return re.escape(mention.day_quote)
    return rf"0?{mention.day}(?:er|st|nd|rd|th|\.)?"


def _date_mentions(
    first: ChangeTarget | None, last: ChangeTarget | None, source: str, today: date
) -> tuple[CalendarDay | None, CalendarDay | None]:
    """Read both date citations before resolving shared years and durations."""
    start = first.read(source, today) if first and not isinstance(first, Offset) else None
    end = last.read(source, today, last=True) if last and not isinstance(last, Offset) else None
    # In "22 au 26 février", the model may expand "22" into a non-verbatim "22 février".
    # Require both literal days side by side and the other endpoint's verified month.
    if not isinstance(first, DateMention) or not isinstance(last, DateMention):
        return start, end
    if first.month != last.month or not first.day or not last.day or bool(start) == bool(end):
        return start, end
    ranges = re.finditer(
        rf"(?<![\w/.-])({_day_pattern(first)})\s*(?:[^\W\d_]+(?:\s+[^\W\d_]+)?|[-–—])\s*"
        rf"({_day_pattern(last)})(?![\w/-])",
        source,
        re.IGNORECASE,
    )
    bound, group = (first, 1) if start else (last, 2)
    excerpt = bound.excerpt(source)
    for days in ranges:
        # Match the verified month at this occurrence, including articles before the day.
        index = excerpt.find(days[group])
        if index < 0 or not source.startswith(excerpt, days.start(group) - index):
            continue
        if not start:
            start = first.read(
                source[: days.end(1)] + source[days.end() :], today, shared_month=True
            )
        else:
            end = last.read(
                source[: days.start()] + source[days.start(2) :],
                today,
                last=True,
                shared_month=True,
            )
        if start and end:
            break
    return start, end


def _line_evidence(need: Need, lines: list[Need], raw_text: str) -> Need:
    """Recover verbatim evidence omitted from a line without changing the model's choices."""
    if need.region_code and need.location_quote is None:
        # A shared project location may only be quoted on the first line.
        locations = {
            line.region_code: line.location_quote
            for line in lines
            if quoted(line.location_quote, raw_text)
        }
        if locations.keys() == {need.region_code}:
            need = need.model_copy(update={"location_quote": locations[need.region_code]})

    # A task or measurement may introduce the line just before the first comma.
    phrases = [skill.matched_from for skill in need.skills]
    phrases.extend(value.quote for value in (need.duration, need.effort) if value)
    for phrase in phrases:
        if not phrase.strip() or any(phrase in line.source_quote for line in lines):
            continue
        match = re.search(
            re.escape(phrase) + r"\s*[,，、:–—]\s*" + re.escape(need.source_quote), raw_text
        )
        if match:
            return need.model_copy(update={"source_quote": match[0]})
    return need


def _draft(
    need: Need,
    raw_text: str,
    skills: dict[int, s.Skill],
    regions: dict[str, str],
    dates: RequestDates,
    *,
    alone: bool,
) -> s.DraftLine:
    """Check quotes and catalog references, then run the same checks as submission.

    Args:
        need: Extracted facts about a line.
        raw_text: Source of the quotes.
        skills: Official catalog entries by database id.
        regions: Allowed staffing regions.
        dates: Calendar for resolving and checking the proposed period.
        alone: Whether this is the only need of the message.

    Returns:
        An editable line, including a question only when information is missing.
    """
    from app.requests_data import missing_fields

    if not quoted(need.source_quote, raw_text):
        raise ValueError("Invalid source quote")
    # A phase cannot borrow facts from another one. A single need owns the whole message,
    # because people often write the dates or the allocation in a later paragraph.
    scope = raw_text if alone else need.source_quote
    matches = []
    seen = set()
    for match in need.skills:
        skill = skills[match.skill_id]
        # A broader quote cannot override a phrase borrowed from another phase.
        if quoted(match.matched_from, raw_text) and match.matched_from not in scope:
            continue
        # A broader fallback clause may describe only the country of the project.
        if skill.category == "language":
            phrase = match.matched_from
            location = need.location_quote or ""
            if not quoted(phrase, scope) or phrase in location or location in phrase.split():
                continue
        evidence = match.evidence(scope)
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

    source = with_trailing_year(scope, raw_text)
    start_date, end_date, duration = need.start_date, need.end_date, need.duration
    first, last = _date_mentions(start_date, end_date, source, dates.today)
    if duration and source.count(duration.quote) == 1:
        # A single count cannot be both the wait until the start and the length of work.
        if isinstance(start_date, AfterToday) and start_date.after_today == duration:
            duration = None
            if end_date == start_date:
                last = end_date = None
        elif first and isinstance(end_date, AfterToday) and end_date.after_today == duration:
            last = None
    # A one-hour event sometime next week must not consume one hour on all five days.
    whole_week = any(
        isinstance(bound, RelativeDay) and bound.anchor == "next_workweek"
        for bound in (start_date, end_date)
    )
    single_session = need.effort is not None and need.effort.single_session
    if whole_week and single_session:
        first = last = None
    start, end = dates.resolve(first, last)
    start_quote = None
    if start and start_date:
        start_quote = (
            start_date.after_today.quote if isinstance(start_date, AfterToday) else start_date.quote
        )
    count = duration.whole_units(source, start_quote=start_quote, start=start) if duration else None
    mismatch = None
    if start and duration and count:
        calculated = duration_end(start, count, duration.unit)
        # A single cited day cannot override a stated length by being returned twice.
        repeated_start = (
            (start == end or start_date == end_date)
            and start_quote
            and source.count(start_quote) == 1
        )
        if end is None or repeated_start:
            if end is None and last:
                mismatch = (
                    "The exact end date was unclear. Check the date calculated "
                    "from the stated duration."
                )
            elif end and calculated < end:
                mismatch = "Only the week was specified. Check which days were intended."
            end = calculated
        elif end != calculated:
            mismatch = (
                f"Check the end date. The stated duration “{duration.quote}” "
                f"would end on {calculated} using the staffing calendar."
            )
    elif single_session and end_date is None and duration is None:
        end = start
    region = need.region_code if quoted(need.location_quote, raw_text) else None
    line = s.LineIn(
        label=need.label.strip(),
        headcount=need.headcount,
        fte=need.effort.fte(scope) if need.effort else None,
        start_date=start,
        end_date=end,
        region_code=region,
        remote_ok=need.remote_ok,
        skills=[s.LineSkillIn.model_validate(match.model_dump()) for match in matches],
    )
    _check_line(line, regions)
    missing = missing_fields(line)
    question = _question(line.label, missing, first, last)
    if question and start is None and end is None and duration and count:
        unit = duration.unit.removesuffix("s") if count == 1 else duration.unit
        question += f" The requested duration is {count} {unit}."
    return s.DraftLine(
        **line.model_dump(exclude={"skills"}),
        skills=matches,
        source_quote=with_trailing_year(need.source_quote, raw_text),
        missing_fields=missing,
        question=question,
        warning=" ".join(filter(None, [mismatch, dates.warning(start, end)])) or None,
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
        text = single_spaced(body.raw_text)
        needs = [_line_evidence(need, draft.lines, text) for need in draft.lines]
        alone = len(needs) == 1
        lines = [_draft(need, text, skills, regions, dates, alone=alone) for need in needs]
        # Keep the writer's order even if the model sorts the phases chronologically.
        lines.sort(key=lambda line: text.index(line.source_quote))
        return s.Analysis(title=draft.title.strip(), lines=lines, ai=ai)


def _move(
    current: date | None,
    change: ChangeTarget | None,
    absolute: date | None,
    source: str,
    *,
    inclusive_end: bool = False,
) -> date | None:
    """Apply one verified boundary edit. An unsupported change blocks the whole proposal."""
    if change is None:
        return current
    if not isinstance(change, Offset):
        if absolute is None:
            raise HTTPException(422, "Give the exact dates for the change or enter them manually.")
        return absolute
    amount = change.signed_units(source)
    if amount is None:
        raise HTTPException(422, "Specify how much earlier or later, in days, weeks or months.")
    if current is None:
        raise HTTPException(422, "Give an explicit date for a missing boundary.")
    return move_date(current, amount, change.unit, inclusive_end=inclusive_end)


def _changed_period(
    line: s.RequestLine, edit: Edit, dates: RequestDates, source: str
) -> tuple[date | None, date | None]:
    """A shift preserves the stored duration. Otherwise either endpoint can move."""
    if edit.dates is None:
        return line.start_date, line.end_date
    change = edit.dates
    if isinstance(change, NewPeriod):
        first, last = change.start_date, change.end_date
    elif isinstance(change, NewDuration):
        first, last = change.start_date, None
    elif change.action in {"end_only", "finish_keep_duration"}:
        first, last = None, change.target
    else:
        first, last = change.target, None
    if (
        edit.effort
        and edit.effort.single_session
        and any(
            isinstance(bound, RelativeDay) and bound.anchor == "next_workweek"
            for bound in (first, last)
        )
    ):
        raise HTTPException(422, "Specify the day of the session.")
    start_day, end_day = _date_mentions(first, last, source, dates.today)
    for mention in (start_day, end_day):
        if mention and mention.day is None:
            raise HTTPException(422, f"Specify the exact day in {mention.month_label()}.")
    start, end = dates.resolve(start_day, end_day)
    start = _move(line.start_date, first, start, source)
    if isinstance(change, NewDuration):
        length = change.total_duration
        start_quote = first.quote if start and isinstance(first, DateMention) else None
        count = length.whole_units(source, start_quote=start_quote, start=start)
        if not start or count is None:
            raise HTTPException(
                422, "Specify a start and the total duration in days, weeks or months."
            )
        return start, duration_end(start, count, length.unit)
    end = _move(line.end_date, last, end, source, inclusive_end=True)
    if isinstance(change, DateChange) and change.action in {
        "move_keep_duration",
        "finish_keep_duration",
    }:
        if start is None or end is None or line.start_date is None or line.end_date is None:
            raise HTTPException(422, "Set both dates before shifting a period.")
        length = line.end_date - line.start_date
        if change.action == "finish_keep_duration":
            return end - length, end
        return start, start + length
    return start, end


def _diff(
    line: s.RequestLine,
    edit: Edit,
    regions: dict[str, str],
    text: str,
    dates: RequestDates,
    question: str = "",
) -> list[s.FieldChange]:
    """Compute one line's changes from the current values, never from model-supplied totals.

    Args:
        line: Current request line.
        edit: Requested operations on that line.
        regions: Allowed staffing regions.
        text: User instructions supporting the proposed changes.
        dates: Calendar for absolute dates in the change request.
        question: Question the text replies to. A short "yes" agrees to values that only
            the question spells out, so they can be quoted from either one.

    Returns:
        The changed fields only, with ISO dates and lowercase booleans.

    Raises:
        HTTPException: If the change is ambiguous or infeasible.
    """
    source = edit.source_quote
    if not sentences_quoted(source, text):
        raise ValueError("Invalid change quote")
    # The separator prevents a quote or a year from running across the two messages.
    asked = f" | {question}" if question else ""
    # A preserved phase may be present with all fields null. It contributes no changes.
    start, end = _changed_period(line, edit, dates, with_trailing_year(source, text) + asked)

    count = edit.headcount if edit.headcount is not None else line.headcount
    if edit.headcount_delta is not None:
        if edit.headcount is not None or line.headcount is None:
            raise HTTPException(422, "Specify the new total number of people.")
        count = line.headcount + edit.headcount_delta

    fte = edit.effort.fte(source + asked) if edit.effort else line.fte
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
                    before=flow.diff_text(before),
                    after=flow.diff_text(after),
                )
            )
    return changes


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
            changes.extend(_diff(line, edit, regions, single_spaced(text), dates))
        if not changes:
            raise HTTPException(422, "Specify which line should change and give its new values.")
        return changes, ai


def _changed_skills(line: s.RequestLine, changes: list[SkillChange]) -> list[s.LineSkill]:
    """Apply the requested levels and priorities to the skills a line already lists.

    Args:
        line: Current request line.
        changes: New requirement of each affected skill. One step never leaves the scale.

    Returns:
        Every skill of the line, in the same order.

    Raises:
        KeyError: If the model names a skill that the line does not list.
    """
    levels = {name.lower(): level for level, name in s.SKILL_LEVELS.items()}
    skills = {skill.skill_id: skill.model_copy() for skill in line.skills}
    for change in changes:
        skill = skills[change.skill_id]
        if change.target in {"preferred", "required"}:
            skill.required = change.target == "required"
        elif change.target == "one_level_lower":
            skill.min_level = max(skill.min_level - 1, min(s.SKILL_LEVELS))
        elif change.target == "one_level_higher":
            skill.min_level = min(skill.min_level + 1, max(s.SKILL_LEVELS))
        else:
            skill.min_level = levels[change.target]
    return list(skills.values())


def _line_answer(
    line: s.RequestLine, changes: list[s.FieldChange], skills: list[s.LineSkill]
) -> s.LineAnswerIn:
    """Build a partial LineAnswerIn from validated changes on one line.

    Args:
        line: Target request line.
        changes: Validated field changes produced by _diff().
        skills: Skills of the line after the reply.

    Returns:
        A LineAnswerIn carrying only the changed fields.
    """
    payload: dict[str, object] = {"line_id": line.line_id}
    if skills != line.skills:
        payload["skills"] = [skill.model_dump(exclude={"name"}) for skill in skills]
    for change in changes:
        val = change.after
        if val is None:
            continue
        if change.field in {"start_date", "end_date"}:
            payload[change.field] = date.fromisoformat(val)
        elif change.field == "headcount":
            payload["headcount"] = int(val)
        elif change.field == "fte":
            payload["fte"] = float(val)
        elif change.field == "remote_ok":
            payload["remote_ok"] = val == "true"
        elif change.field == "region_code":
            payload["region_code"] = val
    return s.LineAnswerIn.model_validate(payload)


def answer_draft(
    conn: Connection,
    detail: s.RequestDetail,
    text: str,
    today: date,
    contract: ContractPeriod | None = None,
) -> s.AnswerDraft:
    """Read what an account lead's reply changes or postpones, without writing to the database.

    Args:
        conn: Read connection for valid region codes.
        detail: Current request awaiting information, including the pending question.
        text: Free-text reply typed by the account lead.
        today: Reference date shown in the application.
        contract: Inclusive bounds of the selected contract, absent for pre-sales.

    Returns:
        Proposed line updates and field diffs, or empty lists when no update is implied.
        `keep_open` tells that the lead will answer later. If the model is unavailable,
        nothing is proposed and the lead decides whether the reply answers the question.
    """
    if not text.strip():
        return s.AnswerDraft()
    regions = _regions(conn)
    lines = {line.line_id: line for line in detail.lines}
    pending = getattr(detail, "pending_question", None)
    question = pending.text if pending else None
    data = {
        "today": today.isoformat(),
        "contract_period": [day.isoformat() for day in contract] if contract else None,
        "pending_question": question,
        "reply": text,
        "title": detail.title,
        "regions": regions,
        "lines": [
            line.model_dump(mode="json", include={"line_id", "label", "skills", *FIELDS})
            for line in detail.lines
        ],
    }
    try:
        with completion("answer_draft", detail.request_id, ANSWER, data, Reply) as (reply, ai):
            dates = RequestDates(today, contract)
            all_changes: list[s.FieldChange] = []
            line_edits: list[s.LineAnswerIn] = []
            for edit in reply.edits:
                if edit.line_id not in lines:
                    continue
                line = lines.pop(edit.line_id)
                line_changes = _diff(
                    line, edit, regions, single_spaced(text), dates, single_spaced(question or "")
                )
                skills = _changed_skills(line, edit.skills)
                skill_changes = flow.skill_changes(line.line_id, line.label, line.skills, skills)
                if line_changes or skill_changes:
                    all_changes.extend(line_changes + skill_changes)
                    line_edits.append(_line_answer(line, line_changes, skills))
            return s.AnswerDraft(
                lines=line_edits, diff=all_changes, keep_open=reply.needs_more_time, ai=ai
            )
    except (HTTPException, Error, KeyError, ValueError):
        return s.AnswerDraft()
