"""
MODULE: models.py

Purpose:
    Database tables of the challan service: violations and challans.

    violations: detected violations waiting for (or after) staff review.
    challans:   fines issued for confirmed violations (at most one each).

Responsibilities:
    - One violation reported by the inference service (via Kafka)
      (Violation).
    - A fine issued when staff confirm a violation (Challan).
"""

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from database import Base


class Violation(Base):
    """
    Purpose:
        One violation reported by the inference service (via Kafka).

    Attributes:
        violation_id:
            Primary key.

        violation_type:
            e.g. "no_helmet"; selects the fine amount.

        vehicle_number:
            Empty until a verifier confirms the violation and enters the plate
            read from the evidence image.

        source:
            The uploaded video's file name.

        status:
            "pending" -> "confirmed" | "rejected" (set by staff).

        confidence_score:
            The model's confidence in the violation (0-1).

        evidence_url:
            Object name of the evidence image in MinIO (unique).

        timestamp:
            When the inference service detected it.

        challan:
            The challan issued for it, if any.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Instances are created and read through the DAO; SQLAlchemy maps each
        one to a row of this table and the session that loaded it is closed
        before it is returned.
    """

    __tablename__ = "violations"

    violation_id = Column(Integer, primary_key=True)
    violation_type = Column(String, nullable=False)
    vehicle_number = Column(String, nullable=True)
    source = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    confidence_score = Column(Float, nullable=False)
    # Unique: one evidence image is one violation. Kafka delivers at least once,
    # so a redelivered event is recognised and skipped instead of stored twice.
    evidence_url = Column(String, nullable=False, unique=True)
    timestamp = Column(DateTime, nullable=False)

    challan = relationship("Challan", back_populates="violation", uselist=False)


class Challan(Base):
    """
    Purpose:
        A fine issued when staff confirm a violation.

    Attributes:
        challan_id:
            Primary key.

        violation_id:
            The confirmed violation (unique: never fined twice).

        vehicle_number:
            The plate the verifier entered; citizens find their challans by
            this.

        fine_amount:
            In rupees.

        issued_at:
            When the verifier confirmed.

        violation:
            The violation it was issued for.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Instances are created and read through the DAO; SQLAlchemy maps each
        one to a row of this table and the session that loaded it is closed
        before it is returned.
    """

    __tablename__ = "challans"

    challan_id = Column(Integer, primary_key=True)
    violation_id = Column(Integer, ForeignKey("violations.violation_id"), nullable=False, unique=True)
    vehicle_number = Column(String, nullable=False)
    fine_amount = Column(Float, nullable=False)
    issued_at = Column(DateTime, nullable=False)

    violation = relationship("Violation", back_populates="challan")
