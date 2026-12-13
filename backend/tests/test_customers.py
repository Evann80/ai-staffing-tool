"""Commercial records created during intake, using the seeded PostgreSQL database."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app import customers, decisions, request_actions, requests_data, suggestions
from app.api.routes.leadership import value_per_fte
from app.api.schemas import LineIn, LineSkillIn, NewRequestIn

SOFIA, MARC, CLAIRE, HELEN = 1, 2, 3, 5
HALDEN = 39
MARCH = date(2027, 3, 1)
APRIL_END = date(2027, 4, 30)
PILOT = {
    "name": "Claims search pilot",
    "value_eur": Decimal("90000"),
    "start_date": MARCH,
    "end_date": APRIL_END,
}


def test_helen_can_use_her_first_contract_and_only_confirmed_work_counts(conn):
    assert conn.execute(
        """SELECT c.customer_id, c.name, t.contract_id FROM customers c
           LEFT JOIN contracts t USING (customer_id) WHERE account_lead_id = %s""",
        (HELEN,),
    ).fetchall() == [(HALDEN, "Halden Assurance", None)]
    before = value_per_fte(conn, MARCH)
    contract = customers.create_contract(conn, HELEN, HALDEN, **PILOT)
    dates = request_actions.request_dates(conn, HALDEN, "delivery", contract.contract_id)
    assert dates.contract == (MARCH, APRIL_END)
    body = NewRequestIn(
        customer_id=HALDEN,
        contract_id=contract.contract_id,
        engagement_type="delivery",
        title=contract.name,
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
    with pytest.raises(HTTPException) as denied:
        request_actions.create(conn, CLAIRE, body)
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as mismatch:
        request_actions.create(conn, CLAIRE, body.model_copy(update={"customer_id": 1}))
    assert mismatch.value.status_code == 422

    request = request_actions.create(conn, HELEN, body)
    detail = requests_data.detail(conn, request.request_id)
    payload = suggestions.build(
        conn, detail, detail.lines[0].line_id, include_remote=False, recommend=False
    )
    key = payload["options"][0]["key"]
    decisions.propose_team(conn, request.request_id, SOFIA, "options", payload, key)
    proposed = value_per_fte(conn, MARCH)
    assert contract.contract_id in {row.contract_id for row in proposed.unstaffed_contracts}
    assert proposed.value_eur_in_month == before.value_eur_in_month
    assert proposed.avg_fte == before.avg_fte
    decisions.confirm(conn, request.request_id, SOFIA)
    confirmed = value_per_fte(conn, MARCH)
    assert contract.contract_id not in {row.contract_id for row in confirmed.unstaffed_contracts}
    # March accounts for 23 of the contract's 45 weekdays.
    assert confirmed.value_eur_in_month == pytest.approx(before.value_eur_in_month + 46_000)
    # The engineer is booked for five of March's 23 weekdays.
    assert confirmed.avg_fte == pytest.approx(before.avg_fte + 5 / 23)
    assert confirmed.eur_per_fte == pytest.approx(
        (before.value_eur_in_month + 46_000) / (before.avg_fte + 5 / 23)
    )


@pytest.mark.parametrize("user_id", [CLAIRE, SOFIA, MARC])
def test_contract_requires_the_customer_owner(conn, user_id):
    with pytest.raises(HTTPException) as denied:
        customers.create_contract(conn, user_id, HALDEN, **PILOT)
    assert denied.value.status_code == 403


@pytest.mark.parametrize(
    "invalid",
    [
        {"name": "  "},
        {"value_eur": Decimal("0")},
        {"value_eur": Decimal("-1")},
        {"value_eur": Decimal("0.001")},
        {"value_eur": Decimal("10000000000")},
        {"end_date": date(2027, 2, 28)},
        {"start_date": date(2024, 12, 31)},
        {"end_date": date(2029, 1, 1)},
    ],
)
def test_invalid_contract_is_not_saved(conn, invalid):
    with pytest.raises(HTTPException) as error:
        customers.create_contract(conn, HELEN, HALDEN, **(PILOT | invalid))
    assert error.value.status_code == 422
    assert not conn.execute("SELECT 1 FROM contracts WHERE customer_id=%s", (HALDEN,)).fetchone()


def test_repeated_save_rejects_an_exact_copy_but_allows_a_different_period(conn):
    customers.create_contract(conn, HELEN, HALDEN, **PILOT)
    with pytest.raises(HTTPException) as duplicate:
        customers.create_contract(conn, HELEN, HALDEN, **PILOT)
    assert duplicate.value.status_code == 409
    renewal = PILOT | {"start_date": APRIL_END}
    customers.create_contract(conn, HELEN, HALDEN, **renewal)
    assert (
        conn.execute("SELECT count(*) FROM contracts WHERE customer_id=%s", (HALDEN,)).fetchone()[0]
        == 2
    )


NEW_CUSTOMER = {"name": "  Avelin Glass  ", "industry": "  Manufacturing  ", "country_code": "GB"}


def test_new_customer_belongs_to_the_caller_and_needs_no_contract_for_pre_sales(conn):
    customer = customers.create_customer(conn, HELEN, **NEW_CUSTOMER)
    assert (customer.name, customer.industry) == ("Avelin Glass", "Manufacturing")
    assert (customer.country_code, customer.region_code) == ("GB", "UKI")
    workshop = NewRequestIn(
        customer_id=customer.customer_id,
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
    with pytest.raises(HTTPException) as denied:
        request_actions.create(conn, CLAIRE, workshop)
    assert denied.value.status_code == 403


@pytest.mark.parametrize("user_id", [SOFIA, MARC])
def test_customer_creation_requires_an_account_lead(conn, user_id):
    with pytest.raises(HTTPException) as denied:
        customers.create_customer(conn, user_id, **NEW_CUSTOMER)
    assert denied.value.status_code == 403


@pytest.mark.parametrize("invalid", [{"name": " "}, {"industry": " "}, {"country_code": "XX"}])
def test_invalid_customer_is_not_saved(conn, invalid):
    with pytest.raises(HTTPException) as error:
        customers.create_customer(conn, HELEN, **(NEW_CUSTOMER | invalid))
    assert error.value.status_code == 422
    assert not conn.execute("SELECT 1 FROM customers WHERE name='Avelin Glass'").fetchone()


def test_duplicate_customer_does_not_disclose_the_owner_or_change_it(conn):
    customers.create_customer(conn, HELEN, **NEW_CUSTOMER)
    for user in (HELEN, CLAIRE):
        with pytest.raises(HTTPException) as duplicate:
            customers.create_customer(conn, user, **(NEW_CUSTOMER | {"name": "Avelin Glass"}))
        assert duplicate.value.status_code == 409
        assert duplicate.value.detail == "This customer name is already in use."
    assert conn.execute(
        "SELECT account_lead_id FROM customers WHERE name='Avelin Glass'"
    ).fetchall() == [(HELEN,)]
