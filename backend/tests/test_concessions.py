"""Follow a lowered level and a shared seat from the manager's offer to the confirmed team."""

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
        """Compute the manager's alternatives again, without asking the model."""
        found = manager.post(f"/api{self.line}/options?recommend=false", json={}).json()
        return found["alternatives"]["variants"]

    def send(self, **changes):
        """Send the cloud concession as the manager, at the version currently shown."""
        body = {
            "event_id": self.detail(manager)["event_id"],
            "variant_id": f"level:{self.cloud}",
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
    # Submitting the request prepared this preview in the background, without a click.
    saved = manager.get(f"/api{cloud.line}/options").json()
    assert saved["options"] == [] and saved["alternatives"]["blocker"] is None
    assert "not configured" in saved["alternatives"]["advice_issue"]
    for caller in (lead, leadership):
        assert caller.get(f"/api{cloud.line}/options").status_code == 403

    variant, shared = saved["alternatives"]["variants"]
    assert [variant, shared] == cloud.variants()
    assert (variant["key"], variant["kind"], variant["skill_id"]) == ("A", "level", cloud.cloud)
    assert variant["variant_id"] == f"level:{cloud.cloud}" and variant["parts"] == []
    # The seat could also be shared: a cloud expert and Julie Fontaine for security.
    assert (shared["key"], shared["kind"]) == ("B", "split")
    assert shared["variant_id"] == f"split:{cloud.cloud}|{cloud.security}"
    assert [a["person_id"] for a in shared["assignments"]] == [28, 26]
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
    found = manager.post(f"/api{cloud.line}/options?recommend=false", json={}).json()
    assert found["options"] and found["alternatives"] is None
    refused = cloud.send()
    assert refused.status_code == 409 and "current requirements" in refused.json()["detail"]


def test_account_lead_accepts_the_level_and_only_confirmation_books_the_person(cloud):
    initial = france()
    sent = cloud.send(condition=CONDITION, evidence=[{"person_id": 26, "quote": QUOTE}])
    assert sent.status_code == 200 and sent.json()["status"] == "ready_to_staff"

    pending = cloud.concession()
    assert pending == cloud.concession(manager)
    assert "assignments" not in pending and pending["kind"] == "level"
    assert (pending["status"], pending["team_available"]) == ("pending", True)
    assert (pending["from_level"], pending["to_level"]) == (3, 2)
    assert (pending["covered_fte_days"], pending["demand_fte_days"]) == (20, 20)
    assert (pending["note"], pending["condition"]) == (NOTE, CONDITION)
    assert pending["evidence"] == [{"quote": QUOTE, "role": None}]
    assert (pending["line_id"], pending["variant_id"]) == (cloud.line_id, f"level:{cloud.cloud}")
    assert pending["sent_by"] == "Sofia Lindqvist" and not pending["can_revert"]
    rows = lead.get("/api/requests?queue=all").json()["requests"]
    assert [r["request_id"] for r in rows if r["concession_pending"]] == [cloud.request_id]
    assert cloud.request_id in manager.get("/api/queue/triage").json()["awaiting_lead"]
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
    why = "The customer wants an expert for the migration itself."
    declined = post(lead, f"/proposals/{proposal}/reject", {"reason": f"  {why} "})
    assert (declined["outcome"], declined["status"]) == ("rejected", "ready_to_staff")
    assert lead.post(reject).status_code == 409
    assert cloud.apply().status_code == 409

    review = cloud.detail(manager)
    refused = review["lines"][0]["concession"]
    assert (refused["status"], refused["reason"]) == ("declined", why)
    assert review["events"][-1]["type"] == "concession_declined"
    assert review["events"][-1]["text"] == why
    assert review["events"][-1]["actor"]["full_name"] == "Claire Vasseur"
    assert cloud.cloud_level() == 3 and not review["lines"][0]["assignments"]
    assert [found["kind"] for found in cloud.variants()] == ["level", "split"]
    assert cloud.send().status_code == 200
    assert cloud.concession()["status"] == "pending"


def test_a_declined_alternative_stays_listed_but_is_not_recommended_again(cloud, monkeypatch):
    assert cloud.send().status_code == 200
    post(lead, f"/proposals/{cloud.concession()['proposal_id']}/reject")
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    abstain = {"reading": "-", "key": "none", "evidence": [], "risk": "No support.", "question": ""}
    complete = AsyncMock(return_value=reply(abstain))
    monkeypatch.setattr(client, "_complete", complete)

    found = post(manager, f"{cloud.line}/options")["alternatives"]
    assert [variant["key"] for variant in found["variants"]] == ["A", "B"]
    assert found["variants"][0]["variant_id"] == cloud.concession()["variant_id"]
    data, schema = complete.await_args.args[4:6]
    assert schema["properties"]["key"]["enum"] == ["B", "none"]
    assert [offered["key"] for offered in data["concessions"]] == ["B"]
    assert [profile["person_id"] for profile in data["profiles"]] == [26, 28]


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

    variant = cloud.variants()[0]
    assert variant["kind"] == "level"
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
    again = cloud.send()
    assert again.status_code == 409 and "already changed this line" in again.json()["detail"]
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
    assert cloud.send(variant_id=f"level:{cloud.security}").status_code == 409
    assert (
        cloud.send(evidence=[{"person_id": 26, "quote": "Ran cloud migrations"}]).status_code == 422
    )
    assert cloud.send(evidence=[{"person_id": 27, "quote": QUOTE}]).status_code == 422
    assert cloud.send(note="  ").status_code == 422
    assert cloud.concession() is None
    assert (
        manager.post(
            "/api/lines/-1/concessions", json={"event_id": 1, "variant_id": "x", "note": "x"}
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
    assert cloud.variants()[0]["demand_fte_days"] == 15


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


def test_advice_is_asked_automatically_audited_and_checked_against_the_profile(
    cloud, database, monkeypatch
):
    review = f"/api{cloud.line}/options"
    assert lead.post(review, json={}).status_code == 403
    offline = post(manager, f"{cloud.line}/options")["alternatives"]
    assert offline["advice"] is None and "not configured" in offline["advice_issue"]
    assert len(offline["variants"]) == 2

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
    # A second request shows the advice arriving with the background preview.
    other = Cloud()
    advised = manager.get(f"/api{other.line}/options").json()["alternatives"]["advice"]
    assert advised["key"] == "A" and advised["evidence"] == answer["evidence"]
    assert (advised["risk"], advised["question"]) == (answer["risk"], answer["question"])
    assert advised["ai"]["model"] == "mistral-medium-2604" and "reading" not in advised
    model, purpose, prompt, data, schema = complete.await_args.args[1:6]
    assert (purpose, model) == ("concession_advice", "mistral-medium-2604")
    assert "exact contiguous quotes" in prompt
    assert schema["properties"]["key"]["enum"] == ["A", "B", "none"]
    offered, shared = data["concessions"]
    assert (offered["key"], offered["kind"], offered["people"]) == ("A", "lower_level", [26])
    assert (offered["required_level"], offered["lowered_level"]) == ("expert", "advanced")
    assert (shared["key"], shared["kind"]) == ("B", "split_role")
    assert shared["roles"] == [
        {"person_id": 28, "owns": ["Cloud infrastructure (expert)"]},
        {"person_id": 26, "owns": ["Security and compliance (advanced)"]},
    ]
    assert [profile["person_id"] for profile in data["profiles"]] == [26, 28]
    assert "full_name" not in json.dumps(data)

    complete.return_value = reply({**answer, "key": "none", "evidence": [], "question": ""})
    abstained = post(manager, f"{cloud.line}/options")["alternatives"]["advice"]
    assert abstained["key"] is None and abstained["question"] is None and abstained["risk"]

    invented = {**answer, "evidence": [{"person_id": 26, "quote": "Led cloud migrations"}]}
    complete.return_value = reply(invented)
    refused = post(manager, f"{cloud.line}/options")["alternatives"]
    assert refused["advice"] is None and "invalid draft" in refused["advice_issue"]
    assert len(refused["variants"]) == 2
    audit = database.execute(
        "SELECT request_id = %s, succeeded FROM ai_calls WHERE purpose='concession_advice'"
        " ORDER BY ai_call_id",
        (cloud.request_id,),
    ).fetchall()
    assert audit == [(False, True), (True, True), (True, False)]


class Rollout:
    """A three-month line in France whose three levels nobody available holds alone.

    On the seeded data Daniel Johnson is expert in retrieval and advanced in cloud, with
    half of his time free. Three people could bring advanced agent design at half time.
    """

    def __init__(self):
        """Submit the request as its account lead and remember the ids used by the tests."""
        customers = lead.get("/api/customers").json()
        customer = next(c["customer_id"] for c in customers if c["name"] == "Bevrin Brands")
        contracts = lead.get(f"/api/customers/{customer}/contracts").json()
        contract = next(c for c in contracts if c["name"] == "Agent design rollout")
        skills = {skill["name"]: skill["skill_id"] for skill in lead.get("/api/skills").json()}
        self.rag = skills["Retrieval-augmented generation"]
        self.agents = skills["Agent design"]
        self.cloud = skills["Cloud infrastructure"]
        body = {
            "customer_id": customer,
            "contract_id": contract["contract_id"],
            "engagement_type": "delivery",
            "title": "Agent rollout",
            "raw_text": "One engineer in France from March to May for the retrieval agents.",
            "lines": [
                {
                    "label": "Delivery",
                    "start_date": "2027-03-01",
                    "end_date": "2027-05-31",
                    "headcount": 1,
                    "fte": 1,
                    "region_code": "FR",
                    "skills": [
                        {"skill_id": self.rag, "min_level": 3},
                        {"skill_id": self.agents, "min_level": 2},
                        {"skill_id": self.cloud, "min_level": 2},
                    ],
                }
            ],
        }
        self.request_id = post(lead, "/requests", body)["request_id"]
        self.path = f"/requests/{self.request_id}"
        self.line_id = self.detail()["lines"][0]["line_id"]
        self.line = f"/lines/{self.line_id}"
        self.variant_id = f"split:{self.rag}+{self.cloud}|{self.agents}"

    def detail(self, caller=lead):
        """Read the request as one of the two roles that can open it."""
        return caller.get("/api" + self.path).json()

    def concession(self, caller=lead):
        """Read what the role sees about the concession on the first line."""
        return self.detail(caller)["lines"][0]["concession"]

    def send(self):
        """Send the split as the manager, at the version currently shown."""
        body = {
            "event_id": self.detail(manager)["event_id"],
            "variant_id": self.variant_id,
            "note": "Each skill keeps its level. Integration between the two roles is open.",
        }
        return manager.post(f"/api{self.line}/concessions", json=body)

    def accept(self):
        """Accept the pending split as the account lead and return the two lines."""
        proposal = self.concession()["proposal_id"]
        post(lead, f"/proposals/{proposal}/apply")
        return self.detail(manager)["lines"]


@pytest.fixture
def rollout(database) -> Rollout:
    """Create the rollout request through the API on the disposable database.

    Args:
        database: Disposable database restored after the test.

    Returns:
        The request with helpers for both roles.
    """
    return Rollout()


def required(line: dict) -> list[tuple[int, int]]:
    """List the mandatory skills of a line with their levels.

    Args:
        line: Request line as returned by the API.

    Returns:
        Skill id and minimum level pairs, in skill order.
    """
    return sorted((s["skill_id"], s["min_level"]) for s in line["skills"] if s["required"])


def test_a_seat_nobody_holds_alone_is_shared_between_two_half_time_roles(rollout):
    saved = manager.get(f"/api{rollout.line}/options").json()
    [variant] = saved["alternatives"]["variants"]
    assert saved["options"] == []
    assert (variant["key"], variant["kind"]) == ("A", "split")
    assert variant["variant_id"] == rollout.variant_id and variant["skill_id"] is None
    first, second = variant["parts"]
    assert first["label"] == "Delivery · Retrieval-augmented generation + Cloud infrastructure"
    assert second["label"] == "Delivery · Agent design"
    assert (first["fte"], second["fte"]) == (0.5, 0.5)
    assert required(first) == [(rollout.rag, 3), (rollout.cloud, 2)]
    assert required(second) == [(rollout.agents, 2)]
    # Every pair depends on the one person who holds retrieval and cloud.
    assert (first["people"], second["people"]) == (1, 3)
    assert [(a["full_name"], a["fte"]) for a in variant["assignments"]] == [
        ("Daniel Johnson", 0.5),
        ("Anaïs Nguyen", 0.5),
    ]
    assert (variant["covered_fte_days"], variant["demand_fte_days"]) == (63, 63)

    [line] = rollout.detail()["lines"]
    assert (line["fte"], len(line["skills"]), line["concession"]) == (1, 3, None)


def test_account_lead_accepts_the_split_and_each_role_is_staffed_separately(rollout):
    initial = france()
    assert rollout.send().status_code == 200
    pending = rollout.concession()
    assert (pending["kind"], pending["status"], pending["team_available"]) == (
        "split",
        "pending",
        True,
    )
    assert [part["people"] for part in pending["parts"]] == [1, 3]
    assert "assignments" not in pending and pending["skill_id"] is None

    first, second = rollout.accept()
    assert first["line_id"] == rollout.line_id and second["line_id"] != rollout.line_id
    assert [first["label"], second["label"]] == [part["label"] for part in pending["parts"]]
    assert required(first) == [(rollout.rag, 3), (rollout.cloud, 2)]
    assert required(second) == [(rollout.agents, 2)]
    for line in (first, second):
        assert (line["headcount"], line["fte"], line["region_code"]) == (1, 0.5, "FR")
        assert (line["start_date"], line["end_date"]) == ("2027-03-01", "2027-05-31")
        assert not line["assignments"] and line["staffing"]["demand_fte_days"] == 31.5
    assert first["concession"]["status"] == "accepted" and first["concession"]["can_revert"]
    # Both roles carry the decision, so neither can be changed by a second concession.
    assert first["concession"]["team_available"] and second["concession"] == first["concession"]
    assert first["concession"]["line_id"] == rollout.line_id
    # The daily volume is unchanged, so the split alone moves no indicator.
    review = rollout.detail(manager)
    assert review["staffing"]["demand_fte_days"] == 63 and france() == pytest.approx(initial)
    decided = review["events"][-1]
    assert decided["type"] == "concession_accepted"
    kept = "Retrieval-augmented generation (Expert), Cloud infrastructure (Advanced)"
    assert [(c["field"], c["before"], c["after"]) for c in decided["diff"]] == [
        ("fte", "1", "0.5"),
        ("skills", f"{kept}, Agent design (Advanced)", kept),
        ("half-time role added", None, "Agent design (Advanced)"),
    ]
    assert decided["diff"][2]["line_id"] == second["line_id"]

    # Each role is then proposed from its own teams and confirmed as usual.
    holders = []
    for line in (first, second):
        teams = manager.get(f"/api/lines/{line['line_id']}/options").json()
        holders.append({a["full_name"] for team in teams["options"] for a in team["assignments"]})
        post(manager, f"/proposals/{teams['proposal_id']}/apply", {"option_key": "A"})
    assert holders[0] == {"Daniel Johnson"}
    assert "Anaïs Nguyen" in holders[1]
    assert holders[1] <= {"Anaïs Nguyen", "Léa Bernard", "Quentin Blanc"}
    event = rollout.detail(manager)["event_id"]
    assert manager.post(f"/api{rollout.path}/confirm", json={"event_id": event}).status_code == 200

    final = rollout.detail()
    assert final["status"] == "confirmed" and final["staffing"]["state"] == "fully_staffed"
    assert france() < initial
    booked = final["lines"][0]["concession"]
    assert not booked["can_revert"]
    assert lead.post(f"/api/proposals/{booked['proposal_id']}/revert").status_code == 409


def test_one_day_of_leave_for_the_only_holder_removes_the_split(rollout, database):
    assert rollout.send().status_code == 200
    database.execute(
        "INSERT INTO time_off(person_id, start_date, end_date) VALUES (42, %s, %s)",
        ("2027-03-15", "2027-03-15"),
    )
    assert rollout.concession()["team_available"] is False
    proposal = rollout.concession()["proposal_id"]
    blocked = lead.post(f"/api/proposals/{proposal}/apply", json={})
    assert blocked.status_code == 409 and "Availability changed" in blocked.json()["detail"]
    assert len(rollout.detail()["lines"]) == 1

    # Without him no two people meet the three levels, and nobody meets them alone.
    review = manager.post(f"/api{rollout.line}/options?recommend=false", json={})
    assert review.status_code == 409
    assert rollout.send().status_code == 409


def test_account_lead_merges_the_roles_back_while_nobody_is_assigned(rollout):
    assert rollout.send().status_code == 200
    proposal = rollout.concession()["proposal_id"]
    _, second = rollout.accept()

    revert = f"/api/proposals/{proposal}/revert"
    assert manager.post(revert).status_code == 403
    restored = post(lead, f"/proposals/{proposal}/revert")
    assert (restored["outcome"], restored["status"]) == ("reverted", "ready_to_staff")
    assert lead.post(revert).status_code == 409

    review = rollout.detail(manager)
    [line] = review["lines"]
    assert (line["line_id"], line["label"], line["fte"]) == (rollout.line_id, "Delivery", 1)
    assert required(line) == [(rollout.rag, 3), (rollout.agents, 2), (rollout.cloud, 2)]
    assert line["concession"]["status"] == "reverted"
    assert review["staffing"]["demand_fte_days"] == 63
    last = review["events"][-1]
    assert last["type"] == "concession_reverted" and "Merged" in last["summary"]
    assert [(c["field"], c["before"], c["after"]) for c in last["diff"]][0] == ("fte", "0.5", "1")
    assert manager.get(f"/api/lines/{second['line_id']}/options").json() is None
    # The same split can be offered again on the restored line.
    assert rollout.send().status_code == 200
