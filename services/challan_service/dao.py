from database import Base, engine
from models import Violation, Challan
from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker


SessionLocal = sessionmaker(bind=engine)

Base.metadata.create_all(bind=engine)

class DataAccessObject:

    def get_all_tables(self):
        return inspect(engine).get_table_names()

    def get_all_violations(self):
        with SessionLocal() as session:
            return session.query(Violation).all()

    def get_all_challans(self):
        with SessionLocal() as session:
            return session.query(Challan).all()

    def get_challans_by_vehicle_numbers(self, vehicle_numbers: list[str]):
        if not vehicle_numbers:
            return []

        with SessionLocal() as session:
            return (
                session.query(Challan)
                .filter(Challan.vehicle_number.in_(vehicle_numbers))
                .all()
            )

    def add_violation(self, violation: Violation):
        with SessionLocal() as session:
            session.add(violation)
            session.commit()
            session.refresh(violation)
            return violation
    
    def update_violation_status(self, violation_id: int, new_status: str):
        with SessionLocal() as session:
            violation = session.query(Violation).filter(Violation.violation_id == violation_id).first()
            if violation:
                violation.status = new_status
                session.commit()
                session.refresh(violation)
                return violation
            return None

    def add_challan(self, challan: Challan):
        with SessionLocal() as session:
            session.add(challan)
            session.commit()
            session.refresh(challan)
            return challan
