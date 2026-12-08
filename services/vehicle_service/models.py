from sqlalchemy import Column, Integer, String, DateTime
from sqlalchemy.sql import func
from database import Base

class Vehicle(Base):
    __tablename__ = "vehicles"

    vehicle_id = Column(Integer, primary_key=True)
    vehicle_number = Column(String, unique=True, nullable=False)
    owner_dl = Column(String, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())