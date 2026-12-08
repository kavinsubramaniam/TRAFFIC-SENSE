from pydantic import BaseModel, ConfigDict
from datetime import datetime

class Challan(BaseModel):
    challan_id: int
    violation_id: int
    vehicle_number: str
    fine_amount: float
    issued_at: datetime

    model_config = ConfigDict(from_attributes=True)

class Violation(BaseModel):
    violation_id: int
    violation_type: str
    vehicle_number: str
    source: str
    status: str
    confidence_score: float
    evidence_url: str
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)
    
class ViolationStatusUpdate(BaseModel):
    violation_id: int
    new_status: str

    model_config = ConfigDict(from_attributes=True)
