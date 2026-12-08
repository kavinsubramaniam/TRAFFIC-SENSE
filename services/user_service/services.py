"""User service functions"""
from dao import DataAccessObject
from fastapi import HTTPException
from models import Citizen, StaffUser
from utils.security import verify_password
from utils.jwt_auth import create_access_token
from schemas import UserJWT

import logging

logging.basicConfig(level=logging.INFO)

def model_to_dict(obj) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}



def login_citizen_service(driving_license_number: str) -> str:
    user_dao = DataAccessObject()
    citizen: Citizen = user_dao.get_citizen_by_driving_license(driving_license_number)
    if citizen is None:
        raise HTTPException(status_code=404, detail="Citizen not found")
    return create_access_token(
        data=UserJWT(
            user_id=f"citizen:{citizen.citizen_id}",
            login_id=citizen.driving_license_number,
            role="citizen",
        ).model_dump()
    )


def login_staff_service(email: str, password: str) -> str:
    user_dao = DataAccessObject()
    staff_user: StaffUser = user_dao.get_staff_user_by_email(email)
    if staff_user is None:
        raise HTTPException(status_code=404, detail="Staff user not found")
    if not verify_password(password, staff_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return create_access_token(
        data=UserJWT(
            user_id=f"staff:{staff_user.staff_user_id}",
            login_id=staff_user.email,
            role=staff_user.role,
        ).model_dump()
    )
