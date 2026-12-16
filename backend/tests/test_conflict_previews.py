"""Automatic replacements on the committed request version, with real background tasks."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection

from app import matching, planning, suggestions
from app.api.main import app

manager = TestClient(app, headers={"X-User-Id": "1"})
lead = TestClient(app, headers={"X-User-Id": "6"})


@pytest.fixture
def pilot(database: Connection) -> str:
    """Locate the confirmed Corwen pilot ending just before Oliver's next project.

    Args:
        database: Seeded database shared by HTTP calls in this test.

    Returns:
        Request URL for both reviewers.
    """
    rid = database.execute(
        "SELECT request_id FROM staffing_requests WHERE title LIKE 'Corwen%'"
    ).fetchone()[0]
    return f"/api/requests/{rid}"


def extend(path: str, end: str = "2027-02-05") -> None:
    """Apply a reviewed date change through the account lead API.

    Args:
        path: Request under review.
        end: Last day of the extended delivery.
    """
    line = lead.get(path).json()["lines"][0]
    change = {"line_id": line["line_id"], "end_date": end}
    draft = lead.post(path + "/plan-change", json=change).json()
    response = lead.post(f"/api/proposals/{draft['proposal_id']}/apply", json={})
    assert response.json()["status"] == "proposed"


@pytest.fixture
def other_manager(database: Connection) -> TestClient:
    """Add an independent reviewer before scheduling previews.

    Args:
        database: Seeded database shared by HTTP calls in this test.

    Returns:
        Client authenticated as the second manager.
    """
    other = database.execute(
        """INSERT INTO users(full_name, email, role)
           VALUES ('Alex', 'alex@example.org', 'staffing_manager') RETURNING user_id"""
    ).fetchone()[0]
    return TestClient(app, headers={"X-User-Id": str(other)})


def test_one_search_per_conflict_shared_across_managers(pilot, other_manager, monkeypatch):
    search = Mock(wraps=planning.propose_fix)
    monkeypatch.setattr(planning, "propose_fix", search)
    extend(pilot)
    search.assert_called_once()
    path = pilot + "/conflict-fix"
    assert lead.get(path).status_code == 403
    first = manager.get(path).json()
    assert first["changes"][0]["person"]["full_name"] == "Oliver Whitfield"
    assert manager.get(path).json() == first
    second = other_manager.get(path).json()
    assert second["proposal_id"] != first["proposal_id"]
    assert second["changes"] == first["changes"]
    url = f"/api/proposals/{first['proposal_id']}"
    assert other_manager.post(url + "/apply", json={}).status_code == 404
    assert manager.post(url + "/reject").status_code == 200
    assert manager.get(path).json() is None
    assert other_manager.get(path).json() == second
    search.assert_called_once()
    refreshed = manager.post(path).json()
    assert refreshed["proposal_id"] not in (first["proposal_id"], second["proposal_id"])
    assert refreshed["changes"] == second["changes"]
    assert manager.post(path).json() == refreshed
    search.assert_called_once()


def test_conflict_free_extension_does_not_search(database, pilot, monkeypatch):
    search = Mock(wraps=planning.propose_fix)
    monkeypatch.setattr(planning, "propose_fix", search)
    extend(pilot, "2027-01-24")
    assert not manager.get(pilot).json()["conflicts"]
    assert manager.get(pilot + "/conflict-fix").json() is None
    search.assert_not_called()
    assert database.execute("SELECT count(*) FROM proposals WHERE kind='fix'").fetchone() == (0,)


def block_cover(database: Connection) -> None:
    """Put all potential replacements on leave for the Corwen extension.

    Args:
        database: Seeded database containing the two assigned people.
    """
    database.execute(
        """INSERT INTO time_off(person_id, start_date, end_date)
           SELECT person_id, '2027-01-25', '2027-02-05' FROM people
           WHERE full_name NOT IN ('Oliver Whitfield', 'Grace Adeyemi')"""
    )


def test_unavailable_cover_can_be_retried_without_changing_bookings(database, pilot):
    block_cover(database)
    extend(pilot)
    before = manager.get(pilot).json()
    path = pilot + "/conflict-fix"
    assert manager.get(path).json() == "unavailable"
    assert manager.post(path).status_code == 409
    assert manager.get(pilot).json() == before
    database.execute("DELETE FROM time_off WHERE start_date='2027-01-25' AND end_date='2027-02-05'")
    fix = manager.post(path).json()
    assert fix["changes"] and manager.get(path).json() == fix
    assert manager.get(pilot).json() == before


def test_new_leave_hides_and_blocks_a_saved_replacement(database, pilot):
    extend(pilot)
    path = pilot + "/conflict-fix"
    fix = manager.get(path).json()
    cover = fix["changes"][1]
    database.execute(
        """INSERT INTO time_off(person_id, start_date, end_date)
           VALUES (%s, %s, %s)""",
        (cover["person"]["person_id"], cover["start_date"], cover["start_date"]),
    )
    before = manager.get(pilot).json()
    assert manager.get(path).json() == "stale"
    apply = f"/api/proposals/{fix['proposal_id']}/apply"
    assert manager.post(apply, json={}).status_code == 409
    assert manager.get(pilot).json() == before
    assert manager.post(path).status_code == 409
    # Another qualified person becomes available after the failed retry.
    database.execute(
        """WITH newcomer AS (
               INSERT INTO people(full_name, job_title, seniority, country_code, city,
                                  capacity_fte, bio)
               SELECT 'Taylor', job_title, seniority, country_code, city, 1, bio
               FROM people WHERE person_id=%s RETURNING person_id
           )
           INSERT INTO person_skills(person_id, skill_id, level)
           SELECT newcomer.person_id, skill_id, level FROM newcomer CROSS JOIN person_skills s
           WHERE s.person_id=%s""",
        (cover["person"]["person_id"], cover["person"]["person_id"]),
    )
    fresh = manager.post(path).json()
    assert fresh["proposal_id"] != fix["proposal_id"]
    assert fresh["changes"][1]["person"]["full_name"] == "Taylor"
    assert manager.get(path).json() == fresh
    assert manager.post(f"/api/proposals/{fresh['proposal_id']}/reject").status_code == 200
    assert manager.get(path).json() is None


def test_fix_becomes_stale_when_the_original_conflict_disappears(database, pilot):
    extend(pilot)
    path = pilot + "/conflict-fix"
    fix = manager.get(path).json()
    database.execute(
        """UPDATE assignments SET status='released'
           WHERE person_id=%s AND start_date='2027-01-25' AND status='confirmed'""",
        (fix["changes"][0]["person"]["person_id"],),
    )
    assert not manager.get(pilot).json()["conflicts"]
    assert manager.get(path).json() == "stale"
    assert manager.post(f"/api/proposals/{fix['proposal_id']}/apply", json={}).status_code == 409


def test_each_fix_requires_approval_and_prepares_only_the_next_gap(database, pilot, monkeypatch):
    database.execute(
        """INSERT INTO time_off(person_id, start_date, end_date)
           SELECT person_id, '2027-01-18', '2027-01-18' FROM people
           WHERE full_name='Oliver Whitfield'"""
    )
    search = Mock(wraps=planning.propose_fix)
    monkeypatch.setattr(planning, "propose_fix", search)
    original = manager.get(pilot).json()["lines"][0]["assignments"]
    extend(pilot)
    report = "/api/kpis?as_of=2027-01-18"
    leadership = TestClient(app, headers={"X-User-Id": "2"})
    kpis = leadership.get(report).json()
    path = pilot + "/conflict-fix"
    assert len(manager.get(pilot).json()["conflicts"]) == 2
    for index, start in enumerate(["2027-01-18", "2027-01-25"], start=1):
        fix = manager.get(path).json()
        assert fix["changes"][0]["start_date"] == start
        assert search.call_count == index
        url = f"/api/proposals/{fix['proposal_id']}/apply"
        assert manager.post(url, json={}).status_code == 200
        assert manager.post(url, json={}).status_code == 409
        request = manager.get(pilot).json()
        assert request["status"] == "proposed"
        assert len(request["conflicts"]) == 2 - index
        assignments = request["lines"][0]["assignments"]
        assert [a for a in assignments if a["status"] == "confirmed"] == original
        assert leadership.get(report).json() == kpis
    assert manager.get(path).json() is None
    assert search.call_count == 2
    review = {"event_id": request["events"][-1]["event_id"]}
    assert manager.post(pilot + "/confirm", json=review).json()["status"] == "confirmed"


def test_failed_task_allows_manual_retry(pilot, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(planning, "propose_fix", Mock(side_effect=RuntimeError("Interrupted")))
        extend(pilot)
    path = pilot + "/conflict-fix"
    assert manager.get(path).json() == "failed"
    fresh = manager.post(path).json()
    assert fresh["changes"] and manager.get(path).json() == fresh


def test_interrupted_search_cannot_be_applied_or_overwrite_a_retry(
    database, pilot, other_manager, monkeypatch
):
    search = Mock(wraps=planning.propose_fix)
    monkeypatch.setattr(planning, "propose_fix", search)
    worker = suggestions._prepare
    delayed = Mock()
    monkeypatch.setattr(suggestions, "_prepare", delayed)
    extend(pilot)
    delayed.assert_called_once()
    path = pilot + "/conflict-fix"
    assert manager.get(path).json() == "generating"
    assert manager.post(path).status_code == 409
    pid = database.execute(
        "SELECT proposal_id FROM proposals WHERE kind='fix' AND user_id=1"
    ).fetchone()[0]
    apply = f"/api/proposals/{pid}/apply"
    assert manager.post(apply, json={}).status_code == 409
    database.execute(
        """UPDATE proposals SET payload=jsonb_build_object('generating_until', now())
           WHERE kind='fix'"""
    )
    assert manager.get(path).json() == other_manager.get(path).json() == "failed"
    refreshed = manager.post(path).json()
    assert refreshed["proposal_id"] != pid
    # The other manager still has a pending but expired preview.
    worker(*delayed.call_args.args)
    assert manager.get(path).json() == refreshed
    assert other_manager.post(path).json()["changes"] == refreshed["changes"]
    assert manager.post(apply, json={}).status_code == 409
    search.assert_called_once()


@pytest.mark.parametrize("action", ["apply", "retry"])
def test_cancelling_a_competing_request_cannot_validate_an_obsolete_fix(
    database, pilot, monkeypatch, action
):
    extend(pilot)
    path = pilot + "/conflict-fix"
    fix = manager.get(path).json()
    cover = fix["changes"][1]["person"]["person_id"]
    # Kalvero already occupies Oliver. Reserve his suggested replacement there too.
    rid, line = database.execute(
        """SELECT request_id, line_id FROM request_lines JOIN staffing_requests USING(request_id)
           WHERE title LIKE 'Kalvero%' AND label='Architecture review'"""
    ).fetchone()
    competing = f"/api/requests/{rid}"
    database.execute("UPDATE request_lines SET remote_ok=true WHERE line_id=%s", (line,))
    check = f"/api/lines/{line}/people/{cover}"
    review = {"event_id": manager.get(check).json()["event_id"]}
    assert manager.post(check + "/propose", json=review).status_code == 200
    event = manager.get(competing).json()["events"][-1]
    assert manager.post(competing + "/confirm", json={"event_id": event["event_id"]}).is_success
    assert manager.get(path).json() == "stale"
    before = manager.get(pilot).json()
    assert before["conflicts"]

    # Cancellation releases both people between the two checks. There was never
    # a point when Oliver still needed cover and the replacement was available.
    can_replace = matching.can_replace

    def cancel_then_check(*args, **kwargs):
        """Cancel Kalvero after the conflict read, before checking the replacement."""
        assert manager.post(competing + "/cancel", json={}).is_success
        return can_replace(*args, **kwargs)

    monkeypatch.setattr(matching, "can_replace", cancel_then_check)
    target = f"/api/proposals/{fix['proposal_id']}/apply" if action == "apply" else path
    assert manager.post(target, json={}).status_code == 409
    after = manager.get(pilot).json()
    assert not after["conflicts"]
    assert after["events"] == before["events"]
    assert after["lines"] == before["lines"]


@pytest.mark.parametrize("background", [False, True], ids=["manual", "background"])
def test_overlapping_searches_without_cover_run_only_once(
    database, pilot, other_manager, monkeypatch, background
):
    block_cover(database)
    path = pilot + "/conflict-fix"
    if not background:
        extend(pilot)
        assert manager.get(path).json() == other_manager.get(path).json() == "unavailable"
    started, resume = Event(), Event()
    propose = planning.propose_fix

    def hold_search(conn, request):
        """Hold the first search until the other reviewer receives a response."""
        started.set()
        assert resume.wait(timeout=10)
        return propose(conn, request)

    search = Mock(side_effect=hold_search)
    monkeypatch.setattr(planning, "propose_fix", search)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(extend, pilot) if background else pool.submit(manager.post, path)
        try:
            assert started.wait(timeout=5)
            if background:
                # The UI offers a retry after the deadline, even if the worker is still alive.
                database.execute(
                    """UPDATE proposals SET payload=jsonb_build_object('generating_until', now())
                       WHERE kind='fix'"""
                )
                assert other_manager.get(path).json() == "failed"
            second = pool.submit(other_manager.post, path)
            assert second.result(timeout=5).status_code == 409
        finally:
            resume.set()
        result = first.result(timeout=5)
        if not background:
            assert result.status_code == 409
    assert manager.get(path).json() == "unavailable"
    search.assert_called_once()
