"""Mistral words a question and picks a replacement, and code keeps working without it."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from unittest.mock import MagicMock, Mock

import httpx2
import pytest
from fake_mistral import sent, text
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import Connection

from app import db, matching, planning, requests_data, suggestions
from app.ai.fixes import FixAdvice, choose_replacement
from app.ai.questions import MAX_CHARS, draft_question, facts, template
from app.api import schemas as s
from app.api.main import app

manager = TestClient(app, headers={"X-User-Id": "1"})
lead = TestClient(app, headers={"X-User-Id": "6"})

# A request waiting for its volume, and one that is complete but short of people.
INCOMPLETE = "Tessaly Bank: ML engineers"
BLOCKED = "Sandmoor Pharma: prototype on Agent design"
ASKED = "Could you confirm the headcount, allocation and end date for ML engineering?"
RATIONALE = "The quoted work matches a retail assistant pilot."
BIO = "Built a store assistant for a grocery chain and trained its floor teams to use it."


def load(conn: Connection, title: str) -> s.RequestDetail:
    (request_id,) = conn.execute(
        "SELECT request_id FROM staffing_requests WHERE title = %s", (title,)
    ).fetchone()
    return requests_data.detail(conn, request_id)


@pytest.fixture
def audit(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Capture audit rows that would otherwise outlive the rolled-back test.

    Args:
        conn: Test connection, opened before the audit connection is replaced.
        monkeypatch: Replaces the connection the audit opens for itself.

    Returns:
        The mock that receives the audit insert.
    """
    connect = MagicMock()
    monkeypatch.setattr(db, "connect", connect)
    return connect.return_value.__enter__.return_value.execute


# Lot 3a: the question to the account lead -------------------------------------------------


def test_the_template_names_every_incomplete_need(conn):
    request = load(conn, INCOMPLETE)
    missing = request.lines[0].missing_fields
    assert missing
    assert template(request) == f"Could you clarify ML engineering ({', '.join(missing)})?"
    complete = load(conn, BLOCKED)
    assert template(complete) == "Could you clarify the staffing constraints?"


def test_without_a_key_the_manager_gets_the_template_and_no_call_is_made(conn, audit):
    request = load(conn, INCOMPLETE)
    assert draft_question(conn, request) == s.DraftText(text=template(request), ai=None)
    audit.assert_not_called()


def test_facts_are_computed_by_code_for_each_need(conn):
    incomplete = facts(conn, load(conn, INCOMPLETE))
    assert incomplete["raw_text"].startswith("We'll need a couple of ML folks")
    assert incomplete["contract"] == {"start_date": "2027-01-04", "end_date": "2027-07-30"}
    # Nothing is solved for a need that is still incomplete.
    assert incomplete["lines"] == [
        {"label": "ML engineering", "missing": load(conn, INCOMPLETE).lines[0].missing_fields}
    ]
    [blocked] = facts(conn, load(conn, BLOCKED))["lines"]
    assert blocked["missing"] == [] and blocked["coverage_pct_today"] == 25
    assert blocked["uncovered"] and blocked["qualified_people_in_other_regions"] > 0
    assert (blocked["region_code"], blocked["remote_allowed"]) == ("DACH", False)


def test_a_proposed_team_does_not_hide_what_blocks_the_need(conn):
    request = load(conn, BLOCKED)
    line = request.lines[0]
    (assignment,) = conn.execute(
        """INSERT INTO assignments(line_id, person_id, start_date, end_date, fte, status)
           SELECT %s, min(person_id), %s, %s, 1, 'proposed' FROM people
           RETURNING assignment_id""",
        (line.line_id, line.start_date, line.start_date),
    ).fetchone()
    # Sending the question drops a proposed team, so the blockers still apply.
    [proposed] = facts(conn, load(conn, BLOCKED))["lines"]
    assert proposed["coverage_pct_today"] == 25 and proposed["uncovered"]
    conn.execute(
        "UPDATE assignments SET status = 'confirmed' WHERE assignment_id = %s", (assignment,)
    )
    [confirmed] = facts(conn, load(conn, BLOCKED))["lines"]
    assert "coverage_pct_today" not in confirmed


def test_mistral_words_the_question_from_those_facts(conn, audit, mistral):
    request = load(conn, INCOMPLETE)
    mistral.side_effect = [text({"text": f"  {ASKED}  "})]
    draft = draft_question(conn, request)

    assert draft.text == ASKED and draft.ai.model == "mistral-medium-2604"
    payload = sent(mistral)
    assert payload["model"] == "mistral-medium-2604" and payload["reasoning_effort"] == "none"
    assert payload["response_format"]["json_schema"]["name"] == "question_draft"
    assert "Write the message in English" in payload["messages"][0]["content"]
    assert json.loads(payload["messages"][1]["content"]) == facts(conn, request)
    row = audit.call_args.args[1]
    assert (row[0], row[1], row[7]) == (request.request_id, "question_draft", True)


@pytest.mark.parametrize(
    "reply",
    [
        text("Could you clarify the volume?"),  # Not the structured output asked for.
        text({"text": "   "}),
        text({"text": "x" * (MAX_CHARS + 1)}),
        text({"text": "Cut off"}, finish="length"),
        httpx2.Response(500, json={"message": "Down"}),
        httpx2.ReadTimeout("Too slow"),
    ],
)
def test_an_unusable_answer_falls_back_to_the_template(conn, audit, mistral, reply):
    request = load(conn, INCOMPLETE)
    mistral.side_effect = [reply]
    assert draft_question(conn, request) == s.DraftText(text=template(request), ai=None)
    mistral.assert_awaited_once()
    # The failed attempt stays visible in the audit trail.
    assert audit.call_args.args[1][1] == "question_draft"
    assert audit.call_args.args[1][7] is False


def test_the_question_endpoint_keeps_its_contract_with_and_without_mistral(database, mistral):
    request = load(database, INCOMPLETE)
    path = f"/api/requests/{request.request_id}/question-draft"
    assert lead.post(path).status_code in (403, 404)

    mistral.side_effect = [text({"text": ASKED}), httpx2.Response(500, json={"message": "Down"})]
    worded = manager.post(path).json()
    assert worded == {
        "text": ASKED,
        "ai": {"model": "mistral-medium-2604", "latency_ms": worded["ai"]["latency_ms"]},
    }
    assert manager.post(path).json() == {"text": template(request), "ai": None}
    assert database.execute(
        "SELECT request_id, purpose, succeeded FROM ai_calls ORDER BY ai_call_id"
    ).fetchall() == [
        (request.request_id, "question_draft", True),
        (request.request_id, "question_draft", False),
    ]


# Lot 3b: the replacement for a conflict ---------------------------------------------------


@pytest.fixture
def pilot(database: Connection) -> str:
    """Locate the confirmed Corwen pilot ending just before Oliver's next project.

    Args:
        database: Seeded database shared by HTTP calls in this test.

    Returns:
        Request URL for both reviewers.
    """
    rid = database.execute(
        "SELECT request_id FROM staffing_requests WHERE title LIKE 'Corwen%'"
    ).fetchone()[0]
    return f"/api/requests/{rid}"


@pytest.fixture
def rival(database: Connection) -> int:
    """Add a second person able to cover the gap, so that there is a choice to make.

    In the seed only Aisha Davis qualifies and is free. The newcomer has her skills,
    her location and a biography of their own.

    Args:
        database: Seeded database shared by HTTP calls in this test.

    Returns:
        The newcomer's person id.
    """
    return database.execute(
        """WITH model AS (
               SELECT * FROM people WHERE full_name = 'Aisha Davis'
           ), newcomer AS (
               INSERT INTO people(full_name, job_title, seniority, country_code, city,
                                  capacity_fte, bio)
               SELECT 'Taylor Quinn', job_title, seniority, country_code, city, 1, %s FROM model
               RETURNING person_id
           ), copied AS (
               INSERT INTO person_skills(person_id, skill_id, level)
               SELECT newcomer.person_id, s.skill_id, s.level
               FROM newcomer, person_skills s JOIN model USING (person_id)
           )
           SELECT person_id FROM newcomer""",
        (BIO,),
    ).fetchone()[0]


def extend(path: str) -> None:
    """Extend the pilot by two weeks, which puts Oliver Whitfield in conflict.

    Args:
        path: Request under review.
    """
    line = lead.get(path).json()["lines"][0]
    change = {"line_id": line["line_id"], "end_date": "2027-02-05"}
    draft = lead.post(path + "/plan-change", json=change).json()
    response = lead.post(f"/api/proposals/{draft['proposal_id']}/apply", json={})
    assert response.json()["status"] == "proposed"


def chooser(seen: list[dict], spoil: Callable[[dict], None] | None = None):
    """Play Mistral for the replacement choice only, and fail every other call.

    The fake picks the second person of the shortlist, so that a test can tell its
    choice from the deterministic one, and quotes the start of that person's bio.

    Args:
        seen: Collects the data of each replacement question received.
        spoil: Changes the answer in place to make it invalid.

    Returns:
        A transport handler.
    """

    def handle(request: httpx2.Request) -> httpx2.Response:
        data = json.loads(json.loads(request.content)["messages"][-1]["content"])
        if "shortlist" not in data:
            return httpx2.Response(500, json={"message": "Not under test"})
        seen.append(data)
        chosen = data["shortlist"][1]
        quote = {"person_id": chosen["person_id"], "quote": chosen["bio"][:40]}
        answer = {"person_id": chosen["person_id"], "evidence": [quote], "rationale": RATIONALE}
        if spoil:
            spoil(answer)
        return text(answer)

    return handle


def fix_calls(database: Connection) -> list[tuple]:
    return database.execute(
        "SELECT succeeded FROM ai_calls WHERE purpose = 'conflict_fix' ORDER BY ai_call_id"
    ).fetchall()


def test_mistral_chooses_between_eligible_people_with_checked_evidence(
    database, pilot, rival, mistral
):
    seen: list[dict] = []
    mistral.side_effect = chooser(seen)
    extend(pilot)
    path = pilot + "/conflict-fix"
    fix = manager.get(path).json()

    [question] = seen
    assert question["gap"] == {
        "start_date": "2027-01-25",
        "end_date": "2027-02-05",
        "replaces": "Oliver Whitfield",
    }
    # The model reads biographies by id. Code already checked skills and free days.
    assert [person["person_id"] for person in question["shortlist"]][1] == rival
    assert question["shortlist"][1]["bio"] == BIO
    assert {"full_name", "name"}.isdisjoint(question["shortlist"][1])
    assert fix["changes"][0]["person"]["full_name"] == "Oliver Whitfield"
    assert fix["changes"][1]["person"]["full_name"] == "Taylor Quinn"
    assert fix["rationale"] == RATIONALE
    assert fix["evidence"] == [{"person_id": rival, "quote": BIO[:40]}]
    assert fix["ai"]["model"] == "mistral-small-2603"
    assert fix_calls(database) == [(True,)]
    # A retry asks again before the request is locked, so the audit never waits on it.
    assert manager.post(f"/api/proposals/{fix['proposal_id']}/reject").status_code == 200
    again = manager.post(path).json()
    assert again["changes"] == fix["changes"] and again["evidence"] == fix["evidence"]
    assert fix_calls(database) == [(True,), (True,)]
    # The manager still approves, and the usual checks apply the chosen person.
    assert manager.post(f"/api/proposals/{again['proposal_id']}/apply", json={}).status_code == 200
    request = manager.get(pilot).json()
    assert not request["conflicts"]
    assert "Taylor Quinn" in {a["person"]["full_name"] for a in request["lines"][0]["assignments"]}


@pytest.mark.parametrize(
    "spoil",
    [
        lambda answer: answer["evidence"][0].update(quote="Invented retail assistant work."),
        lambda answer: answer["evidence"][0].update(person_id=1),
        lambda answer: answer.update(evidence=[]),
        lambda answer: answer.update(person_id=999999),
        lambda answer: answer.update(rationale="  "),
    ],
    ids=["invented quote", "quote from someone else", "no quote", "unknown person", "no reason"],
)
def test_an_answer_that_does_not_check_out_keeps_the_deterministic_pick(
    database, pilot, rival, mistral, spoil
):
    seen: list[dict] = []
    mistral.side_effect = chooser(seen, spoil)
    extend(pilot)
    fix = manager.get(pilot + "/conflict-fix").json()

    assert len(seen) == 1
    assert fix["changes"][1]["person"]["full_name"] == "Aisha Davis"
    assert fix["rationale"].startswith("Aisha Davis meets the skill requirements")
    assert fix["ai"] is None and fix["evidence"] == []
    assert fix_calls(database) == [(False,)]


def test_a_single_eligible_person_is_proposed_without_asking_mistral(database, pilot, mistral):
    # With one person or nobody there is nothing to choose: no connection is even used.
    assert choose_replacement(None, None, None, None, [], set()) is None
    assert choose_replacement(None, None, None, None, [object()], set()) is None
    seen: list[dict] = []
    mistral.side_effect = chooser(seen)
    extend(pilot)
    fix = manager.get(pilot + "/conflict-fix").json()
    assert fix["changes"][1]["person"]["full_name"] == "Aisha Davis"
    assert fix["ai"] is None and fix["evidence"] == []
    assert seen == [] and fix_calls(database) == []


def test_without_a_key_the_deterministic_pick_is_proposed(database, pilot, rival):
    extend(pilot)
    fix = manager.get(pilot + "/conflict-fix").json()
    assert fix["changes"][1]["person"]["full_name"] == "Aisha Davis"
    assert fix["ai"] is None and fix["evidence"] == []
    assert database.execute("SELECT count(*) FROM ai_calls").fetchone() == (0,)


def test_a_retry_during_a_search_does_not_ask_mistral_again(database, pilot, monkeypatch):
    monkeypatch.setattr(suggestions, "latest_fix", lambda *_: "generating")
    asked = Mock()
    monkeypatch.setattr(suggestions, "_fix_advice", asked)
    with db.connect() as conn, pytest.raises(HTTPException) as error:
        suggestions.retry_fix(conn, int(pilot.rsplit("/", 1)[1]), 1)
    assert error.value.status_code == 409
    asked.assert_not_called()


def test_an_advised_pick_is_rechecked_when_the_fix_is_built(database, pilot, rival, monkeypatch):
    extend(pilot)
    request = requests_data.detail(database, int(pilot.rsplit("/", 1)[1]))
    shortlist = planning.fix_shortlist(database, request)
    assert [c.person.full_name for c in shortlist.ranked] == ["Aisha Davis", "Taylor Quinn"]
    second = shortlist.ranked[1].person
    advice = FixAdvice(
        conflict=shortlist.gap.model_dump(mode="json"),
        person_id=second.person_id,
        rationale=RATIONALE,
        evidence=[s.Evidence(person_id=second.person_id, quote="Quoted")],
        ai=s.AiMeta(model="mistral-small-2603", latency_ms=1),
    )
    fix = planning.advised_fix(database, request, advice)
    assert fix["changes"][1]["person"]["person_id"] == second.person_id
    assert (fix["rationale"], fix["ai"]["model"]) == (RATIONALE, "mistral-small-2603")
    assert fix["evidence"] == [{"person_id": second.person_id, "quote": "Quoted"}]
    assert planning.propose_fix(database, request)["changes"][1]["person"]["person_id"] != (
        second.person_id
    )
    # Code, not the model, adds that someone already next to the gap avoids a handover.
    with monkeypatch.context() as patch:
        beside = replace(shortlist, adjacent={second.person_id})
        patch.setattr(planning, "fix_shortlist", lambda *_: beside)
        assert planning.advised_fix(database, request, advice)["rationale"] == (
            f"{RATIONALE} Keeping the same person on adjacent dates avoids an extra handover."
        )
    # Advice computed for another conflict is ignored.
    moved = {**advice.conflict, "start_date": "2027-01-26"}
    assert planning.advised_fix(database, request, replace(advice, conflict=moved)) is None
    # So is a person who took a day off between the model's answer and the lock.
    database.execute(
        "INSERT INTO time_off(person_id, start_date, end_date) VALUES (%s, %s, %s)",
        (second.person_id, shortlist.gap.start_date, shortlist.gap.start_date),
    )
    assert planning.advised_fix(database, request, advice) is None


def test_a_replacement_leaves_no_booking_without_a_working_day(conn):
    request_id = conn.execute(
        """INSERT INTO staffing_requests
               (customer_id, contract_id, engagement_type, requested_by, title, raw_text, status)
           SELECT customer_id, contract_id, 'delivery', account_lead_id, 'Search', 'Search',
                  'proposed'
           FROM customers JOIN contracts USING (customer_id)
           WHERE country_code = 'DE' ORDER BY contract_id LIMIT 1 RETURNING request_id"""
    ).fetchone()[0]
    line_id = conn.execute(
        """INSERT INTO request_lines
               (request_id, label, headcount, fte, start_date, end_date, region_code)
           VALUES (%s, 'Search', 1, 1, '2027-03-01', '2027-03-26', 'DACH') RETURNING line_id""",
        (request_id,),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO line_skills(line_id, skill_id, required, min_level)
           SELECT %s, skill_id, false, 1 FROM skills ORDER BY skill_id LIMIT 1""",
        (line_id,),
    )
    first = matching.replacements(conn, line_id, date(2027, 3, 1), date(2027, 3, 26), 1)[0].person
    conn.execute(
        """INSERT INTO assignments(line_id, person_id, start_date, end_date, fte, status)
           VALUES (%s, %s, '2027-03-01', '2027-03-26', 1, 'proposed')""",
        (line_id, first.person_id),
    )
    # The leave runs to Friday 26 March, Good Friday in Germany: work stops on the 25th.
    conn.execute(
        "INSERT INTO time_off(person_id, start_date, end_date) VALUES (%s, %s, %s)",
        (first.person_id, date(2027, 3, 15), date(2027, 3, 26)),
    )
    request = requests_data.detail(conn, request_id)
    (gap,) = request.conflicts
    assert (gap.start_date, gap.end_date) == (date(2027, 3, 15), date(2027, 3, 25))

    fix = planning.propose_fix(conn, request)
    second = fix["changes"][1]["person"]["person_id"]
    expected = [
        (first.person_id, date(2027, 3, 1), date(2027, 3, 14)),
        (second, date(2027, 3, 15), date(2027, 3, 25)),
    ]
    _, team, *_ = planning.replace_conflict(
        conn, request, gap.assignment_id, gap.start_date, gap.end_date, second
    )
    assert [(a.person_id, a.start_date, a.end_date) for a in team] == expected
    assert [
        (a["person_id"], date.fromisoformat(a["start_date"]), date.fromisoformat(a["end_date"]))
        for a in fix["assignments"]
    ] == expected
