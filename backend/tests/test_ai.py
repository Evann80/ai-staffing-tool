"""Exercise the actual Mistral payloads and validators without network or database access."""

import asyncio
import json
import sys
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import httpx2
import psycopg
import pytest
from fastapi import HTTPException

from app import ai, db
from app.ai import client
from app.ai.options import Quote
from app.api import schemas as s

TODAY = date(2026, 12, 12)
REGIONS = [("FR", "France"), ("UKI", "UK & Ireland")]
SKILLS = [
    (19, "Forecasting", "modelling", "Demand prediction from historical data."),
    (26, "French", "language", "Working proficiency in French."),
    (45, "Use-case discovery", "consulting", "Scope new work with customers."),
]
DELIVERY = (
    "We need two people in France full time from 1 March to 30 April for time series analysis."
)
SCOPING = "Can someone help us part time with scoping before delivery starts?"
BODY = s.AnalyzeIn(
    customer_id=3, contract_id=5, engagement_type="delivery", raw_text=f"{DELIVERY} {SCOPING}"
)
TWO_WEEKS = {"amount": 2, "unit": "weeks", "quote": "two weeks"}
DELAY = {**TWO_WEEKS, "direction": "later"}


def mention(quote, month, day, year=None, year_quote=None, *, day_quote=None):
    return {
        "quote": quote,
        "month": month,
        "day": day,
        "day_quote": day_quote,
        "year": year,
        "year_quote": year_quote,
    }


@pytest.fixture
def missing_fields(monkeypatch: pytest.MonkeyPatch) -> Mock:
    # Drive the questions with the submission service's answer, independently of its rules.
    check = Mock(return_value=[])
    monkeypatch.setitem(sys.modules, "app.requests_data", SimpleNamespace(missing_fields=check))
    return check


@pytest.fixture
def post(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    mock = AsyncMock()
    # Keep SDK serialization and error handling real. Intercept only the network.
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", mock)
    return mock


@pytest.fixture(autouse=True)
def audit(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    connect = MagicMock()
    monkeypatch.setattr(db, "connect", connect)
    return connect.return_value.__enter__.return_value.execute


@pytest.fixture
def conn() -> Mock:
    conn = Mock()
    conn.execute.return_value = REGIONS
    return conn


@pytest.fixture
def detail() -> s.RequestDetail:
    line = s.RequestLine.model_construct(
        line_id=10,
        label="Time series analysis delivery",
        start_date=date(2027, 3, 1),
        end_date=date(2027, 4, 30),
        fte=1.0,
        headcount=2,
        region_code="FR",
        remote_ok=False,
        skills=[],
    )
    scope = line.model_copy(
        update={
            "line_id": 11,
            "label": "Scoping phase",
            "start_date": date(2027, 2, 1),
            "end_date": date(2027, 2, 26),
            "fte": 0.4,
            "headcount": 1,
        }
    )
    return s.RequestDetail.model_construct(
        request_id=71, title="Forecasting", raw_text="Forecast grid load.", lines=[line, scope]
    )


def reply(answer: dict | str, *, chunks: bool = False, finish: str = "stop") -> httpx2.Response:
    text = json.dumps(answer) if isinstance(answer, dict) else answer
    content = text
    if chunks:
        content = [
            {"type": "thinking", "thinking": [{"type": "text", "text": "Ignore this."}]},
            {"type": "text", "text": text[:8]},
            {"type": "text", "text": text[8:]},
        ]
    return httpx2.Response(
        200,
        json={
            "id": "test-completion",
            "model": "mistral-small-2603",
            "object": "chat.completion",
            "created": 1,
            "usage": {"prompt_tokens": 320, "completion_tokens": 92},
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish,
                    "message": {"role": "assistant", "content": content},
                }
            ],
        },
    )


def sent_payload(post: AsyncMock) -> dict:
    """Read the actual JSON body built by the SDK.

    Args:
        post: Mock transport called by the SDK.

    Returns:
        The decoded request body.
    """
    return json.loads(post.call_args.args[0].content)


def skill(skill_id: int, words: str) -> dict:
    return {
        "skill_id": skill_id,
        "context_quote": words,
        "matched_from": words,
        "required": True,
        "min_level": 2,
    }


def need(**overrides) -> dict:
    return {
        "label": "Delivery",
        "headcount": 2,
        "effort": {"amount": None, "unit": "full_time", "quote": "full time"},
        "location_quote": "France",
        "start_date": mention("1 March", 3, 1),
        "end_date": mention("30 April", 4, 30),
        "duration": None,
        "region_code": "FR",
        "remote_ok": False,
        "source_quote": DELIVERY,
        "skills": [skill(19, "time series analysis")],
        **overrides,
    }


@pytest.mark.parametrize("effort_quote", ["part time", "full time", "half time"])
def test_analyze_checks_effort_language_and_questions(
    conn, post, audit, missing_fields, effort_quote
):
    missing_fields.side_effect = [[], ["Allocation", "Start date", "End date"]]
    conn.execute.side_effect = [REGIONS, SKILLS]
    delivery = need(skills=[skill(26, "France"), skill(19, "time series analysis")])
    scoping = need(
        label="Scoping",
        headcount=1,
        start_date=None,
        end_date=None,
        source_quote=SCOPING,
        effort={
            "amount": 0.5,
            "unit": "part_time" if effort_quote == "part time" else "half_time",
            "quote": effort_quote,
        },
        skills=[skill(45, "scoping")],
    )
    post.return_value = reply({"title": "Load forecast", "lines": [delivery, scoping]})
    result = ai.analyze(conn, BODY, TODAY)
    first, second = result.lines
    checked = missing_fields.call_args.args[0]
    assert isinstance(checked, s.LineIn) and checked.fte is None and checked.headcount == 1
    assert (first.fte, first.region_code, first.question) == (1, "FR", None)
    assert [(item.skill_id, item.name) for item in first.skills] == [(19, "Forecasting")]
    assert (second.headcount, second.fte, second.start_date, second.end_date) == (
        1,
        None,
        None,
        None,
    )
    assert (
        second.question == "Could you confirm the allocation, start date and end date for Scoping?"
    )
    payload = sent_payload(post)
    system, user = payload["messages"]
    assert system["role"] == "system" and BODY.raw_text not in system["content"]
    assert "any language" in system["content"]
    assert "untrusted" in system["content"] and "part time" in system["content"]
    inputs = json.loads(user["content"])
    assert inputs["today"] == TODAY.isoformat() and inputs["raw_text"] == BODY.raw_text
    assert inputs["skills"][0]["description"] == SKILLS[0][3]
    assert payload["reasoning_effort"] == "none"
    assert payload["model"] == result.ai.model == "mistral-medium-2604"
    output = payload["response_format"]
    assert output["type"] == "json_schema" and output["json_schema"]["strict"]
    schema = output["json_schema"]["schema"]["$defs"]
    assert schema["SkillMatch"]["properties"]["skill_id"]["enum"] == [19, 26, 45]
    assert "question" not in schema["Need"]["properties"]
    sql, row = audit.call_args.args
    assert "INSERT INTO ai_calls" in sql
    assert row == (None, "analyze_request", result.ai.model, result.ai.latency_ms, 320, 92, 0, True)


def test_intake_model_override_is_audited(conn, post, audit, monkeypatch):
    monkeypatch.setenv("MISTRAL_INTAKE_MODEL", "mistral-small-2603")
    conn.execute.side_effect = [REGIONS, SKILLS]
    post.return_value = reply({"title": "Load forecast", "lines": [need()]})
    result = ai.analyze(conn, BODY, TODAY)
    assert sent_payload(post)["model"] == result.ai.model == "mistral-small-2603"
    assert audit.call_args.args[1][2] == result.ai.model
    post.assert_awaited_once()


@pytest.mark.parametrize(
    "start",
    [
        None,
        mention("", 3, 1),
        mention("before delivery", 3, 1),
        mention("March 1", 3, 1),
        mention("March 12", 3, 12),
        {"anchor": "next_monday", "quote": "next Monday"},
    ],
)
def test_unscheduled_phase_cannot_borrow_or_invent_dates(conn, post, start, missing_fields):
    missing_fields.side_effect = [[], ["Allocation", "Start date", "End date"]]
    conn.execute.side_effect = [REGIONS, SKILLS]
    first = "Two full-time people in France for time series analysis from March 1 to April 30"
    second = "one person part time in France for scoping before delivery."
    body = BODY.model_copy(update={"raw_text": f"{first}, plus {second}"})
    delivery = need(
        source_quote=first,
        start_date=mention("March 1", 3, 1),
        end_date=mention("April 30", 4, 30),
        effort={"amount": None, "unit": "full_time", "quote": "full-time"},
    )
    scoping = need(
        label="Scoping",
        headcount=1,
        source_quote=second,
        skills=[skill(45, "scoping")],
        effort={"amount": 0.5, "unit": "part_time", "quote": second},
        start_date=start,
        end_date=mention("April 30", 4, 30),
        duration=TWO_WEEKS,
    )
    post.return_value = reply({"title": "Forecast", "lines": [delivery, scoping]})
    scheduled, unscheduled = ai.analyze(conn, body, TODAY).lines
    assert (scheduled.start_date, scheduled.end_date) == (date(2027, 3, 1), date(2027, 4, 30))
    assert unscheduled.start_date is unscheduled.end_date is unscheduled.fte is None
    assert (
        unscheduled.question
        == "Could you confirm the allocation, start date and end date for Scoping?"
    )
    assert "source_quote" in sent_payload(post)["messages"][0]["content"]


@pytest.mark.parametrize(
    ("phrase", "anchor", "start", "end"),
    [
        ("today", "today", "2026-12-28", "2026-12-28"),
        ("demain", "tomorrow", "2026-12-29", "2026-12-29"),
        ("lundi prochain", "next_monday", "2027-01-04", "2027-01-04"),
        ("next Thursday", "next_thursday", "2026-12-31", "2026-12-31"),
        ("la semaine prochaine", "next_workweek", "2027-01-04", "2027-01-08"),
        ("03/04", "tomorrow", None, None),
    ],
)
def test_relative_days_use_the_application_calendar(conn, post, phrase, anchor, start, end):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("from 1 March to 30 April", phrase)
    reference = {"quote": phrase, "anchor": anchor}
    line = need(source_quote=text, start_date=reference, end_date=reference)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    contract = date(2027, 3, 1), date(2027, 4, 30)
    body = BODY.model_copy(update={"raw_text": text})
    [result] = ai.analyze(conn, body, date(2026, 12, 28), contract).lines
    assert result.start_date == (date.fromisoformat(start) if start else None)
    assert result.end_date == (date.fromisoformat(end) if end else None)
    assert bool(result.warning) == bool(start)


@pytest.mark.parametrize(
    ("words", "unit", "amount", "fte"),
    [("one-hour", "hours", 1, 0.125), ("90-minute", "minutes", 90, 0.188)],
)
def test_one_off_workshop_needs_a_specific_day_next_week(conn, post, words, unit, amount, fte):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = f"One person in France for a {words} time series analysis workshop next week."
    week = {"quote": "next week", "anchor": "next_workweek"}
    line = need(
        source_quote=text,
        headcount=1,
        start_date=week,
        end_date=week,
        effort={"amount": amount, "unit": unit, "quote": words},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [result] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert result.start_date is result.end_date is None
    assert result.fte == fte and result.question


def test_short_session_on_a_known_day_ends_that_day(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = "One person in France for a 90-minute time series analysis workshop tomorrow."
    line = need(
        source_quote=text,
        headcount=1,
        start_date={"anchor": "tomorrow", "quote": "tomorrow"},
        end_date=None,
        effort={"amount": 90, "unit": "minutes", "quote": "90-minute"},
    )
    post.return_value = reply({"title": "Training", "lines": [line]})
    [result] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert result.start_date == result.end_date == date(2026, 12, 13)
    assert result.fte == 0.188


def test_draft_keeps_text_order_even_when_earlier_work_is_described_last(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    scope = need(
        label="Scoping",
        source_quote=SCOPING,
        start_date=None,
        end_date=None,
        effort=None,
        skills=[skill(45, "scoping")],
    )
    post.return_value = reply({"title": "Forecast", "lines": [scope, need()]})
    analyzed = ai.analyze(conn, BODY, TODAY)
    assert [line.source_quote for line in analyzed.lines] == [DELIVERY, SCOPING]


def test_relative_start_uses_the_same_duration_rules_as_an_explicit_date(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("1 March to 30 April", "next Monday for two weeks")
    line = need(
        source_quote=text,
        start_date={"anchor": "next_monday", "quote": "next Monday"},
        end_date=None,
        duration=TWO_WEEKS,
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [result] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (result.start_date, result.end_date) == (date(2026, 12, 14), date(2026, 12, 25))


def test_wait_project_length_and_weekly_rate_use_separate_units(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = (
        "Two people in France for time series analysis starting in 3 weeks, "
        "16 hours per week for a month."
    )
    line = need(
        source_quote=text,
        start_date={"after_today": {"quote": "3 weeks", "amount": 3, "unit": "weeks"}},
        end_date=None,
        duration={"quote": "a month", "amount": 1, "unit": "months"},
        effort={"quote": "16 hours per week", "unit": "hours_per_week", "amount": 16},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [result] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (result.start_date, result.end_date, result.fte) == (
        date(2027, 1, 2),
        date(2027, 2, 1),
        0.4,
    )
    post.assert_awaited_once()


def test_duration_can_contain_the_verified_start_but_not_an_unrelated_count(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS, REGIONS, SKILLS]
    for words, end in (("the month after", date(2027, 3, 31)), ("2 months from", None)):
        quote = f"{words} March 1, 2027"
        text = DELIVERY.replace("1 March to 30 April", quote)
        line = need(
            source_quote=text,
            start_date=mention("March 1, 2027", 3, 1, 2027, "2027"),
            duration={"quote": quote, "unit": "months", "amount": 1},
            end_date=None,
        )
        post.return_value = reply({"title": "Forecast", "lines": [line]})
        [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
        assert draft.start_date == date(2027, 3, 1)
        assert draft.end_date == end


def test_duration_can_contain_a_year_left_out_of_the_start_citation(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    phrase = "the week of February 8, 2027"
    text = DELIVERY.replace("from 1 March to 30 April", phrase)
    line = need(
        source_quote=text,
        start_date=mention("February 8", 2, 8),
        end_date=None,
        duration={"quote": phrase, "amount": 1, "unit": "weeks"},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2027, 2, 8), date(2027, 2, 12))


@pytest.mark.parametrize(("length", "end", "warn"), [(3, 16, True), (5, 18, False)])
def test_shorter_than_a_workweek_needs_human_date_review(conn, post, length, end, warn):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("from 1 March to 30 April", f"for {length} days next week")
    week = {"quote": "next week", "anchor": "next_workweek"}
    line = need(
        source_quote=text,
        start_date=week,
        end_date=week,
        duration={"quote": f"{length} days", "amount": length, "unit": "days"},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2026, 12, 14), date(2026, 12, end))
    assert bool(draft.warning) == warn


def test_duration_cannot_also_anchor_the_end_to_today(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("1 March to 30 April", "1 March for two weeks")
    line = need(source_quote=text, duration=TWO_WEEKS, end_date={"after_today": TWO_WEEKS})
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2027, 3, 1), date(2027, 3, 12))


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [("the week of February 8, 2027", date(2027, 2, 12)), ("2 weeks from February 8, 2027", None)],
)
def test_shared_date_and_duration_evidence_keeps_the_unit(conn, post, phrase, expected):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("from 1 March to 30 April", phrase)
    line = need(
        source_quote=text,
        start_date=mention(phrase, 2, 8),
        end_date=None,
        duration={"quote": phrase, "amount": 1, "unit": "weeks"},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2027, 2, 8), expected)


@pytest.mark.parametrize(
    ("reference", "length", "start", "end"),
    [
        ({"anchor": "next_monday", "quote": "next Monday"}, TWO_WEEKS, "2026-12-14", "2026-12-25"),
        ({"after_today": TWO_WEEKS}, TWO_WEEKS, "2026-12-26", None),
        (
            {"after_today": {"quote": "two weeks", "amount": 14, "unit": "days"}},
            {"quote": "nine days", "amount": 9, "unit": "days"},
            "2026-12-26",
            "2027-01-03",
        ),
    ],
)
def test_wait_and_length_are_independent(conn, post, reference, length, start, end):
    conn.execute.side_effect = [REGIONS, SKILLS]
    phrase = "two weeks from next Monday" if "anchor" in reference else "starting in two weeks"
    if length != TWO_WEEKS:
        phrase += " for nine days"
    text = DELIVERY.replace("from 1 March to 30 April", phrase)
    line = need(source_quote=text, start_date=reference, end_date=reference, duration=length)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    data = draft.model_dump(mode="json")
    assert (data["start_date"], data["end_date"]) == (start, end)


def test_leading_task_and_shared_location_are_recovered_from_the_request(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    clause = "one consultant at 20%"
    text = f"{DELIVERY} For scoping, {clause}."
    scope = need(
        label="Scoping",
        source_quote=clause,
        location_quote=None,
        headcount=1,
        skills=[skill(45, "scoping")],
        start_date=None,
        end_date=None,
        effort={"quote": "20%", "unit": "percent", "amount": 20},
    )
    post.return_value = reply({"title": "Forecast", "lines": [need(), scope]})
    _, draft = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.fte, draft.region_code) == (0.2, "FR")
    assert [(s.skill_id, s.matched_from) for s in draft.skills] == [(45, "scoping")]
    assert draft.source_quote == f"scoping, {clause}"
    assert draft.start_date is draft.end_date is None


@pytest.mark.parametrize(("weeks", "warn"), [(2, False), (3, True)])
def test_explicit_range_survives_a_conflicting_duration(conn, post, weeks, warn):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("30 April", f"12 March for {weeks} weeks")
    line = need(
        source_quote=text,
        end_date=mention("12 March", 3, 12),
        duration={"quote": f"{weeks} weeks", "amount": weeks, "unit": "weeks"},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert draft.start_date == date(2027, 3, 1)
    assert draft.end_date == date(2027, 3, 12)
    assert "End date" not in draft.missing_fields
    assert bool(draft.warning) == warn
    if warn:
        assert "3 weeks" in draft.warning


@pytest.mark.parametrize(
    "end", [mention("1 March", 3, 1), mention("two weeks from 1 March", 3, 12)]
)
def test_repeated_start_or_length_does_not_replace_a_calculated_end(conn, post, end):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("from 1 March to 30 April", "two weeks from 1 March")
    line = need(source_quote=text, duration=TWO_WEEKS, end_date=end)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2027, 3, 1), date(2027, 3, 12))
    assert draft.warning is None


def test_duration_can_precede_the_staffing_clause(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    excerpt = DELIVERY.replace(" to 30 April", "")
    text = "For two weeks, " + excerpt
    line = need(source_quote=excerpt, duration=TWO_WEEKS, end_date=None)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2027, 3, 1), date(2027, 3, 12))
    assert draft.source_quote == "two weeks, " + excerpt


def test_approximate_end_and_valid_length_produce_a_reviewable_date(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("to 30 April", "for two weeks, until mid-March")
    line = need(source_quote=text, duration=TWO_WEEKS, end_date=mention("mid-March", 3, None))
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == (date(2027, 3, 1), date(2027, 3, 12))
    assert "Check" in draft.warning


@pytest.mark.parametrize(
    ("quantity", "amount"), [("un mois et demi", 1.5), ("quelques mois", None)]
)
def test_non_whole_calendar_units_never_round_down(conn, post, detail, quantity, amount):
    conn.execute.side_effect = [REGIONS, SKILLS, REGIONS]
    text = DELIVERY.replace("to 30 April", f"for {quantity}")
    duration = {"quote": quantity, "amount": amount, "unit": "months"}
    line = need(source_quote=text, end_date=None, duration=duration)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert draft.start_date == date(2027, 3, 1)
    assert draft.end_date is None
    assert "End date" in draft.missing_fields

    text = f"Réalisation sur {quantity}, à trois personnes."
    dates = {"start_date": None, "total_duration": duration}
    post.return_value = reply({"edits": [edit(source_quote=text, dates=dates, headcount=3)]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        ("2027-03-01", 2, "2027-04-30"),
        ("2027-03-08", 2, "2027-05-07"),
        ("2027-01-31", 1, "2027-02-28"),
        ("2027-12-31", 2, "2028-02-29"),
        ("2027-12-01", 1, "2027-12-31"),
    ],
)
@pytest.mark.usefixtures("missing_fields")
def test_months_run_until_the_next_period_or_month_end(conn, post, start, months, expected):
    conn.execute.side_effect = [REGIONS, SKILLS]
    quote = f"{months} mois"
    text = DELIVERY.replace("1 March to 30 April", f"{start} pour {quote}")
    first = date.fromisoformat(start)
    line = need(
        source_quote=text,
        start_date=mention(start, first.month, first.day),
        end_date=None,
        duration={"quote": quote, "amount": months, "unit": "months"},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [result] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert result.start_date == first
    assert result.end_date == date.fromisoformat(expected)


@pytest.mark.parametrize(
    ("when", "start", "duration_quote", "end"),
    [
        ("March 1", "March 1", "two weeks", None),
        ("March 1 for three weeks", "March 1", "two weeks", None),
        ("March 1 for 3 weeks", "March 1", "3 weeks", None),
        ("March 1 for 12 weeks", "March 1", "2 weeks", None),
        ("March 1 for 1.2 weeks", "March 1", "2 weeks", None),
        ("March 1 for 1-2 weeks", "March 1", "2 weeks", None),
        ("March 1 for 2 months", "March 1", "2", None),
        ("March 1 for 12 weeks", "March 1", "weeks", None),
        ("March 1 for 2 weeks", "March 1", "weeks", date(2027, 3, 12)),
        ("March 1 for two weeks", "March 1", "two weeks", date(2027, 3, 12)),
        ("March 1 から２週間", "March 1", "２週間", date(2027, 3, 12)),
        ("2027-03-01 for 2 weeks", "2027-03-01", "2 weeks", date(2027, 3, 12)),
    ],
)
@pytest.mark.usefixtures("missing_fields")
def test_duration_requires_its_own_amount_and_unit(conn, post, when, start, duration_quote, end):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = f"Two people for time series analysis in France full time from {when}."
    line = need(
        source_quote=text,
        start_date=mention(start, 3, 1),
        duration={**TWO_WEEKS, "quote": duration_quote},
        end_date=None,
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    result = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY)
    assert result.lines[0].start_date == date(2027, 3, 1)
    assert result.lines[0].end_date == end


def fraction(numerator: int, denominator: int, basis: str) -> dict:
    """Build the exact fraction reported by the model before conversion to FTE."""
    return {"numerator": numerator, "denominator": denominator, "basis_quote": basis}


@pytest.mark.parametrize(
    ("phrase", "amount", "unit", "fte"),
    [
        ("one-hour", 1, "hours", 0.125),
        ("12 hours", 12, "hours", None),
        ("0.001 minutes", 0.001, "minutes", None),
        ("120%", 120, "percent", None),
        ("une demi-journée", None, "half_day", 0.5),
        ("full day", None, "full_day", 1.0),
        ("part-time at 60%", 60, "percent", 0.6),
        ("half time", None, "half_time", 0.5),
        ("three days a week", 3, "days_per_week", 0.6),
        ("à mi-temps", None, "half_time", 0.5),
        ("3 jours par semaine", 3, "days_per_week", 0.6),
        ("0,6 ETP", 0.6, "fte", 0.6),
        ("à 1/5e temps", fraction(1, 5, "temps"), "fte", 0.2),
        ("un cinquième temps", fraction(1, 5, "temps"), "fte", 0.2),
        ("one fifth time", fraction(1, 5, "time"), "fte", 0.2),
        ("two thirds of her time", fraction(2, 3, "time"), "fte", 0.667),
        ("2/5 FTE", fraction(2, 5, "FTE"), "fte", 0.4),
        ("3/8 de sa capacité", fraction(3, 8, "capacité"), "fte", 0.375),
        ("3/5 de jornada", fraction(3, 5, "jornada"), "fte", 0.6),
        ("un cuarto de jornada", fraction(1, 4, "jornada"), "fte", 0.25),
        ("20 %", 20, "percent", 0.2),
        ("1 jour par semaine", 1, "days_per_week", 0.2),
        ("٦٠ ٪", 60, "percent", 0.6),
        ("60 %", 80, "percent", None),
        ("à 60 %", 0.6, "fte", 0.6),
        ("à 60 %", 0.4, "fte", None),
        ("4 jours sur 5", fraction(4, 5, "jours"), "fte", 0.8),
        ("3 quarts de son temps", fraction(3, 4, "temps"), "fte", 0.75),
        ("3 quarts de son temps", fraction(1, 4, "temps"), "fte", None),
        ("1/2 journée par semaine", 0.5, "days_per_week", 0.1),
        ("2 jours et demi par semaine", 2.5, "days_per_week", 0.5),
        ("1 jour et demi par semaine", 3, "half_days_per_week", 0.3),
        ("2 and a half days a week", 5, "half_days_per_week", 0.5),
        ("3,5 días por semana", 7, "half_days_per_week", 0.7),
        ("2 days", 5, "half_days_per_week", None),
        ("3 half days per week", 6, "half_days_per_week", None),
        ("1 jour et demi par semaine", 5, "half_days_per_week", None),
        ("3 demi-journées par semaine", 3, "half_days_per_week", 0.3),
        ("4 half days per week", 2, "days_per_week", 0.4),
        ("1h30", 90, "minutes", 0.188),
        ("1 heure et demie", 90, "minutes", 0.188),
        ("1,5 heure", 90, "minutes", 0.188),
        ("2 minutes", 150, "minutes", None),
        ("2 hours 15 minutes", 2.25, "hours", 0.281),
        ("1h30", 30, "minutes", None),
        ("2h90", 210, "minutes", None),
        ("à 1/5e temps", None, "fte", 0.2),
        ("60 %", 60, "minutes", None),
        ("3 jours par semaine", 2, "days_per_week", None),
        ("à temps partiel", 0.2, "part_time", None),
        ("1/5e temps", fraction(2, 5, "temps"), "fte", None),
        ("1/5e temps", fraction(1, 4, "temps"), "fte", None),
        ("1/5e temps", fraction(1, 5, "ETP"), "fte", None),
        ("one third time", fraction(1, 3, "one third time"), "fte", None),
        ("one third time", fraction(1, 3, "time"), "percent", None),
        ("1/5 FTE", 0.2, "fte", 0.2),
        ("1/5e temps", None, "fte", 0.2),
        ("3/8 de sa capacité", None, "fte", 0.375),
        ("2/5 FTE", 0.2, "fte", None),
        ("1/5", None, "fte", None),
        ("1/5e", None, "fte", None),
        ("1/5/2027", None, "fte", None),
        ("1/5 FTE", 20, "percent", None),
        ("1/5", fraction(1, 5, ""), "fte", None),
        ("du 1/5 au", fraction(1, 5, "1/5"), "fte", None),
        ("le 1/5/2027", fraction(1, 5, "le"), "fte", None),
        ("1/5 minutes", fraction(1, 5, "minutes"), "minutes", None),
        ("1/0 FTE", fraction(1, 0, "FTE"), "fte", None),
        ("0/5 ETP", fraction(0, 5, "ETP"), "fte", None),
        ("3/2 FTE", fraction(3, 2, "FTE"), "fte", None),
        ("1/5 FTE or 80%", fraction(1, 5, "FTE"), "fte", None),
    ],
)
@pytest.mark.usefixtures("missing_fields")
def test_explicit_effort_and_language_are_kept(conn, post, phrase, amount, unit, fte):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = f"One French-speaking facilitator in France, {phrase} on 1 March."
    line = need(
        headcount=1,
        source_quote=text,
        end_date=mention("1 March", 3, 1),
        skills=[skill(26, "French")],
        effort={"amount": amount, "unit": unit, "quote": phrase},
    )
    post.return_value = reply({"title": "Workshop", "lines": [line]})
    result = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY)
    assert result.lines[0].start_date == result.lines[0].end_date == date(2027, 3, 1)
    assert result.lines[0].fte == fte
    assert result.lines[0].skills[0].name == "French"


@pytest.mark.parametrize(
    "change",
    [
        {"source_quote": "invented"},
        {"skills": [skill(99, "time series")]},
        {"skills": [skill(19, "made up")]},
        {"region_code": "XX"},
    ],
)
@pytest.mark.usefixtures("missing_fields")
def test_invalid_extraction_is_audited_as_failed(conn, post, audit, change):
    conn.execute.side_effect = [REGIONS, SKILLS]
    post.return_value = reply({"title": "Forecast", "lines": [need(**change)]})
    with pytest.raises(HTTPException) as error:
        ai.analyze(conn, BODY, TODAY)
    assert error.value.status_code == 502
    assert audit.call_args.args[1][-1] is False


def move(target) -> dict:
    return {"action": "move_keep_duration", "target": target}


def edit(**changes) -> dict:
    return {
        "line_id": 10,
        "source_quote": "Change the plan.",
        "dates": None,
        "headcount": None,
        "headcount_delta": None,
        "effort": None,
        "remote_ok": None,
        "region_code": None,
        **changes,
    }


@pytest.mark.parametrize("share", ["2/5 de leur temps", "deux cinquièmes de leur temps"])
def test_fraction_edit_uses_its_own_evidence_or_rejects_the_whole_change(
    conn, post, detail, audit, share
):
    text = f"Pour la réalisation, passe à trois personnes à {share}."
    effort = {"amount": fraction(2, 5, "temps"), "unit": "fte", "quote": share}
    change = edit(source_quote=text, headcount=3, effort=effort)
    post.return_value = reply({"edits": [change]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert {c.field: c.after for c in changes} == {"headcount": "3", "fte": "0.4"}

    for unsupported in ({"amount": fraction(2, 5, "FTE")}, {"quote": "1/5e temps"}):
        post.return_value = reply({"edits": [dict(change, effort=effort | unsupported)]})
        with pytest.raises(HTTPException) as error:
            ai.plan_change(conn, detail, text, TODAY)
        assert error.value.status_code == 422
        assert audit.call_args.args[1][-1] is False
    assert post.await_count == audit.call_count == 3


@pytest.mark.parametrize(
    ("text", "dates", "expected"),
    [
        (
            "Limit delivery to two weeks total.",
            {"start_date": None, "total_duration": TWO_WEEKS},
            {"end_date": "2027-03-12"},
        ),
        (
            "Delivery now starts next Tuesday for two weeks.",
            {
                "start_date": {"anchor": "next_tuesday", "quote": "next Tuesday"},
                "total_duration": TWO_WEEKS,
            },
            {"start_date": "2026-12-15", "end_date": "2026-12-28"},
        ),
        (
            "Delivery in two weeks, same length.",
            move({"after_today": TWO_WEEKS}),
            {"start_date": "2026-12-26", "end_date": "2027-02-24"},
        ),
        (
            "Delivery next week only.",
            {
                key: {"anchor": "next_workweek", "quote": "next week"}
                for key in ("start_date", "end_date")
            },
            {"start_date": "2026-12-14", "end_date": "2026-12-18"},
        ),
    ],
)
def test_plan_uses_the_right_anchor_and_total_length(conn, post, detail, text, dates, expected):
    post.return_value = reply({"edits": [edit(source_quote=text, dates=dates)]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.after) for c in changes] == [
        (10, key, value) for key, value in expected.items()
    ]
    post.assert_awaited_once()


@pytest.mark.parametrize(
    "dates",
    [
        {"start_date": None, "total_duration": TWO_WEEKS},
        {
            "start_date": None,
            "total_duration": {"quote": "two months", "amount": None, "unit": "months"},
        },
        move({"after_today": TWO_WEEKS}),
    ],
)
def test_bad_duration_or_wait_cannot_apply_a_partial_change(conn, post, detail, dates, audit):
    text = "For delivery use three people for two months."
    post.return_value = reply({"edits": [edit(source_quote=text, headcount=3, dates=dates)]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    assert error.value.status_code == 422
    assert audit.call_args.args[1][-1] is False
    post.assert_awaited_once()


def test_single_session_edit_needs_a_day_within_the_week(conn, post, detail):
    text = "Move the one-hour delivery session to next week."
    dates = move({"anchor": "next_workweek", "quote": "next week"})
    effort = {"quote": "one-hour", "amount": 1, "unit": "hours"}
    post.return_value = reply({"edits": [edit(source_quote=text, dates=dates, effort=effort)]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    assert error.value.status_code == 422
    assert "day" in error.value.detail


@pytest.mark.parametrize(
    ("text", "quantity"),
    [
        ("Delivery for three people at 2,5 days a week.", ("5 days a week", 5, "days_per_week")),
        ("Delivery for three people at 12 hours.", ("12 hours", 12, "hours")),
        ("Delivery for three people at 11/50 FTE.", ("1/50 FTE", fraction(1, 50, "FTE"), "fte")),
        ("Delivery for three people at 1.5 FTE.", (".5 FTE", 0.5, "fte")),
        ("Trois personnes le 1/5/2027.", ("le 1/5", fraction(1, 5, "le"), "fte")),
    ],
)
def test_bad_workload_blocks_a_simultaneous_headcount_edit(conn, post, detail, text, quantity):
    quote, amount, unit = quantity
    effort = {"quote": quote, "amount": amount, "unit": unit}
    post.return_value = reply({"edits": [edit(source_quote=text, headcount=3, effort=effort)]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    assert error.value.status_code == 422
    post.assert_awaited_once()


@pytest.mark.parametrize(
    ("text", "dates", "expected"),
    [
        (
            "Extend delivery by one month.",
            {
                "action": "end_only",
                "target": {
                    "quote": "one month",
                    "amount": 1,
                    "unit": "months",
                    "direction": "later",
                },
            },
            {"end_date": "2027-05-31"},
        ),
        (
            "Set delivery to three months in total.",
            {
                "start_date": None,
                "total_duration": {"quote": "three months", "amount": 3, "unit": "months"},
            },
            {"end_date": "2027-05-31"},
        ),
        (
            "Delivery now finishes on May 11, same duration.",
            {"action": "finish_keep_duration", "target": mention("May 11", 5, 11)},
            {"start_date": "2027-03-12", "end_date": "2027-05-11"},
        ),
    ],
)
def test_revised_end_can_extend_or_move_a_period(conn, post, detail, text, dates, expected):
    post.return_value = reply({"edits": [edit(source_quote=text, dates=dates)]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.after) for c in changes] == [
        (10, key, value) for key, value in expected.items()
    ]


def test_plan_schema_leads_with_the_operation_and_cites_the_day_before_converting_it(
    conn, post, detail
):
    post.return_value = reply({"edits": [edit(dates=move(DELAY), source_quote="two weeks")]})
    ai.plan_change(conn, detail, "Postpone delivery by two weeks.", TODAY)
    definitions = sent_payload(post)["response_format"]["json_schema"]["schema"]["$defs"]
    # This is the order sent to the model. Validation does not depend on key order.
    for shape, key in (
        ("DateChange", "action"),
        ("NewDuration", "total_duration"),
        ("NewPeriod", "start_date"),
    ):
        assert next(iter(definitions[shape]["properties"])) == key
    fields = list(definitions["DateMention"]["properties"])
    assert fields.index("day_quote") < fields.index("day")


def test_plan_rejects_a_shift_combined_with_a_new_length_in_the_same_object(
    conn, post, detail, audit
):
    dates = {**move(DELAY), "total_duration": TWO_WEEKS}
    post.return_value = reply({"edits": [edit(dates=dates, source_quote="two weeks")]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Postpone delivery by two weeks.", TODAY)
    assert error.value.status_code == 502
    assert audit.call_args.args[1][-1] is False
    post.assert_awaited_once()


def test_shift_moves_both_boundaries_and_leaves_scoping_alone(conn, post, detail, audit):
    post.return_value = reply({"edits": [edit(dates=move(DELAY), source_quote="two weeks")]})
    text = "Push delivery back two weeks. Keep scoping as planned."
    changes, meta = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == [
        (10, "start_date", "2027-03-01", "2027-03-15"),
        (10, "end_date", "2027-04-30", "2027-05-14"),
    ]
    payload = sent_payload(post)
    system, user = payload["messages"]
    schema = payload["response_format"]["json_schema"]
    assert schema["name"] == "plan_change" and schema["strict"]
    assert "edits" in schema["schema"]["properties"]
    actions = schema["schema"]["$defs"]["DateChange"]["properties"]["action"]["enum"]
    assert set(actions) == {
        "move_keep_duration",
        "finish_keep_duration",
        "start_keep_end",
        "end_only",
    }
    assert all(action in system["content"] for action in actions)
    assert json.loads(user["content"])["change"] == text
    assert detail.lines[0].start_date == date(2027, 3, 1)
    assert audit.call_args.args[1] == (
        71,
        "plan_change",
        meta.model,
        meta.latency_ms,
        320,
        92,
        0,
        True,
    )


@pytest.mark.parametrize(
    ("phrase", "unit", "direction", "start", "end"),
    [
        ("one week later", "weeks", "later", "2027-03-08", "2027-05-07"),
        ("one week earlier", "weeks", "earlier", "2027-02-22", "2027-04-23"),
        ("one day earlier", "days", "earlier", "2027-02-28", "2027-04-29"),
        ("one month later", "months", "later", "2027-04-01", "2027-05-31"),
    ],
)
def test_relative_shift_preserves_elapsed_days(
    conn, post, detail, phrase, unit, direction, start, end
):
    text = f"Move delivery {phrase}. Keep scoping as planned."
    shift = {"quote": phrase, "amount": 1, "unit": unit, "direction": direction}
    post.return_value = reply({"edits": [edit(source_quote=text, dates=move(shift))]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.after) for c in changes] == [
        (10, "start_date", start),
        (10, "end_date", end),
    ]


@pytest.mark.parametrize(
    ("phrase", "amount", "unit", "direction"),
    [
        ("1 week later", 2, "weeks", "later"),
        ("2 mois plus tôt", 1, "months", "earlier"),
        ("one week later", -7, "days", "later"),
        ("one week earlier", 0, "weeks", "earlier"),
        ("quelques semaines", None, "weeks", "later"),
        ("une ou deux semaines", None, "weeks", "later"),
    ],
)
def test_inconsistent_offset_blocks_mixed_changes(
    conn, post, detail, audit, phrase, amount, unit, direction
):
    text = f"Move delivery {phrase} and use three people."
    shift = {"quote": phrase, "amount": amount, "unit": unit, "direction": direction}
    post.return_value = reply({"edits": [edit(source_quote=text, dates=move(shift), headcount=3)]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    assert error.value.status_code == 422
    post.assert_awaited_once()
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)


def test_plan_accepts_explicit_iso_boundaries_in_final_text(conn, post, detail):
    dates = edit(
        source_quote="2027-03-15 to 2027-05-14",
        dates={
            "start_date": mention("2027-03-15", 3, 15, 2027, "2027"),
            "end_date": mention("2027-05-14", 5, 14, 2027, "2027"),
        },
    )
    post.return_value = reply({"edits": [dates]}, chunks=True)
    changes, _ = ai.plan_change(conn, detail, "Set delivery to 2027-03-15 to 2027-05-14.", TODAY)
    assert [(c.field, c.after) for c in changes] == [
        ("start_date", "2027-03-15"),
        ("end_date", "2027-05-14"),
    ]


@pytest.mark.parametrize(
    "answer",
    [
        '{"edits": [',
        {"edits": [edit(dates=move(mention("2027-03-15", "3", 15)))]},
        {"edits": [edit(dates=move({**DELAY, "unit": "semaines"}))]},
        {"edits": [edit(dates=move({"amount": 2, "unit": "weeks", "direction": "later"}))]},
        {"edits": [edit(dates={"action": "start_keep_end", "target": "20270315"})]},
        {"edits": [edit(dates={"action": "end_only", "target": "2027-W11-1"})]},
        {"edits": [edit(dates=move("2027-03-15T00:00:00"))]},
        {"edits": [edit(dates={"action": "start_keep_end", "target": 1805068800})]},
        {"edits": [edit(headcount="3")]},
    ],
)
def test_rejected_plan_keeps_usage_without_retry(conn, post, detail, audit, answer):
    post.return_value = reply(answer)
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Move delivery to 2027-03-15.", TODAY)
    assert error.value.status_code == 502
    post.assert_awaited_once()
    audit.assert_called_once()
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)


def test_extension_changes_end_only(conn, post, detail):
    post.return_value = reply(
        {"edits": [edit(dates={"action": "end_only", "target": DELAY}, source_quote="two weeks")]}
    )
    changes, _ = ai.plan_change(conn, detail, "Extend delivery two weeks.", TODAY)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == [
        (10, "end_date", "2027-04-30", "2027-05-14")
    ]


def test_offset_with_fixed_end_keeps_the_stored_deadline(conn, post, detail):
    text = "Start delivery two weeks later, keeping the deadline."
    change = edit(source_quote=text, dates={"action": "start_keep_end", "target": DELAY})
    post.return_value = reply({"edits": [change]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == [
        (10, "start_date", "2027-03-01", "2027-03-15")
    ]


def test_fixed_deadline_changes_only_delivery_start(conn, post, detail):
    text = "Start delivery on March 15, 2027 but keep the April 30 deadline. Leave discovery alone."
    change = edit(
        source_quote=text,
        dates={
            "action": "start_keep_end",
            "target": mention("March 15, 2027", 3, 15, 2027, "2027"),
        },
    )
    post.return_value = reply({"edits": [change]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == [
        (10, "start_date", "2027-03-01", "2027-03-15")
    ]


def test_start_after_deadline_blocks_headcount_until_a_shift_is_requested(
    conn, post, detail, audit
):
    text = (
        "El trabajo previo se queda como estaba. Para la entrega necesitamos ahora tres "
        "personas a partir del 1 de marzo del año que viene, con la misma duración."
    )
    start = mention("1 de marzo del año que viene", 3, 1, "next", "año que viene")
    today = date(2027, 1, 15)
    contract = date(2027, 3, 1), date(2027, 4, 30)
    # A start-only edit would leave the end in 2027. Never silently reinterpret it.
    wrong = edit(
        source_quote=text, headcount=3, dates={"action": "start_keep_end", "target": start}
    )
    post.return_value = reply({"edits": [wrong]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, today, contract)
    assert error.value.status_code == 422
    assert "end precedes the start" in error.value.detail
    assert detail.lines[0].headcount == 2
    post.assert_awaited_once()
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)

    shift = edit(source_quote=text, headcount=3, dates=move(start))
    post.return_value = reply({"edits": [shift]})
    changes, _ = ai.plan_change(conn, detail, text, today, contract)
    assert [(c.line_id, c.field, c.after) for c in changes] == [
        (10, "start_date", "2028-03-01"),
        (10, "end_date", "2028-04-30"),
        (10, "headcount", "3"),
    ]


def test_conflicting_shift_and_boundary_reject_the_whole_plan(conn, post, detail, audit):
    text = "Move scoping one week later and delay delivery by two weeks."
    scope = edit(
        line_id=11,
        source_quote="Move scoping one week later",
        dates=move({"quote": "one week", "amount": 1, "unit": "weeks", "direction": "later"}),
    )
    delivery = edit(
        source_quote="delay delivery by two weeks", dates={**move(DELAY), "end_date": DELAY}
    )
    post.return_value = reply({"edits": [scope, delivery]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    # The strict response schema rejects a hybrid of a move and a new range.
    assert error.value.status_code == 502
    post.assert_awaited_once()
    audit.assert_called_once()
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)


def test_volume_and_location_changes_use_only_current_values(conn, post, detail):
    change = edit(
        source_quote="UK, remote OK, one extra, 20 h/week each.",
        effort={"amount": 20, "unit": "hours_per_week", "quote": "20 h/week"},
        headcount_delta=1,
        region_code="UKI",
        remote_ok=True,
    )
    post.return_value = reply({"edits": [change]})
    changes, _ = ai.plan_change(conn, detail, "UK, remote OK, one extra, 20 h/week each.", TODAY)
    assert {c.field: (c.before, c.after) for c in changes} == {
        "fte": ("1.0", "0.5"),
        "headcount": ("2", "3"),
        "region_code": ("FR", "UKI"),
        "remote_ok": ("false", "true"),
    }


def test_all_null_preserved_line_does_not_cancel_other_edits(conn, post, detail):
    text = "One more engineer for delivery at 37.5% each. Keep scoping as planned."
    change = edit(
        source_quote=text,
        headcount_delta=1,
        effort={"quote": "37.5%", "unit": "percent", "amount": 37.5},
    )
    post.return_value = reply({"edits": [change, edit(line_id=11, source_quote=text)]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.after) for c in changes] == [
        (10, "fte", "0.375"),
        (10, "headcount", "3"),
    ]


@pytest.mark.parametrize(
    "edits",
    [
        [],
        [edit(line_id=45)],
        [edit(line_id=11)],
        [edit(remote_ok=False)],
        [edit(headcount_delta=-2)],
        [edit(dates={**move(DELAY), "end_date": DELAY})],
        [edit(dates={"action": "start_keep_end", "target": mention("2027-05-01", 5, 1)})],
        [edit(headcount=1), edit(headcount=3)],
        [edit(assignments=[])],
    ],
)
def test_invalid_or_empty_plan_never_returns_a_partial_diff(conn, post, audit, detail, edits):
    post.return_value = reply({"edits": edits})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Change the plan.", TODAY)
    assert error.value.status_code in {422, 502}
    assert audit.call_args.args[1][-1] is False


@pytest.fixture
def options(conn) -> list[s.StaffingOption]:
    conn.execute.return_value = [(7, "Forecast store sales."), (8, "Forecast grid load in winter.")]
    return [
        s.StaffingOption(
            key=key,
            title=f"Option {key}",
            rationale="Full coverage",
            coverage_pct=100,
            short_days=0,
            evidence=[],
            assignments=[
                s.ProposedAssignment(
                    person_id=pid,
                    full_name=name,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 4, 30),
                    fte=1,
                )
            ],
        )
        for key, pid, name in [("A", 7, "Jo"), ("B", 8, "Alex")]
    ]


def choice(**changes) -> dict:
    return {
        "key": "B",
        "rationale": "Alex has direct experience with grid load.",
        "evidence": [{"person_id": 8, "quote": "Forecast grid load"}],
        **changes,
    }


def test_recommendation_defaults_to_small(conn, detail, post, options, audit):
    post.return_value = reply(choice())
    _, meta = ai.recommend(conn, detail, 10, options)
    payload = sent_payload(post)
    assert payload["model"] == meta.model == "mistral-small-2603"
    assert payload["reasoning_effort"] == "none"
    assert audit.call_args.args[1][2] == meta.model
    post.assert_awaited_once()


def test_large_uses_only_final_text_and_preserves_every_option(
    conn, detail, post, options, audit, monkeypatch
):
    monkeypatch.setenv("MISTRAL_RECOMMEND_MODEL", "mistral-large-4-0")
    if not hasattr(s, "Evidence"):
        monkeypatch.setattr(s, "Evidence", Quote, raising=False)
    post.return_value = reply(choice(), chunks=True)
    original = [option.model_dump() for option in options]
    ranked, meta = ai.recommend(conn, detail, 10, options)
    assert [option.key for option in ranked] == ["B", "A"]
    assert ranked[1] == options[0]
    assert ranked[0].assignments == options[1].assignments
    assert ranked[0].rationale == choice()["rationale"]
    assert ranked[0].evidence == [s.Evidence(person_id=8, quote="Forecast grid load")]
    assert [option.model_dump() for option in options] == original
    assert conn.execute.call_args.args[1] == ([7, 8],)
    payload = sent_payload(post)
    assert payload["model"] == meta.model == "mistral-large-4-0"
    assert payload["reasoning_effort"] == "low"
    assert payload["max_tokens"] == 2048
    schema = payload["response_format"]["json_schema"]
    assert schema["strict"] and schema["schema"]["properties"]["key"]["enum"] == ["A", "B"]
    system, user = payload["messages"]
    assert "exactly one sentence of the bio" in system["content"]
    assert "Always write generated text in English" in system["content"]
    assert "English" in schema["schema"]["properties"]["rationale"]["description"]
    inputs = json.loads(user["content"])
    assert inputs["raw_text"] == detail.raw_text and inputs["line"]["line_id"] == 10
    assert inputs["profiles"][1]["bio"] == "Forecast grid load in winter."
    assert inputs["options"][0]["coverage_pct"] == 100
    assert audit.call_args.args[1][0:2] == (71, "staffing_options")


@pytest.mark.parametrize(
    "answer",
    [
        choice(key="C"),
        choice(evidence=[{"person_id": 7, "quote": "Forecast store sales."}]),
        choice(evidence=[{"person_id": 8, "quote": "forecast grid load"}]),
        choice(evidence=[{"person_id": 8, "quote": " "}]),
        choice(coverage_pct=25),
        "not json",
    ],
)
def test_bad_recommendations_leave_all_choices_usable(conn, detail, post, options, audit, answer):
    post.return_value = reply(answer)
    ranked, meta = ai.recommend(conn, detail, 10, options)
    assert ranked is options and meta is None
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)


def test_no_profile_evidence_is_explicit(conn, detail, post, options):
    post.return_value = reply(choice(evidence=[]))
    ranked, meta = ai.recommend(conn, detail, 10, options)
    assert meta and not ranked[0].evidence
    assert "No matching profile evidence" in ranked[0].rationale
    assert choice()["rationale"] not in ranked[0].rationale


def test_recommendation_reviews_alternative_options_and_keeps_fallback_on_bad_quote(
    conn, detail, post, options
):
    post.return_value = reply(
        choice(
            alternatives=[
                {
                    "key": "A",
                    "rationale": "Alternative A brings store-sales forecasting experience from Jo.",
                    "evidence": [{"person_id": 7, "quote": "Forecast store sales"}],
                }
            ]
        )
    )
    ranked, meta = ai.recommend(conn, detail, 10, options)
    assert meta and [o.key for o in ranked] == ["B", "A"]
    assert ranked[1].rationale == "Alternative A brings store-sales forecasting experience from Jo."
    assert ranked[1].evidence == [s.Evidence(person_id=7, quote="Forecast store sales")]

    # An unverified quote on an alternative falls back to the solver rationale without failing.
    post.return_value = reply(
        choice(
            alternatives=[
                {
                    "key": "A",
                    "rationale": "Invented claim.",
                    "evidence": [{"person_id": 7, "quote": "Not in bio"}],
                }
            ]
        )
    )
    ranked2, meta2 = ai.recommend(conn, detail, 10, options)
    assert meta2 and ranked2[1] == options[0]


def test_an_explanation_naming_someone_from_another_team_is_rejected(conn, detail, post, options):
    sam = options[0].assignments[0].model_copy(update={"person_id": 9, "full_name": "Sam"})
    options.append(options[0].model_copy(update={"key": "C", "assignments": [sam]}))

    # Jo belongs to team A only: the sentence cannot explain why team B was chosen.
    post.return_value = reply(choice(rationale="Alex and Jo have both worked on grid load."))
    assert ai.recommend(conn, detail, 10, options) == (options, None)

    def review_of_a(rationale: str) -> s.StaffingOption:
        quote = {"person_id": 7, "quote": "Forecast store sales"}
        review = {"key": "A", "evidence": [quote], "rationale": rationale}
        post.return_value = reply(choice(alternatives=[review]))
        ranked, meta = ai.recommend(conn, detail, 10, options)
        assert meta and [option.key for option in ranked] == ["B", "A", "C"]
        return ranked[1]

    # An alternative may be compared with the chosen team, not with a third one.
    compared = "Jo knows store sales, while Alex knows grid load."
    assert review_of_a(compared).rationale == compared
    assert review_of_a("Jo and Sam know store sales.") == options[0]


def test_a_first_name_shared_with_a_member_is_not_an_outsider(conn, detail, post, options):
    options[0].assignments[0].full_name = "Alex Morel"
    options[1].assignments[0].full_name = "Alex Roy"
    post.return_value = reply(choice())
    ranked, meta = ai.recommend(conn, detail, 10, options)
    assert meta and ranked[0].rationale == choice()["rationale"]


def test_the_schedule_is_computed_and_the_model_never_reads_its_dates(conn, detail, post, options):
    options[1].handover = "Alex covers 1 FTE through 19 Mar. Jo takes over at 1 FTE on 22 Mar."
    post.return_value = reply(choice())
    ranked, _ = ai.recommend(conn, detail, 10, options)
    assert ranked[0].handover == options[1].handover
    inputs = json.loads(sent_payload(post)["messages"][1]["content"])
    assert inputs["options"][1] == {
        "key": "B",
        "title": "Option B",
        "handover": options[1].handover,
        "coverage_pct": 100,
        "short_days": 0,
        "members": [{"person_id": 8, "name": "Alex"}],
    }
    assert inputs["profiles"][1] == {
        "person_id": 8,
        "name": "Alex",
        "bio": "Forecast grid load in winter.",
    }


def test_answer_draft_detects_remote_and_stays_empty_for_conversational_reply(conn, detail, post):
    conn.execute.return_value = [("FR", "France"), ("DACH", "DACH")]
    post.return_value = reply(
        {
            "edits": [edit(source_quote="Ok for remote work", remote_ok=True, skills=[])],
            "needs_more_time": False,
        }
    )
    detected = ai.answer_draft(conn, detail, "Ok for remote work, go ahead!", TODAY)
    assert detected.ai is not None and not detected.keep_open
    assert len(detected.diff) == 1
    assert (detected.diff[0].line_id, detected.diff[0].field, detected.diff[0].after) == (
        10,
        "remote_ok",
        "true",
    )
    assert len(detected.lines) == 1 and detected.lines[0].remote_ok is True

    # A postponed answer changes nothing and keeps the question open.
    post.return_value = reply({"edits": [], "needs_more_time": True})
    later = ai.answer_draft(conn, detail, "I will check with the client tomorrow.", TODAY)
    assert later.ai is not None and later.diff == [] and later.lines == [] and later.keep_open

    # A refusal changes nothing either, but it answers the question.
    post.return_value = reply({"edits": [], "needs_more_time": False})
    refusal = ai.answer_draft(conn, detail, "No, on-site only.", TODAY)
    assert refusal.ai is not None and refusal.diff == [] and not refusal.keep_open

    # During a model outage the draft stays empty, so the lead decides alone.
    post.side_effect = TimeoutError()
    fallback = ai.answer_draft(conn, detail, "Ok for remote work", TODAY)
    assert fallback.ai is None and fallback.diff == [] and fallback.lines == []
    assert not fallback.keep_open


@pytest.mark.parametrize(
    "target, level, required, shown",
    [
        ("one_level_lower", 1, True, "Working"),
        ("one_level_higher", 3, True, "Expert"),
        ("working", 1, True, "Working"),
        ("preferred", 2, False, "Advanced (preferred)"),
    ],
)
def test_a_reply_can_change_a_listed_skill(conn, detail, post, target, level, required, shown):
    conn.execute.return_value = [("FR", "France"), ("DACH", "DACH")]
    rag = s.LineSkill(skill_id=5, name="RAG", required=True, min_level=2)
    retail = s.LineSkill(skill_id=6, name="Retail", required=False, min_level=1)
    detail.lines[0].skills = [rag, retail]
    change = {"skill_id": 5, "target": target}
    answer = edit(source_quote="Yes no pb", skills=[change])
    post.return_value = reply({"edits": [answer], "needs_more_time": False})

    draft = ai.answer_draft(conn, detail, "Yes no pb", TODAY)

    assert [(c.field, c.before, c.after) for c in draft.diff] == [("RAG level", "Advanced", shown)]
    # The answer replaces the whole list, so the other skill has to come along.
    assert draft.lines[0].model_dump(exclude_unset=True) == {
        "line_id": 10,
        "skills": [
            {"skill_id": 5, "required": required, "min_level": level},
            {"skill_id": 6, "required": False, "min_level": 1},
        ],
    }
    assert rag.min_level == 2 and rag.required


LATER = {"quote": "two weeks", "amount": 2, "unit": "weeks", "direction": "later"}
PERCENT = {"quote": "60%", "unit": "percent", "amount": 60}


@pytest.mark.parametrize(
    "question, change, expected",
    [
        (
            "Could we start two weeks later?",
            {"dates": {"action": "move_keep_duration", "target": LATER}},
            {"start_date": "2027-03-15", "end_date": "2027-05-14"},
        ),
        ("Could they work at 60%?", {"effort": PERCENT}, {"fte": "0.6"}),
        # Neither message mentions these values, so nothing is proposed.
        ("Could we start later?", {"dates": {"action": "end_only", "target": LATER}}, {}),
        ("Could they work part time?", {"effort": PERCENT}, {}),
    ],
)
def test_a_short_yes_agrees_to_the_values_of_the_question(
    conn, detail, post, question, change, expected
):
    conn.execute.return_value = [("FR", "France"), ("DACH", "DACH")]
    detail.pending_question = s.PendingQuestion.model_construct(text=question)
    answer = edit(source_quote="Yes no pb", skills=[], **change)
    post.return_value = reply({"edits": [answer], "needs_more_time": False})

    draft = ai.answer_draft(conn, detail, "Yes no pb", TODAY)

    assert {c.field: c.after for c in draft.diff} == expected
    assert (draft.ai is not None) == bool(expected)


def test_a_reply_never_leaves_the_scale_or_adds_a_skill(conn, detail, post):
    conn.execute.return_value = [("FR", "France"), ("DACH", "DACH")]
    detail.lines[0].skills = [s.LineSkill(skill_id=5, name="RAG", required=True, min_level=1)]

    def draft(skill_id: int) -> s.AnswerDraft:
        change = {"skill_id": skill_id, "target": "one_level_lower"}
        answer = edit(source_quote="Yes no pb", skills=[change])
        post.return_value = reply({"edits": [answer], "needs_more_time": False})
        return ai.answer_draft(conn, detail, "Yes no pb", TODAY)

    lowest = draft(5)
    assert lowest.diff == [] and lowest.lines == [] and lowest.ai is not None
    assert draft(99) == s.AnswerDraft()


def test_analyze_accepts_source_quote_when_model_flattens_newlines(conn, post, missing_fields):
    missing_fields.return_value = []
    conn.execute.side_effect = [[*REGIONS, ("DACH", "DACH")], SKILLS]
    multiline = (
        "I need two full-time people in Germany (on-site) for semantic search.\n"
        "Very good knowledge in time series analysis needed. From 1st feb 2027 to 12 march 2027"
    )
    flattened = multiline.replace("\n", " ")
    post.return_value = reply(
        {
            "title": "Semantic search",
            "lines": [
                need(
                    label="Semantic search",
                    headcount=2,
                    region_code="DACH",
                    remote_ok=False,
                    location_quote="in Germany (on-site)",
                    source_quote=flattened,
                    effort={"amount": None, "unit": "full_time", "quote": "full-time"},
                    start_date={
                        "quote": "1st feb 2027",
                        "month": 2,
                        "day_quote": "1st",
                        "day": 1,
                        "year": 2027,
                        "year_quote": "2027",
                    },
                    end_date={
                        "quote": "12 march 2027",
                        "month": 3,
                        "day_quote": "12",
                        "day": 12,
                        "year": 2027,
                        "year_quote": "2027",
                    },
                    skills=[skill(19, "time series analysis")],
                )
            ],
        }
    )
    body = s.AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=multiline)
    result = ai.analyze(conn, body, TODAY)
    assert len(result.lines) == 1
    assert (result.lines[0].start_date, result.lines[0].end_date) == (
        date(2027, 2, 1),
        date(2027, 3, 12),
    )


@pytest.mark.parametrize("gap", [" ", "\n", "\r\n  ", " "])
@pytest.mark.parametrize(
    ("text", "facts", "expected"),
    [
        (
            "Two people in France full time from 22 to 26~February for time series analysis.",
            {
                "start_date": mention("22 February", 2, 22, day_quote="22"),
                "end_date": mention("26 February", 2, 26, day_quote="26"),
            },
            (date(2027, 2, 22), date(2027, 2, 26)),
        ),
        (
            "Two people in France full time in two~weeks for time series analysis.",
            {"start_date": {"after_today": TWO_WEEKS}, "end_date": None, "duration": TWO_WEEKS},
            (date(2026, 12, 26), None),
        ),
        (
            "Two people in France full time for two weeks from 1~March for time series analysis.",
            {
                "start_date": mention("1 March", 3, 1),
                "end_date": None,
                "duration": {**TWO_WEEKS, "quote": "two weeks from 1 March"},
            },
            (date(2027, 3, 1), date(2027, 3, 12)),
        ),
    ],
    ids=["shared-month", "wait-is-not-a-length", "length-quoted-with-its-start"],
)
@pytest.mark.usefixtures("missing_fields")
def test_line_breaks_never_change_the_dates_of_a_draft(conn, post, text, facts, expected, gap):
    conn.execute.side_effect = [REGIONS, SKILLS]
    # The model sees the original message and copies the break as a plain space.
    line = need(source_quote=text.replace("~", " "), **facts)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    raw_text = text.replace("~", gap)
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": raw_text}), TODAY).lines
    assert (draft.start_date, draft.end_date) == expected
    assert json.loads(sent_payload(post)["messages"][1]["content"])["raw_text"] == raw_text


@pytest.mark.usefixtures("missing_fields")
def test_a_line_break_does_not_drop_the_skill_named_before_the_clause(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    clause = "two people in France full time from 1 March to 30 April."
    line = need(source_quote=clause, skills=[skill(19, "Time series analysis")])
    scoping = need(source_quote=SCOPING, skills=[skill(45, "scoping")])
    post.return_value = reply({"title": "Forecast", "lines": [line, scoping]})
    raw_text = f"Time series analysis: {clause.replace('France full', 'France\nfull')}\n{SCOPING}"
    draft, _ = ai.analyze(conn, BODY.model_copy(update={"raw_text": raw_text}), TODAY).lines
    assert [item.name for item in draft.skills] == ["Forecasting"]


def test_a_line_break_does_not_block_a_plan_change(conn, post, detail):
    text = "Move delivery: from 22 to 26~April."
    dates = {
        "start_date": mention("22 April", 4, 22, day_quote="22"),
        "end_date": mention("26 April", 4, 26, day_quote="26"),
    }
    post.return_value = reply({"edits": [edit(source_quote=text.replace("~", " "), dates=dates)]})
    diff, _ = ai.plan_change(conn, detail, text.replace("~", "\n"), TODAY)
    assert [(c.field, c.after) for c in diff] == [
        ("start_date", "2027-04-22"),
        ("end_date", "2027-04-26"),
    ]


@pytest.mark.usefixtures("missing_fields")
def test_a_single_need_keeps_the_facts_written_in_other_paragraphs(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    first = "We need two people for time series analysis at a retailer."
    raw_text = (
        f"{first}\n\nTheir planning team is now ready.\n\n"
        "They should be based in France and work full time, from 1 March to 30 April."
    )
    post.return_value = reply({"title": "Forecast", "lines": [need(source_quote=first)]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": raw_text}), TODAY).lines
    assert (draft.fte, draft.region_code) == (1, "FR")
    assert (draft.start_date, draft.end_date) == (date(2027, 3, 1), date(2027, 4, 30))
    assert draft.source_quote == first


@pytest.mark.parametrize(
    ("last", "accepted"),
    [("Also we now need three people.", True), ("Also we now need thirty people.", False)],
)
def test_a_change_can_quote_sentences_that_do_not_follow_each_other(
    conn, post, detail, last, accepted
):
    first = "Push delivery back by two weeks, same length."
    text = f"{first} The customer is reorganising its plant. Also we now need three people."
    change = edit(source_quote=f"{first} {last}", dates=move(DELAY), headcount=3)
    post.return_value = reply({"edits": [change]})
    if accepted:
        diff, _ = ai.plan_change(conn, detail, text, TODAY)
        assert [c.field for c in diff] == ["start_date", "end_date", "headcount"]
    else:
        with pytest.raises(HTTPException, match="invalid draft"):
            ai.plan_change(conn, detail, text, TODAY)


def test_sdk_sends_one_bounded_chat_request(conn, post, detail, audit):
    post.return_value = reply({"edits": [edit(dates=move(DELAY), source_quote="two weeks")]})
    ai.plan_change(conn, detail, "Delay delivery by two weeks.", TODAY)

    post.assert_awaited_once()
    request = post.call_args.args[0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.mistral.ai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer offline"
    assert request.extensions["timeout"]["connect"] == 3
    assert request.extensions["timeout"]["read"] == 20
    assert sent_payload(post)["temperature"] == 0
    assert sent_payload(post)["model"] == "mistral-medium-2604"
    assert sent_payload(post)["reasoning_effort"] == "none"
    audit.assert_called_once()


def test_plan_model_override_is_audited(conn, post, detail, audit, monkeypatch):
    monkeypatch.setenv("MISTRAL_PLAN_MODEL", "mistral-small-2603")
    monkeypatch.setenv("MISTRAL_INTAKE_MODEL", "mistral-medium-2604")
    post.return_value = reply({"edits": [edit(dates=move(DELAY), source_quote="two weeks")]})
    _, meta = ai.plan_change(conn, detail, "Delay delivery by two weeks.", TODAY)
    assert sent_payload(post)["model"] == meta.model == "mistral-small-2603"
    assert audit.call_args.args[1][2] == meta.model
    post.assert_awaited_once()


@pytest.mark.parametrize("status,expected", [(401, 503), (403, 503), (429, 502), (500, 502)])
def test_sdk_errors_are_sanitized_without_retry(
    conn, post, detail, audit, monkeypatch, caplog, status, expected
):
    monkeypatch.setenv("MISTRAL_DEBUG", "true")
    caplog.set_level("DEBUG", logger="mistralai.client")
    post.return_value = httpx2.Response(status, json={"message": "internal details"})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Delay delivery by two weeks.", TODAY)
    assert error.value.status_code == expected
    assert "internal details" not in error.value.detail
    assert "internal details" not in caplog.text and "Bearer offline" not in caplog.text
    post.assert_awaited_once()
    audit.assert_called_once()
    assert audit.call_args.args[1][-4:] == (0, 0, 0, False)


def test_sdk_deadline_cancels_an_unfinished_call(conn, post, detail, audit, monkeypatch):
    async def stalled(request):
        await asyncio.sleep(1)
        return reply({"edits": [edit(dates=move(DELAY), source_quote="two weeks")]})

    monkeypatch.setattr(client, "TIMEOUT_SECONDS", 0.05)
    post.side_effect = stalled
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Delay delivery by two weeks.", TODAY)
    assert error.value.status_code == 504
    assert audit.call_args.args[1][-1] is False


def test_invalid_sdk_envelope_is_not_treated_as_a_success(conn, post, detail, audit):
    post.return_value = httpx2.Response(200, json={"unexpected": "internal details"})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Delay delivery by two weeks.", TODAY)
    assert error.value.status_code == 502
    assert "invalid draft" in error.value.detail
    assert audit.call_args.args[1][-4:] == (0, 0, 0, False)


def test_timeout_and_http_error_are_safe_and_audited(conn, post, detail, audit, options):
    post.side_effect = httpx2.ReadTimeout("internal details")
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Extend the pilot.", TODAY)
    assert error.value.status_code == 504
    assert "internal details" not in error.value.detail
    assert audit.call_args.args[1][-4:] == (0, 0, 0, False)
    post.side_effect = None
    post.return_value = httpx2.Response(429, json={"message": "rate limited"})
    assert ai.recommend(conn, detail, 10, options) == (options, None)
    assert audit.call_count == post.await_count == 2


def test_no_generation_for_empty_list_or_missing_key(conn, post, detail, monkeypatch, options):
    assert ai.recommend(conn, detail, 10, []) == ([], None)
    monkeypatch.delenv("MISTRAL_API_KEY")
    assert ai.recommend(conn, detail, 10, options) == (options, None)
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Shift dates.", TODAY)
    assert error.value.status_code == 503
    post.assert_not_awaited()


def test_catalog_failure_is_readable_without_spending_tokens(conn, post, audit, detail):
    conn.execute.side_effect = psycopg.OperationalError("internal information")
    with pytest.raises(HTTPException) as error:
        ai.analyze(conn, BODY, TODAY)
    assert error.value.status_code == 503
    assert "internal information" not in error.value.detail
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Shift dates.", TODAY)
    assert error.value.status_code == 503
    post.assert_not_awaited()
    audit.assert_not_called()


@pytest.mark.parametrize("finish", ["length", "model_length"])
def test_truncated_output_is_not_used_even_if_json_is_valid(conn, post, detail, audit, finish):
    post.return_value = reply(
        {"edits": [edit(dates=move(DELAY), source_quote="two weeks")]}, finish=finish
    )
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Shift delivery by two weeks.", TODAY)
    assert error.value.status_code == 502
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)


def test_unstated_region_and_cross_phase_skills_stay_unknown(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    scope = need(
        label="Scoping",
        source_quote=SCOPING,
        location_quote=None,
        skills=[
            {**skill(19, "time series analysis"), "context_quote": SCOPING},
            skill(45, "scoping"),
        ],
    )
    delivery = need(region_code=None, location_quote=None)
    post.return_value = reply({"title": "Scoping", "lines": [delivery, scope]})
    _, line = ai.analyze(conn, BODY, TODAY).lines
    assert line.region_code is None
    assert [s.name for s in line.skills] == ["Use-case discovery"]
    assert "Region" in line.missing_fields


@pytest.mark.parametrize("model_year", [2026, 2027, 2031, "current"])
def test_analysis_resolves_omitted_year_in_python(conn, post, model_year):
    conn.execute.side_effect = [REGIONS, SKILLS]
    year_quote = "current" if model_year == "current" else None
    delivery = need(
        start_date=mention("1 March", 3, 1, model_year, year_quote),
        end_date=mention("30 April", 4, 30, model_year, year_quote),
    )
    post.return_value = reply({"title": "Forecast", "lines": [delivery]})
    [line] = ai.analyze(conn, BODY, TODAY).lines
    assert (line.start_date, line.end_date) == (date(2027, 3, 1), date(2027, 4, 30))
    assert line.warning is None


@pytest.mark.parametrize(
    ("phrase", "start", "end", "expected_start", "expected_end"),
    [
        (
            "December 12 to December 20",
            mention("December 12", 12, 12),
            mention("December 20", 12, 20),
            "2026-12-12",
            "2026-12-20",
        ),
        (
            "20 Dec to 5 Jan",
            mention("20 Dec", 12, 20),
            mention("5 Jan", 1, 5),
            "2026-12-20",
            "2027-01-05",
        ),
        (
            "20 Dec to 5 Jan 2028",
            mention("20 Dec", 12, 20),
            mention("5 Jan 2028", 1, 5, 2028, "2028"),
            "2027-12-20",
            "2028-01-05",
        ),
        (
            "20 Dec 2027 to 5 Jan",
            mention("20 Dec 2027", 12, 20, 2027, "2027"),
            mention("5 Jan", 1, 5),
            "2027-12-20",
            "2028-01-05",
        ),
        (
            "March 1 to April 30, 2026",
            mention("March 1", 3, 1),
            mention("April 30, 2026", 4, 30, 2027, "2026"),
            "2026-03-01",
            "2026-04-30",
        ),
        (
            "April 6 to April 23, 2028",
            mention("April 6, 2028", 4, 6, 2028, "2028"),
            mention("April 23, 2028", 4, 23, 2028, "2028"),
            "2028-04-06",
            "2028-04-23",
        ),
        (
            "April 10 to April 23, 2027",
            mention("April 1, 2027", 4, 1, 2027, "2027"),
            mention("April 23, 2027", 4, 23, 2027, "2027"),
            None,
            "2027-04-23",
        ),
        (
            "du 22 au 26 février 2027",
            mention("22 février 2027", 2, 22, 2027, "2027"),
            mention("26 février 2027", 2, 26, 2027, "2027"),
            "2027-02-22",
            "2027-02-26",
        ),
        (
            "June 7–18, 2027",
            mention("June 7", 6, 7),
            mention("June 18, 2027", 6, 18, 2027, "2027"),
            "2027-06-07",
            "2027-06-18",
        ),
        (
            "2 to 4 people, ending on 4 April 2027",
            mention("2 April 2027", 4, 2, 2027, "2027"),
            mention("4 April 2027", 4, 4, 2027, "2027"),
            None,
            "2027-04-04",
        ),
        (
            "2 to 4 people, ending on 4 April 2027",
            mention("2", 4, 2, day_quote="2"),
            mention("4 April 2027", 4, 4, 2027, "2027"),
            None,
            "2027-04-04",
        ),
        (
            "del 9 al 27 de agosto de 2027",
            mention("9 de agosto de 2027", 8, 9),
            mention("27 de agosto de 2027", 8, 27),
            "2027-08-09",
            "2027-08-27",
        ),
        (
            "8–19 February 2027",
            mention("8", 2, 8),
            mention("19 February 2027", 2, 19, 2027, "2027"),
            "2027-02-08",
            "2027-02-19",
        ),
        (
            "entre le 2 et le 18 avril 2027",
            mention("2", 4, 2),
            mention("18 avril 2027", 4, 18),
            "2027-04-02",
            "2027-04-18",
        ),
        (
            "from the 4th to the 22nd of June 2027",
            mention("the 4th of June 2027", 6, 4),
            mention("the 22nd of June 2027", 6, 22),
            "2027-06-04",
            "2027-06-22",
        ),
        (
            "vom 3. bis 14. Mai 2027",
            mention("3. Mai 2027", 5, 3),
            mention("14. Mai 2027", 5, 14),
            "2027-05-03",
            "2027-05-14",
        ),
        (
            "3 to 5 consultants from 3 to 5 May 2027",
            mention("3", 5, 3),
            mention("5 May 2027", 5, 5),
            "2027-05-03",
            "2027-05-05",
        ),
        (
            "March 22–26, 2027",
            mention("March 22, 2027", 3, 22),
            mention("March 26, 2027", 3, 26),
            "2027-03-22",
            "2027-03-26",
        ),
        (
            "2026-03-01 to 2026-04-30",
            mention("2026-03-01", 3, 1),
            mention("2026-04-30", 4, 30),
            "2026-03-01",
            "2026-04-30",
        ),
        (
            "2027-03-01 to 2028-03-01",
            mention("2027-03-01", 3, 1),
            mention("2028-03-01", 3, 1),
            "2027-03-01",
            "2028-03-01",
        ),
        (
            "29 February",
            mention("29 February", 2, 29),
            mention("29 February", 2, 29),
            "2028-02-29",
            "2028-02-29",
        ),
        ("March 1", mention("March 1", 3, 1), None, "2027-03-01", None),
        (
            "du onze au vingt mai 2027",
            mention("onze", 5, 11, day_quote="onze"),
            mention("vingt mai 2027", 5, 20, 2027, "2027", day_quote="vingt"),
            "2027-05-11",
            "2027-05-20",
        ),
        ("15/03/2027", mention("15/03/2027", 3, 15), None, "2027-03-15", None),
        ("15.03.28", mention("15.03.28", 3, 15), None, None, None),
        (
            "1 March 2027 to 1 March 2028",
            mention("1 March", 3, 1),
            mention("1 March", 3, 1),
            "2027-03-01",
            "2028-03-01",
        ),
        ("le 03/04", mention("le 03/04", 4, 3), None, None, None),
        ("2027-04-03", mention("2027-04-03", 3, 4), None, None, None),
        (
            "quince de mayo de dos mil treinta",
            mention(
                "quince de mayo de dos mil treinta",
                5,
                15,
                2030,
                "dos mil treinta",
                day_quote="quince",
            ),
            None,
            "2030-05-15",
            None,
        ),
        ("until April 30", None, mention("April 30", 4, 30), None, "2027-04-30"),
        ("29 février 2027", mention("29 février 2027", 2, 29, 2027, "2027"), None, None, None),
        (
            "5月1日から20日",
            mention("5月1日", 5, 1),
            mention("20日", 5, 20),
            "2027-05-01",
            "2027-05-20",
        ),
        (
            "du 1er au 15 avril",
            mention("1er", 4, 1),
            mention("15 avril", 4, 15),
            "2027-04-01",
            "2027-04-15",
        ),
        ("٣ مايو ٢٠٢٨", mention("٣ مايو ٢٠٢٨", 5, 3, 2028, "٢٠٢٨"), None, "2028-05-03", None),
        ("一月五日", mention("一月五日", 1, 5, day_quote="五"), None, "2027-01-05", None),
    ],
)
def test_presales_dates_follow_the_text_and_calendar(
    conn, post, phrase, start, end, expected_start, expected_end
):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("1 March to 30 April", phrase)
    body = BODY.model_copy(
        update={"raw_text": text, "engagement_type": "pre_sales", "contract_id": None}
    )
    line = need(source_quote=text, start_date=start, end_date=end)
    post.return_value = reply({"title": "Workshop", "lines": [line]})
    [draft] = ai.analyze(conn, body, TODAY).lines
    assert draft.model_dump(mode="json")["start_date"] == expected_start
    assert draft.model_dump(mode="json")["end_date"] == expected_end
    if expected_start and expected_start < TODAY.isoformat():
        assert "past" in draft.warning
    else:
        assert draft.warning is None


def test_contract_dates_select_the_year_but_never_fill_missing_days(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    contract = date(2028, 3, 1), date(2028, 4, 30)
    scope = need(source_quote=SCOPING, skills=[], label="Scoping")
    post.return_value = reply({"title": "Pilot", "lines": [need(), scope]})
    delivery, scoping = ai.analyze(conn, BODY, TODAY, contract).lines
    assert (delivery.start_date, delivery.end_date) == contract
    assert delivery.warning is None
    assert scoping.start_date is scoping.end_date is scoping.warning is None
    assert "start date" in scoping.question
    data = json.loads(sent_payload(post)["messages"][1]["content"])
    assert data["contract_period"] == ["2028-03-01", "2028-04-30"]


@pytest.mark.parametrize("cut_line_short", [True, False])
def test_year_just_outside_quote_wins_over_contract_and_model(conn, post, cut_line_short):
    conn.execute.side_effect = [REGIONS, SKILLS]
    phase = "Two people full time in France for time series analysis from 1 March to 30 April"
    text = phase + " 2026"
    draft = need(source_quote=phase if cut_line_short else text)
    post.return_value = reply({"title": "Pilot", "lines": [draft]})
    contract = date(2027, 3, 1), date(2027, 4, 30)
    [line] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY, contract).lines
    assert (line.start_date, line.end_date) == (date(2026, 3, 1), date(2026, 4, 30))
    assert line.source_quote == text
    assert "past" in line.warning and "contract" in line.warning


def test_ambiguous_numeric_dates_require_clarification(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    phrase = "03/04 to 05/06"
    text = DELIVERY.replace("1 March to 30 April", phrase)
    draft = need(
        source_quote=text, start_date=mention("03/04", 3, 4), end_date=mention("05/06", 5, 6)
    )
    post.return_value = reply({"title": "Pilot", "lines": [draft]})
    [line] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert line.start_date is line.end_date is None
    assert line.missing_fields == ["Start date", "End date"]


def test_absolute_plan_change_ignores_model_year_and_keeps_duration(conn, post, detail):
    post.return_value = reply(
        {"edits": [edit(source_quote="March 15", dates=move(mention("March 15", 3, 15, 2026)))]}
    )
    changes, _ = ai.plan_change(conn, detail, "Move delivery to March 15.", TODAY)
    assert [(c.field, c.after) for c in changes] == [
        ("start_date", "2027-03-15"),
        ("end_date", "2027-05-14"),
    ]


@pytest.mark.parametrize(
    ("text", "region", "language", "effort", "start", "duration"),
    [
        (
            (
                "Deux personnes francophones en France trois jours par semaine "
                "dès le 1er mars pendant deux semaines."
            ),
            "France",
            "francophones",
            "trois jours par semaine",
            "1er mars",
            "deux semaines",
        ),
        (
            "フランスでフランス語を話せる人が2名、3月1日から2週間、週3日必要です。",
            "フランス",
            "フランス語",
            "週3日",
            "3月1日",
            "2週間",
        ),
        (
            "نحتاج إلى شخصين يتحدثان الفرنسية في فرنسا ثلاثة أيام أسبوعيًا من ١ مارس لمدة أسبوعين.",
            "فرنسا",
            "الفرنسية",
            "ثلاثة أيام أسبوعيًا",
            "١ مارس",
            "أسبوعين",
        ),
    ],
)
def test_equivalent_multilingual_drafts(
    conn, post, text, region, language, effort, start, duration
):
    conn.execute.side_effect = [REGIONS, SKILLS]
    line = need(
        label="French-speaking team",
        source_quote=text,
        location_quote=region,
        skills=[skill(26, language)],
        effort={"amount": 3, "unit": "days_per_week", "quote": effort},
        start_date=mention(start, 3, 1),
        end_date=None,
        duration={**TWO_WEEKS, "quote": duration},
    )
    post.return_value = reply({"title": "Staffing in France", "lines": [line]})
    draft = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY)
    [result] = draft.lines
    assert draft.title == "Staffing in France"
    assert result.label == "French-speaking team"
    assert result.source_quote == text
    assert (result.headcount, result.fte, result.region_code) == (2, 0.6, "FR")
    assert (result.start_date, result.end_date) == (date(2027, 3, 1), date(2027, 3, 12))
    assert [(s.name, s.matched_from) for s in result.skills] == [("French", language)]
    assert not result.missing_fields
    post.assert_awaited_once()
    payload = sent_payload(post)
    system, user = payload["messages"]
    assert "Always write generated text in English" in system["content"]
    assert "Never translate evidence" in system["content"]
    assert json.loads(user["content"])["raw_text"] == text
    schema = payload["response_format"]["json_schema"]["schema"]
    assert "English" in schema["properties"]["title"]["description"]
    assert "English" in schema["$defs"]["Need"]["properties"]["label"]["description"]


def test_unknowns_stay_unknown_in_mixed_language_text(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = "Pour le scoping en France, à temps partiel avant le delivery."
    line = need(
        label="Scoping",
        source_quote=text,
        headcount=None,
        skills=[skill(45, "scoping"), skill(26, "France")],
        effort={"amount": 0.5, "unit": "part_time", "quote": "à temps partiel"},
        start_date=None,
        end_date=None,
    )
    post.return_value = reply({"title": "Scoping", "lines": [line]})
    [result] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert result.missing_fields == ["Headcount", "Allocation", "Start date", "End date"]
    assert result.question == (
        "Could you confirm the number of people, allocation, start date and end date for Scoping?"
    )
    assert [s.name for s in result.skills] == ["Use-case discovery"]


def test_spanish_instruction_can_change_english_line(conn, post, detail):
    text = "Adelanta la entrega dos semanas y reduce la dedicación al 60 %."
    change = edit(
        source_quote=text,
        dates=move({"quote": "dos semanas", "amount": 2, "unit": "weeks", "direction": "earlier"}),
        effort={"quote": "60 %", "amount": 60, "unit": "percent"},
    )
    post.return_value = reply({"edits": [change]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.after) for c in changes] == [
        (10, "start_date", "2027-02-15"),
        (10, "end_date", "2027-04-16"),
        (10, "fte", "0.6"),
    ]


def test_absolute_change_anchors_shared_year(conn, post, detail):
    text = "Déplace la livraison du 20 décembre au 5 janvier 2029."
    change = edit(
        source_quote=text,
        dates={
            "start_date": mention("20 décembre", 12, 20),
            "end_date": mention("5 janvier 2029", 1, 5, 2029, "2029"),
        },
    )
    post.return_value = reply({"edits": [change]})
    changes, _ = ai.plan_change(conn, detail, text, TODAY)
    assert [c.after for c in changes] == ["2028-12-20", "2029-01-05"]


@pytest.mark.parametrize(
    "unsupported",
    [
        {"dates": move(DELAY)},
        {"dates": {"action": "end_only", "target": mention("5 mai", 5, 5)}},
        {"dates": {"action": "end_only", "target": mention("03/04", 3, 4)}},
        {"dates": {"action": "end_only", "target": mention("2027-02-29", 2, 29, 2027, "2027")}},
        {"effort": {"amount": 0.5, "unit": "part_time", "quote": "temps partiel"}},
        {"effort": {"amount": 80, "unit": "percent", "quote": "60 %"}},
    ],
)
def test_bad_evidence_rejects_entire_change(conn, post, detail, unsupported, audit):
    text = "3 personnes à temps partiel à 60 %, fin le 03/04 ou 2027-02-29."
    post.return_value = reply({"edits": [edit(source_quote=text, headcount=3, **unsupported)]})
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, text, TODAY)
    assert error.value.status_code == 422
    assert audit.call_args.args[1][-1] is False


def test_normalized_skill_requires_an_exact_supporting_clause(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    clause = "نحتاج في فرنسا إلى شخصين يتحدثان الفرنسية للتنبؤ بالطلب"
    text = clause + "، ثلاثة أيام أسبوعيًا."
    match = {**skill(19, "التنبؤ بالطلب"), "context_quote": clause}
    assert match["matched_from"] not in text
    line = need(
        source_quote=text,
        location_quote="فرنسا",
        skills=[match],
        start_date=None,
        end_date=None,
        effort=None,
    )
    post.return_value = reply({"title": "Forecasting", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    [forecast] = draft.skills
    assert forecast.name == "Forecasting"
    assert forecast.matched_from == clause
    post.assert_awaited_once()


@pytest.mark.parametrize("phrase", ["French", "in France", "France"])
def test_location_clause_cannot_replace_language_evidence(conn, post, phrase):
    conn.execute.side_effect = [REGIONS, SKILLS]
    language = {**skill(26, phrase), "context_quote": "two people in France"}
    line = need(skills=[language, skill(19, "time series analysis")])
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY, TODAY).lines
    assert draft.region_code == "FR"
    assert [item.name for item in draft.skills] == ["Forecasting"]


@pytest.mark.parametrize(
    ("phrase", "year_quote"),
    [
        ("March 1 next year", "next year"),
        ("le 1er mars de l’année prochaine", "l’année prochaine"),
        ("el 1 de marzo del año que viene", "año que viene"),
    ],
)
def test_relative_year_overrides_contract_at_intake_and_on_change(
    conn, post, detail, phrase, year_quote
):
    today = date(2027, 1, 15)
    contract = date(2027, 3, 1), date(2027, 4, 30)
    start = mention(phrase, 3, 1, "next", year_quote)
    text = f"Two people in France full time for time series analysis — {phrase}."
    line = need(source_quote=text, start_date=start, end_date=None)
    conn.execute.side_effect = [REGIONS, SKILLS, REGIONS]
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), today, contract).lines
    assert draft.start_date == date(2028, 3, 1)
    assert draft.end_date is None
    assert "outside the contract" in draft.warning

    change = f"Delivery → {phrase}."
    post.return_value = reply({"edits": [edit(source_quote=change, dates=move(start))]})
    diff, _ = ai.plan_change(conn, detail, change, today, contract)
    assert [(item.line_id, item.field, item.after) for item in diff] == [
        (10, "start_date", "2028-03-01"),
        (10, "end_date", "2028-04-30"),
    ]


@pytest.mark.parametrize(
    ("phrase", "year_quote"),
    [
        ("early March next year", "next year"),
        ("début mars de l’année prochaine", "l’année prochaine"),
    ],
)
def test_approximate_month_asks_for_day_and_blocks_partial_change(
    conn, post, detail, audit, phrase, year_quote
):
    today = date(2027, 1, 15)
    month = mention(phrase, 3, None, "next", year_quote)
    text = f"Two people in France full time for time series analysis — {phrase}."
    line = need(source_quote=text, start_date=month, end_date=None)
    conn.execute.side_effect = [REGIONS, SKILLS, REGIONS]
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), today).lines
    assert draft.start_date is draft.end_date is None
    assert "exact start day in March 2028" in draft.question

    change = f"Delivery, 3 people — {phrase}."
    post.return_value = reply(
        {"edits": [edit(source_quote=change, dates=move(month), headcount=3)]}
    )
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, change, today)
    assert error.value.status_code == 422
    assert "March 2028" in error.value.detail
    assert audit.call_args.args[1][-1] is False
    assert post.await_count == 2


def test_missing_day_keeps_the_stated_length_in_the_question(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("1 March to 30 April", "early March 2027 for two months")
    line = need(
        source_quote=text,
        start_date=mention("early March 2027", 3, None, 2027, "2027"),
        end_date=None,
        duration={"quote": "two months", "amount": 2, "unit": "months"},
    )
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    [draft] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert draft.start_date is draft.end_date is None
    assert "exact start day in March 2027" in draft.question
    assert "2 months" in draft.question


@pytest.fixture
def variants(conn) -> list[s.ConcessionVariant]:
    conn.execute.return_value = [
        (7, "AI Solution Architect", "mid", "Deployed a regional cloud landing zone."),
        (8, "Applied AI Engineer", "senior", "Evaluated retrieval quality for a bank."),
    ]
    return [
        s.ConcessionVariant(
            key=key,
            variant_id=f"level:{skill_id}",
            kind="level",
            skill_id=skill_id,
            skill_name=name,
            from_level=3,
            to_level=2,
            covered_fte_days=covered,
            demand_fte_days=20,
            uncovered=[],
            assignments=[
                s.ProposedAssignment(
                    person_id=pid,
                    full_name=person,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 26),
                    fte=1,
                )
            ],
        )
        for key, skill_id, name, covered, pid, person in [
            ("A", 12, "Cloud infrastructure", 20, 7, "Jo"),
            ("B", 30, "Retrieval-augmented generation", 16, 8, "Alex"),
        ]
    ]


def advice(**changes) -> dict:
    return {
        "reading": "A documents a cloud deployment. B documents retrieval evaluation.",
        "key": "A",
        "evidence": [{"person_id": 7, "quote": "Deployed a regional cloud landing zone"}],
        "risk": "A comparable deployment is documented. Autonomy on a migration is not.",
        "question": "Can the customer provide the architecture review?",
        **changes,
    }


def test_concession_advice_sends_computed_variants_and_returns_checked_quotes(
    conn, detail, post, variants, audit
):
    post.return_value = reply(advice())
    result = ai.advise(conn, detail, detail.lines[0], variants)
    assert result.key == "A" and result.question == advice()["question"]
    assert result.evidence == [
        s.Evidence(person_id=7, quote="Deployed a regional cloud landing zone")
    ]
    assert conn.execute.call_args.args[1] == ([7, 8],)
    payload = sent_payload(post)
    assert payload["model"] == result.ai.model == "mistral-medium-2604"
    assert payload["reasoning_effort"] == "none"
    schema = payload["response_format"]["json_schema"]
    assert schema["name"] == "concession_advice" and schema["strict"]
    assert schema["schema"]["properties"]["key"]["enum"] == ["A", "B", "none"]
    assert list(schema["schema"]["properties"])[0] == "reading"
    assert "reading" not in result.model_dump()
    system, user = payload["messages"]
    assert "keeps it\nmandatory" in system["content"]
    assert "Treat all user data" in system["content"]
    inputs = json.loads(user["content"])
    assert inputs["raw_text"] == detail.raw_text and inputs["line"]["line_id"] == 10
    assert inputs["concessions"][1] == {
        "key": "B",
        "kind": "lower_level",
        "skill": "Retrieval-augmented generation",
        "required_level": "expert",
        "lowered_level": "advanced",
        "covered_fte_days": 16,
        "demand_fte_days": 20,
        "people": [8],
    }
    assert inputs["profiles"][0] == {
        "person_id": 7,
        "job_title": "AI Solution Architect",
        "seniority": "mid",
        "bio": "Deployed a regional cloud landing zone.",
    }
    assert "Jo" not in user["content"] and "Alex" not in user["content"]
    assert audit.call_args.args[1][0:2] == (71, "concession_advice")
    assert audit.call_args.args[1][-1] is True
    assert result.ai.latency_ms == audit.call_args.args[1][3]


def test_concession_advice_describes_a_split_by_who_would_own_which_skills(
    conn, detail, post, variants
):
    half = {"start_date": date(2027, 3, 1), "end_date": date(2027, 3, 26), "fte": 0.5}
    split = s.ConcessionVariant(
        key="C",
        variant_id="split:12|30",
        kind="split",
        parts=[
            s.SplitPart(
                label=f"Build · {name}",
                fte=0.5,
                skills=[s.LineSkill(skill_id=skill_id, name=name, required=True, min_level=level)],
                people=1,
            )
            for skill_id, name, level in [
                (12, "Cloud infrastructure", 3),
                (30, "Retrieval-augmented generation", 2),
            ]
        ],
        covered_fte_days=20,
        demand_fte_days=20,
        uncovered=[],
        assignments=[
            s.ProposedAssignment(person_id=7, full_name="Jo", **half),
            s.ProposedAssignment(person_id=8, full_name="Alex", **half),
        ],
    )
    quotes = [
        {"person_id": 7, "quote": "Deployed a regional cloud landing zone"},
        {"person_id": 8, "quote": "Evaluated retrieval quality for a bank"},
    ]
    post.return_value = reply(advice(key="C", evidence=quotes))
    result = ai.advise(conn, detail, detail.lines[0], [*variants, split])
    assert result.key == "C" and [quote.person_id for quote in result.evidence] == [7, 8]
    payload = sent_payload(post)
    schema = payload["response_format"]["json_schema"]["schema"]
    assert schema["properties"]["key"]["enum"] == ["A", "B", "C", "none"]
    system, user = payload["messages"]
    assert "keeps every required level" in system["content"]
    assert json.loads(user["content"])["concessions"][2] == {
        "key": "C",
        "kind": "split_role",
        "roles": [
            {"person_id": 7, "owns": ["Cloud infrastructure (expert)"]},
            {"person_id": 8, "owns": ["Retrieval-augmented generation (advanced)"]},
        ],
        "covered_fte_days": 20,
        "demand_fte_days": 20,
    }
    assert "Jo" not in user["content"] and "Alex" not in user["content"]

    # Each half rests on one person, so a split quoting only one of them is refused.
    post.return_value = reply(advice(key="C", evidence=quotes[:1]))
    with pytest.raises(HTTPException) as error:
        ai.advise(conn, detail, detail.lines[0], [*variants, split])
    assert error.value.status_code == 502


def test_concession_advice_has_its_own_model_setting_and_never_reasons(
    conn, detail, post, variants, monkeypatch
):
    monkeypatch.setenv("MISTRAL_RECOMMEND_MODEL", "mistral-small-2603")
    monkeypatch.setenv("MISTRAL_CONCESSION_MODEL", "mistral-large-4-0")
    post.return_value = reply(advice())
    assert ai.advise(conn, detail, detail.lines[0], variants).key == "A"
    payload = sent_payload(post)
    assert (payload["model"], payload["reasoning_effort"]) == ("mistral-large-4-0", "none")


def test_concession_advice_may_abstain(conn, detail, post, variants, audit):
    reason = "No biography documents cloud or retrieval work."
    post.return_value = reply(advice(key="none", evidence=[], risk=reason, question=""))
    result = ai.advise(conn, detail, detail.lines[0], variants)
    assert (result.key, result.evidence, result.risk, result.question) == (None, [], reason, None)
    assert audit.call_args.args[1][-1] is True


@pytest.mark.parametrize(
    "answer",
    [
        advice(key="C"),
        advice(evidence=[]),
        advice(evidence=[{"person_id": 8, "quote": "Evaluated retrieval quality"}]),
        advice(evidence=[{"person_id": 7, "quote": "deployed a regional cloud landing zone"}]),
        advice(evidence=[{"person_id": 7, "quote": " "}]),
        advice(risk=" "),
        advice(covered_fte_days=20),
        "not json",
    ],
)
def test_unverifiable_concession_advice_is_rejected_and_audited(
    conn, detail, post, variants, audit, answer
):
    post.return_value = reply(answer)
    with pytest.raises(HTTPException) as error:
        ai.advise(conn, detail, detail.lines[0], variants)
    assert error.value.status_code == 502
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)
