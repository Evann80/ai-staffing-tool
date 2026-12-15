"""Opt-in live evaluation. Each case makes one billable Mistral call on the demo catalog."""

import os
from datetime import date

import pytest
from lingua import Language, LanguageDetectorBuilder

from app import ai, db
from app.ai.client import completion
from app.ai.options import RECOMMEND, Choice
from app.api.schemas import AnalyzeIn

# Only evaluate generated prose. The evidence must stay in the original language.
DETECTOR = LanguageDetectorBuilder.from_languages(
    Language.ENGLISH,
    Language.FRENCH,
    Language.JAPANESE,
    Language.ARABIC,
    Language.SPANISH,
    Language.PORTUGUESE,
    Language.CHINESE,
).build()

pytestmark = pytest.mark.parametrize(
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


@pytest.fixture(scope="module", autouse=True)
def require_key() -> None:
    """Make accidental offline runs explicit before opening the database."""
    if not os.getenv("MISTRAL_API_KEY"):
        pytest.fail("Set MISTRAL_API_KEY to run the live evaluation.")


def assert_english(text: str) -> None:
    """Check each generated field independently, including short titles."""
    language = DETECTOR.detect_language_of(text)
    assert language == Language.ENGLISH, f"Detected {language} in {text!r}"


def test_equivalent_intake(message: str) -> None:
    """Verify English summaries, original citations and normalized staffing facts."""
    body = AnalyzeIn(customer_id=1, contract_id=None, engagement_type="pre_sales", raw_text=message)
    with db.connect() as conn:
        draft = ai.analyze(conn, body, date(2026, 12, 12))

    [line] = draft.lines
    print(draft.title, line.label, sep=" | ")
    assert_english(draft.title)
    assert_english(line.label)
    assert line.source_quote in message
    assert all(skill.matched_from in line.source_quote for skill in line.skills)
    assert (line.headcount, line.fte, line.region_code) == (2, 0.6, "FR")
    assert (line.start_date, line.end_date) == (date(2027, 3, 1), date(2027, 3, 12))
    assert {"Forecasting", "French"} <= {skill.name for skill in line.skills if skill.required}
    assert not line.missing_fields


def test_english_recommendation(message: str) -> None:
    """Exercise the real recommendation prompt with fictional French profile excerpts."""
    bios = {
        1: "A construit des modèles de prévision de la demande en France.",
        2: "A piloté des projets de prévision des ventes hebdomadaires.",
        3: "A conçu des tableaux de bord financiers.",
    }
    names = {1: "Inès Marchetti", 2: "Karim Haddad", 3: "Chloé Martin"}
    teams = {"A": [1, 2], "B": [2, 3]}
    data = {
        "title": "Demand forecasting in France",
        "raw_text": message,
        "line": {"label": "French-speaking demand forecasters", "headcount": 2, "fte": 0.6},
        "options": [
            {
                "key": key,
                "coverage_pct": 100,
                "short_days": 0,
                "members": [{"person_id": pid, "name": names[pid]} for pid in people],
            }
            for key, people in teams.items()
        ],
        "profiles": [
            {"person_id": pid, "name": names[pid], "bio": bio} for pid, bio in bios.items()
        ],
    }
    schema = Choice.model_json_schema()
    schema["properties"]["key"]["enum"] = list(teams)
    with completion("staffing_options", None, RECOMMEND, data, Choice, schema=schema) as (
        choice,
        _,
    ):
        print(choice.rationale)
        assert_english(choice.rationale)
        assert choice.evidence
        for item in choice.evidence:
            assert item.person_id in teams[choice.key]
            assert item.quote.strip() and item.quote in bios[item.person_id]
