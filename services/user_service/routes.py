"""
MODULE: routes.py

Purpose:
    HTTP routes of the user service (mounted under /user_service).

        POST /login         public      citizen login (driving licence number)
        POST /staff/login   public      staff login (email + password)
        POST /logout        public      clears the auth cookie
        GET  /profile       citizen, admin, validator

        GET /vehicles                        admin, validator, service
        GET /vehicles/by_owner/{citizen_id}  admin, validator, service,
                                             citizen (only their own ID)
        GET /vehicles/{vehicle_number}       admin, validator, service

    A successful login sets the JWT in an HTTP-only cookie and returns only the
    user's ID and role; the token itself is never in a response body, so
    frontend JavaScript never handles it.

    The last vehicle route is how the challan service checks that the plate a
    verifier typed belongs to a registered vehicle.

Responsibilities:
    - Store the JWT in an HTTP-only cookie on the response
      (set_auth_cookie).
    - Build the UserService for one request (tests override this dependency)
      (get_user_service).
    - Sign a citizen in with their driving licence number (citizen_login).
    - Sign a staff member (admin or validator) in with email and password
      (staff_login).
    - Return the signed-in user's ID and role (profile).
    - Clear the auth cookie. Public, so an expired session can still log out
      (logout).
    - Build the VehicleService for one request (get_vehicle_service).
    - List every registered vehicle (staff and internal services)
      (get_vehicles).
    - List the vehicles owned by one citizen (get_vehicles_by_owner).
    - Look up one vehicle by number plate (get_vehicle).
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from auth import ADMIN, CITIZEN, SERVICE, STAFF, VALIDATOR, Identity, require_roles
from dao import DataAccessObject
from schemas import CitizenLoginSchema, StaffLoginSchema, Vehicle
from services import UserService, VehicleService

import os

ENVIRONMENT = os.getenv("ENVIRONMENT", "local").lower()
COOKIE_NAME = "access_token"  # the gateway and inference service read this name
COOKIE_MAX_AGE = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")) * 60  # seconds

router = APIRouter()


def set_auth_cookie(response: Response, token: str) -> None:
    """
    Purpose:
        Store the JWT in an HTTP-only cookie on the response.

    Inputs:
        response:
            The response being returned to the browser.

        token:
            The signed JWT from UserService.

    Process:
        1. Set the access_token cookie: HTTP-only, SameSite=Lax, Secure in
           production, expiring with the token, for the whole host.

    Output:
        None.
    """
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE,  # expires together with the token
        httponly=True,  # JavaScript can't read it, so an XSS bug can't steal the token
        secure=(ENVIRONMENT == "production"),  # HTTPS only in production; local dev is plain http
        samesite="lax",  # not sent on cross-site POST/PUT: basic CSRF protection
        path="/",
        # No domain: the cookie belongs to this host (localhost), any port, so
        # the browser also sends it to the inference service for direct uploads.
    )


def get_user_service() -> UserService:
    """
    Purpose:
        Build the UserService for one request (tests override this dependency).

    Inputs:
        None.

    Process:
        1. Create a DataAccessObject.
        2. Return a UserService that uses it.

    Output:
        A UserService.
    """
    dao = DataAccessObject()
    return UserService(dao)


@router.post("/login")
async def citizen_login(
    login_data: CitizenLoginSchema,
    response: Response,
    user_service: UserService = Depends(get_user_service)
):
    """
    Purpose:
        Sign a citizen in with their driving licence number.

    Inputs:
        login_data:
            The licence number, already validated by the schema.

        response:
            Used to set the auth cookie.

        user_service:
            Injected business logic.

    Process:
        1. Check the licence number and sign a token (UserService).
        2. Store the token in the auth cookie.
        3. Return only the user ID and role.

    Output:
        {"user_id": ..., "role": "citizen"}.

        Errors:
            HTTPException: 401 when no citizen has that licence number.
    """
    token, identity = user_service.login_citizen_service(
        login_data.driving_license_number
    )

    set_auth_cookie(response, token)

    # Only internal IDs and the role: the token itself stays in the cookie.
    return identity.model_dump()


@router.post("/staff/login")
async def staff_login(
    login_data: StaffLoginSchema,
    response: Response,
    user_service: UserService = Depends(get_user_service)
):
    """
    Purpose:
        Sign a staff member (admin or validator) in with email and password.

    Inputs:
        login_data:
            Email and password, already validated by the schema.

        response:
            Used to set the auth cookie.

        user_service:
            Injected business logic.

    Process:
        1. Check the email and password and sign a token (UserService).
        2. Store the token in the auth cookie.
        3. Return only the user ID and role.

    Output:
        {"user_id": ..., "role": "admin" | "validator"}.

        Errors:
            HTTPException: 401 for an unknown email or a wrong password (the
                same message for both, so emails cannot be discovered).
    """
    token, identity = user_service.login_staff_service(
        login_data.email,
        login_data.password,
    )

    set_auth_cookie(response, token)

    return identity.model_dump()


@router.get("/profile")
async def profile(identity: Identity = Depends(require_roles(CITIZEN, ADMIN, VALIDATOR))):
    """
    Purpose:
        Return the signed-in user's ID and role.

        The frontend calls this on page load to restore a session: it cannot read
        the HTTP-only cookie itself, so it asks the server who it is.

    Inputs:
        identity:
            The caller, verified by the gateway from the cookie and forwarded as
            X-User-* headers.

    Process:
        1. Return the ID and role from the identity the gateway verified.

    Output:
        {"user_id": ..., "role": ...}.
    """
    return {"user_id": identity.user_id, "role": identity.role}


@router.post("/logout")
async def logout(response: Response):
    """
    Purpose:
        Clear the auth cookie. Public, so an expired session can still log out.

        The attributes must match the ones used when the cookie was set, or the
        browser treats it as a different cookie and keeps the old one.

    Inputs:
        response:
            Used to delete the cookie.

    Process:
        1. Delete the access_token cookie with the same attributes it was set
           with.
        2. Return a confirmation message.

    Output:
        A confirmation message.
    """
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        secure=(ENVIRONMENT == "production"),
        samesite="lax",
        path="/",
    )
    return {"message": "Logged out"}


def get_vehicle_service() -> VehicleService:
    """
    Purpose:
        Build the VehicleService for one request (tests override this dependency).

    Inputs:
        None.

    Process:
        1. Return a VehicleService built on a new DataAccessObject.

    Output:
        A VehicleService.
    """
    return VehicleService(DataAccessObject())


@router.get("/vehicles", response_model=list[Vehicle])
def get_vehicles(
    _: Identity = Depends(require_roles(*STAFF, SERVICE)),
    vehicle_service: VehicleService = Depends(get_vehicle_service),
):
    """
    Purpose:
        List every registered vehicle (staff and internal services).

    Inputs:
        _:
            The caller; only checked for its role.

        vehicle_service:
            Injected business logic.

    Process:
        1. Check the caller's role (dependency).
        2. Return every vehicle from VehicleService.

    Output:
        All vehicles, ordered by ID.
    """
    return vehicle_service.get_all_vehicles()


@router.get("/vehicles/by_owner/{citizen_id}", response_model=list[Vehicle])
def get_vehicles_by_owner(
    citizen_id: int,
    identity: Identity = Depends(require_roles(*STAFF, SERVICE, CITIZEN)),
    vehicle_service: VehicleService = Depends(get_vehicle_service),
):
    """
    Purpose:
        List the vehicles owned by one citizen.

        Staff and services may ask about any citizen; a citizen only about
        themselves (their user_id must equal citizen_id).

    Inputs:
        citizen_id:
            The owner's citizen_id (from the user service).

        identity:
            The caller.

        vehicle_service:
            Injected business logic.

    Process:
        1. Check the caller's role (dependency).
        2. Raise 403 if a citizen asks about another citizen's ID.
        3. Return that citizen's vehicles.

    Output:
        The citizen's vehicles (possibly an empty list).

        Errors:
            HTTPException: 403 when a citizen asks about someone else.
    """
    if identity.role == CITIZEN and identity.user_id != str(citizen_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Citizens can only view their own vehicles")
    return vehicle_service.get_vehicles_by_owner(citizen_id)


@router.get("/vehicles/{vehicle_number}", response_model=Vehicle)
def get_vehicle(
    vehicle_number: str,
    _: Identity = Depends(require_roles(*STAFF, SERVICE)),
    vehicle_service: VehicleService = Depends(get_vehicle_service),
):
    """
    Purpose:
        Look up one vehicle by number plate.

    Inputs:
        vehicle_number:
            The plate, e.g. "TN09AB1234" (case, spaces and dashes are ignored).

        _:
            The caller; only checked for its role.

        vehicle_service:
            Injected business logic.

    Process:
        1. Check the caller's role (dependency).
        2. Look the plate up through VehicleService (404 if unknown).

    Output:
        The vehicle.

        Errors:
            HTTPException: 404 when no vehicle has that plate.
    """
    return vehicle_service.get_vehicle(vehicle_number)
