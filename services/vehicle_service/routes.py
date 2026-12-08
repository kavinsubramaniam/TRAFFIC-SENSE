from fastapi import APIRouter

from services import VehicleService

router = APIRouter()
vehicle_service = VehicleService()


@router.get("/vehicles")
def get_vehicles():
    return vehicle_service.get_all_vehicles()


@router.get("/vehicles/by_owner/{owner_dl}")
def get_vehicles_by_owner_dl(owner_dl: str):
    return vehicle_service.get_vehicles_by_owner_dl(owner_dl)
