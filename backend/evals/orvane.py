"""Opt-in Orvane evaluation against the seeded catalog.

Run `uv run --locked pytest -v -s evals/orvane.py` from backend with a configured key.
Six billable calls write only audit metadata. To compare models on changes alone,
set MISTRAL_PLAN_MODEL to a dated model ID and select `-k change` (three calls).

Run just the two contrasting instructions with English intake labels (two calls):
    ORVANE_DATES=1 uv run --locked pytest -v -s evals/orvane.py -k 'shift or extension'
Use -k 'delivery_dates or approximate_start' for all five extra calls instead.
"""

import os
from datetime import date

import pytest
from fastapi import HTTPException

from app import ai, db
from app.api.schemas import AnalyzeIn, LineSkill, RequestDetail, RequestLine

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
    assert {skill.name for skill in delivery.skills if skill.required} == {"Forecasting"}
    assert {skill.name for skill in scope.skills if skill.required} == {"Use-case discovery"}


def test_advanced_skill_levels() -> None:
    """Keep the requested Advanced level even for a specialist role."""
    message = (
        "For our district heating demand pilot in France, we need one full-time advanced "
        "use-case discovery specialist based in France to scope meter data from March 8, "
        "2027 to March 12, 2027. We then need one full-time advanced forecasting specialist "
        "based in France for delivery from March 22, 2027 to March 26, 2027. "
        "Both phases are on site."
    )
    body = AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=message)
    with db.connect() as conn:
        analysis = ai.analyze(conn, body, TODAY, CONTRACT)
    print(analysis.ai)
    discovery, delivery = analysis.lines
    for line, name in [(discovery, "Use-case discovery"), (delivery, "Forecasting")]:
        [skill] = line.skills
        assert (skill.name, skill.min_level, skill.required) == (name, 2, True)
        assert skill.matched_from in message


@pytest.fixture
def plan() -> RequestDetail:
    """Build fresh in-memory phases with no foreign key on the audit row."""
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
    return RequestDetail.model_construct(
        request_id=None, title="Load forecasting pilot", lines=[delivery, scope]
    )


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
def test_change(plan: RequestDetail, message: str, start: str, end: str) -> None:
    """Exercise the real plan prompt on two in-memory lines without saving a proposal."""
    with db.connect() as conn:
        changes, meta = ai.plan_change(conn, plan, message, TODAY, CONTRACT)
    print(meta, changes)
    assert [(item.line_id, item.field, item.after) for item in changes] == [
        (10, "start_date", start),
        (10, "end_date", end),
    ]


@pytest.fixture
def english_plan(plan: RequestDetail) -> RequestDetail:
    """Reuse the English intake labels without paying for another analysis."""
    if os.getenv("ORVANE_DATES") != "1":
        pytest.skip("Set ORVANE_DATES=1 to run additional billable date cases.")
    plan.title = "Time series analysis and scoping project in France"
    delivery, scope = plan.lines
    delivery.label = "Time series analysis delivery"
    delivery.skills = [LineSkill(skill_id=6, name="Forecasting", required=True, min_level=2)]
    scope.label = "Scoping phase"
    scope.skills = [LineSkill(skill_id=21, name="Use-case discovery", required=True, min_level=2)]
    return plan


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            (
                "Conserve le cadrage de février tel quel et reporte la livraison de deux semaines, "
                "à durée constante."
            ),
            [
                (10, "start_date", "2027-03-01", "2027-03-15"),
                (10, "end_date", "2027-04-30", "2027-05-14"),
            ],
        ),
        (
            "Prolonge la livraison de deux semaines sans changer sa date de début ni le cadrage.",
            [(10, "end_date", "2027-04-30", "2027-05-14")],
        ),
        (
            (
                "Start delivery on March 15, 2027 but keep the April 30 deadline. "
                "Leave discovery alone."
            ),
            [(10, "start_date", "2027-03-01", "2027-03-15")],
        ),
        (
            (
                "El trabajo previo se queda como estaba. Para la entrega necesitamos ahora tres "
                "personas a partir del 1 de marzo del año que viene, con la misma duración."
            ),
            [
                (10, "start_date", "2027-03-01", "2028-03-01"),
                (10, "end_date", "2027-04-30", "2028-04-30"),
                (10, "headcount", "2", "3"),
            ],
        ),
    ],
    ids=["shift", "extension", "fixed-deadline", "same-duration-and-headcount"],
)
def test_delivery_dates(
    english_plan: RequestDetail, message: str, expected: list[tuple[int, str, str, str]]
) -> None:
    """Check the entire diff, including which phase moved and which boundaries changed."""
    with db.connect() as conn:
        changes, meta = ai.plan_change(conn, english_plan, message, TODAY, CONTRACT)
    print(meta, changes)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == expected


def test_approximate_start(english_plan: RequestDetail) -> None:
    """An incomplete start must block the headcount change and ask for the day."""
    message = "Passe à trois personnes et commence début mars de l’année prochaine."
    with db.connect() as conn, pytest.raises(HTTPException) as error:
        ai.plan_change(conn, english_plan, message, TODAY, CONTRACT)
    print(error.value.detail)
    assert error.value.status_code == 422
    assert "exact day in March 2028" in error.value.detail
