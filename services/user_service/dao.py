from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker
from models import Citizen, StaffUser
from database import engine, Base

Base.metadata.create_all(bind=engine)

SessionLocal = sessionmaker(bind=engine)

class DataAccessObject:

    def get_all_tables(self):
        return inspect(engine).get_table_names()
    
    def get_all_citizens(self):
        with SessionLocal() as session:
            return session.query(Citizen).all()

    def get_all_staff_users(self):
        with SessionLocal() as session:
            return session.query(StaffUser).all()

    def get_citizen_by_driving_license(self, driving_license_number: str):
        with SessionLocal() as session:
            return (
                session.query(Citizen)
                .filter(Citizen.driving_license_number == driving_license_number)
                .first()
            )

    def get_staff_user_by_email(self, email: str):
        with SessionLocal() as session:
            return session.query(StaffUser).filter(StaffUser.email == email).first()
