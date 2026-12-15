"""Recommend an existing option using verifiable excerpts from the shortlisted profiles."""

import psycopg
from fastapi import HTTPException
from pydantic import Field

from app.ai.client import Output, completion
from app.api import schemas as s

RECOMMEND = """Choose one existing option key for the specified line of this project,
and review every other feasible option so the staffing manager can compare them.
Consider coverage, continuity and handovers. Prefer relevant project experience when
coverage is comparable. Use only professional experience in the supplied biographies.
Do not infer skills from names or treat absence of evidence as a lack of ability.
Support each experience claim with a quote copied from that person's bio, including
original case and punctuation. A quote is exactly one sentence of the bio, from its
first word to its period: never join sentences, leave words out or use an ellipsis.
Cite only people assigned to the option being reviewed. If no relevant experience is
documented for an option, return empty evidence and state the gap.
For the chosen option (key, evidence, rationale), write the rationale in English in at
most two sentences. Explain the coverage or continuity trade-off and the specific work
each cited person did. When the chosen option leaves open work (short_days > 0), state
that coverage gap first and do not present a low-coverage team as a strong recommendation.
For every remaining option, add one entry in `alternatives` with its key, exact verified
bio quotes from its members, and a concise 1-2 sentence English rationale explaining why
that team is relevant and its main trade-off compared with the top option.
Attribute each example separately. Focus on project tasks. Omit locations and language
skills, which are handled by the staffing filters.
Never change assignments, coverage or short_days. Do not invent other options.
"""


class Quote(Output):
    """One excerpt attributed to a specific person by the model."""

    person_id: int
    quote: str


class OptionReview(Output):
    """Verified rationale and profile quotes for one alternative option."""

    key: str
    evidence: list[Quote]
    rationale: str = Field(
        description="Explain in English why this alternative is relevant and its main trade-off."
    )


class Choice(Output):
    """Pick the top option and review every alternative without altering solver figures."""

    key: str
    evidence: list[Quote]
    rationale: str = Field(description="Explain the choice in English using the cited work.")
    alternatives: list[OptionReview] = Field(
        default_factory=list,
        description="One concise review per remaining option so the manager can compare all teams.",
    )


def _explain(
    option: s.StaffingOption, review: Choice | OptionReview, bios: dict[int, str]
) -> s.StaffingOption:
    """Attach an explanation only if every excerpt checks out.

    Args:
        option: The feasible option selected by key.
        review: Model output to verify for this option.
        bios: Original profile text by person id.

    Returns:
        A copy that retains the original assignments and computed coverage.

    Raises:
        KeyError: If a cited team member has no profile in the supplied biographies.
        ValueError: If the explanation or its sources are invalid.
    """
    members = {assignment.person_id for assignment in option.assignments}
    evidence = []
    for item in review.evidence:
        if item.person_id not in members or not item.quote.strip():
            raise ValueError("Invalid source")
        if item.quote not in bios[item.person_id]:
            raise ValueError("Unverified quote")
        evidence.append(s.Evidence(person_id=item.person_id, quote=item.quote))
    rationale = review.rationale.strip()
    if not rationale:
        raise ValueError("Missing explanation")
    if not evidence:
        rationale = "No matching profile evidence was cited. " + option.rationale
    return option.model_copy(update={"rationale": rationale, "evidence": evidence})


def _explain_alternative(
    option: s.StaffingOption, review: OptionReview | None, bios: dict[int, str]
) -> s.StaffingOption:
    """Attach a verified review to a non-top option, falling back cleanly if invalid.

    Args:
        option: Feasible alternative option computed by the solver.
        review: Optional AI review produced for this alternative.
        bios: Original profile text by person id.

    Returns:
        The reviewed alternative when valid, otherwise the original solver option.
    """
    if review is None:
        return option
    try:
        return _explain(option, review, bios)
    except (KeyError, ValueError):
        return option


def recommend(
    conn: psycopg.Connection, detail: s.RequestDetail, line_id: int, options: list[s.StaffingOption]
) -> tuple[list[s.StaffingOption], s.AiMeta | None]:
    """Put the recommended option first and attach verified reviews to every option.

    Args:
        conn: Read connection for the shortlisted people's biographies.
        detail: Authorized request for project context.
        line_id: Line the options cover.
        options: Options already checked by the staffing solver.

    Returns:
        The ordered options and model attribution, or the original list and None on failure.
    """
    line = next((line for line in detail.lines if line.line_id == line_id), None)
    by_key = {option.key: option for option in options}
    people = {a.person_id for option in options for a in option.assignments}
    if not line or not people or len(by_key) != len(options):
        return options, None
    try:
        bios = dict(
            conn.execute(
                "SELECT person_id, bio FROM people WHERE person_id = ANY(%s)", (sorted(people),)
            )
        )
        data = {
            "title": detail.title,
            "raw_text": detail.raw_text,
            "line": line.model_dump(
                mode="json",
                exclude={"assignments", "uncovered", "staffing", "missing_fields", "concession"},
            ),
            "options": [
                option.model_dump(mode="json", exclude={"evidence", "rationale"})
                for option in options
            ],
            "profiles": [{"person_id": pid, "bio": bio} for pid, bio in bios.items()],
        }
        schema = Choice.model_json_schema()
        schema["properties"]["key"]["enum"] = list(by_key)
        alt_def = schema.get("$defs", {}).get("OptionReview", {})
        if "properties" in alt_def and "key" in alt_def["properties"]:
            alt_def["properties"]["key"]["enum"] = list(by_key)
        with completion(
            "staffing_options", detail.request_id, RECOMMEND, data, Choice, schema=schema
        ) as (choice, ai):
            best = _explain(by_key.pop(choice.key), choice, bios)
            alt_by_key = {
                review.key: review for review in choice.alternatives if review.key in by_key
            }
            others = [
                _explain_alternative(option, alt_by_key.get(key), bios)
                for key, option in by_key.items()
            ]
            return [best, *others], ai
    except (HTTPException, psycopg.Error):
        return options, None
