from dao import DataAccessObject
from schemas import Vehicle


class VehicleService:
    def __init__(self):
        self.dao = DataAccessObject()

    def get_all_vehicles(self):
        return [Vehicle.model_validate(vehicle) for vehicle in self.dao.get_all_vehicles()]

    def get_vehicles_by_owner_dl(self, owner_dl: str):
        return [Vehicle.model_validate(vehicle) for vehicle in self.dao.get_vehicles_by_owner_dl(owner_dl)]
