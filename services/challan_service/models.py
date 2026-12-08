from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from database import Base


class Violation(Base):
    __tablename__ = "violations"

    violation_id = Column(Integer, primary_key=True)
    violation_type = Column(String, nullable=False)
    vehicle_number = Column(String, nullable=False)
    source = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    confidence_score = Column(Float, nullable=False)
    evidence_url = Column(String, nullable=False)
    timestamp = Column(DateTime, nullable=False)

    challan = relationship(
        "Challan",
        back_populates="violation",
        uselist=False
    )



class Challan(Base):
    __tablename__ = "challans"

    challan_id = Column(Integer, primary_key=True)

    violation_id = Column(
        Integer,
        ForeignKey("violations.violation_id"),
        nullable=False,
        unique=True
    )

    vehicle_number = Column(String, nullable=False)
    fine_amount = Column(Float, nullable=False)
    issued_at = Column(DateTime, nullable=False)

    violation = relationship("Violation", back_populates="challan")
