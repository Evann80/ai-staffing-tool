"""Follow one lowered skill level from the manager's offer to the confirmed team."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.ai import client
from app.api.main import app

manager = TestClient(app, headers={"X-User-Id": "1"})
leadership = TestClient(app, headers={"X-User-Id": "2"})
lead = TestClient(app, headers={"X-User-Id": "3"})
other_lead = TestClient(app, headers={"X-User-Id": "4"})

QUOTE = "Mapped document access rights"
NOTE = "Advanced on similar platforms. Autonomy on a critical migration is unverified."
CONDITION = "The customer provides the architecture review."


def post(caller, path, body=None):
    """Send an action and check that it succeeded.

    Args:
        caller: Test client carrying the demo identity.
        path: Endpoint path relative to /api.
        body: JSON payload, defaulting to an empty object.

    Returns:
        The decoded response body.
    """
    res = caller.post("/api" + path, json=body or {})
    assert res.status_code in (200, 201), res.text
    return res.json()


def france():
    """Read France's unfilled demand for March 2027 as leadership.

    Returns:
        Unfilled FTE seen from 15 February 2027.
    """
    kpis = leadership.get("/api/kpis?as_of=2027-02-15").json()
    return next(r["fte"] for r in kpis["unfilled_demand"]["by_region"] if r["region_code"] == "FR")


class Cloud:
    """A four-week cloud line in France that no available expert can take.

    On the seeded data nobody free in March 2027 combines expert cloud infrastructure
    with advanced security. Julie Fontaine is advanced in both and free every day.
    """

    def __init__(self):
        """Submit the request as its account lead and remember the ids used by the tests."""
        customers = lead.get("/api/customers").json()
        customer = next(c["customer_id"] for c in customers if c["name"] == "Orvane Energy")
        [contract] = lead.get(f"/api/customers/{customer}/contracts").json()
        skills = {skill["name"]: skill["skill_id"] for skill in lead.get("/api/skills").json()}
        self.cloud = skills["Cloud infrastructure"]
        self.security = skills["Security and compliance"]
        body = {
            "customer_id": customer,
            "contract_id": contract["contract_id"],
            "engagement_type": "delivery",
            "title": "Cloud migration",
            "raw_text": "One cloud expert in France for four weeks in March.",
            "lines": [
                {
                    "label": "Migration",
                    "start_date": "2027-03-01",
                    "end_date": "2027-03-26",
                    "headcount": 1,
                    "fte": 1,
                    "region_code": "FR",
                    "skills": [
                        {"skill_id": self.cloud, "min_level": 3},
                        {"skill_id": self.security, "min_level": 2},
                    ],
                }
            ],
        }
        self.request_id = post(lead, "/requests", body)["request_id"]
        self.path = f"/requests/{self.request_id}"
        self.line_id = self.detail()["lines"][0]["line_id"]
        self.line = f"/lines/{self.line_id}"

    def detail(self, caller=lead):
        """Read the request as one of the two roles that can open it."""
        return caller.get("/api" + self.path).json()

    def concession(self, caller=lead):
        """Read what the role sees about the concession on the line."""
        return self.detail(caller)["lines"][0]["concession"]

    def cloud_level(self):
        """Read the level currently required for cloud infrastructure."""
        skills = self.detail()["lines"][0]["skills"]
        return next(s["min_level"] for s in skills if s["skill_id"] == self.cloud)

    def variants(self):
        """Read the manager's computed alternatives."""
        return manager.get(f"/api{self.line}/concessions").json()

    def send(self, **changes):
        """Send the cloud concession as the manager, at the version currently shown."""
        body = {
            "event_id": self.detail(manager)["event_id"],
            "skill_id": self.cloud,
            "note": NOTE,
            **changes,
        }
        return manager.post(f"/api{self.line}/concessions", json=body)

    def apply(self, caller=lead, **body):
        """Decide the concession currently shown on the line."""
        proposal = self.concession()["proposal_id"]
        return caller.post(f"/api/proposals/{proposal}/apply", json=body)


@pytest.fixture
def cloud(database) -> Cloud:
    """Create the cloud request through the API on the disposable database.

    Args:
        database: Disposable database restored after the test.

    Returns:
        The request with helpers for both roles.
    """
    return Cloud()


def test_only_the_level_that_unlocks_coverage_is_offered_without_reserving_anyone(cloud):
    assert manager.get(f"/api{cloud.line}/options").json()["options"] == []
    for caller in (lead, leadership):
        assert caller.get(f"/api{cloud.line}/concessions").status_code == 403

    found = cloud.variants()
    assert found["blocker"] is None and found["event_id"] == cloud.detail()["event_id"]
    [variant] = found["variants"]
    assert (variant["key"], variant["skill_id"]) == ("A", cloud.cloud)
    assert (variant["from_level"], variant["to_level"]) == (3, 2)
    assert (variant["covered_fte_days"], variant["demand_fte_days"]) == (20, 20)
    assert variant["uncovered"] == []
    assert [a["full_name"] for a in variant["assignments"]] == ["Julie Fontaine"]

    line = cloud.detail()["lines"][0]
    assert cloud.cloud_level() == 3 and line["concession"] is None
    assert line["staffing"]["covered_fte_days"] == 0 and not line["assignments"]


def test_conforming_people_keep_the_line_in_the_normal_flow(cloud, database):
    database.execute(
        "UPDATE line_skills SET min_level=2 WHERE line_id=%s AND skill_id=%s",
        (cloud.line_id, cloud.cloud),
    )
    found = cloud.variants()
    assert found["variants"] == [] and "current requirements" in found["blocker"]
    assert cloud.send().status_code == 409
    assert manager.post(f"/api{cloud.line}/concessions/advice").status_code == 409


def test_account_lead_accepts_the_level_and_only_confirmation_books_the_person(cloud):
    initial = france()
    sent = cloud.send(condition=CONDITION, evidence=[{"person_id": 26, "quote": QUOTE}])
    assert sent.status_code == 200 and sent.json()["status"] == "ready_to_staff"

    pending = cloud.concession()
    assert pending == cloud.concession(manager)
    assert "assignments" not in pending
    assert (pending["status"], pending["team_available"]) == ("pending", True)
    assert (pending["from_level"], pending["to_level"]) == (3, 2)
    assert (pending["covered_fte_days"], pending["demand_fte_days"]) == (20, 20)
    assert (pending["note"], pending["condition"]) == (NOTE, CONDITION)
    assert pending["evidence"] == [{"person_id": 26, "quote": QUOTE}]
    assert pending["sent_by"] == "Sofia Lindqvist" and not pending["can_revert"]
    rows = lead.get("/api/requests?queue=all").json()["requests"]
    assert [r["request_id"] for r in rows if r["concession_pending"]] == [cloud.request_id]
    assert cloud.cloud_level() == 3

    assert cloud.apply(manager, condition_confirmed=True).status_code == 403
    assert cloud.apply(leadership, condition_confirmed=True).status_code == 403
    assert cloud.apply(other_lead, condition_confirmed=True).status_code == 404
    assert cloud.apply().status_code == 422
    assert cloud.concession()["status"] == "pending" and cloud.cloud_level() == 3

    accepted = cloud.apply(condition_confirmed=True)
    assert accepted.json()["outcome"] == "applied"
    assert accepted.json()["status"] == "ready_to_staff"
    assert cloud.apply(condition_confirmed=True).status_code == 409

    review = cloud.detail(manager)
    line = review["lines"][0]
    assert cloud.cloud_level() == 2
    assert next(s for s in line["skills"] if s["skill_id"] == cloud.cloud)["required"]
    assert line["concession"]["status"] == "accepted"
    assert line["concession"]["can_revert"] and line["concession"]["team_available"]
    assert not line["assignments"] and france() == pytest.approx(initial)
    proposed, decided = review["events"][-2:]
    assert (proposed["type"], proposed["actor"]["role"]) == (
        "concession_proposed",
        "staffing_manager",
    )
    assert CONDITION in proposed["text"]
    assert (decided["type"], decided["actor"]["full_name"]) == (
        "concession_accepted",
        "Claire Vasseur",
    )
    assert CONDITION in decided["text"]
    [change] = decided["diff"]
    assert (change["field"], change["before"], change["after"]) == (
        "Cloud infrastructure level",
        "Expert",
        "Advanced",
    )

    teams = manager.get(f"/api{cloud.line}/options").json()
    assert teams["options"][0]["assignments"][0]["full_name"] == "Julie Fontaine"
    post(manager, f"/proposals/{teams['proposal_id']}/apply", {"option_key": "A"})
    assert france() == pytest.approx(initial)
    review = cloud.detail(manager)
    confirm = f"/api{cloud.path}/confirm"
    assert manager.post(confirm, json={"event_id": review["event_id"]}).status_code == 200

    final = cloud.detail()
    assert final["status"] == "confirmed" and final["staffing"]["state"] == "fully_staffed"
    assert france() < initial
    booked = final["lines"][0]["concession"]
    assert booked["status"] == "accepted" and not booked["can_revert"]
    assert booked["team_available"] is None
    revert = f"/api/proposals/{booked['proposal_id']}/revert"
    assert lead.post(revert).status_code == 409
    assert cloud.cloud_level() == 2


def test_decline_keeps_the_need_and_tells_the_manager(cloud):
    assert cloud.send().status_code == 200
    proposal = cloud.concession()["proposal_id"]
    reject = f"/api/proposals/{proposal}/reject"
    assert manager.post(reject).status_code == 403
    declined = post(lead, f"/proposals/{proposal}/reject")
    assert (declined["outcome"], declined["status"]) == ("rejected", "ready_to_staff")
    assert lead.post(reject).status_code == 409
    assert cloud.apply().status_code == 409

    review = cloud.detail(manager)
    assert review["lines"][0]["concession"]["status"] == "declined"
    assert review["events"][-1]["type"] == "concession_declined"
    assert review["events"][-1]["actor"]["full_name"] == "Claire Vasseur"
    assert cloud.cloud_level() == 3 and not review["lines"][0]["assignments"]
    assert len(cloud.variants()["variants"]) == 1
    assert cloud.send().status_code == 200
    assert cloud.concession()["status"] == "pending"


def test_lost_profile_blocks_the_agreement_until_the_manager_sends_the_new_projection(
    cloud, database
):
    assert cloud.send().status_code == 200
    first = cloud.concession()["proposal_id"]
    database.execute(
        "INSERT INTO time_off(person_id, start_date, end_date) VALUES (26, %s, %s)",
        ("2027-03-15", "2027-03-15"),
    )
    assert cloud.concession()["team_available"] is False
    blocked = cloud.apply()
    assert blocked.status_code == 409 and "Availability changed" in blocked.json()["detail"]
    assert cloud.cloud_level() == 3 and cloud.concession()["status"] == "pending"

    [variant] = cloud.variants()["variants"]
    assert variant["covered_fte_days"] < 20 or variant["assignments"][0]["person_id"] != 26
    assert cloud.send().status_code == 200
    current = cloud.concession()
    assert current["proposal_id"] != first and current["team_available"] is True
    assert current["covered_fte_days"] == variant["covered_fte_days"]
    assert lead.post(f"/api/proposals/{first}/apply", json={}).status_code == 409
    assert cloud.apply().status_code == 200 and cloud.cloud_level() == 2


def test_account_lead_restores_the_level_when_nobody_is_left_after_the_agreement(cloud, database):
    assert cloud.send().status_code == 200
    assert cloud.apply().status_code == 200
    accepted = cloud.concession()
    candidates = manager.get(f"/api{cloud.line}/candidates?include_remote=true").json()
    for candidate in candidates["candidates"]:
        database.execute(
            "INSERT INTO time_off(person_id, start_date, end_date) VALUES (%s, %s, %s)",
            (candidate["person"]["person_id"], "2027-03-01", "2027-03-26"),
        )
    for caller in (lead, manager):
        seen = cloud.concession(caller)
        assert (seen["status"], seen["team_available"], seen["can_revert"]) == (
            "accepted",
            False,
            True,
        )
    assert "already been lowered" in cloud.variants()["blocker"]
    assert cloud.cloud_level() == 2

    revert = f"/api/proposals/{accepted['proposal_id']}/revert"
    assert manager.post(revert).status_code == 403
    assert other_lead.post(revert).status_code == 404
    restored = post(lead, f"/proposals/{accepted['proposal_id']}/revert")
    assert (restored["outcome"], restored["status"]) == ("reverted", "ready_to_staff")
    assert lead.post(revert).status_code == 409
    review = cloud.detail(manager)
    assert cloud.cloud_level() == 3
    assert review["lines"][0]["concession"]["status"] == "reverted"
    last = review["events"][-1]
    assert (last["type"], last["diff"][0]["before"], last["diff"][0]["after"]) == (
        "concession_reverted",
        "Advanced",
        "Expert",
    )


def test_stale_reviews_unknown_variants_and_invented_quotes_are_refused(cloud):
    assert cloud.send(event_id=1).status_code == 409
    assert cloud.send(skill_id=cloud.security).status_code == 409
    assert (
        cloud.send(evidence=[{"person_id": 26, "quote": "Ran cloud migrations"}]).status_code == 422
    )
    assert cloud.send(evidence=[{"person_id": 27, "quote": QUOTE}]).status_code == 422
    assert cloud.send(note="  ").status_code == 422
    assert cloud.concession() is None
    assert (
        manager.post(
            "/api/lines/-1/concessions", json={"event_id": 1, "skill_id": 1, "note": "x"}
        ).status_code
        == 404
    )


def test_a_plan_change_expires_the_pending_concession(cloud):
    assert cloud.send().status_code == 200
    proposal = cloud.concession()["proposal_id"]
    change = post(
        lead, cloud.path + "/plan-change", {"line_id": cloud.line_id, "end_date": "2027-03-19"}
    )
    post(lead, f"/proposals/{change['proposal_id']}/apply")
    expired = cloud.concession()
    assert (expired["status"], expired["team_available"]) == ("expired", None)
    rows = lead.get("/api/requests?queue=all").json()["requests"]
    assert not any(row["concession_pending"] for row in rows)
    stale = lead.post(f"/api/proposals/{proposal}/apply", json={})
    assert stale.status_code == 409 and "Request changed" in stale.json()["detail"]
    assert cloud.cloud_level() == 3
    assert cloud.variants()["variants"][0]["demand_fte_days"] == 15


def reply(answer: dict) -> SimpleNamespace:
    """Build the SDK response for one structured answer.

    Args:
        answer: JSON object returned by the model.

    Returns:
        A completed response with token usage.
    """
    message = SimpleNamespace(content=json.dumps(answer))
    return SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=20, completion_tokens=10),
        choices=[SimpleNamespace(finish_reason="stop", message=message)],
    )


def test_advice_is_optional_audited_and_checked_against_the_profile(cloud, database, monkeypatch):
    advice = f"/api{cloud.line}/concessions/advice"
    assert lead.post(advice).status_code == 403
    assert manager.post(advice).status_code == 503

    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    answer = {
        "reading": "A documents access rights work, which the security review uses.",
        "key": "A",
        "evidence": [{"person_id": 26, "quote": QUOTE}],
        "risk": "Access rights work is documented. Cloud migration autonomy is not.",
        "question": "Can the customer provide the architecture review?",
    }
    complete = AsyncMock(return_value=reply(answer))
    monkeypatch.setattr(client, "_complete", complete)
    advised = post(manager, f"{cloud.line}/concessions/advice")
    assert advised["key"] == "A" and advised["evidence"] == answer["evidence"]
    assert (advised["risk"], advised["question"]) == (answer["risk"], answer["question"])
    assert advised["ai"]["model"] == "mistral-medium-2604" and "reading" not in advised
    model, purpose, prompt, data, schema = complete.await_args.args[1:6]
    assert (purpose, model) == ("concession_advice", "mistral-medium-2604")
    assert "exact contiguous quotes" in prompt
    assert schema["properties"]["key"]["enum"] == ["A", "none"]
    [offered] = data["concessions"]
    assert (offered["key"], offered["people"]) == ("A", [26])
    assert (offered["required_level"], offered["lowered_level"]) == ("expert", "advanced")
    assert [profile["person_id"] for profile in data["profiles"]] == [26]
    assert "full_name" not in json.dumps(data)

    complete.return_value = reply({**answer, "key": "none", "evidence": [], "question": ""})
    abstained = post(manager, f"{cloud.line}/concessions/advice")
    assert abstained["key"] is None and abstained["question"] is None and abstained["risk"]

    invented = {**answer, "evidence": [{"person_id": 26, "quote": "Led cloud migrations"}]}
    complete.return_value = reply(invented)
    assert manager.post(advice).status_code == 502
    assert len(cloud.variants()["variants"]) == 1
    audit = database.execute(
        "SELECT purpose, succeeded FROM ai_calls WHERE request_id=%s ORDER BY ai_call_id",
        (cloud.request_id,),
    ).fetchall()
    assert audit == [
        ("concession_advice", True),
        ("concession_advice", True),
        ("concession_advice", False),
    ]
