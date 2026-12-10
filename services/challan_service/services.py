"""
MODULE: services.py

Purpose:
    Business logic of the challan service: violations, review decisions, challans.

    Flow of one violation:

        1. The inference service publishes a violation event to Kafka; the
           consumer (consumer.py) stores it with status "pending" and no plate.
        2. A verifier opens the evidence image, reads the number plate and
           confirms or rejects (human in the loop: there is no automatic plate
           reading yet).
        3. Confirming checks that the plate is a registered vehicle (the user
           service's vehicle register) and issues exactly one challan to it.

    Citizens see challans through their vehicles: the user service says which
    plates they own, and challans are matched by plate.

Responsibilities:
    - Call the user service's vehicle register directly over the private
      Docker network (VehicleServiceClient).
    - Read issued challans (ChallanService).
    - Store violations and apply verifiers' decisions (ViolationService).
"""

import logging
import os
from datetime import datetime

import httpx
from fastapi import HTTPException, status

from dao import DataAccessObject
from schemas import Challan, Violation, ViolationEvent

logger = logging.getLogger(__name__)

# Fine per violation type, in rupees.
FINE_AMOUNTS = {"no_helmet": 1000.0}
DEFAULT_FINE = 500.0  # any violation type without its own amount


class VehicleServiceClient:
    """
    Purpose:
        Call the user service's vehicle register directly over the private
        Docker network.

        Service-to-service calls skip the gateway (there is no user cookie to
        check). The client sends X-User-Role: service, which the user service's
        require_roles() accepts on the vehicle routes.

    Attributes:
        base_url:
            e.g. "http://user_service:8001/user_service".

        headers:
            The identity headers sent with every call.

    Main operations:
        - get_vehicle_numbers_by_owner(): return the plates of every vehicle a
          citizen owns.
        - vehicle_exists(): return True when the plate belongs to a registered
          vehicle.

    Lifecycle:
        Created per request by the route dependencies (and once by the
        consumer) and passed into the services. It holds only the URL and
        headers; each call opens and closes its own HTTP connection.
    """

    def __init__(self, base_url: str | None = None):
        """
        Purpose:
            Build the client from USER_SERVICE_HOST/PORT unless base_url is
            given.

        Inputs:
            base_url:
                Overrides the URL (used by tests).

        Process:
            1. Read USER_SERVICE_HOST and USER_SERVICE_PORT (localhost:8001
               by default).
            2. Build the base URL unless one was given.
            3. Prepare the service identity headers.

        Output:
            None.
        """
        port = os.getenv("USER_SERVICE_PORT", "8001")
        host = os.getenv("USER_SERVICE_HOST", "localhost")  # container name in Docker
        self.base_url = base_url or f"http://{host}:{port}/user_service"
        self.headers = {"X-User-Id": "challan_service", "X-User-Role": "service"}

    def get_vehicle_numbers_by_owner(self, citizen_id: str) -> list[str]:
        """
        Purpose:
            Return the plates of every vehicle a citizen owns.

        Inputs:
            citizen_id:
                The citizen's ID (their user_id in the JWT).

        Process:
            1. GET /vehicles/by_owner/{citizen_id} with the service headers (10
               s timeout).
            2. Raise 502 if the call fails or returns an error status.
            3. Return the plate of each vehicle in the response.

        Output:
            Plate numbers, possibly an empty list.

            Errors:
                HTTPException: 502 when the user service fails or is down.
        """
        try:
            response = httpx.get(f"{self.base_url}/vehicles/by_owner/{citizen_id}", headers=self.headers, timeout=10.0)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("User service (vehicles) request failed: %s", exc)
            raise HTTPException(status_code=502, detail="Vehicle register unavailable") from exc
        return [vehicle["vehicle_number"] for vehicle in response.json()]

    def vehicle_exists(self, vehicle_number: str) -> bool:
        """
        Purpose:
            Return True when the plate belongs to a registered vehicle.

        Inputs:
            vehicle_number:
                A normalized plate, e.g. "TN09AB1234".

        Process:
            1. GET /vehicles/{vehicle_number} with the service headers (10 s
               timeout).
            2. Return False for 404.
            3. Raise 502 for any other error or failure; otherwise return True.

        Output:
            True when registered, False when the user service answers 404.

            Errors:
                HTTPException: 502 for any other failure, so a user service
                    outage is never mistaken for "not registered".
        """
        try:
            response = httpx.get(f"{self.base_url}/vehicles/{vehicle_number}", headers=self.headers, timeout=10.0)
            if response.status_code == 404:
                return False
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("User service (vehicles) request failed: %s", exc)
            raise HTTPException(status_code=502, detail="Vehicle register unavailable") from exc
        return True


class ChallanService:
    """
    Purpose:
        Read issued challans.

    Attributes:
        dao:
            Reads the challans table.

        vehicle_client:
            Finds which plates a citizen owns.

    Main operations:
        - get_all_challans(): return every challan, newest first (staff view).
        - get_challans_for_citizen(): return the challans issued to any vehicle
          the citizen owns.

    Lifecycle:
        Created per request by get_challan_service() (or by tests with fakes),
        used by one route handler, then discarded. It keeps no state between
        requests.
    """

    def __init__(self, dao: DataAccessObject, vehicle_client: VehicleServiceClient):
        """
        Purpose:
            Store the collaborators the service reads challans and vehicles
            through.

        Inputs:
            dao:
                A DataAccessObject, or a fake in tests.

            vehicle_client:
                A VehicleServiceClient, or a fake in tests.

        Process:
            1. Keep both on self.

        Output:
            None.
        """
        self.dao = dao
        self.vehicle_client = vehicle_client

    def get_all_challans(self) -> list[Challan]:
        """
        Purpose:
            Return every challan, newest first (staff view).

        Inputs:
            None.

        Process:
            1. Read every challan row through the DAO.
            2. Convert each into the Challan schema.

        Output:
            Every challan, newest first (staff view).
        """
        return [Challan.model_validate(c) for c in self.dao.get_all_challans()]

    def get_challans_for_citizen(self, citizen_id: str) -> list[Challan]:
        """
        Purpose:
            Return the challans issued to any vehicle the citizen owns.

        Inputs:
            citizen_id:
                The citizen's ID.

        Process:
            1. Ask the user service which plates the citizen owns.
            2. Read the challans issued to those plates.
            3. Convert each into the Challan schema.

        Output:
            Their challans, possibly an empty list.
        """
        vehicle_numbers = self.vehicle_client.get_vehicle_numbers_by_owner(citizen_id)
        return [Challan.model_validate(c) for c in self.dao.get_challans_by_vehicle_numbers(vehicle_numbers)]


class ViolationService:
    """
    Purpose:
        Store violations and apply verifiers' decisions.

    Attributes:
        dao:
            Reads and writes violations and challans.

        vehicle_client:
            Checks the plate a verifier enters.

    Main operations:
        - get_all_violations(): return every violation, newest first (the staff
          review queue).
        - add_violation(): store a violation from a Kafka event, as "pending"
          with no plate yet.
        - update_violation_status(): record a verifier's decision on a
          violation.

    Lifecycle:
        Created per request by get_violation_service() and once by the Kafka
        consumer (or by tests with fakes). It keeps no state between calls.
    """

    def __init__(self, dao: DataAccessObject, vehicle_client: VehicleServiceClient):
        """
        Purpose:
            Store the collaborators the service reads and writes through.

        Inputs:
            dao:
                A DataAccessObject, or a fake in tests.

            vehicle_client:
                A VehicleServiceClient, or a fake in tests.

        Process:
            1. Keep both on self.

        Output:
            None.
        """
        self.dao = dao
        self.vehicle_client = vehicle_client

    def get_all_violations(self) -> list[Violation]:
        """
        Purpose:
            Return every violation, newest first (the staff review queue).

        Inputs:
            None.

        Process:
            1. Read every violation row through the DAO.
            2. Convert each into the Violation schema.

        Output:
            Every violation, newest first (the staff review queue).
        """
        return [Violation.model_validate(v) for v in self.dao.get_all_violations()]

    def add_violation(self, event: ViolationEvent) -> Violation | None:
        """
        Purpose:
            Store a violation from a Kafka event, as "pending" with no plate yet.

        Inputs:
            event:
                The validated event from the inference service.

        Process:
            1. Insert the event's fields with status pending.
            2. Return the stored violation, or None when the DAO reports a
               duplicate.

        Output:
            The stored violation, or None when it was already stored (Kafka
            delivered the same event twice; its evidence_url is unique).
        """
        violation = self.dao.add_violation(**event.model_dump(), status="pending")
        return Violation.model_validate(violation) if violation else None

    def update_violation_status(self, violation_id: int, new_status: str,
                                vehicle_number: str | None = None) -> Violation:
        """
        Purpose:
            Record a verifier's decision on a violation.

        Inputs:
            violation_id:
                The violation being reviewed.

            new_status:
                "confirmed", "rejected" or "pending" (reopen).

            vehicle_number:
                The plate the verifier read from the evidence image, already
                normalized. Required (by the schema) when confirming; ignored
                otherwise.

        Process:
            1. The violation must exist.
            2. Once a challan exists the decision is final: confirming again is a
               no-op, anything else is refused.
            3. Reject or reopen: only the status changes.
            4. Confirm: the typed plate must be a real registered vehicle.
            5. Insert the challan first: if a concurrent confirm already issued one,
               the unique violation_id makes this a no-op and we return that result
               instead of overwriting the plate the other verifier entered.
            6. Only the verifier whose challan was stored writes the plate.

        Output:
            The updated violation. Confirming an already-confirmed violation
            returns it unchanged (safe to retry).

            Errors:
                HTTPException: 404 unknown violation; 409 changing the status of
                    a violation that already has a challan (the fine stands);
                    400 plate not registered; 502 user service down.
        """
        # 1. The violation must exist.
        violation = self.dao.get_violation(violation_id)
        if violation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Violation not found")

        # 2. Once a challan exists the decision is final: confirming again is a
        # no-op, anything else is refused.
        if self.dao.challan_exists(violation_id):
            if new_status == "confirmed":
                return Violation.model_validate(violation)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Challan already issued for this violation")

        # 3. Reject or reopen: only the status changes.
        if new_status != "confirmed":
            return Violation.model_validate(self.dao.update_violation(violation_id, status=new_status))

        # 4. Confirm: the typed plate must be a real registered vehicle.
        if not self.vehicle_client.vehicle_exists(vehicle_number):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"Vehicle {vehicle_number} is not registered")

        # 5. Insert the challan first: if a concurrent confirm already issued one,
        # the unique violation_id makes this a no-op and we return that result
        # instead of overwriting the plate the other verifier entered.
        challan = self.dao.add_challan(
            violation_id=violation_id,
            vehicle_number=vehicle_number,
            fine_amount=FINE_AMOUNTS.get(violation.violation_type, DEFAULT_FINE),
            issued_at=datetime.now(),
        )
        if challan is None:
            return Violation.model_validate(self.dao.get_violation(violation_id))

        # 6. Only the verifier whose challan was stored writes the plate.
        violation = self.dao.update_violation(violation_id, status="confirmed", vehicle_number=vehicle_number)
        logger.info("Challan issued for violation %s to %s", violation_id, vehicle_number)
        return Violation.model_validate(violation)
