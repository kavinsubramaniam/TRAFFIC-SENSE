"""
MODULE: schemas.py

Purpose:
    Request, response and Kafka event shapes of the challan service (Pydantic).

    FastAPI validates request bodies against these models and answers 422 with
    the details when something is wrong. The consumer validates Kafka messages
    against ViolationEvent the same way.

Responsibilities:
    - A message on the violation_events Kafka topic, sent by the inference
      service (ViolationEvent).
    - A stored violation as returned by the API (the event plus ID and
      status) (Violation).
    - An issued fine as returned by the API (Challan).
    - Body of PUT /challan_service/violation_status (ViolationStatusUpdate).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

# The statuses a verifier can set; any other value is refused with 422.
ViolationStatus = Literal["pending", "confirmed", "rejected"]


class ViolationEvent(BaseModel):
    """
    Purpose:
        A message on the violation_events Kafka topic, sent by the inference service.

        Must match ViolationEvent in inference_service/schemas.py.

    Attributes:
        vehicle_number:
            Always None today: the pipeline does not read plates.

        violation_type:
            e.g. "no_helmet".

        source:
            The uploaded video's file name.

        evidence_url:
            Object name of the evidence image in MinIO.

        confidence_score:
            The model's confidence (0-1).

        timestamp:
            When it was detected.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    vehicle_number: str | None = None   # None: the pipeline does not read plates
    violation_type: str
    source: str
    evidence_url: str
    confidence_score: float
    timestamp: datetime


class Violation(ViolationEvent):
    """
    Purpose:
        A stored violation as returned by the API (the event plus ID and status).

    Attributes:
        (inherited):
            Every ViolationEvent field: type, plate (None until the verifier
            enters it), source, evidence URL, confidence and time.
        violation_id:
            Primary key.
        status:
            pending, confirmed or rejected.
        model_config:
            from_attributes=True, so it can be built from an ORM row.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    violation_id: int
    status: str

    model_config = ConfigDict(from_attributes=True)


class Challan(BaseModel):
    """
    Purpose:
        An issued fine as returned by the API.

    Attributes:
        challan_id:
            Primary key.
        violation_id:
            The confirmed violation it was issued for.
        vehicle_number:
            The plate it was issued to.
        fine_amount:
            The fine in rupees.
        issued_at:
            When it was issued.
        model_config:
            from_attributes=True, so it can be built from an ORM row.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    challan_id: int
    violation_id: int
    vehicle_number: str
    fine_amount: float
    issued_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ViolationStatusUpdate(BaseModel):
    """
    Purpose:
        Body of PUT /challan_service/violation_status.

        An unknown status, or confirming without a plate, is answered with 422.

    Attributes:
        violation_id:
            The violation being reviewed.

        new_status:
            "pending", "confirmed" or "rejected".

        vehicle_number:
            The plate read from the evidence image; required when confirming.

    Main operations:
        - normalize_plate(): normalize a typed plate: 'tn 01-ab 1234' ->
          'TN01AB1234'; blank -> None.
        - plate_required_to_confirm(): refuse a confirm without a plate (runs
          after the field validators).

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    violation_id: int
    new_status: ViolationStatus
    vehicle_number: str | None = None   # required when confirming (read from the evidence)

    @field_validator("vehicle_number")
    @classmethod
    def normalize_plate(cls, value: str | None) -> str | None:
        """
        Purpose:
            Normalize a typed plate: 'tn 01-ab 1234' -> 'TN01AB1234'; blank -> None.

            The user service stores plates the same way, so lookups match.

        Inputs:
            value:
                The plate as typed, or None.

        Process:
            1. Return None for a missing plate.
            2. Uppercase it and remove spaces and dashes.
            3. Return None if nothing is left.

        Output:
            The normalized plate, or None.
        """
        if value is None:
            return None
        return value.upper().replace(" ", "").replace("-", "") or None

    @model_validator(mode="after")
    def plate_required_to_confirm(self):
        """
        Purpose:
            Refuse a confirm without a plate (runs after the field validators).

        Inputs:
            None.

        Process:
            1. Raise ValueError when the status is confirmed and there is no
               plate.
            2. Otherwise return the model unchanged.

        Output:
            The model, unchanged.

            Errors:
                ValueError when confirming without a plate.

            Errors:
                ValueError: Turned into a 422 response by FastAPI.
        """
        if self.new_status == "confirmed" and not self.vehicle_number:
            raise ValueError("vehicle_number is required to confirm a violation")
        return self
