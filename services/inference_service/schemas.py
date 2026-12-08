from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ViolationEvent(BaseModel):
    vehicle_number: str
    violation_type: str
    source: str
    evidence_url: str
    confidence_score: float
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)

class InferenceSummary(BaseModel):
    source: str
    processed_frames: int
    total_detections: int
    violations: list[ViolationEvent]
    output_video_path: str | None = None


class InferenceJobResponse(BaseModel):
    job_id: int
    status: str
    source_filename: str
    frame_stride: int
    max_frames: int | None
    save_output: bool
    result: dict | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
