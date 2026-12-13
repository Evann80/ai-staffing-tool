"""Contract checks and end-to-end flows against the isolated Postgres test database."""

from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.export_openapi import OPENAPI_FILE, contract_as_json
from app.api.export_types import TYPES_FILE, contract_as_types
from app.api.main import app
from app.seed.generate import generate
from app.seed.load import reset_and_load

manager = TestClient(app, headers={"X-User-Id": "1"})
lead = TestClient(app, headers={"X-User-Id": "3"})
leadership = TestClient(app, headers={"X-User-Id": "2"})


@pytest.fixture
def database(test_url, monkeypatch):
    """Allow real commits between HTTP calls and restore the seed after the test.

    Args:
        test_url: Connection string for the disposable database.
        monkeypatch: Redirects the API to that database and disables live model calls.

    Yields:
        An autocommit connection for checking the effects of completed API calls.
    """
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    with psycopg.connect(test_url, autocommit=True) as db:
        try:
            yield db
        finally:
            reset_and_load(db, generate(42, date(2026, 12, 11)))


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
    request = manager.get(path).json()
    assert request["lines"][0] == delivery
    [booking] = request["lines"][1]["assignments"]
    assert booking["status"] == "proposed" and booking["person"]["person_id"] == pid
    assert request["staffing"]["state"] == "not_staffed"
    assert manager.post(propose, json=review).status_code == 409
    occupied = manager.get(check).json()
    assert occupied["assignment"] is None
    assert manager.post(propose, json={"event_id": occupied["event_id"]}).status_code == 409
    assert manager.post(path + "/confirm").json()["status"] == "confirmed"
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
    assert manager.post(path + "/confirm").status_code == 200

    # A proposal on a confirmed line must not release the existing reservation.
    thomas = f"/api{line}/people/{original['person']['person_id']}"
    fit = manager.get(thomas).json()
    assert fit["replaces"] == ["Anaïs Nguyen"]
    assert manager.post(thomas + "/propose", json={"event_id": fit["event_id"]}).status_code == 200
    pending = manager.get(path).json()["lines"][1]["assignments"]
    assert {(a["person"]["full_name"], a["status"]) for a in pending} == {
        ("Anaïs Nguyen", "confirmed"),
        ("Thomas Guérin", "proposed"),
    }
    assert manager.get(check).json()["replaces"] == ["Thomas Guérin"]
    assert manager.post(path + "/confirm").status_code == 200
    [confirmed] = manager.get(path).json()["lines"][1]["assignments"]
    assert confirmed["person"] == original["person"] and confirmed["status"] == "confirmed"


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


def test_request_clarification_staffing_change_and_repair(database):
    initial = france()
    created = post(lead, "/requests", new_request())
    assert created["status"] == "needs_info"
    path = f"/requests/{created['request_id']}"
    assert france() == pytest.approx(initial + 2)
    assert leadership.get("/api" + path).status_code == 403
    assert lead.get("/api" + path, headers={"X-User-Id": "6"}).status_code == 404
    question = post(manager, path + "/question-draft")
    post(manager, path + "/questions", {"text": question["text"]})
    request = lead.get("/api" + path).json()
    assert request["pending_question"]["text"] == question["text"]
    delivery, scoping = request["lines"]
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
    for line in (delivery, scoping):
        line_path = f"/lines/{line['line_id']}"
        assert manager.get("/api" + line_path + "/candidates").json()["candidates"]
        choices = post(manager, line_path + "/options")
        assert choices["ai"] is None
        option = next(o for o in choices["options"] if o["coverage_pct"] == 100)
        apply = f"/proposals/{choices['proposal_id']}/apply"
        assert lead.post("/api" + apply, json={}).status_code == 404
        post(manager, apply, {"option_key": option["key"]})
        assert manager.post("/api" + apply, json={}).status_code == 409
    assert france() == pytest.approx(initial + 2)
    post(manager, path + "/confirm")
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
    request = manager.get("/api" + path).json()
    assert request["status"] == "proposed"
    assert request["conflicts"][0]["person"]["full_name"] == "Karim Haddad"
    assert manager.post("/api" + path + "/confirm").status_code == 409
    fix = post(manager, path + "/conflict-fix")
    post(manager, f"/proposals/{fix['proposal_id']}/apply")
    post(manager, path + "/confirm")
    result = lead.get("/api" + path).json()
    assert result["staffing"]["state"] == "fully_staffed"
    assert not result["conflicts"]
    assert result["lines"][1]["start_date"] == "2027-02-01"
    assert post(lead, path + "/cancel")["status"] == "cancelled"
    assert france() == pytest.approx(initial)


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
    assert post(manager, path + "/confirm")["status"] == "confirmed"


def test_recheck_capacity_before_confirmation(database):
    body = new_request()
    body["lines"] = body["lines"][:1]
    rid = post(lead, "/requests", body)["request_id"]
    path = f"/requests/{rid}"
    line = lead.get("/api" + path).json()["lines"][0]
    choices = post(manager, f"/lines/{line['line_id']}/options")
    option = choices["options"][0]
    post(manager, f"/proposals/{choices['proposal_id']}/apply", {"option_key": option["key"]})
    a = option["assignments"][0]
    database.execute(
        "INSERT INTO time_off(person_id,start_date,end_date) VALUES (%s,%s,%s)",
        (a["person_id"], a["start_date"], a["end_date"]),
    )
    assert manager.post("/api" + path + "/confirm").status_code == 409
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
    post(manager, path + "/confirm")
    after = leadership.get(kpi_path).json()
    first, last = before["people_staffed"], after["people_staffed"]
    assert last["presales_fte"] == pytest.approx(first["presales_fte"] + 0.125)
    for field in ("people", "contracts", "fte"):
        assert last[field] == first[field]
    assert after["value_per_fte"] == before["value_per_fte"]
    assert lead.get("/api" + path).json()["staffing"]["state"] == "fully_staffed"
