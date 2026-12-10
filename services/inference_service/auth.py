"""
MODULE: auth.py

Purpose:
    Authentication and role checks for the inference service.

    Why this service checks the token itself: videos are uploaded straight from
    the browser to this service (not through the API gateway), so the gateway
    can't vouch for the caller. This module verifies the same access_token
    cookie the gateway checks: signature (SECRET_KEY), expiry, issuer, audience.

    The cookie is scoped to the host, not the port, so the cookie set through
    the gateway on localhost:8000 is also sent to localhost:8004. Requests that
    do come through the gateway (jobs, evidence) carry the same cookie.

    Usage:

        identity: Identity = Depends(require_roles(*STAFF))

Responsibilities:
    - The caller, as verified from the JWT cookie (Identity).
    - Verify a JWT and return its claims (decode_token).
    - Read and verify the caller's access_token cookie (get_identity).
    - Build a FastAPI dependency that lets only the given roles through
      (require_roles).
"""

import os
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt

COOKIE_NAME = "access_token"  # set by the user service at login
ADMIN = "admin"
VALIDATOR = "validator"
STAFF = (ADMIN, VALIDATOR)


@dataclass(frozen=True)
class Identity:
    """
    Purpose:
        The caller, as verified from the JWT cookie.

    Attributes:
        user_id:
            The staff_user_id from the token.

        role:
            "admin" or "validator".

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by get_identity() for each request from the verified cookie,
        passed to the route by FastAPI's dependency injection, and discarded
        when the request ends. Frozen, so a route cannot change it.
    """

    user_id: str
    role: str


def decode_token(token: str) -> dict:
    """
    Purpose:
        Verify a JWT and return its claims.

        Checks signature, expiry ("exp"), issuer and audience, using the same
        settings as the user service that issued it.

    Inputs:
        token:
            The encoded JWT from the cookie.

    Process:
        1. Read SECRET_KEY, JWT_AUDIENCE and JWT_ISSUER at call time (so tests
           can set them).
        2. Decode with HS256, requiring exp, iss and aud; jose raises JWTError
           on any failure.

    Output:
        The claims.

        Errors:
            JWTError: When anything is wrong with the token.
    """
    # Same check as the gateway's validate_user: this service is reached
    # directly by the browser for uploads, so it can't trust X-User-* headers
    # and verifies the cookie itself. Read at call time so tests can set env.
    return jwt.decode(
        token,
        os.environ["SECRET_KEY"],
        algorithms=["HS256"],
        audience=os.environ["JWT_AUDIENCE"],
        issuer=os.environ["JWT_ISSUER"],
        options={"require_exp": True, "require_iss": True, "require_aud": True},
    )


def get_identity(request: Request) -> Identity:
    """
    Purpose:
        Read and verify the caller's access_token cookie.

    Inputs:
        request:
            The incoming request.

    Process:
        1. Read the access_token cookie; raise 401 if it is missing.
        2. Verify the token (decode_token); raise 401 if it is invalid or
           expired.
        3. Raise 401 if the claims lack user_id or role.
        4. Return them as an Identity.

    Output:
        The caller's Identity.

        Errors:
            HTTPException: 401 when the cookie is missing or the token is invalid.
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        claims = decode_token(token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc
    if not claims.get("user_id") or not claims.get("role"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    return Identity(user_id=str(claims["user_id"]), role=claims["role"])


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
        A dependency that returns the caller's Identity, or raises 401 (no or
        bad token) or 403 (a role that is not allowed).
    """

    def dependency(identity: Identity = Depends(get_identity)) -> Identity:
        """
        Purpose:
            Let the request through only when the caller's role is allowed.

        Inputs:
            identity:
                The caller, verified from the cookie by get_identity (401 if
                missing).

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
