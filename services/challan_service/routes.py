"""
MODULE: routes.py

Purpose:
    HTTP routes of the challan service (mounted under /challan_service).

    GET /violations         admin, validator
    PUT /violation_status   admin, validator (confirming needs the plate
                            number the verifier reads from the evidence)
    GET /challans           admin, validator (all), citizen (their own)

Responsibilities:
    - Build the ViolationService for one request (tests override this
      dependency) (get_violation_service).
    - Build the ChallanService for one request (tests override this
      dependency) (get_challan_service).
    - List all violations, newest first (the staff review queue)
      (get_violations).
    - Confirm, reject or reopen a violation (human in the loop)
      (update_violation_status).
    - List challans: all of them for staff, their own for a citizen
      (get_challans).
"""

from fastapi import APIRouter, Depends

from auth import CITIZEN, STAFF, Identity, require_roles
from dao import DataAccessObject
from schemas import Challan, Violation, ViolationStatusUpdate
from services import ChallanService, VehicleServiceClient, ViolationService

router = APIRouter()


def get_violation_service() -> ViolationService:
    """
    Purpose:
        Build the ViolationService for one request (tests override this dependency).

    Inputs:
        None.

    Process:
        1. Return a ViolationService built on a new DataAccessObject and
           VehicleServiceClient.

    Output:
        A ViolationService.
    """
    return ViolationService(DataAccessObject(), VehicleServiceClient())


def get_challan_service() -> ChallanService:
    """
    Purpose:
        Build the ChallanService for one request (tests override this dependency).

    Inputs:
        None.

    Process:
        1. Return a ChallanService built on a new DataAccessObject and
           VehicleServiceClient.

    Output:
        A ChallanService.
    """
    return ChallanService(DataAccessObject(), VehicleServiceClient())


@router.get("/violations", response_model=list[Violation])
def get_violations(
    _: Identity = Depends(require_roles(*STAFF)),
    violation_service: ViolationService = Depends(get_violation_service),
):
    """
    Purpose:
        List all violations, newest first (the staff review queue).

    Inputs:
        _:
            The caller; only checked for its role.

        violation_service:
            Injected business logic.

    Process:
        1. Check the caller is staff (dependency).
        2. Return every violation from ViolationService.

    Output:
        Every violation, any status.
    """
    return violation_service.get_all_violations()


@router.put("/violation_status", response_model=Violation)
def update_violation_status(
    payload: ViolationStatusUpdate,
    _: Identity = Depends(require_roles(*STAFF)),
    violation_service: ViolationService = Depends(get_violation_service),
):
    """
    Purpose:
        Confirm, reject or reopen a violation (human in the loop).

        Confirming takes the plate the verifier read from the evidence image and
        issues a challan to that vehicle.

    Inputs:
        payload:
            violation_id, new_status and (to confirm) vehicle_number.

        _:
            The caller; only checked for its role.

        violation_service:
            Injected business logic.

    Process:
        1. Check the caller is staff (dependency).
        2. Validate the body; a confirm without a plate is refused with 422
           before this runs.
        3. Apply the decision through ViolationService and return the updated
           violation.

    Output:
        The updated violation.

        Errors:
            HTTPException: 422 confirming without a plate (schema), 400 plate not
                registered, 404 unknown violation, 409 challan already issued.
    """
    return violation_service.update_violation_status(payload.violation_id, payload.new_status,
                                                     payload.vehicle_number)


@router.get("/challans", response_model=list[Challan])
def get_challans(
    identity: Identity = Depends(require_roles(*STAFF, CITIZEN)),
    challan_service: ChallanService = Depends(get_challan_service),
):
    """
    Purpose:
        List challans: all of them for staff, their own for a citizen.

    Inputs:
        identity:
            The caller; a citizen's user_id selects their vehicles.

        challan_service:
            Injected business logic.

    Process:
        1. Check the caller is staff or a citizen (dependency).
        2. For a citizen, return the challans on their own vehicles.
        3. For staff, return every challan.

    Output:
        Challans, newest first for staff.
    """
    if identity.role == CITIZEN:
        return challan_service.get_challans_for_citizen(identity.user_id)
    return challan_service.get_all_challans()
