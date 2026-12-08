from datetime import datetime

from pydantic import BaseModel, ConfigDict


class Vehicle(BaseModel):
    vehicle_id: int
    vehicle_number: str
    owner_dl: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
