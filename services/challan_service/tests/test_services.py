"""
MODULE: test_services.py

Purpose:
    Challan service logic tests: ViolationService and VehicleServiceClient.

    Run from services/challan_service: python -m pytest

Responsibilities:
    - Check ViolationService: pending status, default fine, duplicates and
      concurrent confirms.
    - Check VehicleServiceClient: URL, service headers, 404 handling and 502 on
      failure.
"""

import httpx
import pytest
from fastapi import HTTPException

from conftest import FakeDAO, FakeVehicleClient, event
from schemas import ViolationEvent
from services import DEFAULT_FINE, VehicleServiceClient, ViolationService


def test_add_violation_starts_pending():
    """A stored event starts as pending."""
    service = ViolationService(FakeDAO(), FakeVehicleClient())
    violation = service.add_violation(ViolationEvent(**event()))
    assert violation.status == "pending" and violation.violation_id == 1


def test_unknown_violation_type_gets_default_fine():
    """A violation type without its own fine gets DEFAULT_FINE."""
    dao = FakeDAO()
    service = ViolationService(dao, FakeVehicleClient())
    service.add_violation(ViolationEvent(**event(violation_type="red_light")))
    service.update_violation_status(1, "confirmed", "TN01AA0001")
    assert dao.challans[0].fine_amount == DEFAULT_FINE


def test_vehicle_client_sends_service_role(monkeypatch):
    """The vehicle client calls the right URL with X-User-Role: service."""
    seen = {}

    def fake_get(url, headers, timeout):
        """
        Purpose:
            Record the call and answer like the user service.

        Inputs:
            url:
                The URL the client requested.

            headers:
                The headers it sent.

            timeout:
                Its timeout (ignored).

        Process:
            1. Record the URL and headers.
            2. Answer 200 with one vehicle.

        Output:
            A 200 response with one vehicle.
        """
        seen.update(url=url, headers=headers)
        return httpx.Response(200, json=[{"vehicle_number": "TN01AA0001"}], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    numbers = VehicleServiceClient(base_url="http://vehicles").get_vehicle_numbers_by_owner("1")
    assert numbers == ["TN01AA0001"]
    assert seen["url"] == "http://vehicles/vehicles/by_owner/1"
    assert seen["headers"]["X-User-Role"] == "service"


def test_vehicle_client_failure_is_502(monkeypatch):
    """A user service connection failure becomes 502."""
    def boom(*args, **kwargs):
        """
        Purpose:
            Fail like an unreachable user service.

        Inputs:
            *args:
                Ignored.

            **kwargs:
                Ignored.

        Process:
            1. Raise httpx.ConnectError, as an unreachable service would.

        Output:
            None.
        """
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", boom)
    with pytest.raises(HTTPException) as exc:
        VehicleServiceClient(base_url="http://vehicles").get_vehicle_numbers_by_owner("1")
    assert exc.value.status_code == 502


@pytest.mark.parametrize("status_code,expected", [(200, True), (404, False)])
def test_vehicle_exists(monkeypatch, status_code, expected):
    """vehicle_exists is True for 200 and False for 404."""
    def fake_get(url, headers, timeout):
        """
        Purpose:
            Answer with the status code under test.

        Inputs:
            url:
                The URL the client requested.

            headers:
                The headers it sent.

            timeout:
                Its timeout (ignored).

        Process:
            1. Check the URL and the service role header.
            2. Answer with the status code under test.

        Output:
            A response with the status code under test.
        """
        assert url == "http://vehicles/vehicles/TN01AA0001" and headers["X-User-Role"] == "service"
        return httpx.Response(status_code, json={}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    assert VehicleServiceClient(base_url="http://vehicles").vehicle_exists("TN01AA0001") is expected


def test_vehicle_exists_server_error_is_502(monkeypatch):
    """A user service 500 becomes 502, never 'not registered'."""
    monkeypatch.setattr(httpx, "get", lambda url, headers, timeout: httpx.Response(
        500, request=httpx.Request("GET", url)))
    with pytest.raises(HTTPException) as exc:
        VehicleServiceClient(base_url="http://vehicles").vehicle_exists("TN01AA0001")
    assert exc.value.status_code == 502


def test_duplicate_event_is_skipped():
    """The same event delivered twice is stored once."""
    dao = FakeDAO()
    service = ViolationService(dao, FakeVehicleClient())
    assert service.add_violation(ViolationEvent(**event())) is not None
    assert service.add_violation(ViolationEvent(**event())) is None  # same evidence_url
    assert len(dao.violations) == 1


def test_concurrent_confirm_keeps_first_plate():
    """Two verifiers confirm at once: the second insert loses, the first plate stands."""
    dao = FakeDAO()
    service = ViolationService(dao, FakeVehicleClient())
    service.add_violation(ViolationEvent(**event()))
    dao.challan_exists = lambda violation_id: False  # both requests passed the check before either inserted
    service.update_violation_status(1, "confirmed", "TN01AA0001")
    result = service.update_violation_status(1, "confirmed", "TN02BB0002")
    assert len(dao.challans) == 1 and result.vehicle_number == "TN01AA0001"
