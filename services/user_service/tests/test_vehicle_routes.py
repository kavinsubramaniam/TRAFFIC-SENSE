"""
MODULE: test_vehicle_routes.py

Purpose:
    Vehicle register tests: responses and role-based access.

    Run from services/user_service: python -m pytest

Responsibilities:
    - Check the role rules on every vehicle route.
    - Check that citizens only see their own vehicles.
    - Check plate lookup: normalization and 404 for unknown plates.
"""

import pytest

from conftest import as_user


def test_health_is_public(client):
    """The health route answers without identity headers."""
    assert client.get("/health").json()["status"] == "ok"


def test_missing_identity_is_401(client):
    """A request without gateway headers is refused with 401."""
    assert client.get("/user_service/vehicles").status_code == 401


@pytest.mark.parametrize("role,expected", [("admin", 200), ("validator", 200), ("service", 200), ("citizen", 403)])
def test_list_all_vehicles_roles(client, role, expected):
    """Staff and services can list all vehicles; citizens cannot."""
    response = client.get("/user_service/vehicles", headers=as_user(role))
    assert response.status_code == expected
    if expected == 200:
        assert [v["vehicle_number"] for v in response.json()] == ["TN01AA0001", "TN01AA0002", "TN02BB0003"]


def test_citizen_sees_own_vehicles(client):
    """A citizen sees exactly their own vehicles."""
    response = client.get("/user_service/vehicles/by_owner/1", headers=as_user("citizen", "1"))
    assert response.status_code == 200
    assert {v["owner_citizen_id"] for v in response.json()} == {1}
    assert len(response.json()) == 2


def test_citizen_cannot_see_other_citizens_vehicles(client):
    """A citizen asking about another citizen gets 403."""
    assert client.get("/user_service/vehicles/by_owner/2", headers=as_user("citizen", "1")).status_code == 403


@pytest.mark.parametrize("role", ["admin", "validator", "service"])
def test_staff_and_services_see_any_owner(client, role):
    """Staff and services can look up any owner's vehicles."""
    response = client.get("/user_service/vehicles/by_owner/2", headers=as_user(role, "99"))
    assert response.status_code == 200 and len(response.json()) == 1


def test_unknown_role_is_403(client):
    """A role the service doesn't know is refused."""
    assert client.get("/user_service/vehicles", headers=as_user("hacker")).status_code == 403


@pytest.mark.parametrize("role,expected", [("admin", 200), ("validator", 200), ("service", 200), ("citizen", 403)])
def test_lookup_by_number_roles(client, role, expected):
    """Plate lookup is for staff and services only."""
    assert client.get("/user_service/vehicles/TN02BB0003", headers=as_user(role)).status_code == expected


def test_lookup_ignores_case_and_spaces(client):
    """Plate lookup normalizes case, spaces and dashes."""
    response = client.get("/user_service/vehicles/tn02 bb-0003", headers=as_user("service"))
    assert response.status_code == 200 and response.json()["owner_citizen_id"] == 2


def test_unknown_number_is_404(client):
    """An unregistered plate gives 404."""
    assert client.get("/user_service/vehicles/XX00XX0000", headers=as_user("service")).status_code == 404
