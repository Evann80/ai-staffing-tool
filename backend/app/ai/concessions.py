"""Weigh computed concessions against the profiles and word the risk for the account lead."""

import psycopg
from pydantic import Field

from app.ai.client import Output, completion
from app.api import schemas as s

ABSTAIN = "none"
ADVISE = """A staffing manager cannot staff one line of this project. Nobody available meets
every required skill level alone. Code has already computed the only concessions that
would unlock coverage. Levels go from working to advanced to expert.

A "lower_level" concession lowers a single required skill by one level and keeps it
mandatory. Everyone listed under it is recorded exactly at the lowered level for that
skill and meets every other requirement of the line.

A "split_role" concession keeps every required level and shares the full-time seat
between two half-time roles. Each role lists the required skills its holder would own,
and that person meets those levels. Neither of them meets the levels of the other role,
so nobody holds the whole scope and the two work side by side every day.

Your reading of the biographies helps the manager choose which concession to put to the
account lead, who decides on behalf of the customer, and drafts the note that goes with
it. The manager checks your draft before sending anything.

Start with reading. For each concession, say in one sentence what work its people
document and whether that work is in the skill at stake, in another skill this project
uses, or unrelated to the project. The skill at stake is the lowered skill or, for a
split, the skills each person would own. Related means the same kind of task or the
same kind of system as the project, whatever the industry. Sharing only a broad theme
such as data or AI is not enough.

Then choose the concession whose people have documented work closest to what this
project asks for. When the evidence is comparable, weigh what each kind gives up for
this project. A lowered level keeps one owner for the whole scope and accepts less depth
in one skill. A split keeps every level and needs the two halves to be integrated. Take
the coverage figures as given and prefer wider coverage when nothing else separates two
concessions. Return the key "none" with empty evidence and an empty question when every
concession is unrelated, and use risk to say what is missing. The computed concessions
stay available to the manager either way, so an abstention is more useful than a forced
choice.

Support a choice with one to three exact contiguous quotes copied from the biographies
of people listed under that concession. For a split, quote each of the two people. Quote
only the words that describe the work done. Leave out the job title, location, years of
experience and skill summary, which are not evidence. Code compares each quote with the
biography character by character and discards the whole answer on a mismatch, so keep
the original case and punctuation.

Write risk in at most two sentences for an account lead who has not seen the profiles.
First say what the quoted work shows for this project. Then name what stays unverified.
For a lowered level, if the quoted work is in the lowered skill, the open point is
depth: name a task of this project that the quote does not show. If the quoted work is
in another skill, say that no work in the lowered skill is documented. For a split, the
open point is integration: name the part of this project where the two roles depend on
each other. Do not name anyone.

Write question as one question the account lead can put to the customer about a
safeguard on the customer's side. For a lowered level, that is a review, a sign-off or
closer supervision of the lowered skill. For a split, that is who on the customer's side
brings the two halves together. Leave dates, allocations and coverage out of both texts.
"""


class Quote(Output):
    """One excerpt attributed to a specific person by the model."""

    person_id: int
    quote: str


class Advice(Output):
    """The model picks a computed concession and words it. It supplies no figures.

    `reading` comes first so the model compares the biographies with the skills at stake
    before it commits to a key. Only the other fields reach the manager.
    """

    reading: str = Field(
        description="One sentence per concession, written first. Code does not show it."
    )
    key: str = Field(description='Key of the recommended concession, or "none" to abstain.')
    evidence: list[Quote]
    risk: str = Field(description="At most two sentences in English for the account lead.")
    question: str = Field(description="One question in English for the customer, or empty.")


def verified_quotes(
    evidence: list[Quote] | list[s.Evidence], team: set[int], bios: dict[int, str]
) -> list[s.Evidence]:
    """Accept only excerpts copied verbatim from the biography of a projected team member.

    The same check applies to the model's answer and to what a manager sends afterwards.

    Args:
        evidence: Quotes attributed to people, from the model or from the manager's review.
        team: People the concession would bring onto the line.
        bios: Original profile text by person id.

    Returns:
        The quotes as API evidence, in the order given.

    Raises:
        ValueError: If a quote is blank, cites someone else or is not in the biography.
    """
    checked = []
    for item in evidence:
        if item.person_id not in team or not item.quote.strip():
            raise ValueError("Invalid source")
        if item.quote not in bios[item.person_id]:
            raise ValueError("Unverified quote")
        checked.append(s.Evidence(person_id=item.person_id, quote=item.quote))
    return checked


def _describe(variant: s.ConcessionVariant) -> dict:
    """Describe one computed concession for the model, with levels as words.

    Args:
        variant: Lowered level or split, with its projected team.

    Returns:
        The key, the kind, what changes, the coverage figures and the person ids.
    """
    people = [assignment.person_id for assignment in variant.assignments]
    coverage = {
        "covered_fte_days": variant.covered_fte_days,
        "demand_fte_days": variant.demand_fte_days,
    }
    if variant.kind == "split":
        roles = [
            {
                "person_id": person_id,
                "owns": [
                    f"{skill.name} ({s.SKILL_LEVELS[skill.min_level].lower()})"
                    for skill in part.skills
                ],
            }
            for part, person_id in zip(variant.parts, people, strict=True)
        ]
        return {"key": variant.key, "kind": "split_role", "roles": roles, **coverage}
    return {
        "key": variant.key,
        "kind": "lower_level",
        "skill": variant.skill_name,
        "required_level": s.SKILL_LEVELS[variant.from_level].lower(),
        "lowered_level": s.SKILL_LEVELS[variant.to_level].lower(),
        **coverage,
        "people": sorted(set(people)),
    }


def advise(
    conn: psycopg.Connection,
    detail: s.RequestDetail,
    line: s.RequestLine,
    variants: list[s.ConcessionVariant],
) -> s.ConcessionAdvice:
    """Ask Mistral which computed concession the profiles support, if any.

    Args:
        conn: Read connection for the biographies of the projected teams.
        detail: Authorized request for project context.
        line: Line nobody can staff as requested.
        variants: Concessions already computed by code, each with its projected team.

    Returns:
        The recommended key with checked quotes, a risk and a question for the customer,
        or an abstention with the reason in `risk`.

    Raises:
        HTTPException: If the model is not configured, fails, or returns an unknown key,
            an unverifiable quote, a recommendation without evidence or no risk.
    """
    by_key = {variant.key: variant for variant in variants}
    teams = {key: {a.person_id for a in v.assignments} for key, v in by_key.items()}
    people = sorted(set().union(*teams.values()))
    rows = list(
        conn.execute(
            "SELECT person_id, job_title, seniority, bio FROM people WHERE person_id = ANY(%s)",
            (people,),
        )
    )
    bios = {person_id: bio for person_id, _, _, bio in rows}
    data = {
        "title": detail.title,
        "raw_text": detail.raw_text,
        "line": line.model_dump(
            mode="json",
            exclude={"assignments", "uncovered", "staffing", "missing_fields", "concession"},
        ),
        "concessions": [_describe(variant) for variant in variants],
        "profiles": [
            {"person_id": person_id, "job_title": title, "seniority": seniority, "bio": bio}
            for person_id, title, seniority, bio in rows
        ],
    }
    schema = Advice.model_json_schema()
    schema["properties"]["key"]["enum"] = [*by_key, ABSTAIN]
    with completion(
        "concession_advice", detail.request_id, ADVISE, data, Advice, schema=schema
    ) as (advice, ai):
        risk = advice.risk.strip()
        if not risk:
            raise ValueError("Missing risk")
        if advice.key == ABSTAIN:
            return s.ConcessionAdvice(key=None, evidence=[], risk=risk, question=None, ai=ai)
        evidence = verified_quotes(advice.evidence, teams[advice.key], bios)
        if not evidence:
            raise ValueError("Recommendation without evidence")
        return s.ConcessionAdvice(
            key=advice.key,
            evidence=evidence,
            risk=risk,
            question=advice.question.strip() or None,
            ai=ai,
        )
