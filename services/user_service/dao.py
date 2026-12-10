"""
MODULE: dao.py

Purpose:
    Database reads for the user service (the data access layer).

    UserService and VehicleService call these methods and never touch
    SQLAlchemy directly, so tests can swap this class for a fake with the same
    method names.

Responsibilities:
    - Look up citizens, staff accounts and vehicles (DataAccessObject).
"""

from sqlalchemy.orm import sessionmaker

from database import engine
from models import Citizen, StaffUser, Vehicle

# Session factory. autoflush=False: nothing is sent to the database until an
# explicit commit or query, which keeps each method's effect predictable.
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class DataAccessObject:
    """
    Purpose:
        Look up citizens, staff accounts and vehicles.

        Each method opens its own short session and closes it before returning,
        so no connection is held between requests.

    Attributes:
        None:
            No state; every method opens its own database session.

    Main operations:
        - get_citizen_by_driving_license(): find a citizen by driving licence
          number.
        - get_staff_user_by_email(): find a staff account by email.
        - get_all_vehicles(): return every vehicle, ordered by vehicle_id.
        - get_vehicles_by_owner(): return the vehicles a citizen owns.
        - get_vehicle_by_number(): return the vehicle with this exact plate, or
          None.

    Lifecycle:
        Created per request by get_user_service() or get_vehicle_service() and
        passed to that service. It holds no state; each method opens a session, runs one query and closes
        the session before returning.
    """

    def get_citizen_by_driving_license(
        self,
        driving_license_number: str,
    ) -> Citizen | None:
        """
        Purpose:
            Find a citizen by driving licence number.

        Inputs:
            driving_license_number:
                The licence number (unique per citizen).

        Process:
            1. Open a session.
            2. Query citizens for the licence number and return the first match
               or None.
            3. Close the session.

        Output:
            The Citizen, or None when no citizen has that number.
        """
        with SessionLocal() as session:
            return (
                session.query(Citizen)
                .filter(
                    Citizen.driving_license_number == driving_license_number
                )
                .first()
            )

    def get_staff_user_by_email(
        self,
        email: str,
    ) -> StaffUser | None:
        """
        Purpose:
            Find a staff account by email.

        Inputs:
            email:
                The login email (unique per staff account).

        Process:
            1. Open a session.
            2. Query staff_users for the email and return the first match or
               None.
            3. Close the session.

        Output:
            The StaffUser, or None when no account has that email.
        """
        with SessionLocal() as session:
            return (
                session.query(StaffUser)
                .filter(StaffUser.email == email)
                .first()
            )

    def get_all_vehicles(self) -> list[Vehicle]:
        """
        Purpose:
            Return every vehicle, ordered by vehicle_id.

        Inputs:
            None.

        Process:
            1. Open a session.
            2. Query every vehicle ordered by vehicle_id.
            3. Close the session and return the rows.

        Output:
            All vehicle rows.
        """
        with SessionLocal() as session:
            return session.query(Vehicle).order_by(Vehicle.vehicle_id).all()

    def get_vehicles_by_owner(self, citizen_id: int) -> list[Vehicle]:
        """
        Purpose:
            Return the vehicles whose owner_citizen_id is citizen_id.

        Inputs:
            citizen_id:
                The owner's citizen_id.

        Process:
            1. Open a session.
            2. Query the vehicles whose owner_citizen_id matches.
            3. Close the session and return the rows.

        Output:
            The citizen's vehicle rows (possibly an empty list).
        """
        with SessionLocal() as session:
            return session.query(Vehicle).filter(Vehicle.owner_citizen_id == citizen_id).all()

    def get_vehicle_by_number(self, vehicle_number: str) -> Vehicle | None:
        """
        Purpose:
            Return the vehicle with this exact plate, or None.

        Inputs:
            vehicle_number:
                An already normalized plate, e.g. "TN09AB1234".

        Process:
            1. Open a session.
            2. Query the vehicle with this exact plate.
            3. Close the session.

        Output:
            The vehicle row, or None when the plate is not registered.
        """
        with SessionLocal() as session:
            return session.query(Vehicle).filter(Vehicle.vehicle_number == vehicle_number).first()
