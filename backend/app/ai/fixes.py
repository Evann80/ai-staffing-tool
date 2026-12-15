"""Choose between several eligible replacements for a conflict, with checked evidence.

Code finds who can cover the gap. Mistral only reads the biographies of that shortlist
and picks one person. The pick is rechecked by code before it reaches the manager.
"""

from dataclasses import dataclass

import psycopg
from fastapi import HTTPException
from pydantic import Field

from app.ai.client import Output, completion
from app.ai.concessions import verified_quotes
from app.ai.options import Quote
from app.api import schemas as s

MAX_SHORTLIST = 4
CHOOSE = """A proposed assignment on one line of this project conflicts with that person's
schedule over the dates in "gap". Code has already found the people in "shortlist": each
one meets every mandatory skill level of the line and is free on every working day of
the gap. Choose the person whose documented experience fits this project's work best.

"adjacent" is true for someone who already works on this line just before or just after
the gap. Keeping that person avoids one more handover: choose an adjacent person unless
another biography documents clearly more relevant work for this project.

Use only professional experience stated in the supplied biographies. Do not infer
skills from names or treat absence of evidence as a lack of ability. Support the choice
with one or two quotes copied from the chosen person's bio, including original case and
punctuation. A quote is exactly one sentence of the bio, from its first word to its
period: never join sentences, leave words out or use an ellipsis. Quote only sentences
that describe the work done. Code compares each quote with the biography character by
character and discards the whole answer on a mismatch.

After selecting evidence, write the rationale in English in at most two sentences. Say
only what the quoted work shows for this project. Leave out handovers, dates,
availability and allocations: code has verified them and adds what applies.
"""


class Pick(Output):
    """The model picks one shortlisted person and explains why. It supplies no dates."""

    person_id: int
    evidence: list[Quote]
    rationale: str = Field(description="At most two sentences in English.")


@dataclass(frozen=True)
class FixAdvice:
    """A verified pick, kept with the conflict it answers so it can be rechecked later.

    Attributes:
        conflict: The conflict the shortlist was computed for, as stored with a fix.
        person_id: Shortlisted person the model chose.
        rationale: Why, in one or two sentences.
        evidence: Excerpts found verbatim in that person's biography.
        ai: Model and latency of the call.
    """

    conflict: dict
    person_id: int
    rationale: str
    evidence: list[s.Evidence]
    ai: s.AiMeta


def choose_replacement(
    conn: psycopg.Connection,
    request: s.RequestDetail,
    line: s.RequestLine,
    gap: s.Conflict,
    ranked: list[s.Candidate],
    adjacent: set[int],
) -> FixAdvice | None:
    """Ask Mistral which eligible person fits the project best, when there is a choice.

    Args:
        conn: Read connection for the shortlisted biographies.
        request: Authorized request for project context.
        line: Line whose proposed schedule has the conflict.
        gap: Conflict to cover.
        ranked: Everyone who can cover the whole gap, the deterministic pick first.
        adjacent: People already on the line right before or after the gap.

    Returns:
        A pick whose person and quotes were verified, or None when there is nothing
        to choose, the model is unavailable or its answer does not check out. The
        caller then keeps the deterministic pick.
    """
    shortlist = ranked[:MAX_SHORTLIST]
    if len(shortlist) < 2:
        return None
    by_id = {candidate.person.person_id: candidate for candidate in shortlist}
    try:
        bios = dict(
            conn.execute(
                "SELECT person_id, bio FROM people WHERE person_id = ANY(%s)", (sorted(by_id),)
            )
        )
        data = {
            "title": request.title,
            "raw_text": request.raw_text,
            "line": line.model_dump(
                mode="json",
                exclude={"assignments", "uncovered", "staffing", "missing_fields", "concession"},
            ),
            "gap": {
                "start_date": gap.start_date.isoformat(),
                "end_date": gap.end_date.isoformat(),
                "replaces": gap.person.full_name,
            },
            "shortlist": [
                {
                    "person_id": person_id,
                    "job_title": candidate.person.job_title,
                    "seniority": candidate.person.seniority,
                    "adjacent": person_id in adjacent,
                    "bio": bios[person_id],
                }
                for person_id, candidate in by_id.items()
            ],
        }
        schema = Pick.model_json_schema()
        schema["properties"]["person_id"]["enum"] = list(by_id)
        call = completion("conflict_fix", request.request_id, CHOOSE, data, Pick, schema=schema)
        with call as (pick, ai):
            if pick.person_id not in by_id:
                raise ValueError("Unknown person")
            evidence = verified_quotes(pick.evidence, {pick.person_id}, bios)
            rationale = pick.rationale.strip()
            if not evidence or not rationale:
                raise ValueError("Unsupported choice")
            return FixAdvice(
                conflict=gap.model_dump(mode="json"),
                person_id=pick.person_id,
                rationale=rationale,
                evidence=evidence,
                ai=ai,
            )
    except (HTTPException, psycopg.Error):
        return None
