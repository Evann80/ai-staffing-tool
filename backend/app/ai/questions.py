"""Word the staffing manager's question to the account lead from facts computed by code.

Code decides what is missing on each line and what blocks staffing. Mistral only turns
those facts into a short message in English, the language every manager can review.
Without a usable answer, the manager gets the deterministic sentence instead.
"""

import psycopg
from fastapi import HTTPException
from pydantic import Field

from app import matching
from app.ai.client import Output, completion
from app.api import schemas as s

MAX_CHARS = 600
QUESTION = """A staffing manager needs the account lead to clarify or reconsider a staffing
request. Draft the message. The manager reviews it before sending.

raw_text is the account lead's original request. "contract" is the contract window, when
there is one. Each entry of "lines" is one need, with facts computed by the application:
- "missing" lists the fields the account lead has not given yet.
- "coverage_pct_today" is how much of a complete need the people available in its
  region can cover on its dates, with the periods left "uncovered".
  "qualified_people_in_other_regions" counts qualified people the region requirement
  currently hides.
- "conflicts" lists periods where a proposed person is no longer available.

Write one message of at most three sentences.
- Ask for every missing item, naming each need by its "label".
- When nothing is missing, state what blocks staffing with the figures and dates given,
  then ask which constraint the customer can relax. Suggest remote work only when
  qualified_people_in_other_regions is above zero. Otherwise ask about the dates or
  the level of a skill.
- Mention the contract window only to help the account lead choose missing dates.
- When nothing is missing and nothing blocks, ask whether any staffing constraint has
  changed.

Write the message in English, whatever the language of raw_text, and match the
register of raw_text. Do not greet, sign or use Markdown. State no fact that is not in
the data, and never propose people, dates or figures yourself.
"""


class Question(Output):
    """The model only words the question. Every fact in it comes from the data."""

    text: str = Field(description="Message to the account lead, in English.")


def template(request: s.RequestDetail) -> str:
    """Build the deterministic question from the missing fields of each line.

    Args:
        request: Request under review.

    Returns:
        A question naming every line with missing fields, or a general prompt when
        all lines are complete.
    """
    needs = [
        f"{line.label} ({', '.join(line.missing_fields)})"
        for line in request.lines
        if line.missing_fields
    ]
    return "Could you clarify " + (" and ".join(needs) or "the staffing constraints") + "?"


def _blockers(conn: psycopg.Connection, line: s.RequestLine) -> dict:
    """Compute what keeps a complete line nobody is confirmed on from being covered.

    Args:
        conn: Connection used by the staffing solver.
        line: Complete line without a confirmed assignment.

    Returns:
        The line's demand, the best coverage its own constraints allow, the periods
        left open and the qualified people its region requirement hides. Empty when
        the line cannot be matched at all, for example without working days.
    """
    try:
        options = matching.options(conn, line.line_id)
        hidden = matching.candidates(conn, line.line_id).hidden_out_of_region
    except HTTPException:
        return {}
    best = max(options, key=lambda option: option.coverage_pct, default=None)
    return {
        "headcount": line.headcount,
        "fte": line.fte,
        "start_date": line.start_date.isoformat(),
        "end_date": line.end_date.isoformat(),
        "region_code": line.region_code,
        "remote_allowed": line.remote_ok,
        "coverage_pct_today": best.coverage_pct if best else 0,
        "uncovered": [
            {
                "from": gap.start_date.isoformat(),
                "to": gap.end_date.isoformat(),
                "missing_fte": gap.fte,
            }
            for gap in (best.uncovered if best else [])
        ],
        "qualified_people_in_other_regions": hidden,
    }


def facts(conn: psycopg.Connection, request: s.RequestDetail) -> dict:
    """Gather everything the question may mention, all computed by code.

    Args:
        conn: Connection used by the staffing solver.
        request: Request under review.

    Returns:
        The original message, the contract window and, for each line, its missing
        fields, its blockers when it is complete and nobody is confirmed on it, and
        its conflicts.
    """
    lines = []
    for line in request.lines:
        entry: dict = {"label": line.label, "missing": line.missing_fields}
        # A proposed team is dropped when the question is sent: only confirmed people count.
        confirmed = any(a.status == "confirmed" for a in line.assignments)
        if not line.missing_fields and not confirmed:
            entry.update(_blockers(conn, line))
        booked = {a.assignment_id for a in line.assignments}
        conflicts = [
            {
                "from": conflict.start_date.isoformat(),
                "to": conflict.end_date.isoformat(),
                "cause": conflict.conflicting_request_title
                if conflict.conflicting_request_id is None
                else "Booked on other work",
            }
            for conflict in request.conflicts
            if conflict.assignment_id in booked
        ]
        if conflicts:
            entry["conflicts"] = conflicts
        lines.append(entry)
    contract = request.contract
    return {
        "raw_text": request.raw_text,
        "contract": {
            "start_date": contract.start_date.isoformat(),
            "end_date": contract.end_date.isoformat(),
        }
        if contract and contract.start_date and contract.end_date
        else None,
        "lines": lines,
    }


def draft_question(conn: psycopg.Connection, request: s.RequestDetail) -> s.DraftText:
    """Draft the question with Mistral, falling back to the deterministic sentence.

    Args:
        conn: Connection used by the staffing solver.
        request: Request the manager is reviewing.

    Returns:
        An unsent question. `ai` is set only when Mistral wrote it.
    """
    try:
        data = facts(conn, request)
        call = completion("question_draft", request.request_id, QUESTION, data, Question)
        with call as (answer, meta):
            text = answer.text.strip()
            if not text or len(text) > MAX_CHARS:
                raise ValueError("Unusable question")
            return s.DraftText(text=text, ai=meta)
    except (HTTPException, psycopg.Error):
        # No key, a timeout or an unusable answer: the manager still gets a question.
        return s.DraftText(text=template(request), ai=None)
