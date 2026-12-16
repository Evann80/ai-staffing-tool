"""Opt-in Orvane evaluation against the seeded catalog.

Run `uv run --locked pytest -v -s evals/orvane.py` from backend with a configured key.
Five billable calls write only audit metadata. To compare models on changes alone,
set MISTRAL_PLAN_MODEL to a dated model ID and select `-k change` (three calls).

Run 30 additional date cases or six allocation cases separately (one call per case):
    ORVANE_DATES=1 uv run --locked pytest -v -s evals/orvane.py -k test_date
    ORVANE_ALLOCATIONS=1 uv run --locked pytest -v evals/orvane.py -k test_allocation
"""

import os
from datetime import date

import pytest
from fastapi import HTTPException

from app import ai, db
from app.api.schemas import AnalyzeIn, LineSkill, RequestDetail, RequestLine

TODAY = date(2027, 1, 15)
CONTRACT = date(2027, 3, 1), date(2027, 4, 30)
extra_dates = pytest.mark.skipif(
    os.getenv("ORVANE_DATES") != "1", reason="Set ORVANE_DATES=1 for billable date cases."
)
allocations = pytest.mark.skipif(
    os.getenv("ORVANE_ALLOCATIONS") != "1", reason="Six paid calls require ORVANE_ALLOCATIONS=1."
)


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


@allocations
@pytest.mark.parametrize(
    ("message", "fte"),
    [
        ("Il nous faut une personne à 1/5e temps en France pour le cadrage.", 0.2),
        ("En France, prévoir un consultant à un cinquième temps pour le cadrage.", 0.2),
        ("We need a consultant in France at one fifth time for scoping.", 0.2),
        ("Una persona en Francia a tres quintos de jornada para el diseño de agentes.", 0.6),
        ("One person in France for scoping, part time starting on 1/5.", None),
    ],
    ids=["digits", "words-fr", "words-en", "words-es", "date-only"],
)
def test_allocation_intake(message: str, fte: float | None) -> None:
    """Compare equivalent shares and keep a date from filling the allocation."""
    body = AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=message)
    with db.connect() as conn:
        analysis = ai.analyze(conn, body, TODAY, CONTRACT)
    (line,) = analysis.lines
    assert (line.headcount, line.fte) == (1, fte)
    assert ("Allocation" in line.missing_fields) == (fte is None)


@allocations
def test_allocation_change(plan: RequestDetail) -> None:
    """Use a new share on delivery without moving dates or changing scoping."""
    message = "Reduce each delivery engineer to five eighths of full time. Keep scoping as is."
    with db.connect() as conn:
        changes, _ = ai.plan_change(conn, plan, message, TODAY, CONTRACT)
    assert [(c.line_id, c.field, c.after) for c in changes] == [(10, "fte", "0.625")]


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
    plan.title = "Time series analysis and scoping project in France"
    delivery, scope = plan.lines
    delivery.label = "Time series analysis delivery"
    delivery.skills = [LineSkill(skill_id=6, name="Forecasting", required=True, min_level=2)]
    scope.label = "Scoping phase"
    scope.skills = [LineSkill(skill_id=21, name="Use-case discovery", required=True, min_level=2)]
    return plan


@extra_dates
@pytest.mark.parametrize(
    ("period", "start", "end"),
    [
        ("à partir du 1er mars 2027 pour deux mois", "2027-03-01", "2027-04-30"),
        ("à partir du 1er mars 2027 pour deux semaines", "2027-03-01", "2027-03-12"),
        ("du 8 au 26 mars 2027", "2027-03-08", "2027-03-26"),
    ],
)
def test_date_intake(period: str, start: str, end: str) -> None:
    """Distinguish calendar months from weeks and preserve a separate scoping phase."""
    message = (
        f"En France, deux personnes à plein temps pour la prévision de charge {period}. "
        "Une personne à mi-temps pour le cadrage du 15 au 19 février 2027."
    )
    body = AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=message)
    with db.connect() as conn:
        analysis = ai.analyze(conn, body, TODAY, CONTRACT)
    assert sorted((line.headcount, line.start_date, line.end_date) for line in analysis.lines) == [
        (1, date(2027, 2, 15), date(2027, 2, 19)),
        (2, date.fromisoformat(start), date.fromisoformat(end)),
    ]


@extra_dates
@pytest.mark.parametrize(
    ("message", "start", "end"),
    [
        ("Une personne en France à mi-temps pour le cadrage la semaine prochaine.", 18, 22),
        ("One engineer in France for two weeks of Python development from next Monday.", 18, 29),
        ("One expert in Paris for a one-hour workshop sometime next week. Day TBD.", None, None),
        ("Un profil en France à 20 % sur le cadrage dès demain pour quelques mois.", 16, None),
    ],
)
def test_date_relative_intake(message: str, start: int | None, end: int | None) -> None:
    """Keep the next workweek distinct from an event with an unspecified day."""
    body = AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=message)
    with db.connect() as conn:
        [line] = ai.analyze(conn, body, TODAY, CONTRACT).lines
    assert line.start_date == (date(2027, 1, start) if start else None)
    assert line.end_date == (date(2027, 1, end) if end else None)


@extra_dates
@pytest.mark.parametrize(
    ("message", "start", "end", "fte"),
    [
        (
            "Un expert à Paris pour un atelier de deux heures mardi prochain.",
            "2027-01-19",
            "2027-01-19",
            0.25,
        ),
        (
            "One trainer in France for a 90-minute workshop on the fifth of February 2027.",
            "2027-02-05",
            "2027-02-05",
            0.188,
        ),
        (
            (
                "We need one cloud engineer in France starting in three weeks. "
                "Book 16 hours per week for a month."
            ),
            "2027-02-05",
            "2027-03-04",
            0.4,
        ),
        (
            "One data engineer in Paris at 60% starting in two weeks, for nine days in total.",
            "2027-01-29",
            "2027-02-06",
            0.6,
        ),
    ],
    ids=["workshop-hours", "workshop-minutes", "wait-length-and-weekly-rate", "wait-and-days"],
)
def test_date_and_rate(message: str, start: str, end: str, fte: float) -> None:
    """Keep the per-person workload distinct from a delay and a calendar duration."""
    body = AnalyzeIn(customer_id=1, contract_id=1, engagement_type="delivery", raw_text=message)
    with db.connect() as conn:
        (line,) = ai.analyze(conn, body, TODAY, CONTRACT).lines
    assert (line.start_date, line.end_date) == (date.fromisoformat(start), date.fromisoformat(end))
    assert (line.headcount, line.fte) == (1, fte)


@extra_dates
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            "Move delivery one week later, keeping its duration and leaving scoping unchanged.",
            [
                (10, "start_date", "2027-03-01", "2027-03-08"),
                (10, "end_date", "2027-04-30", "2027-05-07"),
            ],
        ),
        (
            "Move delivery one week earlier, keeping its duration and leaving scoping unchanged.",
            [
                (10, "start_date", "2027-03-01", "2027-02-22"),
                (10, "end_date", "2027-04-30", "2027-04-23"),
            ],
        ),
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
            "Repousse le début de la livraison au 22 mars. La date de fin reste inchangée.",
            [(10, "start_date", "2027-03-01", "2027-03-22")],
        ),
        (
            "Delivery must still end on April 30, but start one week later.",
            [(10, "start_date", "2027-03-01", "2027-03-08")],
        ),
        (
            "Pour le cadrage, termine deux jours plus tôt. Garde toutes les autres dates.",
            [(11, "end_date", "2027-02-26", "2027-02-24")],
        ),
        (
            "Delivery must finish by April 16, 2027.",
            [(10, "end_date", "2027-04-30", "2027-04-16")],
        ),
        (
            "La livraison se termine finalement le 16 avril, avec la même durée.",
            [
                (10, "start_date", "2027-03-01", "2027-02-15"),
                (10, "end_date", "2027-04-30", "2027-04-16"),
            ],
        ),
        (
            "Change scoping to 8–19 February 2027. Keep delivery as agreed.",
            [
                (11, "start_date", "2027-02-01", "2027-02-08"),
                (11, "end_date", "2027-02-26", "2027-02-19"),
            ],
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
        (
            "La réalisation va finalement durer trois semaines en tout. Le cadrage est validé.",
            [(10, "end_date", "2027-04-30", "2027-03-19")],
        ),
        (
            "Have delivery start on April 19, 2027 for a month at 75% per person.",
            [
                (10, "start_date", "2027-03-01", "2027-04-19"),
                (10, "end_date", "2027-04-30", "2027-05-18"),
                (10, "fte", "1.0", "0.75"),
            ],
        ),
        (
            "Move discovery to next Thursday for just one day. Keep delivery as agreed.",
            [
                (11, "start_date", "2027-02-01", "2027-01-21"),
                (11, "end_date", "2027-02-26", "2027-01-21"),
            ],
        ),
    ],
    ids=[
        "later",
        "earlier",
        "shift",
        "extension",
        "fixed-deadline",
        "fixed-deadline-separate-sentence",
        "offset-with-fixed-deadline",
        "earlier-finish",
        "new-deadline",
        "new-finish-same-duration",
        "new-scoping-range",
        "same-duration-and-headcount",
        "set-total-length",
        "new-start-length-and-rate",
        "named-day-and-length",
    ],
)
def test_date_changes(
    english_plan: RequestDetail, message: str, expected: list[tuple[int, str, str, str]]
) -> None:
    """Check the entire diff, including which phase moved and which boundaries changed."""
    with db.connect() as conn:
        changes, meta = ai.plan_change(conn, english_plan, message, TODAY, CONTRACT)
    print(meta, changes)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == expected


@extra_dates
@pytest.mark.parametrize(
    "message",
    [
        (
            "Décale la prévision de plusieurs semaines et passe l’équipe de prévision "
            "à quatre personnes."
        ),
        (
            "Make delivery either two weeks or three weeks long and use two thirds of "
            "each engineer’s time."
        ),
    ],
)
def test_date_undecided_change(english_plan: RequestDetail, message: str) -> None:
    """Keep ambiguous lengths out of a proposal even when a staffing change is clear."""
    with db.connect() as conn, pytest.raises(HTTPException) as error:
        ai.plan_change(conn, english_plan, message, TODAY, CONTRACT)
    assert error.value.status_code == 422


@extra_dates
def test_date_keep_preparation(english_plan: RequestDetail) -> None:
    """Read the exclusion even when stored labels differ from the language of the edit."""
    delivery, preparation = english_plan.lines
    delivery.label = "Forecast demand for returns"
    preparation.label = "Frame use cases"
    message = (
        "Sur la prévision, il faut ramener le travail à cinq jours calendaires en tout. "
        "Le cadrage reste identique."
    )
    with db.connect() as conn:
        changes, _ = ai.plan_change(conn, english_plan, message, TODAY, CONTRACT)
    assert [(c.line_id, c.field, c.before, c.after) for c in changes] == [
        (10, "end_date", "2027-04-30", "2027-03-05")
    ]


@extra_dates
def test_date_approximate_start(english_plan: RequestDetail) -> None:
    """An incomplete start must block the headcount change and ask for the day."""
    message = "Passe à trois personnes et commence début mars de l’année prochaine."
    with db.connect() as conn, pytest.raises(HTTPException) as error:
        ai.plan_change(conn, english_plan, message, TODAY, CONTRACT)
    print(error.value.detail)
    assert error.value.status_code == 422
    assert "exact day in March 2028" in error.value.detail
