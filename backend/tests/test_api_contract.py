"""Contract checks and end-to-end flows against the isolated Postgres test database."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import ai, requests_data, suggestions
from app.ai import client
from app.api import schemas as s
from app.api.export_openapi import OPENAPI_FILE, contract_as_json
from app.api.export_types import TYPES_FILE, contract_as_types
from app.api.main import app

manager = TestClient(app, headers={"X-User-Id": "1"})
lead = TestClient(app, headers={"X-User-Id": "3"})
leadership = TestClient(app, headers={"X-User-Id": "2"})


def test_contract_files_are_current():
    assert OPENAPI_FILE.read_text() == contract_as_json()
    assert TYPES_FILE.read_text() == contract_as_types()


def test_authentication_and_validation():
    assert TestClient(app).get("/api/requests").status_code == 401
    assert lead.get("/api/requests?queue=unknown").status_code == 422
    body = {"customer_id": 1, "contract_id": None, "engagement_type": "pre_sales", "raw_text": ""}
    assert lead.post("/api/requests/analyze", json=body).status_code == 422
    assert (
        lead.post(
            "/api/requests",
            json={**body, "title": "Test", "lines": [{"label": "test", "fte": 1.5, "skills": []}]},
        ).status_code
        == 422
    )


def post(client, path, body=None):
    """Submit an action as the selected demo user and verify that it succeeded.

    Args:
        client: Test client carrying the caller's demo identity.
        path: Endpoint path relative to /api.
        body: JSON payload, defaulting to an empty object.

    Returns:
        The decoded response body.

    Raises:
        AssertionError: If the API returns a status other than 200 or 201.
    """
    res = client.post("/api" + path, json=body or {})
    assert res.status_code in (200, 201), res.text
    return res.json()


def confirm(review):
    """Confirm the request version that was visible when the manager reviewed the team.

    Args:
        review: Request detail returned to the manager before the click.

    Returns:
        Confirmation response, including conflicts if the review is stale.
    """
    path = f"/api/requests/{review['request_id']}/confirm"
    return manager.post(path, json={"event_id": review["event_id"]})


def new_request():
    """Build the Orvane example using the form's reference endpoints.

    Returns:
        A submission with a dated delivery line and scoping awaiting dates and FTE.
    """
    customers = lead.get("/api/customers").json()
    cid = next(c["customer_id"] for c in customers if c["name"] == "Orvane Energy")
    [contract] = lead.get(f"/api/customers/{cid}/contracts").json()
    skills = {s["name"]: s["skill_id"] for s in lead.get("/api/skills").json()}
    return {
        "customer_id": cid,
        "contract_id": contract["contract_id"],
        "engagement_type": "delivery",
        "title": "Grid load pilot",
        "raw_text": "Two people for forecasting, then scoping.",
        "lines": [
            {
                "label": "Delivery",
                "start_date": "2027-03-01",
                "end_date": "2027-04-30",
                "headcount": 2,
                "fte": 1,
                "region_code": "FR",
                "skills": [{"skill_id": skills["Forecasting"], "min_level": 2}],
            },
            {
                "label": "Scoping",
                "headcount": 1,
                "region_code": "FR",
                "skills": [{"skill_id": skills["Use-case discovery"], "min_level": 2}],
            },
        ],
    }


def france():
    """Read the regional shortfall as leadership on 15 February 2027.

    Returns:
        Unfilled demand in France for March 2027, in FTE.
    """
    kpis = leadership.get("/api/kpis?as_of=2027-02-15").json()
    return next(r["fte"] for r in kpis["unfilled_demand"]["by_region"] if r["region_code"] == "FR")


def test_named_proposal_is_separate_from_check_and_confirmation(database):
    body = new_request()
    scope = body["lines"][1]
    scope.update(start_date="2027-02-01", end_date="2027-02-26", fte=0.4)
    scope["skills"][0]["min_level"] = 1
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/api/requests/{rid}"
    before = manager.get(path).json()
    delivery, scoping = before["lines"]
    delivery_options = f"/api/lines/{delivery['line_id']}/options"
    previous = manager.get(delivery_options).json()
    assert previous["options"]
    kpis = leadership.get("/api/kpis?as_of=2027-02-15").json()
    line = f"/lines/{scoping['line_id']}"
    assert lead.get("/api/people").status_code == 403
    people = {p["full_name"]: p["person_id"] for p in manager.get("/api/people").json()}
    pid = people["Anaïs Nguyen"]
    options = post(manager, line + "/options?recommend=false")["options"]
    assert all(a["person_id"] != pid for o in options for a in o["assignments"])
    check = f"/api{line}/people/{pid}"
    propose = check + "/propose"
    assert leadership.get(check).status_code == 403
    assert manager.get(f"/api{line}/people/999999").status_code == 404
    count = database.execute("SELECT count(*) FROM proposals").fetchone()
    fit = manager.get(check).json()
    assert fit["candidate"]["free_days"] == 20
    assert not fit["blockers"] and fit["assignment"]["fte"] == 0.4
    review = {"event_id": fit["event_id"]}
    assert lead.post(propose, json=review).status_code == 403
    multi = f"/api/lines/{delivery['line_id']}/people/{people['Bastien Leroux']}"
    assert manager.post(multi + "/propose", json=review).status_code == 409
    assert manager.get(path).json() == before
    assert database.execute("SELECT count(*) FROM proposals").fetchone() == count

    assert manager.post(propose, json=review).json()["status"] == "proposed"
    refreshed = manager.get(delivery_options).json()
    assert refreshed and refreshed["proposal_id"] != previous["proposal_id"]
    assert len(refreshed["options"]) == len(previous["options"])
    assert manager.get("/api" + line + "/options").json() is None
    old = f"/api/proposals/{previous['proposal_id']}/apply"
    assert manager.post(old, json={"option_key": "A"}).status_code == 409
    request = manager.get(path).json()
    assert request["lines"][0] == delivery
    [booking] = request["lines"][1]["assignments"]
    assert booking["status"] == "proposed" and booking["person"]["person_id"] == pid
    assert request["staffing"]["state"] == "not_staffed"
    assert manager.post(propose, json=review).status_code == 409
    occupied = manager.get(check).json()
    assert occupied["assignment"] is None
    assert manager.post(propose, json={"event_id": occupied["event_id"]}).status_code == 409
    assert manager.get(delivery_options).json() == refreshed
    assert leadership.get("/api/kpis?as_of=2027-02-15").json() == kpis
    assert confirm(request).json()["status"] == "confirmed"
    assert manager.get(check).json()["assignment"] is None
    assert manager.get(path).json()["lines"][1]["staffing"]["state"] == "fully_staffed"


def test_manual_choice_can_replace_option_a_before_and_after_confirmation(database):
    body = new_request()
    scope = body["lines"][1]
    scope.update(start_date="2027-02-01", end_date="2027-02-26", fte=0.4)
    scope["skills"][0]["min_level"] = 1
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/api/requests/{rid}"
    delivery, scoping = manager.get(path).json()["lines"]
    line = f"/lines/{scoping['line_id']}"
    people = {p["full_name"]: p["person_id"] for p in manager.get("/api/people").json()}
    check = f"/api{line}/people/{people['Anaïs Nguyen']}"
    propose = check + "/propose"

    # Stage another line so an accidental request-wide replacement is visible.
    other = post(manager, f"/lines/{delivery['line_id']}/options?recommend=false")
    post(manager, f"/proposals/{other['proposal_id']}/apply", {"option_key": "A"})
    sibling = manager.get(path).json()["lines"][0]
    first = manager.get(check).json()
    assert first["replaces"] == []
    assert manager.post(propose, json={"event_id": first["event_id"]}).status_code == 200
    options = post(manager, line + "/options?recommend=false")
    post(manager, f"/proposals/{options['proposal_id']}/apply", {"option_key": "A"})
    before = manager.get(path).json()
    [original] = before["lines"][1]["assignments"]
    assert original["person"]["full_name"] == "Thomas Guérin"
    fit = manager.get(check).json()
    assert fit["replaces"] == ["Thomas Guérin"] and fit["assignment"]
    assert manager.post(propose, json={"event_id": first["event_id"]}).status_code == 409
    assert manager.get(path).json() == before
    assert manager.post(propose, json={"event_id": fit["event_id"]}).status_code == 200
    updated = manager.get(path).json()
    assert updated["lines"][0] == sibling
    [replacement] = updated["lines"][1]["assignments"]
    assert replacement["person"]["full_name"] == "Anaïs Nguyen"
    assert replacement["status"] == "proposed"
    assert confirm(before).status_code == 409
    assert manager.get(path).json() == updated
    assert confirm(updated).status_code == 200

    # A proposal on a confirmed line must not release the existing reservation.
    thomas = f"/api{line}/people/{original['person']['person_id']}"
    fit = manager.get(thomas).json()
    assert fit["replaces"] == ["Anaïs Nguyen"]
    assert manager.post(thomas + "/propose", json={"event_id": fit["event_id"]}).status_code == 200
    reviewed = manager.get(path).json()
    pending = reviewed["lines"][1]["assignments"]
    assert {(a["person"]["full_name"], a["status"]) for a in pending} == {
        ("Anaïs Nguyen", "confirmed"),
        ("Thomas Guérin", "proposed"),
    }
    assert manager.get(check).json()["replaces"] == ["Thomas Guérin"]
    assert confirm(reviewed).status_code == 200
    [confirmed] = manager.get(path).json()["lines"][1]["assignments"]
    assert confirmed["person"] == original["person"] and confirmed["status"] == "confirmed"


def test_confirmation_rejects_a_replaced_team_on_one_of_two_lines(database, monkeypatch):
    body = new_request()
    body["lines"][1].update(start_date="2027-02-01", end_date="2027-02-26", fte=0.4)
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/api/requests/{rid}"
    delivery, scope = manager.get(path).json()["lines"]
    for line in (delivery, scope):
        options = manager.get(f"/api/lines/{line['line_id']}/options").json()
        post(manager, f"/proposals/{options['proposal_id']}/apply", {"option_key": "A"})
    initial = manager.get(path).json()
    other = post(manager, f"/lines/{delivery['line_id']}/options?recommend=false")
    read_lines = requests_data._lines

    def replace_delivery_after_read(conn, request_ids):
        """Commit a second tab's replacement after the first tab reads its assignments.

        Args:
            conn: First tab's connection.
            request_ids: Requests being read.

        Returns:
            Lines as seen before the concurrent change.
        """
        lines = read_lines(conn, request_ids)
        monkeypatch.setattr(requests_data, "_lines", read_lines)
        post(manager, f"/proposals/{other['proposal_id']}/apply", {"option_key": "B"})
        return lines

    monkeypatch.setattr(requests_data, "_lines", replace_delivery_after_read)
    first_tab = manager.get(path).json()
    assert first_tab == initial
    updated = manager.get(path).json()
    assert updated["lines"][0]["assignments"] != first_tab["lines"][0]["assignments"]
    assert updated["lines"][1] == first_tab["lines"][1]
    gap = france()
    assert confirm(first_tab).status_code == 409
    assert manager.post(path + "/confirm", json={}).status_code == 422
    assert france() == gap
    reviewed = manager.get(path).json()
    assert reviewed == updated
    assert confirm(reviewed).status_code == 200
    result = manager.get(path).json()
    assert result["status"] == "confirmed"
    for line, saved in zip(reviewed["lines"], result["lines"], strict=True):
        assert saved["assignments"] == [
            {**assignment, "status": "confirmed"} for assignment in line["assignments"]
        ]


def test_remote_check_leaves_the_region_policy_intact_until_proposal(database):
    body = new_request()
    line = body["lines"][0]
    line.update(headcount=1, region_code="DACH", end_date="2027-03-01")
    body["lines"] = [line]
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/api/requests/{rid}"
    request = manager.get(path).json()
    pid = database.execute(
        "SELECT person_id FROM people WHERE full_name='Bastien Leroux'"
    ).fetchone()[0]
    check = f"/api/lines/{request['lines'][0]['line_id']}/people/{pid}"
    assert not manager.get(check).json()["assignment"]
    fit = manager.get(check + "?include_remote=true").json()
    assert fit["assignment"] and fit["enable_remote"]
    review = {"event_id": fit["event_id"]}
    assert manager.post(check + "/propose", json=review).status_code == 409
    assert manager.get(path).json() == request
    review["include_remote"] = True
    assert manager.post(check + "/propose", json=review).status_code == 200
    updated = manager.get(path).json()
    assert updated["lines"][0]["remote_ok"]
    assert updated["events"][-1]["diff"][0]["field"] == "remote_ok"

def propose_remote_person(database) -> tuple[str, int]:
    """Submit an on-site need in Germany and propose somebody based in France.

    Args:
        database: Connection to the seeded test database.

    Returns:
        The API path of the request and the id of its only line.
    """
    body = new_request()
    body["lines"] = [
        {**body["lines"][0], "headcount": 1, "region_code": "DACH", "end_date": "2027-03-01"}
    ]
    path = f"/requests/{post(lead, '/requests', body)['request_id']}"
    line_id = manager.get("/api" + path).json()["lines"][0]["line_id"]
    person_id = database.execute(
        "SELECT person_id FROM people WHERE full_name='Bastien Leroux'"
    ).fetchone()[0]
    person = f"/lines/{line_id}/people/{person_id}"
    fit = manager.get(f"/api{person}?include_remote=true").json()
    post(manager, person + "/propose", {"event_id": fit["event_id"], "include_remote": True})
    assert manager.get("/api" + path).json()["lines"][0]["remote_ok"]
    return path, line_id


@pytest.mark.parametrize("way_back", ["remove", "question"])
def test_dropping_a_remote_draft_returns_the_need_to_on_site(database, way_back):
    path, line_id = propose_remote_person(database)
    if way_back == "remove":
        post(manager, f"/lines/{line_id}/unstage")
    else:
        post(manager, path + "/questions", {"text": "Can this work be done remotely?"})
    after = manager.get("/api" + path).json()
    assert after["lines"][0]["remote_ok"] is False
    change = after["events"][-1]["diff"][0]
    assert (change["field"], change["before"], change["after"]) == ("remote_ok", "true", "false")


def test_confirmed_remote_work_survives_a_later_draft(database):
    path, line_id = propose_remote_person(database)
    assert confirm(manager.get("/api" + path).json()).json()["status"] == "confirmed"
    options = post(manager, f"/lines/{line_id}/options?recommend=false")
    post(manager, f"/proposals/{options['proposal_id']}/apply", {"option_key": "A"})
    assert post(manager, f"/lines/{line_id}/unstage")["status"] == "confirmed"
    assert manager.get("/api" + path).json()["lines"][0]["remote_ok"]


def test_remote_work_allowed_by_the_account_lead_survives_a_removed_draft(database):
    body = new_request()
    body["lines"] = [{**body["lines"][0], "headcount": 1, "remote_ok": True}]
    path = f"/requests/{post(lead, '/requests', body)['request_id']}"
    line_id = manager.get("/api" + path).json()["lines"][0]["line_id"]
    options = post(manager, f"/lines/{line_id}/options?recommend=false&include_remote=true")
    post(manager, f"/proposals/{options['proposal_id']}/apply", {"option_key": "A"})
    post(manager, f"/lines/{line_id}/unstage")
    assert manager.get("/api" + path).json()["lines"][0]["remote_ok"]


def test_named_proposal_rechecks_pending_questions_and_new_leave(database):
    body = new_request()
    body["lines"][0]["headcount"] = 1
    rid = post(lead, "/requests", body)["request_id"]
    request = manager.get(f"/api/requests/{rid}").json()
    delivery, scope = request["lines"]
    pid = database.execute(
        "SELECT person_id FROM people WHERE full_name='Bastien Leroux'"
    ).fetchone()[0]
    check = f"/api/lines/{delivery['line_id']}/people/{pid}"
    pending = manager.get(check).json()
    assert pending["candidate"]["free_days"] == 44 and not pending["assignment"]
    propose = check + "/propose"
    old = {"event_id": pending["event_id"]}
    assert manager.post(propose, json=old).status_code == 409
    post(
        lead,
        f"/requests/{rid}/answers",
        {
            "lines": [
                {
                    "line_id": scope["line_id"],
                    "start_date": "2027-02-01",
                    "end_date": "2027-02-26",
                    "fte": 0.4,
                }
            ]
        },
    )
    fit = manager.get(check).json()
    assert fit["assignment"] and manager.post(propose, json=old).status_code == 409
    database.execute(
        "INSERT INTO time_off(person_id,start_date,end_date) VALUES (%s,'2027-03-01','2027-03-01')",
        (pid,),
    )
    assert manager.post(propose, json={"event_id": fit["event_id"]}).status_code == 409
    assert manager.get(check).json()["candidate"]["free_days"] == 43
    database.execute(
        "UPDATE time_off SET end_date='2027-04-30' WHERE person_id=%s AND start_date='2027-03-01'",
        (pid,),
    )
    unavailable = manager.get(check).json()
    assert not unavailable["assignment"] and unavailable["candidate"]["free_days"] == 0
    assert unavailable["candidate"]["partial_days"] == 0
    assert manager.get(f"/api/requests/{rid}").json()["status"] == "ready_to_staff"


def test_line_preview_cannot_be_applied_during_clarification(database):
    rid = post(lead, "/requests", new_request())["request_id"]
    path = f"/api/requests/{rid}"
    request = manager.get(path).json()
    delivery, scoping = request["lines"]
    line = f"/api/lines/{delivery['line_id']}"
    preview = manager.get(line + "/options").json()
    assert preview["options"] and preview["ai"] is None
    assert manager.get(f"/api/lines/{scoping['line_id']}/options").json() is None
    candidates = manager.get(line + "/candidates").json()
    report = "/api/kpis?as_of=2027-02-15"
    kpis = leadership.get(report).json()

    apply = f"/api/proposals/{preview['proposal_id']}/apply"
    choice = {"option_key": preview["options"][0]["key"]}
    assert manager.post(apply, json=choice).status_code == 409
    assert manager.post(line + "/options?include_remote=true").status_code == 409
    review = {"event_id": request["events"][-1]["event_id"]}
    assert manager.post(path + "/confirm", json=review).status_code == 409
    assert manager.get(path).json() == request
    assert manager.get(line + "/options").json() == preview
    assert manager.get(line + "/candidates").json() == candidates
    assert leadership.get(report).json() == kpis


def test_request_clarification_staffing_change_and_repair(database):
    initial = france()
    created = post(lead, "/requests", new_request())
    assert created["status"] == "needs_info"
    path = f"/requests/{created['request_id']}"
    assert france() == pytest.approx(initial + 2)
    assert leadership.get("/api" + path).status_code == 403
    assert lead.get("/api" + path, headers={"X-User-Id": "6"}).status_code == 404
    delivery, scoping = lead.get("/api" + path).json()["lines"]
    first_path = f"/api/lines/{delivery['line_id']}/options"
    preview = manager.get(first_path).json()
    assert preview["options"]
    question = post(manager, path + "/question-draft")
    post(manager, path + "/questions", {"text": question["text"]})
    request = lead.get("/api" + path).json()
    assert request["pending_question"]["text"] == question["text"]
    assert manager.get(first_path).json() is None
    answer = post(
        lead,
        path + "/answers",
        {
            "lines": [
                {
                    "line_id": scoping["line_id"],
                    "fte": 0.4,
                    "start_date": "2027-02-01",
                    "end_date": "2027-02-26",
                }
            ]
        },
    )
    assert answer["status"] == "ready_to_staff"
    assert manager.get(first_path).json()["proposal_id"] != preview["proposal_id"]
    expired = f"/api/proposals/{preview['proposal_id']}/apply"
    assert manager.post(expired, json={"option_key": "A"}).status_code == 409
    second_path = f"/api/lines/{scoping['line_id']}/options"
    original = manager.get(second_path).json()
    assert original["options"]
    for line in (delivery, scoping):
        line_path = f"/lines/{line['line_id']}"
        assert manager.get("/api" + line_path + "/candidates").json()["candidates"]
        choices = manager.get("/api" + line_path + "/options").json()
        assert choices["ai"] is None and not choices["generating"]
        if line == scoping:
            assert original["proposal_id"] != choices["proposal_id"]
            stale = f"/api/proposals/{original['proposal_id']}/apply"
            assert manager.post(stale, json={"option_key": "A"}).status_code == 409
        option = next(o for o in choices["options"] if o["coverage_pct"] == 100)
        apply = f"/proposals/{choices['proposal_id']}/apply"
        assert lead.post("/api" + apply, json={}).status_code == 404
        post(manager, apply, {"option_key": option["key"]})
        assert manager.post("/api" + apply, json={}).status_code == 409
    assert france() == pytest.approx(initial + 2)
    assert confirm(manager.get("/api" + path).json()).status_code == 200
    assert france() == pytest.approx(initial)
    assert lead.get("/api" + path).json()["staffing"]["state"] == "fully_staffed"
    draft = post(
        lead,
        path + "/plan-change",
        {"line_id": delivery["line_id"], "start_date": "2027-03-15", "end_date": "2027-05-14"},
    )
    assert draft["warning"]
    assert lead.get("/api" + path).json()["lines"][0]["start_date"] == "2027-03-01"
    post(lead, f"/proposals/{draft['proposal_id']}/apply")
    preview = manager.get("/api" + path + "/conflict-fix").json()
    outgoing, cover = preview["changes"]
    assert outgoing["person"]["full_name"] == "Karim Haddad"
    assert cover["person"]["full_name"] == "Inès Marchetti"
    assert (cover["start_date"], cover["end_date"]) == ("2027-04-12", "2027-04-23")
    assert preview["rationale"] and preview["ai"] is None
    request = manager.get("/api" + path).json()
    assert request["status"] == "proposed"
    assert request["conflicts"][0]["person"]["full_name"] == "Karim Haddad"
    assert request["confirmation_coverage"] is None
    assert confirm(request).status_code == 409
    fix = post(manager, path + "/conflict-fix")
    post(manager, f"/proposals/{fix['proposal_id']}/apply")
    assert confirm(manager.get("/api" + path).json()).status_code == 200
    result = lead.get("/api" + path).json()
    assert result["staffing"]["state"] == "fully_staffed"
    assert not result["conflicts"]
    assert result["lines"][1]["start_date"] == "2027-02-01"
    assert post(lead, path + "/cancel")["status"] == "cancelled"
    assert france() == pytest.approx(initial)


@pytest.mark.parametrize("complete_request", [True, False])
def test_submission_ranks_once_for_all_managers_before_any_workspace_read(
    database, monkeypatch, complete_request
):
    other = database.execute(
        """INSERT INTO users(full_name, email, role)
           VALUES ('Alex', 'alex@example.org', 'staffing_manager') RETURNING user_id"""
    ).fetchone()[0]
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    answer = {"key": "B", "rationale": "Similar coverage.", "evidence": []}
    response = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=20, completion_tokens=10),
        choices=[
            SimpleNamespace(
                finish_reason="stop", message=SimpleNamespace(content=json.dumps(answer))
            )
        ],
    )
    complete = AsyncMock(return_value=response)
    monkeypatch.setattr(client, "_complete", complete)
    body = new_request()
    if complete_request:
        body["lines"] = body["lines"][:1]
    created = post(lead, "/requests", body)
    assert created["status"] == ("ready_to_staff" if complete_request else "needs_info")
    rid = created["request_id"]
    assert database.execute(
        "SELECT purpose, succeeded FROM ai_calls WHERE request_id=%s", (rid,)
    ).fetchall() == [("staffing_options", True)]
    line = lead.get(f"/api/requests/{rid}").json()["lines"][0]
    assert not line["assignments"]
    path = f"/api/lines/{line['line_id']}/options"
    for caller in (lead, leadership):
        assert caller.get(path).status_code == 403
    saved = manager.get(path).json()
    assert saved["ai"]["model"] and saved["options"][0]["key"] == "B"
    assert manager.get(path).json() == saved
    shared = manager.get(path, headers={"X-User-Id": str(other)}).json()
    assert shared["options"] == saved["options"] and shared["proposal_id"] != saved["proposal_id"]
    complete.assert_awaited_once()
    apply = f"/api/proposals/{shared['proposal_id']}/apply"
    assert manager.post(apply, json={"option_key": "B"}).status_code == 404
    post(lead, f"/requests/{rid}/cancel")
    assert manager.get(path).json() is None


@pytest.mark.parametrize("complete_request", [True, False])
def test_discussion_invalidates_the_preview_without_ranking_again(
    database, monkeypatch, complete_request
):
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    complete = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(client, "_complete", complete)
    body = new_request()
    if complete_request:
        body["lines"] = body["lines"][:1]
    created = post(lead, "/requests", body)
    rid = created["request_id"]
    delivery = manager.get(f"/api/requests/{rid}").json()["lines"][0]
    path = f"/api/lines/{delivery['line_id']}/options"
    preview = manager.get(path).json()
    assert preview["options"] and preview["ai"] is None
    post(manager, f"/requests/{rid}/questions", {"text": "Still on site?"})
    assert manager.get(path).json() is None
    reply = post(lead, f"/requests/{rid}/answers", {"lines": [], "note": "Yes."})
    assert reply["status"] == created["status"]
    assert manager.get(path).json() is None
    complete.assert_awaited_once()


def test_clarification_during_generation_discards_the_late_result(database, monkeypatch):
    previews = []

    def interrupted(conn, request, line_id, options):
        previews.append(manager.get(f"/api/lines/{line_id}/options").json())
        post(manager, f"/requests/{request.request_id}/questions", {"text": "Still on site?"})
        return options, None

    monkeypatch.setattr(ai, "recommend", interrupted)
    body = new_request()
    body["lines"] = body["lines"][:1]
    rid = post(lead, "/requests", body)["request_id"]
    [preview] = previews
    assert preview["generating"] and preview["options"] == []
    request = manager.get(f"/api/requests/{rid}").json()
    assert request["status"] == "needs_info"
    assert request["pending_question"]["text"] == "Still on site?"
    assert not request["lines"][0]["missing_fields"]
    assert database.execute(
        "SELECT payload->'options' FROM proposals WHERE proposal_id=%s", (preview["proposal_id"],)
    ).fetchone() == ([],)
    line_id = request["lines"][0]["line_id"]
    assert manager.get(f"/api/lines/{line_id}/options").json() is None
    apply = f"/api/proposals/{preview['proposal_id']}/apply"
    assert manager.post(apply, json={"option_key": "A"}).status_code == 409


def test_unmatchable_line_and_model_timeout_leave_other_options_usable(database, monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    complete = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(client, "_complete", complete)
    body = new_request()
    delivery = body["lines"][0]
    weekend = dict(delivery, label="Weekend", start_date="2027-03-06", end_date="2027-03-07")
    body["lines"] = [weekend, delivery]
    rid = post(lead, "/requests", body)["request_id"]
    first, second = manager.get(f"/api/requests/{rid}").json()["lines"]
    empty = manager.get(f"/api/lines/{first['line_id']}/options").json()
    assert not empty["generating"] and empty["options"] == []
    assert empty["issue"] is None
    path = f"/lines/{second['line_id']}/options"
    saved = manager.get("/api" + path).json()
    assert saved["options"] and saved["ai"] is None
    complete.assert_awaited_once()
    remote = post(manager, path + "?include_remote=true&recommend=false")
    assert remote["proposal_id"] != saved["proposal_id"]
    assert manager.get("/api" + path).json() == saved


def test_failed_preview_can_be_retried_without_blocking_other_lines(database, monkeypatch):
    build = suggestions.build

    def fail_first_line(conn, request, line_id, include_remote, recommend):
        if line_id == request.lines[0].line_id:
            raise RuntimeError("Matching interrupted")
        return build(conn, request, line_id, include_remote, recommend)

    body = new_request()
    body["lines"][1].update(start_date="2027-02-01", end_date="2027-02-26", fte=0.4)
    with monkeypatch.context() as patch:
        patch.setattr(suggestions, "build", fail_first_line)
        rid = post(lead, "/requests", body)["request_id"]
    first, second = manager.get(f"/api/requests/{rid}").json()["lines"]
    path = f"/lines/{first['line_id']}/options"
    failed = manager.get("/api" + path).json()
    assert failed["issue"] == "failed" and not failed["generating"] and not failed["options"]
    assert manager.get(f"/api/lines/{second['line_id']}/options").json()["options"]
    fresh = post(manager, path + "?recommend=false")
    assert fresh["options"] and fresh["issue"] is None
    assert manager.get("/api" + path).json() == fresh


def test_interrupted_task_expires_across_workspace_visits(database, monkeypatch):
    monkeypatch.setattr(suggestions, "_prepare", lambda *args: None)
    body = new_request()
    body["lines"] = body["lines"][:1]
    rid = post(lead, "/requests", body)["request_id"]
    [line] = manager.get(f"/api/requests/{rid}").json()["lines"]
    path = f"/api/lines/{line['line_id']}/options"
    pending = manager.get(path).json()
    assert pending["generating"] and pending["issue"] is None
    database.execute(
        """UPDATE proposals
           SET payload=payload || jsonb_build_object('generating_until', now()-interval '1 second')
           WHERE proposal_id=%s""",
        (pending["proposal_id"],),
    )
    expired = manager.get(path).json()
    assert expired["issue"] == "failed" and not expired["generating"]
    assert manager.get(path).json() == expired


def test_competing_booking_invalidates_preview_on_read_and_apply(database, monkeypatch):
    body = new_request()
    body["lines"] = body["lines"][:1]
    first = post(lead, "/requests", body)["request_id"]
    second = post(lead, "/requests", body)["request_id"]
    [one] = manager.get(f"/api/requests/{first}").json()["lines"]
    [two] = manager.get(f"/api/requests/{second}").json()["lines"]
    path = f"/lines/{one['line_id']}/options"
    original = manager.get("/api" + path).json()
    competing = manager.get(f"/api/lines/{two['line_id']}/options").json()
    post(manager, f"/proposals/{competing['proposal_id']}/apply", {"option_key": "A"})
    # A proposal on another request does not reserve capacity.
    assert manager.get("/api" + path).json() == original
    assert confirm(manager.get(f"/api/requests/{second}").json()).status_code == 200

    stale = manager.get("/api" + path).json()
    assert stale["issue"] == "stale" and stale["options"] == [] and stale["ai"] is None
    apply = f"/api/proposals/{original['proposal_id']}/apply"
    assert manager.post(apply, json={"option_key": "A"}).status_code == 409
    unchanged = lead.get(f"/api/requests/{first}").json()
    assert unchanged["status"] == "ready_to_staff" and not unchanged["lines"][0]["assignments"]
    # The workspace shows these teams before it asks for a ranking, so they cannot wait on Mistral.
    monkeypatch.setattr(ai, "recommend", lambda *args: pytest.fail("Mistral was called"))
    fresh = post(manager, path + "?recommend=false")
    assert fresh["options"] != original["options"] and fresh["issue"] is None
    assert manager.get("/api" + path).json() == fresh


def test_leave_during_manual_comparison_never_returns_or_saves_old_team(database, monkeypatch):
    body = new_request()
    body["lines"] = body["lines"][:1]
    rid = post(lead, "/requests", body)["request_id"]
    [line] = manager.get(f"/api/requests/{rid}").json()["lines"]
    path = f"/api/lines/{line['line_id']}/options"
    original = manager.get(path).json()

    def add_leave(conn, request, line_id, options):
        member = options[0].assignments[0]
        database.execute(
            "INSERT INTO time_off(person_id,start_date,end_date) VALUES (%s,%s,%s)",
            (member.person_id, member.start_date, member.end_date),
        )
        return options, None

    monkeypatch.setattr(ai, "recommend", add_leave)
    assert manager.post(path, json={}).status_code == 409
    stale = manager.get(path).json()
    assert stale["proposal_id"] == original["proposal_id"] and stale["issue"] == "stale"


def test_extension_and_stale_proposal(database):
    tom = TestClient(app, headers={"X-User-Id": "6"})
    rid = database.execute(
        "SELECT request_id FROM staffing_requests WHERE title LIKE 'Corwen%'"
    ).fetchone()[0]
    path = f"/requests/{rid}"
    line = tom.get("/api" + path).json()["lines"][0]
    change = {"line_id": line["line_id"], "end_date": "2027-02-05"}
    first = post(tom, path + "/plan-change", change)
    stale = post(tom, path + "/plan-change", change)
    post(tom, f"/proposals/{first['proposal_id']}/apply")
    assert tom.post(f"/api/proposals/{stale['proposal_id']}/apply", json={}).status_code == 409
    fix = post(manager, path + "/conflict-fix")
    assert fix["changes"][0]["person"]["full_name"] == "Oliver Whitfield"
    post(manager, f"/proposals/{fix['proposal_id']}/apply")
    assert confirm(manager.get("/api" + path).json()).json()["status"] == "confirmed"


def test_recheck_capacity_before_confirmation(database):
    body = new_request()
    body["lines"] = body["lines"][:1]
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/requests/{rid}"
    line = lead.get("/api" + path).json()["lines"][0]
    choices = post(manager, f"/lines/{line['line_id']}/options")
    option = choices["options"][0]
    post(manager, f"/proposals/{choices['proposal_id']}/apply", {"option_key": option["key"]})
    reviewed = manager.get("/api" + path).json()
    a = option["assignments"][0]
    database.execute(
        "INSERT INTO time_off(person_id,start_date,end_date) VALUES (%s,%s,%s)",
        (a["person_id"], a["start_date"], a["end_date"]),
    )
    assert confirm(reviewed).status_code == 409
    result = lead.get("/api" + path).json()
    assert result["status"] == "proposed" and result["staffing"]["state"] == "not_staffed"


def test_one_hour_workshop_changes_presales_only_without_an_api_key(database):
    day = "2027-01-19"
    kpi_path = f"/api/kpis?as_of={day}&month={day}"
    before = leadership.get(kpi_path).json()
    skills = lead.get("/api/skills").json()
    rag = next(s for s in skills if s["name"] == "Retrieval-augmented generation")
    body = {
        "customer_id": new_request()["customer_id"],
        "contract_id": None,
        "engagement_type": "pre_sales",
        "raw_text": "Could we get a one-hour workshop on document retrieval?",
    }
    assert lead.post("/api/requests/analyze", json=body).status_code == 503
    line = {
        "label": "Workshop",
        "headcount": 1,
        "fte": 0.125,
        "region_code": "FR",
        "start_date": day,
        "end_date": day,
        "skills": [{"skill_id": rag["skill_id"], "min_level": 2}],
    }
    created = post(lead, "/requests", {**body, "title": "RAG workshop", "lines": [line]})
    path = f"/requests/{created['request_id']}"
    [saved] = manager.get("/api" + path).json()["lines"]
    options = post(manager, f"/lines/{saved['line_id']}/options")
    assert options["ai"] is None
    post(manager, f"/proposals/{options['proposal_id']}/apply", {"option_key": "A"})
    assert leadership.get(kpi_path).json() == before
    assert confirm(manager.get("/api" + path).json()).status_code == 200
    after = leadership.get(kpi_path).json()
    first, last = before["people_staffed"], after["people_staffed"]
    assert last["presales_fte"] == pytest.approx(first["presales_fte"] + 0.125)
    for field in ("people", "contracts", "fte"):
        assert last[field] == first[field]
    assert after["value_per_fte"] == before["value_per_fte"]
    assert lead.get("/api" + path).json()["staffing"]["state"] == "fully_staffed"


def test_confirmation_projects_the_whole_request_without_reserving_capacity(database):
    body = new_request()
    body["lines"][0].update(start_date="2027-03-15", end_date="2027-05-14")
    body["lines"][1].update(start_date="2027-02-01", end_date="2027-02-26", fte=0.4)
    created = post(lead, "/requests", body)
    path = f"/requests/{created['request_id']}"
    initial = manager.get("/api" + path).json()
    assert initial["confirmation_coverage"] is None
    delivery, scope = initial["lines"]
    before = france()
    for line, remaining in ((delivery, 8), (scope, 0)):
        choices = manager.get(f"/api/lines/{line['line_id']}/options").json()
        post(manager, f"/proposals/{choices['proposal_id']}/apply", {"option_key": "A"})
        review = manager.get("/api" + path).json()
        assert review["staffing"]["covered_fte_days"] == 0
        assert review["confirmation_coverage"]["covered_fte_days"] == 94 - remaining
        assert review["confirmation_coverage"]["remaining_fte_days"] == remaining
        assert bool(review["confirmation_coverage"]["gaps"]) == bool(remaining)
        assert france() == before
    assert confirm(review).status_code == 200
    unchanged = manager.get("/api" + path).json()["lines"][1]

    draft = post(lead, path + "/plan-change", {"line_id": delivery["line_id"], "headcount": 3})
    post(lead, f"/proposals/{draft['proposal_id']}/apply")
    revised = manager.get("/api" + path).json()
    assert revised["staffing"]["demand_fte_days"] == 137
    assert revised["staffing"]["covered_fte_days"] == 94
    assert revised["confirmation_coverage"]["covered_fte_days"] == 94
    assert revised["confirmation_coverage"]["remaining_fte_days"] == 43
    assert revised["confirmation_coverage"]["gaps"]

    # The new team replaces the two booked seats. Scoping stays at eight FTE-days.
    before = france()
    choices = post(manager, f"/lines/{delivery['line_id']}/options?recommend=false")
    post(manager, f"/proposals/{choices['proposal_id']}/apply", {"option_key": "A"})
    review = manager.get("/api" + path).json()
    assert review["staffing"] == revised["staffing"]
    assert review["confirmation_coverage"]["covered_fte_days"] == 129.5
    assert review["confirmation_coverage"]["remaining_fte_days"] == 7.5
    assert review["confirmation_coverage"]["gaps"]
    assert france() == before
    assert confirm(review).status_code == 200
    confirmed = manager.get("/api" + path).json()
    assert confirmed["confirmation_coverage"] is None
    assert confirmed["staffing"]["covered_fte_days"] == 129.5
    assert confirmed["staffing"]["state"] == "partially_staffed"
    assert confirmed["lines"][1] == unchanged


@pytest.fixture
def scoped_request(database):
    """Confirm scoping first and leave delivery open on the same request.

    Args:
        database: Disposable database shared by the API calls.

    Returns:
        Request detail with one booked line followed by one unstaffed line.
    """
    body = new_request()
    delivery, scope = body["lines"]
    scope.update(start_date="2027-02-01", end_date="2027-02-26", fte=0.4)
    delivery["end_date"] = "2027-05-31"
    body["lines"] = [scope, delivery]
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/api/requests/{rid}"
    scope_id = manager.get(path).json()["lines"][0]["line_id"]
    choices = manager.get(f"/api/lines/{scope_id}/options").json()
    post(manager, f"/proposals/{choices['proposal_id']}/apply", {"option_key": "A"})
    assert confirm(manager.get(path).json()).status_code == 200
    return manager.get(path).json()


def test_open_line_stays_editable_and_refreshes_options_after_partial_confirmation(scoped_request):
    rid = scoped_request["request_id"]
    path = f"/requests/{rid}"
    scope, delivery = scoped_request["lines"]
    line_id = delivery["line_id"]
    options = f"/api/lines/{line_id}/options"
    assert manager.get(options).json() is None
    initial = france()

    first = post(lead, path + "/plan-change", {"line_id": line_id, "end_date": "2027-04-30"})
    assert post(lead, f"/proposals/{first['proposal_id']}/apply")["status"] == "confirmed"
    preview = manager.get(options).json()
    assert preview["options"]
    second = post(lead, path + "/plan-change", {"line_id": line_id, "start_date": "2027-04-01"})
    assert post(lead, f"/proposals/{second['proposal_id']}/apply")["status"] == "confirmed"
    changed = manager.get("/api" + path).json()
    assert changed["lines"][0] == scope
    assert not changed["lines"][1]["assignments"]
    assert changed["staffing"]["state"] == "partially_staffed"
    assert changed["confirmation_coverage"] is None
    assert changed["status_history"] == scoped_request["status_history"]
    assert [event["diff"] for event in changed["events"][-2:]] == [first["diff"], second["diff"]]
    assert france() == pytest.approx(initial - 2)
    assert confirm(changed).status_code == 409

    stale = f"/api/proposals/{preview['proposal_id']}/apply"
    assert manager.post(stale, json={"option_key": "A"}).status_code == 409
    current = manager.get(options).json()
    assert current["options"]
    post(manager, f"/proposals/{current['proposal_id']}/apply", {"option_key": "A"})
    assert confirm(manager.get("/api" + path).json()).status_code == 200
    final = lead.get("/api" + path).json()
    assert final["lines"][0] == scope
    assert final["staffing"]["state"] == "fully_staffed"


def test_mixed_change_still_requires_review_of_the_booked_line(scoped_request, monkeypatch):
    path = f"/requests/{scoped_request['request_id']}"
    scope, delivery = scoped_request["lines"]
    changes = [
        s.FieldChange(
            line_id=line["line_id"],
            line_label=line["label"],
            field="end_date",
            before=line["end_date"],
            after=end,
        )
        for line, end in [(scope, "2027-02-19"), (delivery, "2027-04-30")]
    ]
    monkeypatch.setattr(ai, "plan_change", lambda *_: (changes, None))
    draft = post(lead, path + "/plan-change", {"text": "Shorten both phases."})
    assert post(lead, f"/proposals/{draft['proposal_id']}/apply")["status"] == "proposed"
    review = manager.get("/api" + path).json()
    booked, open_line = review["lines"]
    assert open_line["end_date"] == "2027-04-30" and not open_line["assignments"]
    assert {a["status"]: a["end_date"] for a in booked["assignments"]} == {
        "confirmed": "2027-02-26",
        "proposed": "2027-02-19",
    }
    assert confirm(scoped_request).status_code == 409
    assert confirm(review).status_code == 200
    final = lead.get("/api" + path).json()
    assert final["status"] == "confirmed"
    assert final["staffing"]["state"] == "partially_staffed"
    assert final["lines"][0]["assignments"][0]["end_date"] == "2027-02-19"


def test_manual_conflict_replacement_and_contract_warnings(database):
    tom = TestClient(app, headers={"X-User-Id": "6"})
    rid = database.execute(
        "SELECT request_id FROM staffing_requests WHERE title LIKE 'Corwen%'"
    ).fetchone()[0]
    path = f"/requests/{rid}"
    initial = tom.get("/api" + path).json()
    line = initial["lines"][0]
    draft = post(tom, path + "/plan-change", {"line_id": line["line_id"], "end_date": "2027-02-05"})
    post(tom, f"/proposals/{draft['proposal_id']}/apply")

    review = manager.get("/api" + path).json()
    assert review["contract"]["start_date"] and review["contract"]["end_date"]
    assert review["conflicts"]
    conflict = review["conflicts"][0]
    cands = manager.get(
        f"/api/lines/{line['line_id']}/candidates?start={conflict['start_date']}&end={conflict['end_date']}"
    ).json()["candidates"]
    busy = {
        a["person"]["person_id"]
        for a in review["lines"][0]["assignments"]
        if a["status"] == "proposed"
        and a["start_date"] <= conflict["end_date"]
        and a["end_date"] >= conflict["start_date"]
    }
    choice = next(
        c
        for c in cands
        if c["person"]["person_id"] not in busy and c["free_days"] == c["total_days"]
    )
    payload = {
        "event_id": review["event_id"],
        "assignment_id": conflict["assignment_id"],
        "start_date": conflict["start_date"],
        "end_date": conflict["end_date"],
        "person_id": choice["person"]["person_id"],
        "include_remote": False,
    }
    # Account lead cannot replace a conflict.
    assert tom.post(f"/api{path}/conflicts/replace", json=payload).status_code == 403
    # Stale event_id is rejected.
    assert (
        manager.post(
            f"/api{path}/conflicts/replace", json={**payload, "event_id": review["event_id"] - 1}
        ).status_code
        == 409
    )
    # Busy person on the same line is rejected.
    assert (
        manager.post(
            f"/api{path}/conflicts/replace",
            json={**payload, "person_id": next(iter(busy))},
        ).status_code
        == 409
    )
    # Valid manual replacement stages the fix and allows confirmation.
    replaced = post(manager, path + "/conflicts/replace", payload)
    assert replaced["status"] == "proposed"
    after = manager.get("/api" + path).json()
    assert not after["conflicts"]
    assert any(
        a["person"]["person_id"] == choice["person"]["person_id"] and a["status"] == "proposed"
        for a in after["lines"][0]["assignments"]
    )
    assert confirm(after).json()["status"] == "confirmed"


def test_unstage_line_and_question_from_unconfirmed_draft(database):
    body = new_request()
    body["lines"] = [
        {**body["lines"][1], "fte": 0.4, "start_date": "2027-02-01", "end_date": "2027-02-26"}
    ]
    created = post(lead, "/requests", body)
    rid = created["request_id"]
    path = f"/requests/{rid}"
    line = manager.get("/api" + path).json()["lines"][0]
    line_id = line["line_id"]
    cand = next(
        c
        for c in manager.get(f"/api/lines/{line_id}/candidates").json()["candidates"]
        if c["free_days"] == c["total_days"]
    )
    person_id = cand["person"]["person_id"]
    fit = manager.get(f"/api/lines/{line_id}/people/{person_id}").json()

    # Stage a candidate, then unstage back to ready_to_staff.
    assert post(
        manager,
        f"/lines/{line_id}/people/{person_id}/propose",
        {"event_id": fit["event_id"], "include_remote": False},
    )["status"] == "proposed"
    assert lead.post(f"/api/lines/{line_id}/unstage").status_code == 403
    unstaged = post(manager, f"/lines/{line_id}/unstage")
    assert unstaged["status"] == "ready_to_staff"
    assert manager.get("/api" + path).json()["lines"][0]["assignments"] == []
    assert manager.post(f"/api/lines/{line_id}/unstage").status_code == 409

    # Stage again, then ask the account lead a question: draft clears and moves to needs_info.
    fit = manager.get(f"/api/lines/{line_id}/people/{person_id}").json()
    post(
        manager,
        f"/lines/{line_id}/people/{person_id}/propose",
        {"event_id": fit["event_id"], "include_remote": False},
    )
    asked = post(manager, path + "/questions", {"text": "Can we start one week later?"})
    assert asked["status"] == "needs_info"
    detail = manager.get("/api" + path).json()
    assert detail["pending_question"]["text"] == "Can we start one week later?"
    assert detail["lines"][0]["assignments"] == []

    # Reply, confirm bookings, then stage a replacement: question stays blocked, unstage restores.
    post(lead, path + "/answers", {"lines": [], "note": "Keep original dates."})
    fit = manager.get(f"/api/lines/{line_id}/people/{person_id}").json()
    post(
        manager,
        f"/lines/{line_id}/people/{person_id}/propose",
        {"event_id": fit["event_id"], "include_remote": False},
    )
    assert confirm(manager.get("/api" + path).json()).json()["status"] == "confirmed"
    other = next(
        c
        for c in manager.get(f"/api/lines/{line_id}/candidates").json()["candidates"]
        if c["person"]["person_id"] != person_id and c["free_days"] == c["total_days"]
    )
    fit2 = manager.get(f"/api/lines/{line_id}/people/{other['person']['person_id']}").json()
    post(
        manager,
        f"/lines/{line_id}/people/{other['person']['person_id']}/propose",
        {"event_id": fit2["event_id"], "include_remote": False},
    )
    assert (
        manager.post(f"/api{path}/questions", json={"text": "Too late?"}).status_code == 409
    )
    restored = post(manager, f"/lines/{line_id}/unstage")
    assert restored["status"] == "confirmed"
    final_assignments = manager.get("/api" + path).json()["lines"][0]["assignments"]
    assert len(final_assignments) == 1
    assert final_assignments[0]["status"] == "confirmed"
    assert final_assignments[0]["person"]["person_id"] == person_id
