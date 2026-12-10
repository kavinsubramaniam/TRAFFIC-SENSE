"""
MODULE: conftest.py

Purpose:
    User service test setup: test settings and a fake DAO (no database needed).

    The environment variables are set before app is imported, because
    database.py and utils/jwt_auth.py read and check them at import time.

Responsibilities:
    - Set test settings before the app is imported.
    - Provide fake vehicle rows (Row).
    - Provide a fake DAO with one citizen, one admin and three vehicles
      (FakeDAO).
    - Provide a test client whose services use the fake, and gateway-style
      identity headers (client, as_user).
"""

import os
from datetime import datetime
from types import SimpleNamespace

os.environ.update({
    "USER_SERVICE_DB_URL": "postgresql://test:test@localhost:5432/test",
    "SECRET_KEY": "test-secret-key-that-is-long-enough-123",
    "ALGORITHM": "HS256",
    "JWT_ISSUER": "trafficsense-user-service",
    "JWT_AUDIENCE": "trafficsense-api-gateway",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "60",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402
from routes import get_user_service, get_vehicle_service  # noqa: E402
from services import UserService, VehicleService  # noqa: E402
from utils.security import hash_password  # noqa: E402

PASSWORD_HASH = hash_password("password123")


class Row:
    """
    Purpose:
        A fake vehicle row with the same attributes as the ORM model.

    Attributes:
        vehicle_id / vehicle_number / owner_citizen_id:
            The vehicle's ID, plate and owner.

        created_at:
            A fixed registration date.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Three rows are created once, when FakeDAO's class body runs, and
        shared read-only by every test.
    """

    def __init__(self, vehicle_id, number, owner):
        """
        Purpose:
            Create a fake vehicle row.

        Inputs:
            vehicle_id:
                Primary key.

            number:
                The plate.

            owner:
                The owner's citizen_id.

        Process:
            1. Store the ID, plate and owner.
            2. Set a fixed created_at date.

        Output:
            None.
        """
        self.vehicle_id, self.vehicle_number, self.owner_citizen_id = vehicle_id, number, owner
        self.created_at = datetime(2026, 1, 1)


class FakeDAO:
    """
    Purpose:
        Stands in for DataAccessObject: one citizen, one admin and three
        vehicles.

        Citizen: licence AB123456, citizen_id 3.
        Admin: admin@trafficsense.in / password123, staff_user_id 1.
        Vehicles: citizen 1 owns TN01AA0001 and TN01AA0002; citizen 2 owns
        TN02BB0003.

    Attributes:
        rows:
            The three test vehicles (shared by all tests). The citizen and
            admin are hard-coded in the methods.

    Main operations:
        - get_citizen_by_driving_license(): return the test citizen for
          AB123456, otherwise None.
        - get_staff_user_by_email(): return the test admin for
          admin@trafficsense.in, otherwise None.
        - get_all_vehicles(): return all three test vehicles.
        - get_vehicles_by_owner(): return the test vehicles owned by
          citizen_id.
        - get_vehicle_by_number(): return the test vehicle with this plate, or
          None.

    Lifecycle:
        Created inside the client fixture's dependency overrides for each
        request; it has no per-instance state, so every test sees the same
        data.
    """

    rows = [Row(1, "TN01AA0001", 1), Row(2, "TN01AA0002", 1), Row(3, "TN02BB0003", 2)]

    def get_citizen_by_driving_license(self, number):
        """
        Purpose:
            Return the test citizen for AB123456, otherwise None.

        Inputs:
            number:
                The licence number to look up.

        Process:
            1. Return a citizen with citizen_id 3 for AB123456, otherwise None.

        Output:
            The citizen, or None.
        """
        return SimpleNamespace(citizen_id=3) if number == "AB123456" else None

    def get_staff_user_by_email(self, email):
        """
        Purpose:
            Return the test admin for admin@trafficsense.in, otherwise None.

        Inputs:
            email:
                The email to look up.

        Process:
            1. Return the admin (id 1, real bcrypt hash of password123) for
               admin@trafficsense.in, otherwise None.

        Output:
            The admin, or None.
        """
        if email == "admin@trafficsense.in":
            return SimpleNamespace(staff_user_id=1, role="admin", password_hash=PASSWORD_HASH)
        return None

    def get_all_vehicles(self):
        """
        Purpose:
            Return all three test vehicles.

        Inputs:
            None.

        Process:
            1. Return the rows.

        Output:
            The three rows.
        """
        return self.rows

    def get_vehicles_by_owner(self, citizen_id):
        """
        Purpose:
            Return the test vehicles owned by citizen_id.

        Inputs:
            citizen_id:
                The owner to filter by.

        Process:
            1. Return the rows whose owner_citizen_id matches.

        Output:
            The matching rows.
        """
        return [r for r in self.rows if r.owner_citizen_id == citizen_id]

    def get_vehicle_by_number(self, number):
        """
        Purpose:
            Return the test vehicle with this plate, or None.

        Inputs:
            number:
                An already normalized plate.

        Process:
            1. Return the first row with that plate, or None.

        Output:
            The row, or None.
        """
        return next((r for r in self.rows if r.vehicle_number == number), None)


@pytest.fixture
def client():
    """
    Purpose:
        Yield a test client whose UserService and VehicleService use FakeDAO.

    Inputs:
        None.

    Process:
        1. Override get_user_service and get_vehicle_service to build their
           services with FakeDAO.
        2. Yield a TestClient (the lifespan is not run, so no database is
           needed).
        3. Remove the overrides after the test.

    Output:
        The test client.
    """
    app.dependency_overrides[get_user_service] = lambda: UserService(FakeDAO())
    app.dependency_overrides[get_vehicle_service] = lambda: VehicleService(FakeDAO())
    yield TestClient(app)
    app.dependency_overrides.clear()


def as_user(role: str, user_id: str = "1") -> dict:
    """
    Purpose:
        Build the identity headers the gateway would add.

    Inputs:
        role:
            The caller's role.

        user_id:
            The caller's ID ("1" by default).

    Process:
        1. Return the X-User-Id and X-User-Role headers as a dict.

    Output:
        A headers dict.
    """
    return {"X-User-Id": user_id, "X-User-Role": role}
