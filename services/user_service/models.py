"""
MODULE: models.py

Purpose:
    Database tables of the user service: citizens, staff_users and vehicles.

    Citizens sign in with their driving licence number; staff (admins and
    validators) sign in with email and password. The two are separate tables, so
    the role in the JWT tells which table a user_id belongs to. Vehicles belong
    to citizens, so they live in the same database with a real foreign key.

Responsibilities:
    - A registered citizen who can view their own challans (Citizen).
    - A staff account: an admin or a validator (verifies violations)
      (StaffUser).
    - A registered vehicle owned by a citizen (Vehicle).
"""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.sql import func

from database import Base


class Citizen(Base):
    """
    Purpose:
        A registered citizen who can view their own challans.

    Attributes:
        citizen_id:
            Primary key; the user_id in a citizen's JWT.

        name:
            Full name.

        email:
            Unique email address.

        driving_license_number:
            Unique licence number, used to sign in.

        created_at:
            When the record was created (set by the database).

    Main operations:
        None: it only holds data.

    Lifecycle:
        Instances are created and read through the DAO; SQLAlchemy maps each
        one to a row of this table and the session that loaded it is closed
        before it is returned.
    """

    __tablename__ = "citizens"

    citizen_id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    driving_license_number = Column(String, unique=True, nullable=False)
    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),  # filled in by Postgres, not by Python
    )


class StaffUser(Base):
    """
    Purpose:
        A staff account: an admin or a validator (verifies violations).

    Attributes:
        staff_user_id:
            Primary key; the user_id in a staff member's JWT.

        name:
            Full name.

        email:
            Unique login email.

        password_hash:
            bcrypt hash of the password (never the password).

        role:
            "admin" or "validator"; copied into the JWT at login.

        created_at:
            When the account was created (set by the database).

    Main operations:
        None: it only holds data.

    Lifecycle:
        Instances are created and read through the DAO; SQLAlchemy maps each
        one to a row of this table and the session that loaded it is closed
        before it is returned.
    """

    __tablename__ = "staff_users"

    staff_user_id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)
    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),  # filled in by Postgres, not by Python
    )


class Vehicle(Base):
    """
    Purpose:
        A registered vehicle owned by a citizen.

    Attributes:
        vehicle_id:
            Primary key.

        vehicle_number:
            Registration number, e.g. TN09AB1234 (unique, stored uppercase
            without spaces).

        owner_citizen_id:
            The owner: a foreign key to citizens.citizen_id, so a vehicle can
            never point at a citizen who does not exist.

        created_at:
            Registration time (set by the database).

    Main operations:
        None: it only holds data.

    Lifecycle:
        Instances are created and read through the DAO; SQLAlchemy maps each
        one to a row of this table and the session that loaded it is closed
        before it is returned.
    """

    __tablename__ = "vehicles"

    vehicle_id = Column(Integer, primary_key=True)
    vehicle_number = Column(String, unique=True, nullable=False)
    owner_citizen_id = Column(Integer, ForeignKey("citizens.citizen_id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
