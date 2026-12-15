"""Exercise the request and reference routes against the seeded database."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import Connection

from app import db, flow, suggestions
from app.api.routes import drafts, reference, requests
from app.api.schemas import LineIn
from app.request_coverage import line_coverage
from app.requests_data import detail, missing_fields

SOFIA = {"X-User-Id": "1"}
MARC = {"X-User-Id": "2"}
CLAIRE = {"X-User-Id": "3"}
TOM = {"X-User-Id": "6"}


@pytest.fixture
def client(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Run each route in a savepoint on the test connection."""

    @contextmanager
    def connect(*, snapshot: bool = False) -> Iterator[Connection]:
        """Keep the caller's connection open across HTTP requests.

        Args:
            snapshot: The fixture already shares one transaction across requests.

        Yields:
            The test connection inside a savepoint.
        """
        with conn.transaction():
            yield conn

    monkeypatch.setattr(db, "connect", connect)
    # Keep pending previews here. The worker needs its own post-commit connection,
    # exercised by the end-to-end tests in test_api_contract.py.
    monkeypatch.setattr(suggestions, "_prepare", lambda *args: None)
    app = FastAPI()
    app.include_router(drafts.router)
    app.include_router(reference.router)
    app.include_router(requests.router)
    with conn.transaction(force_rollback=True), TestClient(app) as http:
        yield http


@pytest.fixture
def delivery(conn: Connection) -> dict:
    """Find the real Orvane contract and skill independently of example ids."""
    customer_id, contract_id = conn.execute(
        """
        SELECT customer_id, contract_id FROM contracts JOIN customers c USING (customer_id)
        WHERE c.name = 'Orvane Energy'
        """
    ).fetchone()
    skill_id = conn.execute("SELECT skill_id FROM skills WHERE name = 'Forecasting'").fetchone()[0]
    return {
        "customer_id": customer_id,
        "contract_id": contract_id,
        "engagement_type": "delivery",
        "title": "Load forecast",
        "raw_text": "Two people on load forecasting for the grid operator.",
        "lines": [
            {
                "label": "Forecasting",
                "headcount": 2,
                "fte": 1,
                "region_code": "FR",
                "start_date": "2027-03-01",
                "end_date": "2027-04-30",
                "remote_ok": True,
                "skills": [{"skill_id": skill_id, "min_level": 2}],
            }
        ],
    }


def test_missing_fields_include_skills_and_preserve_field_order() -> None:
    assert missing_fields(LineIn(label="Scoping", skills=[])) == [
        "Headcount",
        "Allocation",
        "Start date",
        "End date",
        "Region",
        "Skills",
    ]


def test_daily_coverage_caps_surplus_and_splits_gaps_on_a_staffed_day() -> None:
    line = LineIn(
        label="Scoping",
        headcount=2,
        fte=0.5,
        start_date=date(2027, 3, 5),
        end_date=date(2027, 3, 10),
        skills=[],
    )
    days = [
        (date(2027, 3, 5), Decimal("0.75")),
        (date(2027, 3, 8), Decimal("0.75")),
        (date(2027, 3, 9), Decimal("1.5")),
        (date(2027, 3, 10), Decimal("0.75")),
    ]
    staffing, gaps = line_coverage(line, days)
    assert staffing.covered_fte_days == 3.25
    assert staffing.demand_fte_days == 4
    assert staffing.seats_filled == 1
    assert [(gap.start_date.day, gap.end_date.day, gap.fte) for gap in gaps] == [
        (5, 8, 0.25),
        (10, 10, 0.25),
    ]


def test_reference_and_request_visibility(client: TestClient, delivery: dict) -> None:
    assert client.get("/meta").json() == {"app_name": "Orchestral", "today": "2026-12-11"}
    users = client.get("/users").json()
    assert {u["role"] for u in users} == {"account_lead", "staffing_manager", "leadership"}
    assert all(set(u) == {"user_id", "full_name", "role"} for u in users)
    assert client.get("/skills", headers={"X-User-Id": "-1"}).status_code == 401
    assert client.get("/requests", headers=MARC).status_code == 403
    assert client.post("/requests", headers=SOFIA, json=delivery).status_code == 403
    assert client.post("/requests", headers=TOM, json=delivery).status_code == 403

    customers = client.get("/customers", headers=CLAIRE).json()
    own = {c["customer_id"] for c in customers}
    assert delivery["customer_id"] in own
    assert len(own) < len(client.get("/customers", headers=SOFIA).json())
    contracts = f"/customers/{delivery['customer_id']}/contracts"
    assert client.get(contracts, headers=TOM).status_code == 403
    assert client.get(contracts, headers=CLAIRE).json()[0]["contract_id"] == delivery["contract_id"]
    assert any(r["region_code"] == "FR" for r in client.get("/regions", headers=MARC).json())
    assert any(s["name"] == "Forecasting" for s in client.get("/skills", headers=CLAIRE).json())

    result = client.get("/requests?queue=all", headers=CLAIRE).json()
    rows = result["requests"]
    assert result["counts"]["all"] == len(rows)
    assert all(row["customer"]["customer_id"] in own for row in rows)
    assert [r["created_at"] for r in rows] == sorted((r["created_at"] for r in rows), reverse=True)


def test_create_read_and_cancel_across_roles(client: TestClient, delivery: dict) -> None:
    response = client.post("/requests", headers=CLAIRE, json=delivery)
    assert response.status_code == 201
    assert response.json()["status"] == "ready_to_staff"
    url = f"/requests/{response.json()['request_id']}"
    assert client.get(url, headers=TOM).status_code == 404
    assert client.post(f"{url}/cancel", headers=TOM).status_code == 404
    request = client.get(url, headers=SOFIA).json()
    assert request["contract"]["contract_id"] == delivery["contract_id"]
    assert request["raw_text"] == delivery["raw_text"]
    assert request["requested_by"]["full_name"] == "Claire Vasseur"
    assert request["lines"][0]["skills"][0]["name"] == "Forecasting"
    assert request["lines"][0]["remote_ok"]
    assert request["lines"][0]["working_days"] == 44  # Easter Monday in France
    assert request["staffing"]["demand_fte_days"] == 88
    assert request["staffing"]["state"] == "not_staffed"
    assert request["lines"][0]["uncovered"] == [
        {"start_date": "2027-03-01", "end_date": "2027-04-30", "fte": 2}
    ]
    assert client.post(f"{url}/cancel", headers=SOFIA).json()["status"] == "cancelled"
    assert client.post(f"{url}/cancel", headers=SOFIA).status_code == 409
    cancelled = client.get(url, headers=CLAIRE).json()
    assert [event["type"] for event in cancelled["events"]] == ["submitted", "cancelled"]
    assert [s["status"] for s in cancelled["status_history"]] == ["ready_to_staff", "cancelled"]


def test_one_hour_pre_sales_follows_customer_ownership(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    delivery.update(engagement_type="pre_sales", contract_id=None)
    delivery["lines"][0].update(headcount=1, fte=0.125, end_date="2027-03-01")
    response = client.post("/requests", headers=CLAIRE, json=delivery)
    assert response.status_code == 201
    rid = response.json()["request_id"]
    request = detail(conn, rid)
    assert request.contract is None
    assert request.staffing.demand_fte_days == 0.125
    assert request.lines[0].working_days == 1

    # Visibility follows the current customer owner even when somebody else submitted.
    conn.execute(
        "UPDATE customers SET account_lead_id = %s WHERE customer_id = %s",
        (int(TOM["X-User-Id"]), delivery["customer_id"]),
    )
    for headers, visible in ((CLAIRE, False), (TOM, True)):
        rows = client.get("/requests?queue=to_staff", headers=headers).json()
        assert rows["counts"]["to_staff"] == len(rows["requests"])
        assert (rid in {r["request_id"] for r in rows["requests"]}) == visible
    assert client.get(f"/requests/{rid}", headers=CLAIRE).status_code == 404
    transferred = client.get(f"/requests/{rid}", headers=TOM).json()
    assert transferred["requested_by"]["full_name"] == "Claire Vasseur"
    assert transferred["account_lead"]["full_name"] == "Tom Gallagher"
    queue = client.get("/requests?queue=to_staff", headers=SOFIA).json()
    row = next(item for item in queue["requests"] if item["request_id"] == rid)
    assert row["account_lead"] == transferred["account_lead"]


def test_one_answer_updates_two_lines_and_records_one_diff(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    line = delivery["lines"][0]
    delivery["lines"] = [
        {**line, "fte": None},
        {**line, "label": "Scoping", "headcount": None, "end_date": None},
    ]
    created = client.post("/requests", headers=CLAIRE, json=delivery).json()
    assert created["status"] == "needs_info"
    rid = created["request_id"]
    url = f"/requests/{rid}"
    flow.record(conn, rid, 1, "question_asked", "Asked a question", text="What is the volume?")
    pending = detail(conn, rid)
    assert pending.staffing.seats_total is None
    assert pending.staffing.demand_fte_days is None
    assert pending.lines[1].working_days is None
    assert pending.pending_question.text == "What is the volume?"
    rows = client.get("/requests?queue=needs_info", headers=CLAIRE).json()["requests"]
    row = next(r for r in rows if r["request_id"] == rid)
    assert row["pending_question"]["asked_by"] == "Sofia Lindqvist"
    assert row["last_event"]["type"] == "question_asked"

    first, second = pending.lines
    answer = {
        "lines": [
            {"line_id": first.line_id, "fte": 0.5},
            {"line_id": second.line_id, "headcount": 1, "end_date": "2027-03-05"},
        ],
        "note": "The scoping phase lasts one week.",
    }
    assert client.post(f"{url}/answers", headers=SOFIA, json=answer).status_code == 403
    assert (
        client.post(f"{url}/answers", headers=CLAIRE, json=answer).json()["status"]
        == "ready_to_staff"
    )
    saved = detail(conn, rid)
    assert saved.pending_question is None
    assert saved.lines[0].headcount == 2  # omitted fields survive the answer
    assert saved.staffing.demand_fte_days == 49
    assert [s.status for s in saved.status_history] == ["needs_info", "ready_to_staff"]
    assert len(saved.events) == 3
    assert saved.events[-1].text == answer["note"]
    assert {(d.field, d.before, d.after) for d in saved.events[-1].diff} == {
        ("fte", None, "0.5"),
        ("headcount", None, "1"),
        ("end_date", None, "2027-03-05"),
    }
    assert client.post(f"{url}/answers", headers=CLAIRE, json=answer).status_code == 409
    follow_up = client.post(
        f"{url}/answers", headers=CLAIRE, json={"lines": [], "note": "Client also approved remote."}
    )
    assert follow_up.status_code == 200 and follow_up.json()["status"] == "ready_to_staff"
    assert detail(conn, rid).events[-1].summary == "Added a follow-up note"


def test_an_answer_can_allow_remote_work_on_a_complete_need(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    delivery["lines"][0]["remote_ok"] = False
    rid = client.post("/requests", headers=CLAIRE, json=delivery).json()["request_id"]
    waiting = "UPDATE staffing_requests SET status='needs_info' WHERE request_id=%s"
    conn.execute(waiting, (rid,))
    flow.record(conn, rid, 1, "question_asked", "Asked a question", text="Can it be remote?")
    line = detail(conn, rid).lines[0]
    path = f"/requests/{rid}/answers"

    # A null is refused: the flag is either sent or left out.
    unknown = {"lines": [{"line_id": line.line_id, "remote_ok": None}]}
    assert client.post(path, headers=CLAIRE, json=unknown).status_code == 422
    assert detail(conn, rid).pending_question is not None

    allowed = {"lines": [{"line_id": line.line_id, "remote_ok": True}]}
    response = client.post(path, headers=CLAIRE, json=allowed)
    assert response.json()["status"] == "ready_to_staff"
    saved = detail(conn, rid)
    assert saved.lines[0].remote_ok is True
    assert (saved.lines[0].headcount, saved.lines[0].region_code) == (2, line.region_code)
    # The history writes the flag as the request page reads it.
    assert [(d.field, d.before, d.after) for d in saved.events[-1].diff] == [
        ("remote_ok", "false", "true")
    ]

    # A later answer that leaves the flag out keeps it, whatever the schema default is.
    conn.execute(waiting, (rid,))
    client.post(path, headers=CLAIRE, json={"lines": [{"line_id": line.line_id, "headcount": 3}]})
    later = detail(conn, rid).lines[0]
    assert (later.headcount, later.remote_ok) == (3, True)


def test_answer_draft_route_detects_remote_update_without_writing(
    conn: Connection, client: TestClient, delivery: dict, mistral
) -> None:
    import httpx2

    delivery["lines"][0]["remote_ok"] = False
    rid = client.post("/requests", headers=CLAIRE, json=delivery).json()["request_id"]
    conn.execute("UPDATE staffing_requests SET status='needs_info' WHERE request_id=%s", (rid,))
    flow.record(conn, rid, 1, "question_asked", "Asked a question", text="Can it be remote?")
    line = detail(conn, rid).lines[0]

    mistral.return_value = httpx2.Response(
        200,
        json={
            "id": "draft-1",
            "model": "mistral-medium-2604",
            "object": "chat.completion",
            "created": 1,
            "usage": {"prompt_tokens": 200, "completion_tokens": 60},
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": (
                            f'{{"edits":[{{"line_id":{line.line_id},'
                            '"source_quote":"Ok for remote work","dates":null,"effort":null,'
                            '"headcount":null,"headcount_delta":null,"region_code":null,'
                            '"remote_ok":true,"skills":[]}],"needs_more_time":false}'
                        ),
                    },
                }
            ],
        },
    )

    res = client.post(
        f"/requests/{rid}/answers/draft", headers=CLAIRE, json={"text": "Ok for remote work"}
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["diff"]) == 1 and body["diff"][0]["field"] == "remote_ok"
    assert body["diff"][0]["after"] == "true"
    assert len(body["lines"]) == 1
    assert body["lines"][0]["line_id"] == line.line_id and body["lines"][0]["remote_ok"] is True
    # Read-only: database row stays unchanged until the user approves.
    assert detail(conn, rid).lines[0].remote_ok is False


def test_an_answer_records_skill_changes_in_words(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    rid = client.post("/requests", headers=CLAIRE, json=delivery).json()["request_id"]
    conn.execute("UPDATE staffing_requests SET status='needs_info' WHERE request_id=%s", (rid,))
    line = detail(conn, rid).lines[0]
    asked = line.skills[0]
    added = conn.execute(
        "SELECT skill_id, name FROM skills WHERE skill_id <> ALL(%s) ORDER BY skill_id LIMIT 1",
        ([skill.skill_id for skill in line.skills],),
    ).fetchone()
    skills = [
        {"skill_id": asked.skill_id, "required": True, "min_level": 1},
        {"skill_id": added[0], "required": False, "min_level": 3},
    ]
    res = client.post(
        f"/requests/{rid}/answers",
        headers=CLAIRE,
        json={"lines": [{"line_id": line.line_id, "skills": skills}]},
    )
    assert res.status_code == 200
    saved = detail(conn, rid)
    assert {(k.skill_id, k.required, k.min_level) for k in saved.lines[0].skills} == {
        (asked.skill_id, True, 1),
        (added[0], False, 3),
    }
    assert [(c.field, c.before, c.after) for c in saved.events[-1].diff] == [
        (f"{asked.name} level", "Advanced", "Working"),
        (f"{added[1]} level", None, "Expert (preferred)"),
    ]


@pytest.mark.parametrize("complete", [True, False])
def test_message_only_answer_closes_question_without_editing_fields(
    conn: Connection, client: TestClient, delivery: dict, complete: bool
) -> None:
    if not complete:
        delivery["lines"][0]["fte"] = None
    rid = client.post("/requests", headers=CLAIRE, json=delivery).json()["request_id"]
    conn.execute("UPDATE staffing_requests SET status='needs_info' WHERE request_id=%s", (rid,))
    flow.record(conn, rid, 1, "question_asked", "Asked a question", text="What allocation?")
    before = detail(conn, rid)
    path = f"/requests/{rid}/answers"
    blank = client.post(path, headers=CLAIRE, json={"note": "   ", "lines": []})
    assert blank.status_code == 422
    assert detail(conn, rid).pending_question == before.pending_question

    reply = {"note": "  0.4 FTE, to be confirmed.  ", "lines": []}
    assert client.post(path, headers=TOM, json=reply).status_code == 404
    response = client.post(path, headers=CLAIRE, json=reply)
    assert response.json()["status"] == ("ready_to_staff" if complete else "needs_info")
    saved = detail(conn, rid)
    assert saved.pending_question is None
    assert saved.lines == before.lines
    assert saved.events[:-1] == before.events
    assert saved.events[-1].actor.full_name == "Claire Vasseur"
    assert saved.events[-1].text == reply["note"].strip()
    assert saved.events[-1].diff == []
    assert client.get(f"/requests/{rid}", headers=SOFIA).json()["events"][-1]["text"] == (
        saved.events[-1].text
    )


def test_a_postponed_answer_keeps_the_question_open_until_the_real_one(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    rid = client.post("/requests", headers=CLAIRE, json=delivery).json()["request_id"]
    conn.execute("UPDATE staffing_requests SET status='needs_info' WHERE request_id=%s", (rid,))
    flow.record(conn, rid, 1, "question_asked", "Asked a question", text="Can it be remote?")
    before = detail(conn, rid)
    path = f"/requests/{rid}/answers"

    later = {"lines": [], "note": "Let me check with my client", "keep_open": True}
    assert client.post(path, headers=CLAIRE, json=later).json()["status"] == "needs_info"
    saved = detail(conn, rid)
    assert saved.status == "needs_info"
    assert saved.pending_question == before.pending_question
    assert (saved.events[-1].type, saved.events[-1].text) == ("answer_pending", later["note"])

    # A confirmed field change is an answer, whatever the flag says.
    line = {"line_id": saved.lines[0].line_id, "remote_ok": not saved.lines[0].remote_ok}
    final = {"lines": [line], "note": "Remote is ok", "keep_open": True}
    assert client.post(path, headers=CLAIRE, json=final).json()["status"] == "ready_to_staff"
    answered = detail(conn, rid)
    assert answered.pending_question is None
    assert answered.events[-1].type == "question_answered"


def test_invalid_answer_preserves_all_lines_and_activity(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    delivery["lines"][0]["skills"] = []
    delivery["lines"][0]["fte"] = None
    rid = client.post("/requests", headers=CLAIRE, json=delivery).json()["request_id"]
    line = detail(conn, rid).lines[0]
    foreign_id = conn.execute(
        "SELECT line_id FROM request_lines WHERE request_id <> %s LIMIT 1", (rid,)
    ).fetchone()[0]
    edit = {"line_id": line.line_id, "fte": 0.25}
    for invalid in (
        [edit, {"line_id": foreign_id, "headcount": 3}],
        [edit, edit],
        [{**edit, "skills": None}],
        [{**edit, "end_date": "2027-02-01"}],
    ):
        response = client.post(f"/requests/{rid}/answers", headers=CLAIRE, json={"lines": invalid})
        assert response.status_code == 422
    before = detail(conn, rid)
    assert before.lines[0].fte is None
    assert len(before.events) == 1
    response = client.post(f"/requests/{rid}/answers", headers=CLAIRE, json={"lines": [edit]})
    assert response.json()["status"] == "needs_info"
    assert detail(conn, rid).lines[0].missing_fields == ["Skills"]


def test_invalid_submission_writes_nothing(
    conn: Connection, client: TestClient, delivery: dict
) -> None:
    other_contract = conn.execute(
        "SELECT contract_id FROM contracts WHERE customer_id <> %s LIMIT 1",
        (delivery["customer_id"],),
    ).fetchone()[0]
    line = delivery["lines"][0]
    before = conn.execute("SELECT count(*) FROM staffing_requests").fetchone()
    for patch in (
        {"contract_id": other_contract},
        {"engagement_type": "pre_sales"},
        {"lines": [line, {**line, "region_code": "BAD"}]},
        {"lines": [{**line, "skills": [{"skill_id": -1}]}]},
        {"lines": [{**line, "skills": line["skills"] * 2}]},
    ):
        result = client.post("/requests", headers=CLAIRE, json={**delivery, **patch})
        assert result.status_code == 422
    assert conn.execute("SELECT count(*) FROM staffing_requests").fetchone() == before


def test_manager_queues_and_confirmed_coverage(conn: Connection, client: TestClient) -> None:
    rid, line_id = conn.execute(
        """
        SELECT r.request_id, l.line_id FROM staffing_requests r
        JOIN customers c USING (customer_id) JOIN request_lines l USING (request_id)
        WHERE c.name = 'Corwen Retail'
        """
    ).fetchone()
    assert detail(conn, rid).staffing.state == "fully_staffed"
    conn.execute("UPDATE request_lines SET end_date = '2027-02-05' WHERE line_id = %s", (line_id,))
    conn.execute(
        """
        INSERT INTO assignments (line_id, person_id, start_date, end_date, fte, status)
        SELECT line_id, person_id, '2027-01-25', '2027-02-05', fte, 'proposed'
        FROM assignments WHERE line_id = %s AND status = 'confirmed'
        """,
        (line_id,),
    )
    partial = detail(conn, rid)
    assert partial.staffing.state == "partially_staffed"
    assert partial.staffing.seats_filled == 0
    assert partial.staffing.covered_fte_days == 74
    assert partial.staffing.demand_fte_days == 94
    assert len(partial.lines[0].assignments) == 4
    assert partial.lines[0].uncovered[0].fte == 2
    seats = client.get("/requests?queue=open_seats", headers=SOFIA).json()
    assert seats["counts"]["open_seats"] == len(seats["requests"])
    row = next(row for row in seats["requests"] if row["request_id"] == rid)
    assert row["open_seat_from"] == "2027-01-25"
    assert row["staffing"] == partial.staffing.model_dump()
    opened = client.get("/requests", headers=SOFIA).json()
    assert opened["counts"] == seats["counts"]
    assert opened["counts"]["open"] == len(opened["requests"])
    starts = [row["start_date"] or "9999" for row in opened["requests"]]
    assert starts == sorted(starts)
    assert all(row["status"] not in ("confirmed", "cancelled") for row in opened["requests"])

    conn.execute("UPDATE staffing_requests SET status = 'proposed' WHERE request_id = %s", (rid,))
    approvals = client.get("/requests?queue=to_approve", headers=SOFIA).json()
    row = next(row for row in approvals["requests"] if row["request_id"] == rid)
    assert row["conflict_count"] >= 1
    assert approvals["counts"]["conflicts"] >= 1
    assert client.post(f"/requests/{rid}/cancel", headers=TOM).status_code == 200
    assert conn.execute(
        "SELECT DISTINCT status FROM assignments WHERE line_id = %s", (line_id,)
    ).fetchall() == [("released",)]
    assert detail(conn, rid).staffing.covered_fte_days == 0


def test_contract_and_past_warnings_on_manual_entry(client: TestClient, delivery: dict) -> None:
    line = delivery["lines"][0]
    line.update(start_date="2026-03-01", end_date="2026-04-30")
    saved = client.post("/requests", headers=CLAIRE, json=delivery).json()
    assert "past" in saved["warning"] and "contract" in saved["warning"]
    request = client.get(f"/requests/{saved['request_id']}", headers=CLAIRE).json()
    assert request["lines"][0]["start_date"] == "2026-03-01"

    line.update(label="Scoping", start_date="2027-02-01", end_date="2027-02-26")
    warning = client.post("/requests", headers=CLAIRE, json=delivery).json()["warning"]
    assert "Scoping" in warning and "contract" in warning and "past" not in warning


def mock_completion(monkeypatch: pytest.MonkeyPatch, answer: dict) -> None:
    """Supply one structured SDK reply while preserving the database audit."""
    import json
    from unittest.mock import AsyncMock

    from mistralai.client.chat import Chat
    from mistralai.client.models import ChatCompletionResponse

    message = {"role": "assistant", "content": json.dumps(answer)}
    reply = ChatCompletionResponse.model_validate(
        {
            "id": "test-completion",
            "created": 1,
            "object": "chat.completion",
            "model": "mistral-small-2603",
            "usage": {},
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        }
    )
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    monkeypatch.setattr(Chat, "complete_async", AsyncMock(return_value=reply))


def test_analysis_with_wrong_model_year_uses_selected_contract(
    conn: Connection, client: TestClient, delivery: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A future contract more than one year away distinguishes contract lookup
    # from simply taking the next occurrence of March.
    conn.execute(
        "UPDATE contracts SET start_date='2028-03-01', end_date='2028-04-30' WHERE contract_id=%s",
        (delivery["contract_id"],),
    )
    text = "Deux personnes à temps plein en France pour la prévision du 1er mars au 30 avril."
    line = {
        **delivery["lines"][0],
        "source_quote": text,
        "location_quote": "France",
        "effort": {"amount": None, "unit": "full_time", "quote": "temps plein"},
        "start_date": {
            "quote": "1er mars",
            "month": 3,
            "day": 1,
            "day_quote": None,
            "year": 2026,
            "year_quote": None,
        },
        "end_date": {
            "quote": "30 avril",
            "month": 4,
            "day": 30,
            "day_quote": None,
            "year": 2026,
            "year_quote": None,
        },
        "duration": None,
        "skills": [
            {
                **delivery["lines"][0]["skills"][0],
                "matched_from": "prévision",
                "context_quote": "pour la prévision",
                "required": True,
            }
        ],
    }
    del line["fte"]
    mock_completion(monkeypatch, {"title": "Pilot", "lines": [line]})
    body = {key: delivery[key] for key in ("customer_id", "contract_id", "engagement_type")}
    response = client.post("/requests/analyze", headers=CLAIRE, json={**body, "raw_text": text})
    assert response.status_code == 200
    [draft] = response.json()["lines"]
    assert (draft["start_date"], draft["end_date"]) == ("2028-03-01", "2028-04-30")
    assert draft["warning"] is None
    assert draft["source_quote"] == text
    assert draft["fte"] == 1
    assert draft["skills"][0]["matched_from"] == "prévision"
    assert draft["skills"][0]["name"] == "Forecasting"


def test_approximate_change_saves_nothing_until_clarified(
    conn: Connection, client: TestClient, delivery: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn.execute("UPDATE demo_clock SET today='2027-01-15'")
    created = client.post("/requests", headers=CLAIRE, json=delivery).json()
    rid = created["request_id"]
    [original] = detail(conn, rid).lines
    # A complete request already has staffing options before the first plan change.
    query = "SELECT proposal_id, kind FROM proposals WHERE request_id=%s ORDER BY proposal_id"
    existing = conn.execute(query, (rid,)).fetchall()
    assert existing and all(kind == "options" for _, kind in existing)
    phrase = "début mars de l’année prochaine"
    text = f"Passe à 3 personnes et fais commencer la livraison {phrase}."
    shift = {
        "quote": phrase,
        "month": 3,
        "day": None,
        "day_quote": None,
        "year": "next",
        "year_quote": "l’année prochaine",
    }
    edit = {
        "line_id": original.line_id,
        "source_quote": text,
        "dates": {"action": "move_keep_duration", "target": shift},
        "effort": None,
        "headcount": 3,
        "headcount_delta": None,
        "region_code": None,
        "remote_ok": None,
    }
    mock_completion(monkeypatch, {"edits": [edit]})
    path = f"/requests/{rid}/plan-change"
    response = client.post(path, headers=CLAIRE, json={"text": text})
    assert response.status_code == 422 and "March 2028" in response.json()["detail"]
    assert conn.execute(query, (rid,)).fetchall() == existing

    exact = "le 1er mars de l’année prochaine"
    clarified = text.replace(phrase, exact)
    edit["source_quote"] = clarified
    edit["dates"]["target"] = {**shift, "quote": exact, "day": 1}
    mock_completion(monkeypatch, {"edits": [edit]})
    response = client.post(path, headers=CLAIRE, json={"text": clarified})
    assert response.status_code == 200
    proposal = response.json()
    assert {item["field"]: item["after"] for item in proposal["diff"]} == {
        "start_date": "2028-03-01",
        "end_date": "2028-04-30",
        "headcount": "3",
    }
    assert "outside the contract" in proposal["warning"]
    assert conn.execute(query, (rid,)).fetchall() == [*existing, (proposal["proposal_id"], "plan")]
    assert detail(conn, rid).lines == [original]


def test_default_seed_uses_live_clock_and_explicit_day_stays_fixed(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, conn: Connection
) -> None:
    import sys
    from unittest.mock import Mock

    from app import access
    from app.seed import __main__ as seed

    # Inspect the rows produced by the CLI without resetting the database.
    load = Mock()
    monkeypatch.setattr(seed, "connect", db.connect)
    monkeypatch.setattr(seed, "reset_and_load", load)
    monkeypatch.setattr(sys, "argv", ["app.seed"])
    seed.main()
    assert load.call_args.args[1].demo_clock == []
    monkeypatch.setattr(sys, "argv", ["app.seed", "--today", "2026-12-11"])
    seed.main()
    assert load.call_args.args[1].demo_clock[0].today == date(2026, 12, 11)

    clock = Mock()
    monkeypatch.setattr(access, "date", clock)
    clock.today.return_value = date(2026, 12, 31)
    assert client.get("/meta").json()["today"] == "2026-12-11"
    conn.execute("DELETE FROM demo_clock")
    assert client.get("/meta").json()["today"] == "2026-12-31"
    clock.today.return_value = date(2027, 1, 1)
    assert client.get("/meta").json()["today"] == "2027-01-01"
