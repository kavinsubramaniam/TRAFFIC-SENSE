"""
MODULE: jwt_auth.py

Purpose:
    Create the signed JWT a user receives at login.

    The token is signed with SECRET_KEY (HS256). The API gateway and the
    inference service verify it with the same key, so all three must share
    SECRET_KEY, JWT_ISSUER and JWT_AUDIENCE from .env. The settings are checked
    when this module is imported, so a misconfigured service fails at startup.

Responsibilities:
    - Sign a JWT carrying the user's identity (create_access_token).
"""

import logging
import os

from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from jose import jwt

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
JWT_ISSUER = os.getenv("JWT_ISSUER")      # "iss": who signed the token
JWT_AUDIENCE = os.getenv("JWT_AUDIENCE")  # "aud": who the token is meant for

# Token lifetime; the cookie's max_age uses the same value (routes.py).
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
)

if not all([SECRET_KEY, JWT_ISSUER, JWT_AUDIENCE]):
    raise RuntimeError("JWT configuration is incomplete (SECRET_KEY, JWT_ISSUER, JWT_AUDIENCE)")

# HS256 is only as strong as the shared secret: a short one can be brute-forced
# offline from any issued token, and then anyone can sign an admin token.
if len(SECRET_KEY) < 32:
    if os.getenv("ENVIRONMENT") == "production":
        raise RuntimeError("SECRET_KEY must be at least 32 characters")
    logging.getLogger(__name__).warning("SECRET_KEY is shorter than 32 characters; use a longer one")


def create_access_token(data: dict) -> str:
    """
    Purpose:
        Sign a JWT carrying the user's identity.

        Adds the standard claims the verifiers require: exp (expiry), iss
        (issuer) and aud (audience).

    Inputs:
        data:
            The identity claims, {"user_id": ..., "role": ...}.

    Process:
        1. Copy the identity claims.
        2. Add exp (now + ACCESS_TOKEN_EXPIRE_MINUTES), iss and aud.
        3. Sign the claims with SECRET_KEY using HS256.

    Output:
        The encoded token, to be stored in the access_token cookie.
    """
    # Copy so the caller's dict is not modified.
    to_encode = data.copy()

    expiration = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    to_encode.update({
        "exp": expiration,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    })

    return jwt.encode(
        to_encode,
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
