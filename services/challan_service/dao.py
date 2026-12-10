"""
MODULE: dao.py

Purpose:
    Database reads and writes for the challan service (the data access layer).

    The services call these methods and never touch SQLAlchemy directly, so
    tests can swap this class for a fake with the same method names.

    Two inserts rely on unique constraints instead of "check, then insert",
    which would race under concurrency:

        - add_violation: evidence_url is unique, so a Kafka redelivery is skipped.
        - add_challan: violation_id is unique, so two verifiers confirming the
          same violation at once produce one challan.

Responsibilities:
    - Read and write the violations and challans tables (DataAccessObject).
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from database import engine
from models import Challan, Violation

# Session factory. autoflush=False: nothing is sent to the database until an
# explicit commit or query, which keeps each method's effect predictable.
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class DataAccessObject:
    """
    Purpose:
        Read and write the violations and challans tables.

        Each method opens its own short session and closes it before returning, so
        no connection is held between requests.

    Attributes:
        None:
            No state; every method opens its own database session.

    Main operations:
        - get_all_violations(): return every violation, newest first.
        - add_violation(): insert a violation.
        - get_violation(): return the violation with this ID, or None.
        - update_violation(): set the given columns on one violation.
        - get_all_challans(): return every challan, newest first.
        - get_challans_by_vehicle_numbers(): return the challans issued to any
          of these plates.
        - challan_exists(): return True when this violation already has a
          challan.
        - add_challan(): insert a challan.

    Lifecycle:
        Created per request by the route dependencies (and once by the
        consumer) and passed to the services. It holds no state; each method
        opens a session, does one unit of work and closes the session before
        returning.
    """


    def get_all_violations(self) -> list[Violation]:
        """
        Purpose:
            Return every violation, newest first.

        Inputs:
            None.

        Process:
            1. Open a session.
            2. Query every violation, newest ID first.
            3. Close the session and return the rows.

        Output:
            Every violation, newest first.
        """
        with SessionLocal() as session:
            return session.query(Violation).order_by(Violation.violation_id.desc()).all()

    def add_violation(self, **fields) -> Violation | None:
        """
        Purpose:
            Insert a violation.

        Inputs:
            **fields:
                Violation columns (from the Kafka event, plus status).

        Process:
            1. Open a session and add the new violation.
            2. Commit; on IntegrityError (duplicate evidence_url) roll back and
               return None.
            3. Reload the row to get its generated ID and return it.

        Output:
            The stored violation, or None when one with the same evidence_url
            already exists (the same event delivered twice).
        """
        with SessionLocal() as session:
            violation = Violation(**fields)
            session.add(violation)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return None
            session.refresh(violation)
            return violation

    def get_violation(self, violation_id: int) -> Violation | None:
        """
        Purpose:
            Return the violation with this ID, or None.

        Inputs:
            violation_id:
                The violation's primary key.

        Process:
            1. Open a session and load the violation by primary key.
            2. Close the session and return it or None.

        Output:
            The violation with this ID, or None.
        """
        with SessionLocal() as session:
            return session.get(Violation, violation_id)

    def update_violation(self, violation_id: int, **fields) -> Violation | None:
        """
        Purpose:
            Set the given columns on one violation.

        Inputs:
            violation_id:
                The violation to change.

            **fields:
                Column values, e.g. status="confirmed", vehicle_number=...

        Process:
            1. Open a session and load the violation (return None if missing).
            2. Set each given column.
            3. Commit, reload and return the row.

        Output:
            The updated violation, or None when it does not exist.
        """
        with SessionLocal() as session:
            violation = session.get(Violation, violation_id)
            if violation is None:
                return None
            for name, value in fields.items():
                setattr(violation, name, value)
            session.commit()
            session.refresh(violation)
            return violation


    def get_all_challans(self) -> list[Challan]:
        """
        Purpose:
            Return every challan, newest first.

        Inputs:
            None.

        Process:
            1. Open a session.
            2. Query every challan, newest ID first.
            3. Close the session and return the rows.

        Output:
            Every challan, newest first.
        """
        with SessionLocal() as session:
            return session.query(Challan).order_by(Challan.challan_id.desc()).all()

    def get_challans_by_vehicle_numbers(self, vehicle_numbers: list[str]) -> list[Challan]:
        """
        Purpose:
            Return the challans issued to any of these plates.

        Inputs:
            vehicle_numbers:
                Plates, e.g. a citizen's vehicles.

        Process:
            1. Return an empty list at once when no plates are given.
            2. Otherwise query challans whose vehicle_number is in the list.

        Output:
            Matching challans; an empty list for no plates (an empty IN () is
            skipped rather than sent to the database).
        """
        if not vehicle_numbers:
            return []
        with SessionLocal() as session:
            return session.query(Challan).filter(Challan.vehicle_number.in_(vehicle_numbers)).all()

    def challan_exists(self, violation_id: int) -> bool:
        """
        Purpose:
            Return True when this violation already has a challan.

        Inputs:
            violation_id:
                The violation's primary key.

        Process:
            1. Query for one challan ID with this violation_id.
            2. Return whether a row was found.

        Output:
            True when this violation already has a challan.
        """
        with SessionLocal() as session:
            return session.query(Challan.challan_id).filter(Challan.violation_id == violation_id).first() is not None

    def add_challan(self, **fields) -> Challan | None:
        """
        Purpose:
            Insert a challan.

            challans.violation_id is unique, so when two verifiers confirm the same
            violation at the same moment only one insert succeeds; the other gets None
            instead of a 500 error.

        Inputs:
            **fields:
                Challan columns.

        Process:
            1. Open a session and add the new challan.
            2. Commit; on IntegrityError (this violation already has a challan)
               roll back and return None.
            3. Reload the row to get its generated ID and return it.

        Output:
            The new challan, or None when this violation already has one.
        """
        with SessionLocal() as session:
            challan = Challan(**fields)
            session.add(challan)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return None
            session.refresh(challan)
            return challan
