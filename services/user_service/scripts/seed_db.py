"""
MODULE: seed_db.py

Purpose:
    Seed the user service database with test citizens, staff and vehicles.

    Run from services/user_service:

        python -m scripts.seed_db              # warm: seed only if the tables are empty
        python -m scripts.seed_db --mode cold  # drop and recreate the tables, then seed

    Prints the logins and some plates it created. Vehicles are linked to the
    new citizens in the same transaction, since both live in this database.

Responsibilities:
    - Create the citizen and staff rows to insert (not yet saved)
      (build_records).
    - Create a unique registration number (vehicle_number).
    - Print the logins just created, so they can be used straight away
      (print_logins).
    - Insert test users and their vehicles (seed).
    - Parse --mode and seed; exit with status 1 on failure (main).
"""

import argparse
import logging
import os
import sys

from dotenv import load_dotenv

# Load .env before importing database.py, which reads USER_SERVICE_DB_URL on import.
load_dotenv()

from faker import Faker  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from database import Base, engine  # noqa: E402
from models import Citizen, StaffUser, Vehicle  # noqa: E402
from utils.security import hash_password  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("seed_db")

CITIZEN_COUNT = 10
STAFF_ACCOUNTS = [
    ("admin@trafficsense.in", "admin"),
    ("validator1@trafficsense.in", "validator"),
    ("validator2@trafficsense.in", "validator"),
]
STAFF_PASSWORD = os.getenv("SEED_STAFF_PASSWORD", "password123")  # local test logins only
VEHICLES_PER_CITIZEN = 2


def build_records(faker: Faker) -> tuple[list[Citizen], list[StaffUser]]:
    """
    Purpose:
        Create the citizen and staff rows to insert (not yet saved).

    Inputs:
        faker:
            Generates names, emails and unique licence numbers.

    Process:
        1. Create CITIZEN_COUNT citizens with fake names, unique emails and
           unique licence numbers.
        2. Hash STAFF_PASSWORD once.
        3. Create one StaffUser per STAFF_ACCOUNTS entry with that hash.

    Output:
        (citizens, staff). All staff share STAFF_PASSWORD, hashed once.
    """
    citizens = [
        Citizen(
            name=faker.name(),
            email=faker.unique.email(),
            driving_license_number=faker.unique.bothify(text="??######").upper(),
        )
        for _ in range(CITIZEN_COUNT)
    ]
    password_hash = hash_password(STAFF_PASSWORD)
    staff = [
        StaffUser(name=faker.name(), email=email, password_hash=password_hash, role=role)
        for email, role in STAFF_ACCOUNTS
    ]
    return citizens, staff


def vehicle_number(faker: Faker) -> str:
    """
    Purpose:
        Return a unique Indian-style registration number, e.g. TN09AB1234.

    Inputs:
        faker:
            Its .unique proxy never returns the same plate twice.

    Process:
        1. Fill the pattern ??##??#### with random letters and digits, never
           repeating a plate.
        2. Return it in uppercase.

    Output:
        The registration number.
    """
    return faker.unique.bothify(text="??##??####").upper()


def print_logins(citizens: list[Citizen], staff: list[StaffUser]) -> None:
    """
    Purpose:
        Print the logins just created, so they can be used straight away.

    Inputs:
        citizens:
            Saved citizens (citizen_id is set after the commit).

        staff:
            Saved staff accounts.

    Process:
        1. Log each staff email and role, with the shared password.
        2. Log each citizen's ID and licence number.

    Output:
        None.
    """
    logger.info("\nStaff logins (password: %s)", STAFF_PASSWORD)
    for user in staff:
        logger.info("  %-32s %s", user.email, user.role)
    logger.info("\nCitizen logins (driving licence number)")
    for citizen in citizens:
        logger.info("  citizen_id=%-3s %s", citizen.citizen_id, citizen.driving_license_number)


def seed(mode: str) -> None:
    """
    Purpose:
        Insert test users and their vehicles.

    Inputs:
        mode:
            "warm" seeds only when the user tables are empty; "cold" drops and
            recreates every table first (deletes all users and vehicles).

    Process:
        1. In cold mode, drop the tables (vehicles first, because of the
           foreign key; SQLAlchemy orders this).
        2. Create missing tables.
        3. In warm mode, stop if any users already exist.
        4. Insert the citizens and staff, flush to get the citizen IDs, then
           add VEHICLES_PER_CITIZEN vehicles per citizen; commit everything in
           one transaction (rolled back on error).
        5. Print the logins and a few plates.

    Output:
        None.
    """
    if mode == "cold":
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    Session = sessionmaker(bind=engine)
    with Session() as session:
        if mode == "warm":
            existing = session.query(Citizen).count() + session.query(StaffUser).count()
            if existing:
                logger.info("User tables already have %s rows. Skipping (use --mode cold to reset).", existing)
                return

        faker = Faker()
        citizens, staff = build_records(faker)
        try:
            session.add_all(citizens + staff)
            session.flush()  # assigns citizen_id, needed for the vehicles' foreign key
            vehicles = [
                Vehicle(vehicle_number=vehicle_number(faker), owner_citizen_id=citizen.citizen_id)
                for citizen in citizens
                for _ in range(VEHICLES_PER_CITIZEN)
            ]
            session.add_all(vehicles)
            session.commit()
        except Exception:
            session.rollback()
            raise
        logger.info("Seeded %s citizens, %s staff users and %s vehicles.",
                    len(citizens), len(staff), len(vehicles))
        print_logins(citizens, staff)
        logger.info("\nSome registered plates")
        for vehicle in vehicles[:6]:
            logger.info("  %s  owner citizen_id=%s", vehicle.vehicle_number, vehicle.owner_citizen_id)


def main() -> None:
    """
    Purpose:
        Parse --mode and seed; exit with status 1 on failure.

    Inputs:
        None.

    Process:
        1. Parse --mode (warm or cold).
        2. Run seed().
        3. Log the error and exit with status 1 if it fails.

    Output:
        None.
    """
    parser = argparse.ArgumentParser(description="Seed the user service database.")
    parser.add_argument("--mode", choices=["warm", "cold"], default="warm")
    args = parser.parse_args()
    try:
        seed(args.mode)
    except Exception as exc:
        logger.error("Seeding failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
