"""
MODULE: services.py

Purpose:
    Business logic of the user service: check credentials, issue tokens and
    read the vehicle register.

    Routes call UserService or VehicleService; both read through the DAO.
    UserService signs tokens with utils/jwt_auth.py. Every login failure raises
    the same 401 "Invalid credentials", so a caller cannot tell which part was
    wrong.

Responsibilities:
    - Authenticate citizens and staff and create their JWTs (UserService).
    - Read operations on registered vehicles (VehicleService).
"""

from fastapi import HTTPException, status

from dao import DataAccessObject
from models import Citizen, StaffUser
from schemas import UserJWT, Vehicle

from utils.security import DUMMY_PASSWORD_HASH, verify_password
from utils.jwt_auth import create_access_token


class UserService:
    """
    Purpose:
        Authenticate citizens and staff and create their JWTs.

    Attributes:
        dao:
            Reads citizen and staff records from the database. Injected so tests
            can pass a fake instead of a real database.

    Main operations:
        - login_citizen_service(): sign a citizen in by driving licence number.
        - login_staff_service(): sign a staff member in by email and password.

    Lifecycle:
        Created per request by get_user_service() (or by tests with a fake
        DAO), used by one route handler, then discarded. It keeps no state
        between requests.
    """

    def __init__(self, dao: DataAccessObject):
        """
        Purpose:
            Store the data access object the service reads users through.

        Inputs:
            dao:
                A DataAccessObject, or a fake with the same methods in tests.

        Process:
            1. Keep the DAO on self.dao.

        Output:
            None.
        """
        self.dao = dao

    def login_citizen_service(self, driving_license_number: str) -> tuple[str, UserJWT]:
        """
        Purpose:
            Sign a citizen in by driving licence number.

        Inputs:
            driving_license_number:
                The licence number the citizen typed (already normalized by the
                schema).

        Process:
            1. Look up the citizen by licence number.
            2. Raise 401 if there is none.
            3. Build the identity (citizen_id, role citizen).
            4. Sign a JWT carrying that identity.

        Output:
            (token, identity): the signed JWT and the identity it carries.

            Errors:
                HTTPException: 401 when no citizen has that licence number.
        """
        citizen: Citizen = self.dao.get_citizen_by_driving_license(
            driving_license_number
        )

        if citizen is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
            )

        # The token carries only the ID and role; every service authorizes
        # from these two claims.
        user_data = UserJWT(
            user_id=str(citizen.citizen_id),
            role="citizen",
        )

        token = create_access_token(data=user_data.model_dump())
        return token, user_data

    def login_staff_service(self, email: str, password: str) -> tuple[str, UserJWT]:
        """
        Purpose:
            Sign a staff member in by email and password.

        Inputs:
            email:
                The staff account's email.

            password:
                The password typed at login.

        Process:
            1. Look up the staff account by email.
            2. Verify the password against its hash, or against a dummy hash
               when the email is unknown, so both cases take the same time.
            3. Raise 401 if the account is missing or the password is wrong.
            4. Build the identity (staff_user_id and the account's role) and
               sign a JWT.

        Output:
            (token, identity): the signed JWT and the identity it carries;
            the role is the account's role (admin or validator).

            Errors:
                HTTPException: 401 for an unknown email or a wrong password.
        """
        staff_user: StaffUser = self.dao.get_staff_user_by_email(email)

        # Always run one bcrypt check (against a dummy hash for unknown emails)
        # so the response time is the same whether or not the email exists.
        password_hash = staff_user.password_hash if staff_user else DUMMY_PASSWORD_HASH
        password_ok = verify_password(password, password_hash)
        if staff_user is None or not password_ok:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
            )

        user_data = UserJWT(
            user_id=str(staff_user.staff_user_id),
            role=staff_user.role,
        )

        token = create_access_token(data=user_data.model_dump())
        return token, user_data


class VehicleService:
    """
    Purpose:
        Read operations on registered vehicles.

    Attributes:
        dao:
            Reads the vehicles table. Injected so tests can pass a fake.

    Main operations:
        - get_all_vehicles(): return every registered vehicle.
        - get_vehicles_by_owner(): return the vehicles owned by one citizen.
        - get_vehicle(): return one vehicle by number plate.

    Lifecycle:
        Created per request by get_vehicle_service() (or by tests with a fake
        DAO), used by one route handler, then discarded. It keeps no state
        between requests.
    """

    def __init__(self, dao: DataAccessObject):
        """
        Purpose:
            Store the data access object the service reads vehicles through.

        Inputs:
            dao:
                A DataAccessObject, or a fake with the same methods in tests.

        Process:
            1. Keep the DAO on self.dao.

        Output:
            None.
        """
        self.dao = dao

    def get_all_vehicles(self) -> list[Vehicle]:
        """
        Purpose:
            Return every registered vehicle.

        Inputs:
            None.

        Process:
            1. Read every vehicle row through the DAO.
            2. Convert each row into the Vehicle schema.

        Output:
            All vehicles, ordered by ID.
        """
        return [Vehicle.model_validate(v) for v in self.dao.get_all_vehicles()]

    def get_vehicles_by_owner(self, citizen_id: int) -> list[Vehicle]:
        """
        Purpose:
            Return the vehicles owned by one citizen.

        Inputs:
            citizen_id:
                The owner's citizen_id.

        Process:
            1. Read the owner's vehicle rows through the DAO.
            2. Convert each row into the Vehicle schema.

        Output:
            The citizen's vehicles (possibly an empty list).
        """
        return [Vehicle.model_validate(v) for v in self.dao.get_vehicles_by_owner(citizen_id)]

    def get_vehicle(self, vehicle_number: str) -> Vehicle:
        """
        Purpose:
            Return one vehicle by number plate.

            The plate is normalized the same way the challan service stores it
            (uppercase, no spaces or dashes), so "tn 09-ab 1234" finds TN09AB1234.

        Inputs:
            vehicle_number:
                The plate as typed.

        Process:
            1. Normalize the plate: uppercase, no spaces or dashes.
            2. Look it up through the DAO.
            3. Raise 404 if there is no such vehicle, otherwise return it as a
               Vehicle.

        Output:
            The vehicle.

            Errors:
                HTTPException: 404 when no vehicle has that plate.
        """
        number = vehicle_number.upper().replace(" ", "").replace("-", "")
        vehicle = self.dao.get_vehicle_by_number(number)
        if vehicle is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
        return Vehicle.model_validate(vehicle)
