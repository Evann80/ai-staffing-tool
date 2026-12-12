"""Exercise the actual Mistral payloads and validators without network or database access."""

import asyncio
import json
import sys
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import httpx2
import psycopg
import pytest
from fastapi import HTTPException
from mistralai.client.chat import Chat

from app import ai, db
from app.ai import client
from app.ai.drafts import Plan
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
TWO_WEEKS = {"amount": 2, "unit": "weeks"}


@pytest.fixture
def missing_fields(monkeypatch: pytest.MonkeyPatch) -> Mock:
    # Drive the questions with the submission service's answer, independently of its rules.
    check = Mock(return_value=[])
    monkeypatch.setitem(sys.modules, "app.requests_data", SimpleNamespace(missing_fields=check))
    return check


@pytest.fixture
def post(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    monkeypatch.delenv("MISTRAL_SMALL_MODEL", raising=False)
    monkeypatch.delenv("MISTRAL_RECOMMEND_MODEL", raising=False)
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
        label="Delivery",
        start_date=date(2027, 3, 1),
        end_date=date(2027, 4, 30),
        fte=1.0,
        headcount=2,
        region_code="FR",
        remote_ok=False,
        skills=[],
    )
    scope = line.model_copy(update={"line_id": 11, "label": "Scoping"})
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
    return {"skill_id": skill_id, "matched_from": words, "required": True, "min_level": 2}


def need(**overrides) -> dict:
    return {
        "label": "Delivery",
        "headcount": 2,
        "effort": {"amount": 1, "unit": "fte", "quote": "full time"},
        "location_quote": "France",
        "period_quote": "1 March to 30 April",
        "start_date": "2027-03-01",
        "end_date": "2027-04-30",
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
        headcount=None,
        period_quote=None,
        start_date=None,
        end_date=None,
        source_quote=SCOPING,
        effort={"amount": 0.5, "unit": "fte", "quote": effort_quote},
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
    assert "untrusted" in system["content"] and "part time" in system["content"]
    inputs = json.loads(user["content"])
    assert inputs["today"] == TODAY.isoformat() and inputs["raw_text"] == BODY.raw_text
    assert inputs["skills"][0]["description"] == SKILLS[0][3]
    assert payload["reasoning_effort"] == "none"
    assert payload["model"] == result.ai.model == "mistral-small-2603"
    output = payload["response_format"]
    assert output["type"] == "json_schema" and output["json_schema"]["strict"]
    schema = output["json_schema"]["schema"]["$defs"]
    assert schema["SkillMatch"]["properties"]["skill_id"]["enum"] == [19, 26, 45]
    assert "question" not in schema["Need"]["properties"]
    sql, row = audit.call_args.args
    assert "INSERT INTO ai_calls" in sql
    assert row == (None, "analyze_request", result.ai.model, result.ai.latency_ms, 320, 92, 0, True)


@pytest.mark.parametrize(
    "period_quote", [None, "", "before delivery", "March 1 to March 12", "March 1 to April 30"]
)
def test_unscheduled_phase_cannot_borrow_or_invent_dates(conn, post, period_quote, missing_fields):
    missing_fields.side_effect = [[], ["Allocation", "Start date", "End date"]]
    conn.execute.side_effect = [REGIONS, SKILLS]
    first = "Two full-time people in France for time series analysis from March 1 to April 30"
    second = "one person part time in France for scoping before delivery."
    body = BODY.model_copy(update={"raw_text": f"{first}, plus {second}"})
    delivery = need(
        source_quote=first,
        period_quote="March 1 to April 30",
        effort={"amount": 1, "unit": "fte", "quote": "full-time"},
    )
    scoping = need(
        label="Scoping",
        headcount=1,
        source_quote=second,
        skills=[skill(45, "scoping")],
        effort={"amount": 0.5, "unit": "fte", "quote": second},
        period_quote=period_quote,
        start_date="2027-03-01",
        end_date="2027-03-12",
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
    assert "period_quote" in sent_payload(post)["messages"][0]["content"]


@pytest.mark.parametrize(
    ("when", "end"),
    [
        ("March 1", None),
        ("March 1 for three weeks", None),
        ("March 1 for two weeks", date(2027, 3, 12)),
        ("2027-03-01 for 2 weeks", date(2027, 3, 12)),
    ],
)
@pytest.mark.usefixtures("missing_fields")
def test_duration_requires_its_own_amount_and_unit(conn, post, when, end):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = f"Two people for time series analysis in France full time from {when}."
    line = need(source_quote=text, period_quote=when, duration=TWO_WEEKS, end_date=None)
    post.return_value = reply({"title": "Forecast", "lines": [line]})
    result = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY)
    assert result.lines[0].start_date == date(2027, 3, 1)
    assert result.lines[0].end_date == end


@pytest.mark.parametrize(
    ("phrase", "amount", "unit", "fte"),
    [
        ("one-hour", 1, "hours", 0.125),
        ("part-time at 60%", 60, "percent", 0.6),
        ("half time", 0.5, "fte", 0.5),
        ("three days a week", 3, "days_per_week", 0.6),
    ],
)
@pytest.mark.usefixtures("missing_fields")
def test_explicit_effort_and_language_are_kept(conn, post, phrase, amount, unit, fte):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = f"One French-speaking facilitator in France, {phrase} on 1 March."
    line = need(
        headcount=1,
        source_quote=text,
        period_quote="1 March",
        end_date="2027-03-01",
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


def edit(**changes) -> dict:
    return {
        "line_id": 10,
        "shift": None,
        "start_date": None,
        "end_date": None,
        "headcount": None,
        "headcount_delta": None,
        "effort": None,
        "remote_ok": None,
        "region_code": None,
        **changes,
    }


def test_shift_moves_both_boundaries_and_leaves_scoping_alone(conn, post, detail, audit):
    post.return_value = reply({"edits": [edit(shift=TWO_WEEKS)]})
    text = "Push delivery back two weeks. Keep scoping as planned."
    changes, meta = ai.plan_change(conn, detail, text, TODAY)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == [
        (10, "start_date", "2027-03-01", "2027-03-15"),
        (10, "end_date", "2027-04-30", "2027-05-14"),
    ]
    payload = sent_payload(post)
    system, user = payload["messages"]
    schema = payload["response_format"]["json_schema"]
    assert schema["name"] == "Plan" and schema["strict"]
    assert "edits" in schema["schema"]["properties"]
    assert "shift" in system["content"] and "extension" in system["content"]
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


def test_plan_accepts_explicit_iso_boundaries_in_final_text(conn, post, detail):
    dates = edit(start_date="2027-03-15", end_date="2027-05-14")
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
        {"edits": [edit(shift="2027-02-29")]},
        {"edits": [edit(start_date="20270315")]},
        {"edits": [edit(end_date="2027-W11-1")]},
        {"edits": [edit(shift="2027-03-15T00:00:00")]},
        {"edits": [edit(start_date=1805068800)]},
        {"edits": [edit(headcount="3")]},
    ],
)
def test_rejected_plan_keeps_usage_without_retry(conn, post, detail, audit, answer):
    # As on the network, the body is unread when the response hook runs.
    envelope = reply(answer)
    post.return_value = httpx2.Response(
        200, headers=envelope.headers, stream=httpx2.ByteStream(envelope.content)
    )
    with pytest.raises(HTTPException) as error:
        ai.plan_change(conn, detail, "Move delivery to 2027-03-15.", TODAY)
    assert error.value.status_code == 502
    post.assert_awaited_once()
    audit.assert_called_once()
    assert audit.call_args.args[1][-4:] == (320, 92, 0, False)


def test_extension_changes_end_only(conn, post, detail):
    post.return_value = reply({"edits": [edit(end_date=TWO_WEEKS)]})
    changes, _ = ai.plan_change(conn, detail, "Extend delivery two weeks.", TODAY)
    assert [(c.field, c.after) for c in changes] == [("end_date", "2027-05-14")]


def test_volume_and_location_changes_use_only_current_values(conn, post, detail):
    change = edit(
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


@pytest.mark.parametrize(
    "edits",
    [
        [],
        [edit(line_id=45)],
        [edit(remote_ok=False)],
        [edit(headcount_delta=-2)],
        [edit(shift=TWO_WEEKS, end_date=TWO_WEEKS)],
        [edit(start_date="2027-05-01")],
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


def test_large_uses_only_final_text_and_preserves_every_option(
    conn, detail, post, options, audit, monkeypatch
):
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
    assert "exact contiguous quote" in system["content"]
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


def test_sdk_sends_one_bounded_chat_request(conn, post, detail, audit):
    post.return_value = reply({"edits": [edit(shift=TWO_WEEKS)]})
    with patch.object(Chat, "parse_async", autospec=True, side_effect=Chat.parse_async) as parse:
        ai.plan_change(conn, detail, "Delay delivery by two weeks.", TODAY)

    parse.assert_awaited_once()
    assert parse.await_args.kwargs["response_format"] is Plan
    post.assert_awaited_once()
    request = post.call_args.args[0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.mistral.ai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer offline"
    assert request.extensions["timeout"]["connect"] == 3
    assert request.extensions["timeout"]["read"] == 20
    assert sent_payload(post)["temperature"] == 0
    audit.assert_called_once()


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
        return reply({"edits": [edit(shift=TWO_WEEKS)]})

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
    post.return_value = reply({"edits": [edit(shift=TWO_WEEKS)]}, finish=finish)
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
        skills=[skill(19, "time series analysis"), skill(45, "scoping")],
    )
    post.return_value = reply({"title": "Scoping", "lines": [scope]})
    [line] = ai.analyze(conn, BODY, TODAY).lines
    assert line.region_code is None
    assert [s.name for s in line.skills] == ["Use-case discovery"]
    assert "Region" in line.missing_fields


@pytest.mark.parametrize("model_year", [2026, 2027, 2031])
def test_analysis_resolves_omitted_year_in_python(conn, post, model_year):
    conn.execute.side_effect = [REGIONS, SKILLS]
    delivery = need(start_date=f"{model_year}-03-01", end_date=f"{model_year}-04-30")
    post.return_value = reply({"title": "Forecast", "lines": [delivery]})
    [line] = ai.analyze(conn, BODY, TODAY).lines
    assert (line.start_date, line.end_date) == (date(2027, 3, 1), date(2027, 4, 30))
    assert line.warning is None


@pytest.mark.parametrize(
    ("phrase", "start", "end", "expected_start", "expected_end"),
    [
        ("December 12 to December 20", "2025-12-12", "2025-12-20", "2026-12-12", "2026-12-20"),
        ("20 Dec to 5 Jan", "2026-12-20", "2026-01-05", "2026-12-20", "2027-01-05"),
        ("20 Dec to 5 Jan 2028", "2026-12-20", "2026-01-05", "2027-12-20", "2028-01-05"),
        ("20 Dec 2027 to 5 Jan", "2027-12-20", "2027-01-05", "2027-12-20", "2028-01-05"),
        ("March 1 to April 30, 2026", "2027-03-01", "2027-04-30", "2026-03-01", "2026-04-30"),
        ("2026-03-01 to 2026-04-30", "2026-03-01", "2026-04-30", "2026-03-01", "2026-04-30"),
        ("2027-03-01 to 2028-03-01", "2027-03-01", "2028-03-01", "2027-03-01", "2028-03-01"),
        ("29 February", "2024-02-29", "2024-02-29", "2028-02-29", "2028-02-29"),
        ("March 1", "2026-03-01", None, "2027-03-01", None),
        ("until April 30", None, "2026-04-30", None, "2027-04-30"),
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
    line = need(source_quote=text, period_quote=phrase, start_date=start, end_date=end)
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
    scope = need(source_quote=SCOPING, skills=[], label="Scoping", period_quote=None)
    post.return_value = reply({"title": "Pilot", "lines": [need(), scope]})
    delivery, scoping = ai.analyze(conn, BODY, TODAY, contract).lines
    assert (delivery.start_date, delivery.end_date) == contract
    assert delivery.warning is None
    assert scoping.start_date is scoping.end_date is scoping.warning is None
    assert "start date" in scoping.question
    data = json.loads(sent_payload(post)["messages"][1]["content"])
    assert data["contract_period"] == ["2028-03-01", "2028-04-30"]


def test_year_just_outside_quote_wins_over_contract_and_model(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    text = DELIVERY.replace("30 April", "30 April 2026")
    draft = need(source_quote=text)
    post.return_value = reply({"title": "Pilot", "lines": [draft]})
    contract = date(2027, 3, 1), date(2027, 4, 30)
    [line] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY, contract).lines
    assert (line.start_date, line.end_date) == (date(2026, 3, 1), date(2026, 4, 30))
    assert "past" in line.warning and "contract" in line.warning


def test_ambiguous_numeric_dates_require_clarification(conn, post):
    conn.execute.side_effect = [REGIONS, SKILLS]
    phrase = "03/04 to 05/06"
    text = DELIVERY.replace("1 March to 30 April", phrase)
    draft = need(source_quote=text, period_quote=phrase)
    post.return_value = reply({"title": "Pilot", "lines": [draft]})
    [line] = ai.analyze(conn, BODY.model_copy(update={"raw_text": text}), TODAY).lines
    assert line.start_date is line.end_date is None
    assert line.missing_fields == ["Start date", "End date"]


def test_absolute_plan_change_ignores_model_year_and_keeps_duration(conn, post, detail):
    post.return_value = reply({"edits": [edit(shift="2026-03-15")]})
    changes, _ = ai.plan_change(conn, detail, "Move delivery to March 15.", TODAY)
    assert [(c.field, c.after) for c in changes] == [
        ("start_date", "2027-03-15"),
        ("end_date", "2027-05-14"),
    ]
