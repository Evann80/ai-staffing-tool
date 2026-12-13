"""Check which lines get a background job before any matching or model call."""

from datetime import date

from fastapi import BackgroundTasks
from psycopg import Connection

from app import request_actions, requests_data, suggestions
from app.api import schemas as s


def test_partial_answer_schedules_only_the_newly_complete_line_for_both_managers(
    conn: Connection,
) -> None:
    customer, contract, lead = conn.execute(
        """SELECT customer_id, contract_id, account_lead_id
           FROM customers c JOIN contracts USING (customer_id) WHERE c.name = 'Orvane Energy'"""
    ).fetchone()
    skill = conn.execute("SELECT skill_id FROM skills WHERE name = 'Forecasting'").fetchone()[0]
    conn.execute(
        """INSERT INTO users(full_name, email, role)
           VALUES ('Alex', 'alex@example.org', 'staffing_manager')"""
    )
    body = s.NewRequestIn(
        customer_id=customer,
        contract_id=contract,
        engagement_type="delivery",
        title="Load forecast",
        raw_text="Two people for delivery and one for scoping.",
        lines=[
            s.LineIn(
                label="Delivery",
                headcount=2,
                fte=1,
                region_code="FR",
                start_date=date(2027, 3, 1),
                end_date=date(2027, 4, 30),
                skills=[],
            ),
            s.LineIn(label="Scoping", headcount=1, region_code="FR", skills=[]),
        ],
    )
    result = request_actions.create(conn, lead, body)
    rid = result.request_id
    tasks = BackgroundTasks()
    suggestions.schedule(conn, tasks, result)
    assert not tasks.tasks
    delivery, scoping = requests_data.detail(conn, rid).lines
    assert delivery.missing_fields == ["Skills"]

    edit = s.LineAnswerIn(line_id=delivery.line_id, skills=[s.LineSkillIn(skill_id=skill)])
    updated = request_actions.answer(conn, rid, lead, s.AnswerIn(lines=[edit]))
    assert updated.status == "needs_info"
    suggestions.schedule(conn, tasks, updated)
    assert len(tasks.tasks) == 1
    rows = conn.execute(
        """SELECT user_id, (payload->>'line_id')::int FROM proposals
           WHERE request_id=%s AND kind='options'""",
        (rid,),
    ).fetchall()
    assert len({user for user, _ in rows}) == 2
    assert {line for _, line in rows} == {delivery.line_id}
    assert suggestions.latest(conn, scoping.line_id, 1) is None

    reply = request_actions.answer(conn, rid, lead, s.AnswerIn(lines=[], note="Dates to follow."))
    suggestions.schedule(conn, tasks, reply)
    assert len(tasks.tasks) == 1
    assert suggestions.latest(conn, delivery.line_id, 1) is None
