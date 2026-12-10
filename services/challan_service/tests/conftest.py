"""
MODULE: conftest.py

Purpose:
    Challan service test setup: in-memory fakes, so no database, Kafka or
    user service is needed.

    CHALLAN_SERVICE_DB_URL is set before app is imported, because database.py
    reads it at import time. The engine never connects: startup is skipped.

Responsibilities:
    - Set the database URL before the app is imported.
    - Provide in-memory fakes for the DAO and the user service (FakeDAO,
      FakeVehicleClient).
    - Provide a sample event, the shared fake DAO, a test client and identity
      headers (event, dao, client, as_user).
"""

import os
from datetime import datetime
from types import SimpleNamespace

os.environ.setdefault("CHALLAN_SERVICE_DB_URL", "postgresql://test:test@localhost:5432/test")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402
from routes import get_challan_service, get_violation_service  # noqa: E402
from services import ChallanService, ViolationService  # noqa: E402


class FakeDAO:
    """
    Purpose:
        In-memory stand-in for DataAccessObject.

        It mirrors the two unique constraints of the real tables (evidence_url,
        challans.violation_id) so duplicate and concurrency behaviour can be tested.

    Attributes:
        violations:
            Stored violations by ID.
        challans:
            Stored challans in insert order.

    Main operations:
        - get_all_violations(): return every stored violation.
        - add_violation(): store a violation, or return None for a duplicate
          evidence_url.
        - get_violation(): return the violation with this ID, or None.
        - update_violation(): set the given fields on a violation and return it
          (None if unknown).
        - get_all_challans(): return every challan.
        - get_challans_by_vehicle_numbers(): return the challans issued to any
          of these plates.
        - challan_exists(): return True when this violation already has a
          challan.
        - add_challan(): store a challan, or return None when the violation
          already has one.

    Lifecycle:
        Created fresh for each test by the dao fixture and shared by every
        service the client builds during that test, so a test can inspect what
        was stored.
    """

    def __init__(self):
        """
        Purpose:
            Start with no violations and no challans.

        Inputs:
            None.

        Process:
            1. Create an empty violations dict (by ID) and an empty challans
               list.

        Output:
            None.
        """
        self.violations: dict[int, SimpleNamespace] = {}
        self.challans: list[SimpleNamespace] = []

    def get_all_violations(self):
        """
        Purpose:
            Return every stored violation.

        Inputs:
            None.

        Process:
            1. Return the stored violations as a list.

        Output:
            Every stored violation.
        """
        return list(self.violations.values())

    def add_violation(self, **fields):
        """
        Purpose:
            Store a violation, or return None for a duplicate evidence_url.

        Inputs:
            **fields:
                The violation's columns.

        Process:
            1. Return None if a violation with the same evidence_url exists
               (the unique constraint).
            2. Otherwise store it with the next ID and return it.

        Output:
            The stored row, or None for a duplicate.
        """
        if any(v.evidence_url == fields["evidence_url"] for v in self.violations.values()):
            return None
        row = SimpleNamespace(violation_id=len(self.violations) + 1, **fields)
        self.violations[row.violation_id] = row
        return row

    def get_violation(self, violation_id):
        """
        Purpose:
            Return the violation with this ID, or None.

        Inputs:
            violation_id:
                The violation's primary key.

        Process:
            1. Return the stored violation, or None.

        Output:
            The violation with this ID, or None.
        """
        return self.violations.get(violation_id)

    def update_violation(self, violation_id, **fields):
        """
        Purpose:
            Set the given fields on a violation and return it (None if unknown).

        Inputs:
            violation_id:
                The violation to change.

            **fields:
                Column values to set.

        Process:
            1. Find the violation.
            2. Set the given fields if it exists, and return it (or None).

        Output:
            The updated row, or None if the ID is unknown.
        """
        row = self.violations.get(violation_id)
        if row:
            vars(row).update(fields)
        return row

    def get_all_challans(self):
        """
        Purpose:
            Return every challan.

        Inputs:
            None.

        Process:
            1. Return the stored challans.

        Output:
            Every challan.
        """
        return self.challans

    def get_challans_by_vehicle_numbers(self, numbers):
        """
        Purpose:
            Return the challans issued to any of these plates.

        Inputs:
            numbers:
                The plates to match.

        Process:
            1. Return the challans whose plate is in the list.

        Output:
            The challans issued to any of these plates.
        """
        return [c for c in self.challans if c.vehicle_number in numbers]

    def challan_exists(self, violation_id):
        """
        Purpose:
            Return True when this violation already has a challan.

        Inputs:
            violation_id:
                The violation's primary key.

        Process:
            1. Return whether any challan has this violation_id.

        Output:
            True when this violation already has a challan.
        """
        return any(c.violation_id == violation_id for c in self.challans)

    def add_challan(self, **fields):
        """
        Purpose:
            Store a challan, or return None when the violation already has one.

        Inputs:
            **fields:
                The challan's columns.

        Process:
            1. Return None if this violation already has a challan (the unique
               constraint).
            2. Otherwise store it with the next ID and return it.

        Output:
            The stored row, or None when the violation already has a challan.
        """
        if any(c.violation_id == fields["violation_id"] for c in self.challans):  # the unique constraint
            return None
        row = SimpleNamespace(challan_id=len(self.challans) + 1, **fields)
        self.challans.append(row)
        return row


class FakeVehicleClient:
    """
    Purpose:
        Stands in for VehicleServiceClient: TN01AA0001 (citizen 1) and
        TN02BB0002 (citizen 2).

    Attributes:
        owners:
            Registered test plates -> owner citizen ID.

    Main operations:
        - get_vehicle_numbers_by_owner(): return the test plates owned by
          citizen_id.
        - vehicle_exists(): return True for the two registered test plates.

    Lifecycle:
        Created inside the client fixture's overrides for each request (or
        directly by tests); its plate table is a class attribute shared by all
        tests.
    """

    owners = {"TN01AA0001": "1", "TN02BB0002": "2"}

    def get_vehicle_numbers_by_owner(self, citizen_id):
        """
        Purpose:
            Return the test plates owned by citizen_id.

        Inputs:
            citizen_id:
                The owner to filter by.

        Process:
            1. Return the test plates owned by that citizen.

        Output:
            The test plates owned by citizen_id.
        """
        return [number for number, owner in self.owners.items() if owner == citizen_id]

    def vehicle_exists(self, vehicle_number):
        """
        Purpose:
            Return True for the two registered test plates.

        Inputs:
            vehicle_number:
                A normalized plate.

        Process:
            1. Return whether it is one of the two test plates.

        Output:
            True for the two registered test plates.
        """
        return vehicle_number in self.owners


def event(**overrides) -> dict:
    """
    Purpose:
        Return a valid violation event as a dict.

    Inputs:
        **overrides:
            Fields to change, e.g. evidence_url=... for a second event.

    Process:
        1. Build a valid no_helmet event.
        2. Apply the overrides and return it.

    Output:
        A valid violation event as a dict.
    """
    data = dict(violation_type="no_helmet", source="video119.mp4",
                evidence_url="http://minio/traffic-data/evidence/a.jpg", confidence_score=0.9,
                timestamp=datetime(2026, 1, 1, 10, 0))
    data.update(overrides)
    return data


@pytest.fixture
def dao():
    """
    Purpose:
        Return a fresh, empty FakeDAO (shared with the client fixture).

    Inputs:
        None.

    Process:
        1. Return a new, empty FakeDAO.

    Output:
        A fresh, empty FakeDAO (shared with the client fixture).
    """
    return FakeDAO()


@pytest.fixture
def client(dao):
    """
    Purpose:
        Yield a test client whose services use the fakes.

    Inputs:
        dao:
            The test's FakeDAO, shared with the services.

    Process:
        1. Override both service dependencies to use the fake DAO and fake
           vehicle client.
        2. Yield a TestClient (the lifespan is not run, so no database is
           needed).
        3. Remove the overrides after the test.

    Output:
        Yields the test client.
    """
    app.dependency_overrides[get_violation_service] = lambda: ViolationService(dao, FakeVehicleClient())
    app.dependency_overrides[get_challan_service] = lambda: ChallanService(dao, FakeVehicleClient())
    yield TestClient(app)
    app.dependency_overrides.clear()


def as_user(role: str, user_id: str = "1") -> dict:
    """
    Purpose:
        Return the identity headers the gateway would add after verifying a cookie.

    Inputs:
        role:
            X-User-Role value.

        user_id:
            X-User-Id value.

    Process:
        1. Return the X-User-Id and X-User-Role headers as a dict.

    Output:
        The identity headers the gateway would add after verifying a cookie.
    """
    return {"X-User-Id": user_id, "X-User-Role": role}
