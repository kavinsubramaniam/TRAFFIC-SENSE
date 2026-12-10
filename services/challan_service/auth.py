"""
MODULE: auth.py

Purpose:
    Role-based access control for this service's routes.

    The API gateway verifies the user's JWT cookie, removes any identity headers
    the client sent, and forwards the verified identity as:

        X-User-Id:   numeric ID (citizen_id or staff_user_id)
        X-User-Role: citizen | admin | validator

    Internal services calling this one directly send X-User-Role: service.

    Each route declares who may call it:

        identity: Identity = Depends(require_roles("admin", "validator"))

    The gateway authenticates; each service authorizes its own routes. The same
    file is used in the user, vehicle and challan services.

Responsibilities:
    - The caller, as verified by the API gateway (Identity).
    - Read the caller's identity from the gateway's headers (get_identity).
    - Build a FastAPI dependency that lets only the given roles through
      (require_roles).
"""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status

# Role names, exactly as they appear in the JWT and the X-User-Role header.
CITIZEN = "citizen"
ADMIN = "admin"
VALIDATOR = "validator"
SERVICE = "service"  # another backend service, not a person
STAFF = (ADMIN, VALIDATOR)


@dataclass(frozen=True)
class Identity:
    """
    Purpose:
        The caller, as verified by the API gateway.

    Attributes:
        user_id:
            citizen_id for citizens, staff_user_id for staff.

        role:
            One of the role constants above.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by get_identity() for each request from the gateway's X-User-*
        headers, passed to the route by FastAPI's dependency injection, and
        discarded when the request ends. Frozen, so a route cannot change it.
    """

    user_id: str
    role: str


def get_identity(request: Request) -> Identity:
    """
    Purpose:
        Read the caller's identity from the gateway's headers.

    Inputs:
        request:
            The incoming request.

    Process:
        1. Read X-User-Id and X-User-Role from the request headers.
        2. Raise 401 if either is missing.
        3. Return them as an Identity.

    Output:
        The caller's Identity.

        Errors:
            HTTPException: 401 when either header is missing.
    """
    # Trusting these headers is safe only because (1) the gateway deletes any
    # X-User-* header the client sent and sets them from the verified JWT, and
    # (2) this service has no published port: it is reachable only on the
    # private Docker network, i.e. through the gateway or another service.
    user_id = request.headers.get("X-User-Id")
    role = request.headers.get("X-User-Role")
    if not user_id or not role:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return Identity(user_id=user_id, role=role)


def require_roles(*allowed_roles: str):
    """
    Purpose:
        Build a FastAPI dependency that lets only the given roles through.

    Inputs:
        *allowed_roles:
            Roles allowed to call the route.

    Process:
        1. Remember the allowed roles.
        2. Build and return a dependency that gets the caller's Identity and
           checks its role.

    Output:
        A dependency that returns the caller's Identity, or raises 401
        (no identity) or 403 (a role that is not allowed).
    """

    def dependency(identity: Identity = Depends(get_identity)) -> Identity:
        """
        Purpose:
            Let the request through only when the caller's role is allowed.

        Inputs:
            identity:
                The caller, resolved by get_identity (401 if missing).

        Process:
            1. Raise 403 if the role is not in allowed_roles.
            2. Return the Identity so the route can use it.

        Output:
            The caller's Identity, passed on to the route.

            Errors:
                HTTPException: 403 when the role is not allowed.
        """
        if identity.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed for this role")
        return identity

    return dependency
