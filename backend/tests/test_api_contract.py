"""Exercise the API payload contract and its generated frontend types."""

import pytest
from fastapi.testclient import TestClient

from app.api.export_openapi import OPENAPI_FILE, contract_as_json
from app.api.export_types import TYPES_FILE, contract_as_types
from app.api.main import app

client = TestClient(app, headers={"X-User-Id": "1"})

NEW_REQUEST = {
    "customer_id": 43,
    "contract_id": 91,
    "engagement_type": "delivery",
    "title": "Orvane Energy: Load forecasting pilot",
    "raw_text": "Two people who know time series analysis, from 1 March to 30 April.",
    "lines": [
        {
            "label": "Time series delivery",
            "headcount": 2,
            "fte": 1.0,
            "start_date": "2027-03-01",
            "end_date": "2027-04-30",
            "region_code": "FR",
            "skills": [{"skill_id": 4, "required": True, "min_level": 2}],
        },
        # A line can be submitted with unknown fields: the request then needs information.
        {"label": "Scoping", "headcount": 1, "skills": [{"skill_id": 19}]},
    ],
}
ANALYZE = {
    "customer_id": 43,
    "contract_id": None,
    "engagement_type": "delivery",
    "raw_text": "Two people who know time series analysis, from 1 March to 30 April.",
}
ANSWER = {"lines": [{"line_id": 268, "fte": 0.5, "start_date": "2027-02-15"}], "note": "Half time."}

# One call per route of the contract: (method, route) -> (URL to call, JSON body).
CALLS = {
    ("GET", "/api/meta"): ("/api/meta", None),
    ("GET", "/api/users"): ("/api/users", None),
    ("GET", "/api/regions"): ("/api/regions", None),
    ("GET", "/api/skills"): ("/api/skills", None),
    ("GET", "/api/customers"): ("/api/customers", None),
    ("GET", "/api/customers/{customer_id}/contracts"): ("/api/customers/43/contracts", None),
    ("GET", "/api/requests"): ("/api/requests?queue=open_seats", None),
    ("POST", "/api/requests"): ("/api/requests", NEW_REQUEST),
    ("POST", "/api/requests/analyze"): ("/api/requests/analyze", ANALYZE),
    ("GET", "/api/requests/{request_id}"): ("/api/requests/105", None),
    ("GET", "/api/requests/{request_id}/ai-calls"): ("/api/requests/105/ai-calls", None),
    ("POST", "/api/requests/{request_id}/answers"): ("/api/requests/105/answers", ANSWER),
    ("POST", "/api/requests/{request_id}/cancel"): ("/api/requests/105/cancel", None),
    ("POST", "/api/requests/{request_id}/plan-change"): (
        "/api/requests/102/plan-change",
        {"text": "The customer wants to extend the pilot by two weeks."},
    ),
    ("POST", "/api/requests/{request_id}/gap-explanation"): (
        "/api/requests/105/gap-explanation",
        None,
    ),
    ("GET", "/api/lines/{line_id}/candidates"): (
        "/api/lines/267/candidates?include_remote=true&start=2027-03-01&end=2027-03-19",
        None,
    ),
    ("POST", "/api/lines/{line_id}/options"): ("/api/lines/267/options", None),
    ("POST", "/api/requests/{request_id}/question-draft"): (
        "/api/requests/100/question-draft",
        None,
    ),
    ("POST", "/api/requests/{request_id}/questions"): (
        "/api/requests/100/questions",
        {"text": "How many people do you need, and until when?"},
    ),
    ("POST", "/api/requests/{request_id}/confirm"): ("/api/requests/105/confirm", None),
    ("POST", "/api/requests/{request_id}/conflict-fix"): ("/api/requests/102/conflict-fix", None),
    ("POST", "/api/proposals/{proposal_id}/apply"): (
        "/api/proposals/11/apply",
        {"option_key": "A"},
    ),
    ("POST", "/api/proposals/{proposal_id}/reject"): ("/api/proposals/11/reject", None),
    ("GET", "/api/people/{person_id}"): ("/api/people/409?start=2027-03-01&end=2027-05-31", None),
    ("GET", "/api/kpis"): ("/api/kpis?as_of=2026-12-11&month=2026-12-01", None),
}


def routes_of_the_contract() -> set[tuple[str, str]]:
    """List the routes the application declares.

    Returns:
        One (method, path) pair per route, for example ("GET", "/api/kpis").
    """
    paths = app.openapi()["paths"]
    return {(method.upper(), path) for path, methods in paths.items() for method in methods}


def test_every_route_is_exercised_below() -> None:
    assert set(CALLS) == routes_of_the_contract()


@pytest.mark.parametrize("method, route", sorted(CALLS))
def test_route_answers_with_its_documented_shape(conn, method: str, route: str) -> None:
    url, body = CALLS[(method, route)]
    response = client.request(method, url, json=body)
    # FastAPI checks every answer against the schema of the route before sending it.
    assert response.status_code in (200, 201), response.text
    assert response.json() is not None


def test_a_call_without_user_is_refused() -> None:
    response = TestClient(app).get("/api/requests")
    assert response.status_code == 401
    assert response.json() == {"detail": "Send the X-User-Id header."}


def test_the_user_list_needs_no_user() -> None:
    assert TestClient(app).get("/api/users").status_code == 200


def test_an_empty_request_text_is_refused() -> None:
    response = client.post("/api/requests/analyze", json={**ANALYZE, "raw_text": ""})
    assert response.status_code == 422


def test_an_fte_above_one_is_refused() -> None:
    line = {**NEW_REQUEST["lines"][0], "fte": 1.5}
    response = client.post("/api/requests", json={**NEW_REQUEST, "lines": [line]})
    assert response.status_code == 422


def test_an_unknown_queue_is_refused() -> None:
    assert client.get("/api/requests?queue=everything").status_code == 422


def test_the_example_with_a_conflict_is_reachable() -> None:
    request = client.get("/api/requests/102").json()
    assert request["status"] == "proposed"
    assert request["conflicts"][0]["person"]["full_name"] == "Oliver Whitfield"


def test_the_committed_contract_is_up_to_date() -> None:
    assert OPENAPI_FILE.read_text() == contract_as_json(), (
        "Run: uv run python -m app.api.export_openapi"
    )


def test_types_are_current() -> None:
    assert TYPES_FILE.read_text() == contract_as_types()
