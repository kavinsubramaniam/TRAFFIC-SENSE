"""
MODULE: validate_user.py

Purpose:
    Verify the JWT in the access_token cookie and return its claims.

    The user service signs the token at login (user_service/utils/jwt_auth.py)
    and stores it in an HTTP-only cookie. The gateway checks it on every
    protected request with the same shared secret (HS256), so it never needs to
    call the user service to know who is calling.

    The settings are checked when this module is imported, so a misconfigured
    gateway fails at startup instead of on the first request.

Responsibilities:
    - Verify the request's JWT cookie and return the token's claims
      (validate_user).
"""

import logging
import os

from dotenv import load_dotenv
from fastapi import Request, HTTPException, status
from jose import jwt, JWTError

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
JWT_ISSUER = os.getenv("JWT_ISSUER")
JWT_AUDIENCE = os.getenv("JWT_AUDIENCE")

# Only HS256 is supported by the current shared-secret configuration.
if ALGORITHM != "HS256":
    raise RuntimeError("Unsupported JWT algorithm")

if not all([SECRET_KEY, JWT_ISSUER, JWT_AUDIENCE]):
    raise RuntimeError("JWT authentication configuration is incomplete")

# HS256 is only as strong as the shared secret: a short one can be brute-forced
# offline from any token, letting an attacker sign their own admin token.
if len(SECRET_KEY) < 32:
    if os.getenv("ENVIRONMENT") == "production":
        raise RuntimeError("SECRET_KEY must be at least 32 characters")
    logging.getLogger(__name__).warning("SECRET_KEY is shorter than 32 characters; use a longer one")

# Roles the user service issues. A token with any other role is refused.
KNOWN_ROLES = {"citizen", "admin", "validator"}


async def validate_user(request: Request) -> dict:
    """
    Purpose:
        Verify the request's JWT cookie and return the token's claims.

        Checks the signature, expiry (exp), issuer (iss) and audience (aud),
        then requires a user_id and one of the KNOWN_ROLES.

    Inputs:
        request:
            The incoming request carrying the access_token cookie.

    Process:
        1. The token lives in an HTTP-only cookie, never in a header.
        2. Signature, exp, iss and aud are all checked by decode(); the options
           make a token without them invalid instead of accepted.
        3. The services authorize by role, so both claims must be usable.

    Output:
        The verified claims, e.g. {"user_id": 3, "role": "admin", ...}.

        Errors:
            HTTPException: 401 when the cookie is missing, or the token is
                malformed, expired, signed with another key, or has no valid
                user ID or role.
    """
    # 1. The token lives in an HTTP-only cookie, never in a header.
    token = request.cookies.get("access_token")

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        # 2. Signature, exp, iss and aud are all checked by decode(); the
        # options make a token without them invalid instead of accepted.
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require_exp": True,
                "require_iss": True,
                "require_aud": True,
            },
        )

        # 3. The services authorize by role, so both claims must be usable.
        if payload.get("user_id") is None or payload.get("role") not in KNOWN_ROLES:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User ID or role missing or invalid in token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return payload

    except JWTError:
        # One generic message for every token failure, so a client cannot
        # learn why a forged token was refused.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
