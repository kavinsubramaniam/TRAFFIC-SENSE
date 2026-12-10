"""
MODULE: test_routes.py

Purpose:
    Challan service route tests: human-in-the-loop review, challan issuing and roles.

    Run from services/challan_service: python -m pytest

Responsibilities:
    - Check role rules on the violation and challan routes.
    - Check the human-in-the-loop confirm: plate required, plate registered,
      one challan.
    - Check reject, reopen-after-challan and validation errors.
"""

import pytest

from conftest import as_user, event
from schemas import ViolationEvent


@pytest.fixture
def pending(dao):
    """
    Purpose:
        Store one pending violation (ID 1) and return the DAO.

    Inputs:
        dao:
            The test's FakeDAO.

    Process:
        1. Store one valid event as a pending violation (it gets ID 1).

    Output:
        None.
    """
    dao.add_violation(**ViolationEvent(**event()).model_dump(), status="pending")


def review(client, role="validator", **body):
    """
    Purpose:
        Send PUT /violation_status as a staff member.

    Inputs:
        client:
            The test client.

        role:
            The caller's role.

        **body:
            The request body fields.

    Process:
        1. Send PUT /challan_service/violation_status for violation 1 with the
           given fields and role headers.
        2. Return the response.

    Output:
        The response.
    """
    return client.put("/challan_service/violation_status", json={"violation_id": 1, **body}, headers=as_user(role))


def test_missing_identity_is_401(client):
    """Requests without gateway headers are refused with 401."""
    assert client.get("/challan_service/violations").status_code == 401


@pytest.mark.parametrize("role,expected", [("admin", 200), ("validator", 200), ("citizen", 403), ("service", 403)])
def test_violations_are_staff_only(client, pending, role, expected):
    """Only admins and validators can list violations."""
    assert client.get("/challan_service/violations", headers=as_user(role)).status_code == expected


def test_new_violation_has_no_plate(client, pending):
    """A violation from Kafka starts pending with no plate."""
    assert client.get("/challan_service/violations", headers=as_user("admin")).json()[0]["vehicle_number"] is None


def test_confirm_requires_plate(client, dao, pending):
    """Confirming without a plate is refused with 422 and changes nothing."""
    assert review(client, new_status="confirmed").status_code == 422
    assert review(client, new_status="confirmed", vehicle_number="  ").status_code == 422
    assert dao.challans == []


def test_confirm_with_unregistered_plate_is_400(client, dao, pending):
    """Confirming with an unregistered plate is refused with 400 and issues no challan."""
    response = review(client, new_status="confirmed", vehicle_number="ZZ99ZZ9999")
    assert response.status_code == 400 and "not registered" in response.json()["detail"]
    assert dao.violations[1].status == "pending" and dao.challans == []


def test_confirm_saves_plate_and_issues_one_challan(client, dao, pending):
    """Confirming saves the normalized plate and issues one challan; re-confirming adds none."""
    for _ in range(2):  # confirming twice must not fine twice
        response = review(client, new_status="confirmed", vehicle_number="tn 01-aa 0001")  # normalized
        assert response.status_code == 200
        assert response.json()["status"] == "confirmed" and response.json()["vehicle_number"] == "TN01AA0001"
    assert len(dao.challans) == 1
    assert dao.challans[0].vehicle_number == "TN01AA0001" and dao.challans[0].fine_amount == 1000.0


def test_cannot_reject_after_challan_issued(client, dao, pending):
    """Once a challan exists, rejecting is refused with 409."""
    review(client, new_status="confirmed", vehicle_number="TN01AA0001")
    assert review(client, new_status="rejected").status_code == 409
    assert dao.violations[1].status == "confirmed"


def test_reject_needs_no_plate_and_issues_no_challan(client, dao, pending):
    """Rejecting needs no plate and issues no challan."""
    response = review(client, role="admin", new_status="rejected")
    assert response.status_code == 200 and response.json()["status"] == "rejected"
    assert dao.challans == []


def test_unknown_violation_is_404(client):
    """Reviewing a violation that doesn't exist gives 404."""
    response = client.put("/challan_service/violation_status",
                          json={"violation_id": 42, "new_status": "confirmed", "vehicle_number": "TN01AA0001"},
                          headers=as_user("admin"))
    assert response.status_code == 404


def test_invalid_status_is_422(client, pending):
    """A status outside pending/confirmed/rejected is refused with 422."""
    assert review(client, role="admin", new_status="paid").status_code == 422


def test_citizen_cannot_review(client, pending):
    """Citizens cannot review violations (403)."""
    assert review(client, role="citizen", new_status="rejected").status_code == 403


def test_challans_staff_see_all_citizens_see_own(client, dao, pending):
    """Staff see every challan; a citizen sees only those on their vehicles."""
    review(client, role="admin", new_status="confirmed", vehicle_number="TN01AA0001")
    assert len(client.get("/challan_service/challans", headers=as_user("admin")).json()) == 1
    assert len(client.get("/challan_service/challans", headers=as_user("citizen", "1")).json()) == 1
    assert client.get("/challan_service/challans", headers=as_user("citizen", "2")).json() == []
