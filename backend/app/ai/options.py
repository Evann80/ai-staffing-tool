"""Recommend an existing option using verifiable excerpts from the shortlisted profiles.

Mistral writes about experience only. The solver computes coverage and handovers, and the
screen shows them beside Mistral's text.
"""

import re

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
Cite only members of the option being reviewed. If no relevant experience is documented
for an option, return empty evidence and say so.
For the chosen option (key, evidence, rationale), write the rationale in English in at
most two sentences: the specific work each cited person did and how it helps this project.
For every remaining option, add one entry in `alternatives` with its key, exact verified
bio quotes from its members, and one or two English sentences on the experience this team
brings and how that experience compares with the chosen team.
Write about experience only. The screen already shows the computed schedule next to your
text: never mention dates, coverage, gaps in the schedule, availability, continuity,
handovers or workload, even to say that nothing is missing.
Name only members of the option being reviewed or of the chosen option it is compared
with. Call an option "Team" and its key.
Attribute each example separately. Focus on project tasks. Report a task exactly as the
bio states it: a bio lists strengths next to a task, but does not say that the task used
them, so never merge the two. Omit locations and language skills, which are handled by
the staffing filters. Do not invent other options.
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
        description="Compare this team's experience with the chosen team's, in English."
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


def _names_outsider(text: str, allowed: set[int], names: dict[int, str]) -> bool:
    """Tell whether a text names a shortlisted person who has no place in it.

    Args:
        text: Explanation written by the model.
        allowed: People the explanation may name.
        names: Full name of every shortlisted person by id.

    Returns:
        True if the first name of anyone else appears. A first name shared with an
        allowed person is ignored, because it may be that person.
    """
    first_names = {pid: name.split()[0] for pid, name in names.items()}
    expected = {first_names[pid] for pid in allowed}
    outsiders = set(first_names.values()) - expected
    return any(re.search(rf"\b{re.escape(name)}\b", text) for name in outsiders)


def _explain(
    option: s.StaffingOption,
    review: Choice | OptionReview,
    bios: dict[int, str],
    names: dict[int, str],
    chosen: set[int],
) -> s.StaffingOption:
    """Attach an explanation only if every excerpt and every name checks out.

    Args:
        option: The feasible option selected by key.
        review: Model output to verify for this option.
        bios: Original profile text by person id.
        names: Full name of every shortlisted person by id.
        chosen: Members of the chosen option, which an alternative is compared with.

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
    if _names_outsider(rationale, members | chosen, names):
        raise ValueError("Explanation names someone from another team")
    if not evidence:
        rationale = "No matching profile evidence was cited. " + option.rationale
    return option.model_copy(update={"rationale": rationale, "evidence": evidence})


def _explain_alternative(
    option: s.StaffingOption,
    review: OptionReview | None,
    bios: dict[int, str],
    names: dict[int, str],
    chosen: set[int],
) -> s.StaffingOption:
    """Attach a verified review to a non-top option, falling back cleanly if invalid.

    Args:
        option: Feasible alternative option computed by the solver.
        review: Optional AI review produced for this alternative.
        bios: Original profile text by person id.
        names: Full name of every shortlisted person by id.
        chosen: Members of the chosen option.

    Returns:
        The reviewed alternative when valid, otherwise the original solver option.
    """
    if review is None:
        return option
    try:
        return _explain(option, review, bios, names, chosen)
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
    names = {a.person_id: a.full_name for option in options for a in option.assignments}
    if not line or not names or len(by_key) != len(options):
        return options, None
    try:
        bios = dict(
            conn.execute(
                "SELECT person_id, bio FROM people WHERE person_id = ANY(%s)", (sorted(names),)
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
                {
                    # Each person's dates stay out: the model misread them.
                    **option.model_dump(
                        include={"key", "title", "coverage_pct", "short_days", "handover"}
                    ),
                    "members": [
                        {"person_id": pid, "name": names[pid]}
                        for pid in sorted({a.person_id for a in option.assignments})
                    ],
                }
                for option in options
            ],
            "profiles": [
                {"person_id": pid, "name": names[pid], "bio": bio} for pid, bio in bios.items()
            ],
        }
        schema = Choice.model_json_schema()
        schema["properties"]["key"]["enum"] = list(by_key)
        alt_def = schema.get("$defs", {}).get("OptionReview", {})
        if "properties" in alt_def and "key" in alt_def["properties"]:
            alt_def["properties"]["key"]["enum"] = list(by_key)
        with completion(
            "staffing_options", detail.request_id, RECOMMEND, data, Choice, schema=schema
        ) as (choice, ai):
            best = by_key.pop(choice.key)
            chosen = {a.person_id for a in best.assignments}
            best = _explain(best, choice, bios, names, chosen)
            alt_by_key = {
                review.key: review for review in choice.alternatives if review.key in by_key
            }
            others = [
                _explain_alternative(option, alt_by_key.get(key), bios, names, chosen)
                for key, option in by_key.items()
            ]
            return [best, *others], ai
    except (HTTPException, psycopg.Error):
        return options, None
