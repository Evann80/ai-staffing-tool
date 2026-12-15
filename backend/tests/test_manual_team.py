"""Tests for manual team preview, staging hard guards and full confirmation flow."""

from datetime import date

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import Connection

from app.api.main import app
from app.api.schemas import ManualAssignmentIn
from app.matching import manual_preview, validate_manual_team

manager = TestClient(app, headers={"X-User-Id": "1"})
lead = TestClient(app, headers={"X-User-Id": "3"})


def _create_orvane_request(
    headcount: int = 2,
    min_level: int = 2,
    extra_lines: list[dict] | None = None,
) -> tuple[int, list[int]]:
    """Create a complete Orvane Energy forecasting request through the HTTP API.

    Args:
        headcount: Number of seats on the forecasting line.
        min_level: Mandatory minimum level for the Forecasting skill.
        extra_lines: Optional additional lines included on the same request.

    Returns:
        Tuple of (request_id, line_ids).
    """
    customers = lead.get("/api/customers").json()
    cid = next(c["customer_id"] for c in customers if c["name"] == "Orvane Energy")
    [contract] = lead.get(f"/api/customers/{cid}/contracts").json()
    skills = {s["name"]: s["skill_id"] for s in lead.get("/api/skills").json()}
    lines = [
        {
            "label": "Forecasting",
            "start_date": "2027-03-01",
            "end_date": "2027-04-30",
            "headcount": headcount,
            "fte": 1,
            "region_code": "FR",
            "skills": [{"skill_id": skills["Forecasting"], "min_level": min_level}],
        }
    ]
    if extra_lines:
        for line in extra_lines:
            lines.append(
                {
                    **line,
                    "skills": line.get(
                        "skills", [{"skill_id": skills["Forecasting"], "min_level": min_level}]
                    ),
                }
            )
    res = lead.post(
        "/api/requests",
        json={
            "customer_id": cid,
            "contract_id": contract["contract_id"],
            "engagement_type": "delivery",
            "title": "Manual team pilot",
            "raw_text": "Forecasting support for Orvane.",
            "lines": lines,
        },
    )
    assert res.status_code == 201, res.text
    rid = res.json()["request_id"]
    detail = manager.get(f"/api/requests/{rid}").json()
    return rid, [line["line_id"] for line in detail["lines"]]


def _insert_line(
    conn: Connection,
    *,
    headcount: int = 2,
    fte: float = 1.0,
    start: str = "2027-03-01",
    end: str = "2027-04-30",
    remote_ok: bool = False,
    status: str = "ready_to_staff",
) -> tuple[int, int]:
    """Insert a lightweight Orvane request and line inside a rolled-back test transaction.

    Args:
        conn: Open transaction connection.
        headcount: Requested seats.
        fte: Requested FTE per seat.
        start: Inclusive start ISO date.
        end: Inclusive end ISO date.
        remote_ok: Whether the line already allows remote consultants.
        status: Initial request status.

    Returns:
        Tuple of (request_id, line_id).
    """
    request_id = conn.execute(
        """
        INSERT INTO staffing_requests
            (customer_id, contract_id, engagement_type, requested_by, title, raw_text, status)
        SELECT customer_id, contract_id, 'delivery', account_lead_id, 'Forecasting', 'Pilot', %s
        FROM customers c JOIN contracts USING (customer_id)
        WHERE c.name = 'Orvane Energy' RETURNING request_id
        """,
        [status],
    ).fetchone()[0]
    line_id = conn.execute(
        """
        INSERT INTO request_lines
            (request_id, label, headcount, fte, start_date, end_date, region_code, remote_ok)
        VALUES (%s, 'Forecasting', %s, %s, %s, %s, 'FR', %s) RETURNING line_id
        """,
        [request_id, headcount, fte, start, end, remote_ok],
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO line_skills SELECT %s, skill_id, true, 2 FROM skills WHERE name='Forecasting'",
        [line_id],
    )
    return request_id, line_id


def _person_id(conn: Connection, full_name: str) -> int:
    """Look up a seeded person id by full name.

    Args:
        conn: Open database connection.
        full_name: Exact full name in the people table.

    Returns:
        The matching person_id.
    """
    row = conn.execute("SELECT person_id FROM people WHERE full_name=%s", (full_name,)).fetchone()
    assert row is not None, full_name
    return row[0]


def _slots_payload(preview: dict) -> list[dict]:
    """Extract ManualAssignmentIn dicts from a ManualPreviewOut JSON response.

    Args:
        preview: JSON response from POST /manual-preview.

    Returns:
        List of assignment dicts suitable for POST /manual-stage.
    """
    return [
        {
            "person_id": a["person_id"],
            "start_date": a["start_date"],
            "end_date": a["end_date"],
            "fte": a["fte"],
        }
        for a in preview["assignments"]
    ]


def test_manual_preview_multi_seat_relay_and_partial_warnings(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=2)
    bastien = _person_id(conn, "Bastien Leroux")
    karim = _person_id(conn, "Karim Haddad")
    ines = _person_id(conn, "Inès Marchetti")
    helene = _person_id(conn, "Hélène Carpentier")

    full = manual_preview(conn, line_id, [bastien, karim, ines])
    assert full.can_stage is True
    assert full.coverage_pct == 100
    assert full.covered_fte_days == 88.0
    assert full.demand_fte_days == 88.0
    assert full.short_days == 0.0
    assert not full.uncovered
    assert not full.enables_remote
    assert [m.person.person_id for m in full.members] == [bastien, karim, ines]
    assert {(a.full_name, a.start_date, a.end_date, a.fte) for a in full.assignments} == {
        ("Bastien Leroux", date(2027, 3, 1), date(2027, 4, 30), 1.0),
        ("Karim Haddad", date(2027, 3, 1), date(2027, 4, 9), 1.0),
        ("Inès Marchetti", date(2027, 4, 12), date(2027, 4, 30), 1.0),
    }

    partial = manual_preview(conn, line_id, [karim, helene])
    assert partial.can_stage is True
    assert 0 < partial.coverage_pct < 100
    assert partial.short_days > 0
    assert any(w.kind == "partial" for w in partial.warnings)
    assert partial.uncovered


def test_manual_preview_respects_pick_order_deduplicates_and_rejects_unknown(
    conn: Connection,
) -> None:
    _, line_id = _insert_line(conn, headcount=1, start="2027-03-01", end="2027-03-19")
    bastien = _person_id(conn, "Bastien Leroux")
    karim = _person_id(conn, "Karim Haddad")

    # Both are free at 1.0 FTE across the whole 3-week window: manager pick order decides.
    first_order = manual_preview(conn, line_id, [bastien, karim, bastien])
    assert [m.person.person_id for m in first_order.members] == [bastien, karim]
    assert {a.person_id for a in first_order.assignments} == {bastien}

    second_order = manual_preview(conn, line_id, [karim, bastien])
    assert {a.person_id for a in second_order.assignments} == {karim}

    with pytest.raises(HTTPException) as missing:
        manual_preview(conn, line_id, [999999])
    assert missing.value.status_code == 404


def test_manual_preview_flags_no_capacity_redundant_and_unassigned_remote(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=1, start="2027-03-01", end="2027-03-19")
    bastien = _person_id(conn, "Bastien Leroux")
    helene = _person_id(conn, "Hélène Carpentier")
    de_person = conn.execute(
        "SELECT person_id FROM people WHERE country_code='DE' ORDER BY person_id LIMIT 1"
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO time_off(person_id, start_date, end_date)
           VALUES (%s, '2027-03-01', '2027-03-19')""",
        [de_person],
    )

    empty = manual_preview(conn, line_id, [de_person])
    assert empty.can_stage is False
    assert empty.assignments == []
    assert empty.enables_remote is False
    assert any(w.kind == "no_capacity" for w in empty.members[0].warnings)
    remote_warn = next(w for w in empty.members[0].warnings if w.kind == "remote")
    assert "Staging enables remote work" not in remote_warn.message

    redundant = manual_preview(conn, line_id, [bastien, helene])
    assert redundant.coverage_pct == 100
    assert redundant.members[1].assignments == []
    assert any(w.kind == "redundant" for w in redundant.members[1].warnings)


def test_manual_preview_on_remote_ok_line_has_no_remote_warning(conn: Connection) -> None:
    _, line_id = _insert_line(
        conn, headcount=1, start="2027-03-01", end="2027-03-19", remote_ok=True
    )
    de_free = conn.execute(
        """
        SELECT p.person_id
        FROM people p
        JOIN countries c USING (country_code)
        WHERE c.region_code = 'DACH'
          AND NOT EXISTS (
              SELECT 1 FROM assignments a
              WHERE a.person_id = p.person_id AND a.status = 'confirmed'
                AND a.start_date <= '2027-03-19' AND a.end_date >= '2027-03-01'
          )
          AND NOT EXISTS (
              SELECT 1 FROM time_off t
              WHERE t.person_id = p.person_id
                AND t.start_date <= '2027-03-19' AND t.end_date >= '2027-03-01'
          )
        ORDER BY p.person_id
        LIMIT 1
        """
    ).fetchone()[0]

    preview = manual_preview(conn, line_id, [de_free])
    assert preview.enables_remote is False
    assert all(w.kind != "remote" for w in preview.warnings)
    assert all(w.kind != "remote" for w in preview.members[0].warnings)


def test_manual_stage_refuses_a_skill_gap_then_confirms_end_to_end(database: Connection) -> None:
    rid, [line_id] = _create_orvane_request(headcount=2, min_level=2)
    bastien = _person_id(database, "Bastien Leroux")
    qualified = [
        bastien,
        _person_id(database, "Karim Haddad"),
        _person_id(database, "Inès Marchetti"),
    ]
    unskilled_row = database.execute(
        """
        SELECT p.person_id, p.full_name
        FROM people p
        JOIN countries c USING (country_code)
        WHERE c.region_code = 'FR'
          AND NOT EXISTS (
              SELECT 1 FROM person_skills ps JOIN skills s USING (skill_id)
              WHERE ps.person_id = p.person_id AND s.name = 'Forecasting'
          )
          AND NOT EXISTS (
              SELECT 1 FROM assignments a
              WHERE a.person_id = p.person_id AND a.status = 'confirmed'
                AND a.start_date <= '2027-04-30' AND a.end_date >= '2027-03-01'
          )
          AND NOT EXISTS (
              SELECT 1 FROM time_off t
              WHERE t.person_id = p.person_id
                AND t.start_date <= '2027-04-30' AND t.end_date >= '2027-03-01'
          )
        ORDER BY p.person_id
        LIMIT 1
        """
    ).fetchone()
    assert unskilled_row is not None
    unskilled_id, unskilled_name = unskilled_row

    assert (
        lead.post(
            f"/api/lines/{line_id}/manual-preview", json={"person_ids": [bastien, unskilled_id]}
        ).status_code
        == 403
    )

    preview_res = manager.post(
        f"/api/lines/{line_id}/manual-preview", json={"person_ids": [bastien, unskilled_id]}
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    # The preview shows the gap, and neither the screen nor the server lets it through.
    assert preview["can_stage"] is False
    assert preview["coverage_pct"] == 100
    assert any(w["kind"] == "skill_gap" for w in preview["warnings"])
    refused = manager.post(
        f"/api/lines/{line_id}/manual-stage",
        json={
            "event_id": preview["event_id"],
            "include_remote": False,
            "assignments": _slots_payload(preview),
        },
    )
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        f"{unskilled_name} is below the required level for Forecasting."
    )
    assert manager.get(f"/api/requests/{rid}").json()["status"] == "ready_to_staff"

    preview = manager.post(
        f"/api/lines/{line_id}/manual-preview", json={"person_ids": qualified}
    ).json()
    assert preview["can_stage"] is True
    assert preview["coverage_pct"] == 100
    assert preview["replaces"] == []

    stage_body = {
        "event_id": preview["event_id"],
        "include_remote": False,
        "assignments": _slots_payload(preview),
    }
    assert lead.post(f"/api/lines/{line_id}/manual-stage", json=stage_body).status_code == 403

    stage_res = manager.post(f"/api/lines/{line_id}/manual-stage", json=stage_body)
    assert stage_res.status_code == 200, stage_res.text
    assert stage_res.json()["status"] == "proposed"

    # Stale event_id must be rejected with 409.
    assert manager.post(f"/api/lines/{line_id}/manual-stage", json=stage_body).status_code == 409

    detail = manager.get(f"/api/requests/{rid}").json()
    assert detail["status"] == "proposed"
    assert detail["conflicts"] == []
    assert detail["staffing"]["covered_fte_days"] == 0
    assert detail["confirmation_coverage"]["covered_fte_days"] == 88.0
    assert any(
        "Manually composed team:" in e["summary"] and "Inès Marchetti" in e["summary"]
        for e in detail["events"]
    )

    confirm_res = manager.post(
        f"/api/requests/{rid}/confirm", json={"event_id": detail["event_id"]}
    )
    assert confirm_res.status_code == 200, confirm_res.text
    confirmed = manager.get(f"/api/requests/{rid}").json()
    assert confirmed["staffing"]["state"] == "fully_staffed"
    assert confirmed["staffing"]["covered_fte_days"] == 88.0


def test_manual_stage_replaces_confirmed_line_only_on_confirmation(database: Connection) -> None:
    rid, [line_id] = _create_orvane_request(headcount=1, min_level=2)
    bastien = _person_id(database, "Bastien Leroux")
    karim = _person_id(database, "Karim Haddad")

    # Confirm Bastien first.
    first_preview = manager.post(
        f"/api/lines/{line_id}/manual-preview", json={"person_ids": [bastien]}
    ).json()
    assert (
        manager.post(
            f"/api/lines/{line_id}/manual-stage",
            json={
                "event_id": first_preview["event_id"],
                "include_remote": False,
                "assignments": _slots_payload(first_preview),
            },
        ).status_code
        == 200
    )
    detail = manager.get(f"/api/requests/{rid}").json()
    assert (
        manager.post(
            f"/api/requests/{rid}/confirm", json={"event_id": detail["event_id"]}
        ).status_code
        == 200
    )

    # Previewing Karim now announces that staging replaces Bastien.
    next_preview = manager.post(
        f"/api/lines/{line_id}/manual-preview", json={"person_ids": [karim]}
    ).json()
    assert next_preview["replaces"] == ["Bastien Leroux"]
    assert (
        manager.post(
            f"/api/lines/{line_id}/manual-stage",
            json={
                "event_id": next_preview["event_id"],
                "include_remote": False,
                "assignments": _slots_payload(next_preview),
            },
        ).status_code
        == 200
    )

    # Confirmed booking stays active until confirmation.
    pending = manager.get(f"/api/requests/{rid}").json()
    confirmed_names = [
        a["person"]["full_name"]
        for a in pending["lines"][0]["assignments"]
        if a["status"] == "confirmed"
    ]
    assert confirmed_names == ["Bastien Leroux"]

    assert (
        manager.post(
            f"/api/requests/{rid}/confirm", json={"event_id": pending["event_id"]}
        ).status_code
        == 200
    )
    after = manager.get(f"/api/requests/{rid}").json()
    assert {
        a["person"]["full_name"]
        for a in after["lines"][0]["assignments"]
        if a["status"] == "confirmed"
    } == {"Karim Haddad"}


def test_manual_stage_rejects_capacity_taken_between_preview_and_stage(
    database: Connection,
) -> None:
    rid1, [line1] = _create_orvane_request(headcount=1, min_level=2)
    rid2, [line2] = _create_orvane_request(headcount=1, min_level=2)
    bastien = _person_id(database, "Bastien Leroux")

    # Preview Bastien on request 1 while he is free.
    preview1 = manager.post(
        f"/api/lines/{line1}/manual-preview", json={"person_ids": [bastien]}
    ).json()

    # Meanwhile, request 2 stages and confirms Bastien on the exact same dates.
    preview2 = manager.post(
        f"/api/lines/{line2}/manual-preview", json={"person_ids": [bastien]}
    ).json()
    assert (
        manager.post(
            f"/api/lines/{line2}/manual-stage",
            json={
                "event_id": preview2["event_id"],
                "include_remote": False,
                "assignments": _slots_payload(preview2),
            },
        ).status_code
        == 200
    )
    detail2 = manager.get(f"/api/requests/{rid2}").json()
    assert (
        manager.post(
            f"/api/requests/{rid2}/confirm", json={"event_id": detail2["event_id"]}
        ).status_code
        == 200
    )

    # Request 1's event_id is unchanged, yet live capacity under lock rejects with 409.
    conflict = manager.post(
        f"/api/lines/{line1}/manual-stage",
        json={
            "event_id": preview1["event_id"],
            "include_remote": False,
            "assignments": _slots_payload(preview1),
        },
    )
    assert conflict.status_code == 409
    assert "over capacity" in conflict.json()["detail"]
    assert manager.get(f"/api/requests/{rid1}").json()["status"] == "ready_to_staff"


def test_manual_stage_respects_sibling_proposed_line(database: Connection) -> None:
    _, [line1, line2] = _create_orvane_request(
        headcount=1,
        min_level=2,
        extra_lines=[
            {
                "label": "Forecasting 2",
                "start_date": "2027-03-01",
                "end_date": "2027-04-30",
                "headcount": 1,
                "fte": 1,
                "region_code": "FR",
            }
        ],
    )
    bastien = _person_id(database, "Bastien Leroux")
    p1 = manager.post(f"/api/lines/{line1}/manual-preview", json={"person_ids": [bastien]}).json()
    assert (
        manager.post(
            f"/api/lines/{line1}/manual-stage",
            json={
                "event_id": p1["event_id"],
                "include_remote": False,
                "assignments": _slots_payload(p1),
            },
        ).status_code
        == 200
    )

    # Bastien is now staged on sibling line 1: line 2 sees zero free capacity and rejects staging.
    p2 = manager.post(f"/api/lines/{line2}/manual-preview", json={"person_ids": [bastien]}).json()
    assert p2["can_stage"] is False
    assert any(w["kind"] == "no_capacity" for w in p2["members"][0]["warnings"])

    res = manager.post(
        f"/api/lines/{line2}/manual-stage",
        json={
            "event_id": p2["event_id"],
            "include_remote": False,
            "assignments": _slots_payload(p1),
        },
    )
    assert res.status_code == 409


def test_manual_stage_remote_requires_confirmation_and_enables_remote(database: Connection) -> None:
    rid, [line_id] = _create_orvane_request(headcount=1, min_level=2)
    remote_id = _person_id(database, "Jonas Reinhardt")

    preview = manager.post(
        f"/api/lines/{line_id}/manual-preview", json={"person_ids": [remote_id]}
    ).json()
    assert preview["enables_remote"] is True
    assert any(w["kind"] == "remote" for w in preview["warnings"])

    slots = _slots_payload(preview)
    blocked = manager.post(
        f"/api/lines/{line_id}/manual-stage",
        json={"event_id": preview["event_id"], "include_remote": False, "assignments": slots},
    )
    assert blocked.status_code == 409

    staged = manager.post(
        f"/api/lines/{line_id}/manual-stage",
        json={"event_id": preview["event_id"], "include_remote": True, "assignments": slots},
    )
    assert staged.status_code == 200, staged.text
    detail = manager.get(f"/api/requests/{rid}").json()
    assert detail["lines"][0]["remote_ok"] is True
    assert any(
        d["field"] == "remote_ok" and d["after"] == "true"
        for e in detail["events"]
        for d in e["diff"]
    )


def test_manual_preview_and_stage_guard_needs_info_and_cancelled(database: Connection) -> None:
    rid, [line_id] = _create_orvane_request(headcount=1, min_level=2)
    bastien = _person_id(database, "Bastien Leroux")

    # Send request to needs_info: preview stays read-only (can_stage=False), stage returns 409.
    assert (
        manager.post(f"/api/requests/{rid}/questions", json={"text": "Confirm scope?"}).status_code
        == 200
    )
    preview = manager.post(
        f"/api/lines/{line_id}/manual-preview", json={"person_ids": [bastien]}
    ).json()
    assert preview["can_stage"] is False
    assert (
        manager.post(
            f"/api/lines/{line_id}/manual-stage",
            json={
                "event_id": preview["event_id"],
                "include_remote": False,
                "assignments": _slots_payload(preview),
            },
        ).status_code
        == 409
    )

    # Cancel request: preview rejects with 422, stage rejects with 409.
    assert lead.post(f"/api/requests/{rid}/cancel").status_code == 200
    assert (
        manager.post(
            f"/api/lines/{line_id}/manual-preview", json={"person_ids": [bastien]}
        ).status_code
        == 422
    )
    assert (
        manager.post(
            f"/api/lines/{line_id}/manual-stage",
            json={
                "event_id": preview["event_id"],
                "include_remote": False,
                "assignments": _slots_payload(preview),
            },
        ).status_code
        == 409
    )


def test_validate_manual_team_rejects_over_capacity(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=1)
    helene = _person_id(conn, "Hélène Carpentier")
    with pytest.raises(HTTPException) as err:
        validate_manual_team(
            conn,
            line_id,
            [
                ManualAssignmentIn(
                    person_id=helene,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 5),
                    fte=1.0,
                )
            ],
        )
    assert err.value.status_code == 409
    assert "over capacity" in err.value.detail


def test_validate_manual_team_rejects_time_off(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=1)
    karim = _person_id(conn, "Karim Haddad")
    leave_day = conn.execute(
        """SELECT start_date FROM time_off
           WHERE person_id=%s AND start_date BETWEEN '2027-03-01' AND '2027-04-30'
           ORDER BY start_date LIMIT 1""",
        [karim],
    ).fetchone()[0]
    with pytest.raises(HTTPException) as err:
        validate_manual_team(
            conn,
            line_id,
            [ManualAssignmentIn(person_id=karim, start_date=leave_day, end_date=leave_day, fte=1)],
        )
    assert err.value.status_code == 409
    assert "time off" in err.value.detail


def test_validate_manual_team_rejects_public_holiday(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=1)
    de_person = _person_id(conn, "Jonas Reinhardt")
    with pytest.raises(HTTPException) as err:
        validate_manual_team(
            conn,
            line_id,
            [
                ManualAssignmentIn(
                    person_id=de_person,
                    start_date=date(2027, 3, 26),
                    end_date=date(2027, 3, 26),
                    fte=0.5,
                )
            ],
            include_remote=True,
        )
    assert err.value.status_code == 409
    assert "public holiday" in err.value.detail


def test_validate_manual_team_rejects_invalid_dates_and_weekend_only(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=1)
    bastien = _person_id(conn, "Bastien Leroux")
    for start, end in [
        (date(2027, 2, 25), date(2027, 3, 5)),  # before line start
        (date(2027, 3, 6), date(2027, 3, 7)),  # Saturday-Sunday only
    ]:
        with pytest.raises(HTTPException) as err:
            validate_manual_team(
                conn,
                line_id,
                [ManualAssignmentIn(person_id=bastien, start_date=start, end_date=end, fte=1.0)],
            )
        assert err.value.status_code == 422


def test_validate_manual_team_rejects_invalid_fte_precision_and_rate(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=1, fte=0.5)
    bastien = _person_id(conn, "Bastien Leroux")
    for bad_fte in (0.1234, 0.75):
        with pytest.raises(HTTPException) as err:
            validate_manual_team(
                conn,
                line_id,
                [
                    ManualAssignmentIn(
                        person_id=bastien,
                        start_date=date(2027, 3, 1),
                        end_date=date(2027, 3, 5),
                        fte=bad_fte,
                    )
                ],
            )
        assert err.value.status_code == 422


def test_validate_manual_team_rejects_headcount_exceeded_and_overlap(conn: Connection) -> None:
    _, line_id = _insert_line(conn, headcount=2)
    bastien = _person_id(conn, "Bastien Leroux")
    karim = _person_id(conn, "Karim Haddad")
    helene = _person_id(conn, "Hélène Carpentier")

    # 3 concurrent people on a 2-seat line -> 422.
    with pytest.raises(HTTPException) as hc_err:
        validate_manual_team(
            conn,
            line_id,
            [
                ManualAssignmentIn(
                    person_id=bastien,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 5),
                    fte=1.0,
                ),
                ManualAssignmentIn(
                    person_id=karim,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 5),
                    fte=1.0,
                ),
                ManualAssignmentIn(
                    person_id=helene,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 5),
                    fte=0.5,
                ),
            ],
        )
    assert hc_err.value.status_code == 422

    # Overlapping slots for the same person -> 422.
    with pytest.raises(HTTPException) as overlap_err:
        validate_manual_team(
            conn,
            line_id,
            [
                ManualAssignmentIn(
                    person_id=bastien,
                    start_date=date(2027, 3, 1),
                    end_date=date(2027, 3, 5),
                    fte=0.5,
                ),
                ManualAssignmentIn(
                    person_id=bastien,
                    start_date=date(2027, 3, 5),
                    end_date=date(2027, 3, 10),
                    fte=0.5,
                ),
            ],
        )
    assert overlap_err.value.status_code == 422
