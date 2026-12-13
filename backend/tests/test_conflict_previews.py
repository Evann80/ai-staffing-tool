"""Automatic replacements on the committed request version, with real background tasks."""

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection

from app import planning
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


def test_one_search_per_conflict_shared_across_managers(database, pilot, monkeypatch):
    other = database.execute(
        """INSERT INTO users(full_name, email, role)
           VALUES ('Alex', 'alex@example.org', 'staffing_manager') RETURNING user_id"""
    ).fetchone()[0]
    search = Mock(wraps=planning.propose_fix)
    monkeypatch.setattr(planning, "propose_fix", search)
    extend(pilot)
    search.assert_called_once()
    path = pilot + "/conflict-fix"
    assert lead.get(path).status_code == 403
    first = manager.get(path).json()
    assert first["changes"][0]["person"]["full_name"] == "Oliver Whitfield"
    assert manager.get(path).json() == first
    other_manager = TestClient(app, headers={"X-User-Id": str(other)})
    second = other_manager.get(path).json()
    assert second["proposal_id"] != first["proposal_id"]
    assert second["changes"] == first["changes"]
    url = f"/api/proposals/{first['proposal_id']}"
    assert other_manager.post(url + "/apply", json={}).status_code == 404
    assert manager.post(url + "/reject").status_code == 200
    assert manager.get(path).json() is None
    assert other_manager.get(path).json() == second
    search.assert_called_once()
    assert manager.post(path).json()["proposal_id"] != first["proposal_id"]


def test_conflict_free_extension_does_not_search(database, pilot, monkeypatch):
    search = Mock(wraps=planning.propose_fix)
    monkeypatch.setattr(planning, "propose_fix", search)
    extend(pilot, "2027-01-24")
    assert not manager.get(pilot).json()["conflicts"]
    assert manager.get(pilot + "/conflict-fix").json() is None
    search.assert_not_called()
    assert database.execute("SELECT count(*) FROM proposals WHERE kind='fix'").fetchone() == (0,)
