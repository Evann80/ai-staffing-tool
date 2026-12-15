"""Recommend an existing option using verifiable excerpts from the shortlisted profiles."""

import psycopg
from fastapi import HTTPException
from pydantic import Field

from app.ai.client import Output, completion
from app.api import schemas as s

RECOMMEND = """Choose one existing option key for the specified line of this project.
Consider coverage, continuity and handovers. Prefer relevant project experience when
coverage is comparable. Use only professional experience in the supplied biographies.
Do not infer skills from names or treat absence of evidence as a lack of ability.
Support each experience claim with an exact contiguous quote copied from that person's
bio, including original case and punctuation. Cite only people assigned to your chosen
option. If no relevant experience is documented, return empty evidence and state the gap.
After selecting evidence, write the rationale in English in at most two sentences.
Explain the coverage or continuity trade-off and the specific work each cited person
did. When the chosen option leaves open work (short_days > 0), state that coverage gap
first and do not present a low-coverage team as a strong recommendation. Attribute each
example separately. Focus on project tasks. Omit locations and language skills, which
are handled by the staffing filters.
Never change assignments, coverage or short_days. Do not invent other options.
"""


class Quote(Output):
    """One excerpt attributed to a specific person by the model."""

    person_id: int
    quote: str


class Choice(Output):
    """The model may explain a choice, but cannot supply assignments or scores."""

    key: str
    evidence: list[Quote]
    rationale: str = Field(description="Explain the choice in English using the cited work.")


def _explain(option: s.StaffingOption, choice: Choice, bios: dict[int, str]) -> s.StaffingOption:
    """Attach an explanation only if every excerpt checks out.

    Args:
        option: The feasible option selected by key.
        choice: Model output to verify.
        bios: Original profile text by person id.

    Returns:
        A copy that retains the original assignments and computed coverage.

    Raises:
        KeyError: If a cited team member has no profile in the supplied biographies.
        ValueError: If the explanation or its sources are invalid.
    """
    members = {assignment.person_id for assignment in option.assignments}
    evidence = []
    for item in choice.evidence:
        if item.person_id not in members or not item.quote.strip():
            raise ValueError("Invalid source")
        if item.quote not in bios[item.person_id]:
            raise ValueError("Unverified quote")
        evidence.append(s.Evidence(person_id=item.person_id, quote=item.quote))
    rationale = choice.rationale.strip()
    if not rationale:
        raise ValueError("Missing explanation")
    if not evidence:
        rationale = "No matching profile evidence was cited. " + option.rationale
    return option.model_copy(update={"rationale": rationale, "evidence": evidence})


def recommend(
    conn: psycopg.Connection, detail: s.RequestDetail, line_id: int, options: list[s.StaffingOption]
) -> tuple[list[s.StaffingOption], s.AiMeta | None]:
    """Put the recommended option first, preserving every feasible alternative.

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
        with completion(
            "staffing_options", detail.request_id, RECOMMEND, data, Choice, schema=schema
        ) as (choice, ai):
            best = _explain(by_key.pop(choice.key), choice, bios)
            return [best, *by_key.values()], ai
    except (HTTPException, psycopg.Error):
        return options, None
