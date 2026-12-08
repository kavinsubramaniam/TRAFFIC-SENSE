from fastapi import APIRouter, Request, Response
from services import login_citizen_service, login_staff_service

from schemas import CitizenLoginSchema, StaffLoginSchema

router = APIRouter()

@router.post("/login")
async def citizen_login(login_data: CitizenLoginSchema, response: Response):
    token = login_citizen_service(login_data.driving_license_number)
    response.set_cookie(key="access_token", value=token, httponly=True)
    return {"access_token": token}


@router.post("/staff/login")
async def staff_login(login_data: StaffLoginSchema, response: Response):
    token = login_staff_service(login_data.email, login_data.password)
    response.set_cookie(key="access_token", value=token, httponly=True)
    return {"access_token": token}

@router.get("/profile")
async def profile(request: Request):
    user_id = request.headers.get("X-User-Id")
    return {"message": "User profile data (protected route)", "user_id": user_id}
