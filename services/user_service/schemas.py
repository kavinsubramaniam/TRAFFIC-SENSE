"""
MODULE: schemas.py

Purpose:
    Request, token and response shapes of the user service (Pydantic).

    FastAPI validates every request body against these models and answers 422
    with the details when a field is missing or invalid.

Responsibilities:
    - Body of POST /user_service/login (CitizenLoginSchema).
    - Body of POST /user_service/staff/login (StaffLoginSchema).
    - The identity carried inside a JWT and returned by the login routes
      (UserJWT).
    - A vehicle as returned by the API (Vehicle).
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class CitizenLoginSchema(BaseModel):
    """
    Purpose:
        Body of POST /user_service/login.

    Attributes:
        driving_license_number:
            The citizen's licence number (5-30 chars).

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    driving_license_number: str = Field(
        min_length=5,
        max_length=30,
    )


class StaffLoginSchema(BaseModel):
    """
    Purpose:
        Body of POST /user_service/staff/login.

    Attributes:
        email:
            The staff account's email (format checked by EmailStr).

        password:
            The password typed at login.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    email: EmailStr
    password: str = Field(min_length=1)


class UserJWT(BaseModel):
    """
    Purpose:
        The identity carried inside a JWT and returned by the login routes.

    Attributes:
        user_id:
            citizen_id for citizens, staff_user_id for staff. The role says
            which table it belongs to.

        role:
            "citizen", "admin" or "validator".

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Pydantic when data is validated (a request body, a Kafka
        message or a database row) and discarded once the request or message is
        handled.
    """

    user_id: str
    role: str


class Vehicle(BaseModel):
    """
    Purpose:
        A vehicle as returned by the API.

        from_attributes=True lets Vehicle.model_validate() read an ORM row
        directly.

    Attributes:
        vehicle_id:
            Primary key.

        vehicle_number:
            Registration number, e.g. TN09AB1234.

        owner_citizen_id:
            The owner's citizen_id.

        created_at:
            Registration time.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by VehicleService from a database row and discarded once the
        response is sent.
    """

    vehicle_id: int
    vehicle_number: str
    owner_citizen_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
