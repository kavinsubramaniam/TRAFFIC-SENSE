import os

import dotenv
from fastapi import APIRouter, HTTPException, Request, Response, status
from jose import JWTError, jwt
from services import ChallanService, ViolationService
from schemas import ViolationStatusUpdate

dotenv.load_dotenv()

router = APIRouter()
challanService = ChallanService()
violationService = ViolationService()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")


def _get_token_payload(request: Request) -> dict:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="Authorization header missing")

    try:
        scheme, token = auth_header.split()
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid authorization header") from exc

    if scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid authentication scheme")

    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ) from exc


def _get_auth_context(request: Request) -> tuple[str, str]:
    role = request.headers.get("X-User-Role")
    login_id = request.headers.get("X-Login-Id")

    if role and login_id:
        return role, login_id

    payload = _get_token_payload(request)
    resolved_role = role or payload.get("role")
    resolved_login_id = login_id or payload.get("login_id") or payload.get("driving_license_number")

    if not resolved_role:
        raise HTTPException(status_code=401, detail="Missing user role")
    if not resolved_login_id:
        raise HTTPException(status_code=401, detail="Missing user login id")

    return resolved_role, resolved_login_id


def _get_request_role(request: Request) -> str:
    role, _ = _get_auth_context(request)
    return role


def _get_request_login_id(request: Request) -> str:
    _, login_id = _get_auth_context(request)
    return login_id


def _ensure_staff(request: Request) -> None:
    role = _get_request_role(request)
    if role not in {"admin", "validator"}:
        raise HTTPException(status_code=403, detail="Staff access required")

@router.get("/violations")
def get_violations(request: Request):
    _ensure_staff(request)
    return violationService.get_all_violations()

@router.put("/violation_status")
def update_violation_status(payload: ViolationStatusUpdate, request: Request):
    _ensure_staff(request)
    return violationService.update_violation_status(payload.violation_id, payload.new_status)

@router.get("/challans")
def get_challans(request: Request):
    role = _get_request_role(request)
    if role in {"admin", "validator"}:
        return challanService.get_all_challans()
    if role == "citizen":
        return challanService.get_challans_by_owner_dl(_get_request_login_id(request))
    raise HTTPException(status_code=403, detail="Unsupported role")
