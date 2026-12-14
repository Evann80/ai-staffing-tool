"""Exercise the bounded function-calling loop without network or database access."""

import asyncio
import json
from unittest.mock import MagicMock, Mock

import httpx2
import pytest
from fake_mistral import calls, sent, text, tool_results
from fastapi import HTTPException
from mistralai.client.utils import BackoffStrategy, RetryConfig
from pydantic import Field

from app import db
from app.ai import client
from app.ai.client import Arguments, Tool, ToolError, tool_loop
from app.api.schemas import ChatMessage


class Weeks(Arguments):
    """Arguments of the test tool."""

    weeks: int = Field(ge=1, le=4)


@pytest.fixture(autouse=True)
def audit(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    connect = MagicMock()
    monkeypatch.setattr(db, "connect", connect)
    return connect.return_value.__enter__.return_value.execute


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the retry policy and remove its waits: 1 ms apart, for at most 50 ms.

    Args:
        monkeypatch: Replaces the policy for the duration of each test.
    """
    quick = RetryConfig("backoff", BackoffStrategy(1, 1, 1, 50, jitter_ms=0), False)
    monkeypatch.setattr(client, "LOOP_RETRIES", quick)


@pytest.fixture
def run() -> Mock:
    return Mock(side_effect=lambda args: {"covered": args.weeks * 10})


@pytest.fixture
def tools(run: Mock) -> list[Tool]:
    return [Tool("simulate", "Simulate a number of weeks.", Weeks, run)]


def ask(tools: list[Tool], *history: str, purpose: str = "staffing_explore"):
    """Run the loop on a conversation whose turns alternate, ending with the question.

    Args:
        tools: Functions offered to the model.
        *history: Message contents, oldest first. Defaults to one short question.
        purpose: Audited operation, which selects the model.

    Returns:
        The loop's answer.
    """
    contents = history or ("Which shift helps?",)
    roles = ["user", "assistant"] * len(contents)
    start = 0 if len(contents) % 2 else 1
    messages = [
        ChatMessage(role=role, content=content)
        for role, content in zip(roles[start:], contents, strict=False)
    ]
    return tool_loop(purpose, 71, "Task rules.", {"line": "Delivery"}, messages, tools)


def audited(audit: MagicMock) -> tuple:
    audit.assert_called_once()
    return audit.call_args.args[1]


def test_loop_runs_validated_tools_and_audits_one_row(mistral, audit, run, tools):
    mistral.side_effect = [
        calls(("simulate", {"weeks": 2}), ("simulate", {"weeks": 3})),
        text("Go."),
    ]
    answer = ask(tools)

    assert answer.text == "Go."
    assert [(r.name, r.arguments.weeks, r.result) for r in answer.runs] == [
        ("simulate", 2, {"covered": 20}),
        ("simulate", 3, {"covered": 30}),
    ]
    assert answer.meta.model == "mistral-medium-2604"
    first, second = sent(mistral, 0), sent(mistral, 1)
    assert first["tool_choice"] == "auto" and first["temperature"] == 0
    assert first["reasoning_effort"] == "none"
    [spec] = first["tools"]
    assert spec["function"]["name"] == "simulate"
    assert spec["function"]["parameters"]["properties"]["weeks"]["maximum"] == 4
    assert [m["role"] for m in first["messages"]] == ["system", "user"]
    assert first["messages"][0]["content"].endswith("Task rules.")
    assert json.loads(first["messages"][1]["content"]) == {
        "context": {"line": "Delivery"},
        "question": "Which shift helps?",
    }
    # The second request resends everything: nothing is stored on Mistral's side.
    assert [m["role"] for m in second["messages"]] == [
        "system",
        "user",
        "assistant",
        "tool",
        "tool",
    ]
    assert second["messages"][2]["tool_calls"][1]["id"] == "call1"
    assert second["messages"][4]["tool_call_id"] == "call1"
    assert tool_results(mistral) == [{"covered": 20}, {"covered": 30}]
    request = mistral.call_args.args[0]
    assert request.extensions["timeout"]["connect"] == 3
    assert request.extensions["timeout"]["read"] == 25
    row = audited(audit)
    assert (row[0], row[1], row[2]) == (71, "staffing_explore", "mistral-medium-2604")
    assert row[3] == answer.meta.latency_ms
    assert row[4:] == (200, 20, 2, True)


def test_tools_are_disabled_after_four_rounds(mistral, audit, run, tools):
    mistral.side_effect = [calls(("simulate", {"weeks": 1}))] * 4 + [text("Best effort.")]
    assert ask(tools).text == "Best effort."
    assert mistral.await_count == 5
    assert [sent(mistral, i)["tool_choice"] for i in range(5)] == ["auto"] * 4 + ["none"]
    assert run.call_count == 4
    assert audited(audit)[4:] == (500, 50, 4, True)
    # Only the results of the last round tell the model to wrap up.
    notices = ["notice" in result for result in tool_results(mistral)]
    assert notices == [False, False, False, True]


def test_a_model_that_never_answers_is_stopped_and_audited(mistral, audit, run, tools):
    mistral.side_effect = [calls(("simulate", {"weeks": 1}))] * 5
    with pytest.raises(HTTPException) as error:
        ask(tools)
    assert error.value.status_code == 502
    assert mistral.await_count == 5
    # The fifth call had no tools to offer: what it still asks for is not run.
    assert run.call_count == 4
    assert audited(audit)[4:] == (500, 50, 4, False)


@pytest.mark.parametrize(
    ("name", "arguments", "problem"),
    [
        ("simulate", {"weeks": 9}, "Invalid arguments."),
        ("simulate", {"weeks": 2, "line_id": 7}, "Invalid arguments."),
        ("simulate", "not json", "Invalid arguments."),
        ("delete_line", {}, "Unknown tool. Use one of: simulate."),
    ],
)
def test_rejected_calls_go_back_to_the_model_as_data(
    mistral, audit, run, tools, name, arguments, problem
):
    mistral.side_effect = [calls((name, arguments)), text("I could not simulate that.")]
    answer = ask(tools)

    assert answer.text == "I could not simulate that." and answer.runs == []
    run.assert_not_called()
    assert tool_results(mistral)[-1]["error"] == problem
    assert audited(audit)[4:] == (200, 20, 1, True)


@pytest.mark.parametrize(
    "refusal", [ToolError("Unknown region_code."), HTTPException(422, "Outside the calendar.")]
)
def test_a_tool_can_refuse_values_without_failing_the_request(mistral, audit, tools, run, refusal):
    run.side_effect = refusal
    mistral.side_effect = [calls(("simulate", {"weeks": 2})), text("That value is not available.")]
    answer = ask(tools)

    assert answer.runs == []
    assert tool_results(mistral) == [{"error": getattr(refusal, "detail", str(refusal))}]
    assert audited(audit)[6:] == (1, True)


def test_empty_arguments_are_accepted_for_a_tool_without_any(mistral, tools):
    done = Mock(return_value={"ok": True})
    mistral.side_effect = [calls(("check", "")), text("Done.")]
    answer = ask([Tool("check", "Check.", Arguments, done)])
    assert [run.result for run in answer.runs] == [{"ok": True}]


def test_calls_beyond_the_budget_are_not_run(mistral, audit, run, tools):
    mistral.side_effect = [calls(*[("simulate", {"weeks": 1})] * 10), text("Enough.")]
    answer = ask(tools)

    assert run.call_count == len(answer.runs) == client.MAX_TOOL_CALLS == 8
    replies = tool_results(mistral)
    assert len(replies) == 10 and "budget" in replies[-1]["error"]
    assert audited(audit)[6:] == (10, True)


def test_history_keeps_six_messages_of_a_thousand_characters(mistral, tools):
    mistral.side_effect = [text("Fine.")]
    ask(tools, "q1", "a1", "q2", "a2", "x" * 3000, "a3", "q4", "a4", "last question")

    messages = sent(mistral)["messages"][1:]
    # Six messages are kept, then the window is trimmed to open on a user turn.
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant", "user"]
    assert messages[0]["content"] == "x" * 1000
    assert json.loads(messages[-1]["content"])["question"] == "last question"


@pytest.mark.parametrize(
    "turns", [[("user", "question"), ("assistant", "answer")], [("user", "q" * 1001)]]
)
def test_the_question_comes_last_and_stays_short(mistral, audit, tools, turns):
    messages = [ChatMessage(role=role, content=content) for role, content in turns]
    with pytest.raises(HTTPException) as error:
        tool_loop("staffing_explore", 71, "Task rules.", {}, messages, tools)
    assert error.value.status_code == 422
    mistral.assert_not_awaited()
    audit.assert_not_called()


def test_each_assistant_has_its_own_versioned_model(mistral, audit, tools, monkeypatch):
    monkeypatch.setenv("MISTRAL_LEADERSHIP_MODEL", "mistral-large-4-0")
    mistral.side_effect = [text("Leadership."), text("Explorer.")]
    assert ask(tools, purpose="leadership_ask").meta.model == "mistral-large-4-0"
    # Mistral Large rejects "none", so it reasons at the lowest effort it accepts.
    assert sent(mistral)["model"] == "mistral-large-4-0"
    assert sent(mistral)["reasoning_effort"] == "low"
    assert ask(tools).meta.model == "mistral-medium-2604"
    assert sent(mistral)["reasoning_effort"] == "none"

    monkeypatch.setenv("MISTRAL_EXPLORE_MODEL", "mistral-medium-latest")
    with pytest.raises(HTTPException) as error:
        ask(tools)
    assert error.value.status_code == 503
    assert mistral.await_count == 2


def test_missing_key_skips_the_call_and_the_audit(mistral, audit, tools, monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY")
    with pytest.raises(HTTPException) as error:
        ask(tools)
    assert error.value.status_code == 503
    mistral.assert_not_awaited()
    audit.assert_not_called()


def test_one_deadline_covers_every_round(mistral, audit, tools, monkeypatch):
    async def slow(*_):
        await asyncio.sleep(0.2)
        return calls(("simulate", {"weeks": 1}))

    monkeypatch.setattr(client, "LOOP_TIMEOUT_SECONDS", 0.5)
    mistral.side_effect = slow
    with pytest.raises(HTTPException) as error:
        ask(tools)
    assert error.value.status_code == 504
    # Rounds that finished before the deadline are still counted.
    row = audited(audit)
    assert 1 <= row[6] <= 3 and row[7] is False


def test_a_transient_upstream_error_is_retried_without_using_a_round(mistral, audit, run, tools):
    busy = httpx2.Response(502, json={"message": "Bad gateway"})
    limited = httpx2.Response(429, json={"message": "Rate limit"})
    mistral.side_effect = [busy, calls(("simulate", {"weeks": 2})), limited, busy, text("Go.")]
    assert ask(tools).text == "Go."
    assert mistral.await_count == 5 and run.call_count == 1
    # The failed attempts are not rounds: the audit counts the two answers that came back.
    assert audited(audit)[4:] == (200, 20, 1, True)


@pytest.mark.parametrize(
    ("reply", "status", "retried"),
    [
        (httpx2.Response(401, json={"message": "Unauthorized"}), 503, False),
        (httpx2.Response(500, json={"message": "Down"}), 502, True),
        (text("Cut off", finish="length"), 502, False),
        (text(""), 502, False),
        (text("   "), 502, False),
    ],
)
def test_failures_are_readable_and_audited(mistral, audit, tools, reply, status, retried):
    mistral.return_value = reply
    with pytest.raises(HTTPException) as error:
        ask(tools)
    assert error.value.status_code == status
    assert "offline" not in str(error.value.detail)
    # Only an error that may pass is tried again, and only for a bounded time.
    assert (mistral.await_count > 1) is retried
    assert audited(audit)[7] is False
