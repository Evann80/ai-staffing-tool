"""Opt-in Orvane evaluation against the seeded catalog.

Run `uv run --locked pytest -v -s evals/orvane.py` from backend with a configured key.
Five billable calls write only audit metadata. To compare models on changes alone,
set MISTRAL_SMALL_MODEL to a dated model ID and select `-k change` (three calls).
"""

from datetime import date

import pytest

from app import ai, db
from app.api.schemas import AnalyzeIn, RequestDetail, RequestLine

TODAY = date(2027, 1, 15)
CONTRACT = date(2027, 3, 1), date(2027, 4, 30)


@pytest.mark.parametrize(
    "message",
    [
        (
            "Two full-time people in France for time series analysis from March 1 to April 30, "
            "plus one person part time in France for scoping before delivery."
        ),
        (
            "Deux personnes à temps plein en France pour de l’analyse de séries temporelles "
            "du 1er mars au 30 avril, plus une personne à temps partiel en France pour le "
            "cadrage avant la livraison."
        ),
    ],
    ids=["en", "fr"],
)
def test_intake(message: str) -> None:
    """Compare both phases with the expected business facts in either language."""
    body = AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=message)
    with db.connect() as conn:
        analysis = ai.analyze(conn, body, TODAY, CONTRACT)
    print(analysis.ai)
    delivery, scope = analysis.lines
    assert (delivery.headcount, delivery.fte, delivery.region_code) == (2, 1, "FR")
    assert (delivery.start_date, delivery.end_date) == CONTRACT
    assert (scope.headcount, scope.region_code) == (1, "FR")
    assert scope.fte is scope.start_date is scope.end_date is None
    assert "Forecasting" in {skill.name for skill in delivery.skills}
    assert "Use-case discovery" in {skill.name for skill in scope.skills}
    assert all(skill.name != "French" for line in analysis.lines for skill in line.skills)


@pytest.mark.parametrize(
    ("message", "start", "end"),
    [
        (
            (
                "Please move the whole delivery period to start on 2027-03-15, "
                "keeping its duration and leaving scoping unchanged."
            ),
            "2027-03-15",
            "2027-05-14",
        ),
        (
            "Garde le cadrage en février. Décale uniquement la livraison de deux semaines.",
            "2027-03-15",
            "2027-05-14",
        ),
        (
            (
                "Mueve la entrega al 1 de marzo del año que viene sin cambiar su duración. "
                "No cambies la fase de definición."
            ),
            "2028-03-01",
            "2028-04-30",
        ),
    ],
    ids=["en", "fr", "es"],
)
def test_change(message: str, start: str, end: str) -> None:
    """Exercise the real plan prompt on two in-memory lines without saving a proposal."""
    delivery = RequestLine.model_construct(
        line_id=10,
        label="Delivery",
        start_date=CONTRACT[0],
        end_date=CONTRACT[1],
        fte=1.0,
        headcount=2,
        region_code="FR",
        remote_ok=False,
        skills=[],
    )
    scope = RequestLine.model_construct(
        line_id=11,
        label="Scoping",
        start_date=date(2027, 2, 1),
        end_date=date(2027, 2, 26),
        fte=0.4,
        headcount=1,
        region_code="FR",
        remote_ok=False,
        skills=[],
    )
    # No foreign key on the audit row: these lines belong to no stored request.
    request = RequestDetail.model_construct(
        request_id=None, title="Load forecasting pilot", lines=[delivery, scope]
    )
    with db.connect() as conn:
        changes, meta = ai.plan_change(conn, request, message, TODAY, CONTRACT)
    print(meta, changes)
    assert [(item.line_id, item.field, item.after) for item in changes] == [
        (10, "start_date", start),
        (10, "end_date", end),
    ]
