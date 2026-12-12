"""Opt-in live evaluation. Each case makes one billable Mistral call on the demo catalog."""

import os
from datetime import date

import pytest

from app import ai, db
from app.api.schemas import AnalyzeIn


# Keep these out of the default, offline test suite. Compare business facts, never prose.
@pytest.mark.parametrize(
    "message",
    [
        (
            "We need two French-speaking people in France for demand forecasting, "
            "three days a week each for two weeks starting March 1."
        ),
        (
            "Il nous faut deux personnes francophones en France pour la prévision de la demande, "
            "chacune trois jours par semaine pendant deux semaines à partir du 1er mars."
        ),
        (
            "フランスで需要予測のため、フランス語を話せる人が2名必要です。"
            "3月1日から2週間、各自週3日勤務です。"
        ),
        (
            "نحتاج في فرنسا إلى شخصين يتحدثان الفرنسية للتنبؤ بالطلب، "
            "ثلاثة أيام أسبوعيًا لكل منهما لمدة أسبوعين بدءًا من ١ مارس."
        ),
        (
            "Necesitamos a dos personas que hablen francés en Francia para la previsión de la "
            "demanda. Cada una trabajará tres días a la semana durante dos semanas a partir "
            "del 1 de marzo."
        ),
        (
            "Precisamos de duas pessoas na França que falem francês para fazer a previsão "
            "da demanda. Cada uma trabalhará três dias por semana durante duas semanas "
            "a partir de 1º de março."
        ),
        (
            "我们需要两名会说法语的人员在法国负责需求预测。"
            "从3月1日开始，连续两周，每人每周工作三天。"
        ),
    ],
    ids=["en", "fr", "ja", "ar", "es", "pt", "zh"],
)
def test_equivalent_intake(message: str) -> None:
    """Verify extraction, normalization and cross-language catalog matching together."""
    if not os.getenv("MISTRAL_API_KEY"):
        pytest.fail("Set MISTRAL_API_KEY to run the live evaluation.")
    body = AnalyzeIn(customer_id=1, contract_id=None, engagement_type="pre_sales", raw_text=message)
    with db.connect() as conn:
        draft = ai.analyze(conn, body, date(2026, 12, 12))

    [line] = draft.lines
    assert (line.headcount, line.fte, line.region_code) == (2, 0.6, "FR")
    assert (line.start_date, line.end_date) == (date(2027, 3, 1), date(2027, 3, 12))
    assert {"Forecasting", "French"} <= {skill.name for skill in line.skills if skill.required}
    assert not line.missing_fields
