from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from database import Base


class InferenceJob(Base):
    __tablename__ = "jobs"

    job_id = Column(Integer, primary_key=True, autoincrement=True)
    status = Column(String, nullable=False, default="queued")
    source_filename = Column(String, nullable=False)
    frame_stride = Column(Integer, nullable=False)
    max_frames = Column(Integer, nullable=True)
    save_output = Column(Boolean, nullable=False, default=False)
    result = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
