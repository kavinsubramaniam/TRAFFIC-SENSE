from database import Base, engine
from models import Vehicle
from sqlalchemy.orm import sessionmaker
from sqlalchemy import inspect

Sessionmaker = sessionmaker(bind=engine)

Base.metadata.create_all(bind=engine)

class DataAccessObject:

    def get_all_tables(self):
        return inspect(engine).get_table_names()

    def get_all_vehicles(self):
        with Sessionmaker() as session:
            return session.query(Vehicle).all()

    def get_vehicles_by_owner_dl(self, owner_dl: str):
        with Sessionmaker() as session:
            return session.query(Vehicle).filter(Vehicle.owner_dl == owner_dl).all()

    def add_vehicle(self, vehicle: Vehicle):
        with Sessionmaker() as session:
            session.add(vehicle)
            session.commit()
            session.refresh(vehicle)
            return vehicle
