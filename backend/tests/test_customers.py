"""Create commercial records through the API against seeded PostgreSQL data."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection

from app import db, decisions, request_actions, requests_data, suggestions
from app.api.main import app
from app.api.routes.leadership import value_per_fte
from app.api.schemas import LineIn, LineSkillIn, NewRequestIn

SOFIA, MARC, CLAIRE, HELEN = 1, 2, 3, 5
HALDEN = 39
CUSTOMERS = "/api/customers"
CONTRACTS = f"{CUSTOMERS}/{HALDEN}/contracts"
MARCH = date(2027, 3, 1)
PILOT = {
    "name": "Claims search pilot",
    "value_eur": 90000,
    "start_date": "2027-03-01",
    "end_date": "2027-04-30",
}
NEW_CUSTOMER = {"name": "  Avelin Glass  ", "industry": "  Manufacturing  ", "country_code": "GB"}


@pytest.fixture
def client(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Exercise the API as Helen with changes rolled back after each test.

    Args:
        conn: Seeded database connection shared with the reporting checks.
        monkeypatch: Bind route transactions to that connection.

    Yields:
        The application client with Helen as the default account.
    """

    @contextmanager
    def connect() -> Iterator[Connection]:
        """Run one reference request inside a savepoint.

        Yields:
            The test connection without committing the outer transaction.
        """
        with conn.transaction():
            yield conn

    monkeypatch.setattr(db, "connect", connect)
    with TestClient(app, headers={"X-User-Id": str(HELEN)}) as http:
        yield http


def test_helen_can_use_her_first_contract_and_only_confirmed_work_counts(conn, client):
    customers = client.get(CUSTOMERS).json()
    assert [(row["customer_id"], row["name"]) for row in customers] == [
        (HALDEN, "Halden Assurance")
    ]
    assert client.get(CONTRACTS).json() == []
    before = value_per_fte(conn, MARCH)
    response = client.post(CONTRACTS, json=PILOT)
    assert response.status_code == 201
    contract = response.json()
    assert client.get(CONTRACTS).json() == [contract]
    assert contract == {**PILOT, "contract_id": contract["contract_id"]}
    body = NewRequestIn(
        customer_id=HALDEN,
        contract_id=contract["contract_id"],
        engagement_type="delivery",
        title=contract["name"],
        raw_text="One engineer for the first week of March.",
        lines=[
            LineIn(
                label="Search",
                headcount=1,
                fte=1,
                start_date=MARCH,
                end_date=date(2027, 3, 5),
                region_code="FR",
                skills=[LineSkillIn(skill_id=1)],
            )
        ],
    )
    other = {"X-User-Id": str(CLAIRE)}
    delivery = body.model_dump(mode="json")
    assert client.post("/api/requests", headers=other, json=delivery).status_code == 403
    delivery["customer_id"] = 1  # Claire's own customer, still using Helen's contract.
    assert client.post("/api/requests", headers=other, json=delivery).status_code == 422

    request = request_actions.create(conn, HELEN, body)
    detail = requests_data.detail(conn, request.request_id)
    payload = suggestions.build(
        conn, detail, detail.lines[0].line_id, include_remote=False, recommend=False
    )
    key = payload["options"][0]["key"]
    decisions.propose_team(conn, request.request_id, SOFIA, "options", payload, key)
    proposed = value_per_fte(conn, MARCH)
    assert contract["contract_id"] in {row.contract_id for row in proposed.unstaffed_contracts}
    assert proposed.value_eur_in_month == before.value_eur_in_month
    assert proposed.avg_fte == before.avg_fte
    reviewed = requests_data.detail(conn, request.request_id)
    decisions.confirm(conn, request.request_id, SOFIA, reviewed.event_id)
    confirmed = value_per_fte(conn, MARCH)
    assert contract["contract_id"] not in {row.contract_id for row in confirmed.unstaffed_contracts}
    # March accounts for 23 of the contract's 45 weekdays.
    assert confirmed.value_eur_in_month == pytest.approx(before.value_eur_in_month + 46_000)
    # The engineer is booked for five of March's 23 weekdays.
    assert confirmed.avg_fte == pytest.approx(before.avg_fte + 5 / 23)
    assert confirmed.eur_per_fte == pytest.approx(
        (before.value_eur_in_month + 46_000) / (before.avg_fte + 5 / 23)
    )


@pytest.mark.parametrize("user_id", [CLAIRE, SOFIA, MARC])
def test_contract_requires_the_customer_owner(client, user_id):
    headers = {"X-User-Id": str(user_id)}
    assert client.post(CONTRACTS, headers=headers, json=PILOT).status_code == 403
    assert client.get(CONTRACTS).json() == []


@pytest.mark.parametrize(
    "invalid",
    [
        {"name": "  "},
        {"value_eur": 0},
        {"value_eur": -1},
        {"value_eur": "0.001"},
        {"value_eur": "10000000000"},
        {"end_date": "2027-02-28"},
        {"start_date": "2024-12-31"},
        {"end_date": "2029-01-01"},
        {"customer_id": 1},
    ],
)
def test_invalid_contract_is_not_saved(client, invalid):
    assert client.post(CONTRACTS, json=PILOT | invalid).status_code == 422
    assert client.get(CONTRACTS).json() == []


def test_repeated_save_rejects_an_exact_copy_but_allows_a_different_period(client):
    assert client.post(CONTRACTS, json=PILOT).status_code == 201
    assert client.post(CONTRACTS, json=PILOT).status_code == 409
    renewal = PILOT | {"start_date": PILOT["end_date"], "value_eur": "90000.50"}
    assert client.post(CONTRACTS, json=renewal).status_code == 201
    assert [row["value_eur"] for row in client.get(CONTRACTS).json()] == [90000.50, 90000]


def test_new_customer_belongs_to_the_caller_and_needs_no_contract_for_pre_sales(conn, client):
    countries = client.get("/api/countries").json()
    assert {"country_code": "GB", "name": "United Kingdom"} in countries
    assert [c["name"] for c in countries] == sorted(c["name"] for c in countries)
    response = client.post(CUSTOMERS, json=NEW_CUSTOMER)
    assert response.status_code == 201
    customer = response.json()
    assert (customer["name"], customer["industry"]) == ("Avelin Glass", "Manufacturing")
    assert (customer["country_code"], customer["region_code"]) == ("GB", "UKI")
    assert customer in client.get(CUSTOMERS).json()
    other = {"X-User-Id": str(CLAIRE)}
    assert customer not in client.get(CUSTOMERS, headers=other).json()
    workshop = NewRequestIn(
        customer_id=customer["customer_id"],
        engagement_type="pre_sales",
        contract_id=None,
        title="Discovery workshop",
        raw_text="One hour on retrieval-augmented generation.",
        lines=[
            LineIn(
                label="Workshop",
                headcount=1,
                fte=0.125,
                start_date=MARCH,
                end_date=MARCH,
                region_code="FR",
                skills=[LineSkillIn(skill_id=1)],
            )
        ],
    )
    request = request_actions.create(conn, HELEN, workshop)
    saved = requests_data.detail(conn, request.request_id)
    assert saved.contract is None
    assert saved.staffing.demand_fte_days == 0.125
    assert saved.account_lead.user_id == HELEN


@pytest.mark.parametrize("user_id", [SOFIA, MARC])
def test_customer_creation_requires_an_account_lead(client, user_id):
    response = client.post(CUSTOMERS, headers={"X-User-Id": str(user_id)}, json=NEW_CUSTOMER)
    assert response.status_code == 403


@pytest.mark.parametrize(
    "invalid",
    [{"name": " "}, {"industry": " "}, {"country_code": "XX"}, {"account_lead_id": CLAIRE}],
)
def test_invalid_customer_is_not_saved(client, invalid):
    assert client.post(CUSTOMERS, json=NEW_CUSTOMER | invalid).status_code == 422
    assert [c["customer_id"] for c in client.get(CUSTOMERS).json()] == [HALDEN]


def test_duplicate_customer_does_not_disclose_the_owner_or_change_it(client):
    assert client.post(CUSTOMERS, json=NEW_CUSTOMER).status_code == 201
    for user in (HELEN, CLAIRE):
        duplicate = client.post(
            CUSTOMERS,
            headers={"X-User-Id": str(user)},
            json=NEW_CUSTOMER | {"name": "Avelin Glass"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "This customer name is already in use."
    assert [c["name"] for c in client.get(CUSTOMERS).json()] == ["Avelin Glass", "Halden Assurance"]
