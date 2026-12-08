import os

import httpx

from dao import DataAccessObject
from schemas import Violation, Challan
from datetime import datetime
from models import Violation as ViolationModel, Challan as ChallanModel
from fastapi import HTTPException


class VehicleServiceClient:
    def __init__(self):
        vehicle_service_port = os.getenv("VEHICLE_SERVICE_PORT", "8002")
        if os.getenv("ENVIRONMENT") == "local":
            self.base_url = f"http://localhost:{vehicle_service_port}/vehicle_service"
        else:
            self.base_url = f"http://vehicle_service:{vehicle_service_port}/vehicle_service"

    def get_vehicle_numbers_by_owner_dl(self, owner_dl: str) -> list[str]:
        try:
            response = httpx.get(f"{self.base_url}/vehicles/by_owner/{owner_dl}", timeout=10.0)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Vehicle service request failed: {exc}") from exc

        vehicles = response.json()
        return [vehicle["vehicle_number"] for vehicle in vehicles]

class ChallanService:
    def __init__(self):
        self.dao = DataAccessObject()
        self.vehicle_service_client = VehicleServiceClient()

    def get_all_tables(self):
        return self.dao.get_all_tables()

    def get_all_challans(self):
        return [Challan.model_validate(c) for c in self.dao.get_all_challans()]

    def get_challans_by_owner_dl(self, owner_dl: str):
        vehicle_numbers = self.vehicle_service_client.get_vehicle_numbers_by_owner_dl(owner_dl)
        return [Challan.model_validate(c) for c in self.dao.get_challans_by_vehicle_numbers(vehicle_numbers)]

    def add_challan(self, challan):
        return Challan.model_validate(self.dao.add_challan(challan))

class ViolationService:
    def __init__(self):
        self.dao = DataAccessObject()
        self.challan_service = ChallanService()

    def get_all_violations(self):
        return [Violation.model_validate(v) for v in self.dao.get_all_violations()]
    
    def add_violation(self, violation):
        return Violation.model_validate(self.dao.add_violation(violation))

    def update_violation_status(self, violation_id, new_status):
        updated_violation = self.dao.update_violation_status(violation_id, new_status)
        if updated_violation:
            if new_status == "confirmed":
                new_challan = ChallanModel(
                    violation_id=updated_violation.violation_id,
                    vehicle_number=updated_violation.vehicle_number,  # This should ideally come from the violation data
                    fine_amount=100.0,  # This should be calculated based on the violation type
                    issued_at= datetime.now()  # This should be the current timestamp
                )
                self.challan_service.add_challan(new_challan)
            return Violation.model_validate(updated_violation)
        return None
2
