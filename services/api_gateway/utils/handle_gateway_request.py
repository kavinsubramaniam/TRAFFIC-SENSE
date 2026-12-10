"""
MODULE: handle_gateway_request.py

Purpose:
    The gateway pipeline: guard, authenticate, then forward each request.

    Called by the catch-all route in app.py for every request. The order is:

        1. Guards (request_guards.py): bad paths and cross-site writes.
        2. Video uploads are refused here: they go directly to the inference
           service so the gateway never buffers large files.
        3. Public routes (login, logout) are forwarded without a token.
        4. Every other route needs a valid JWT cookie (validate_user.py); the
           verified user ID and role are attached for forward_request.py.

    The gateway authenticates (who is calling). Each service authorizes its own
    routes (what that role may do) with require_roles() in its auth.py.

Responsibilities:
    - Run one request through the gateway steps and return the response
      (handle_gateway_request).
"""

from fastapi import HTTPException, Request, status

import os

from utils.forward_request import forward_request
from utils.request_guards import check_origin, check_path
from utils.validate_user import validate_user

# Routes anyone may call without being signed in.
PUBLIC_ROUTES = {
    "/user_service/login",
    "/user_service/staff/login",
    "/user_service/logout",  # public so an expired session can still log out
}

# Large uploads go straight to the inference service (it verifies the cookie
# itself), so the gateway never buffers video bodies.
DIRECT_UPLOAD_ROUTES = {
    ("POST", "/inference_service/process/video"),
}

# Same list as the CORS middleware in app.py: the frontend origins.
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]


def _is_public_route(path: str) -> bool:
    """
    Purpose:
        Return True when the path can be called without signing in.

        Trailing slashes are ignored, and the match is exact: a path that only
        starts with a public route (e.g. /user_service/login/x) is not public.

    Inputs:
        path:
            The request's URL path.

    Process:
        1. Strip trailing slashes (an empty result becomes "/").
        2. Return whether the path is exactly one of PUBLIC_ROUTES.

    Output:
        True for a public route, otherwise False.
    """
    normalized_path = path.rstrip("/") or "/"
    return normalized_path in PUBLIC_ROUTES


async def handle_gateway_request(request: Request):
    """
    Purpose:
        Run one request through the gateway steps and return the response.

    Inputs:
        request:
            The incoming request (URL, headers, cookies, body).

    Process:
        1. Cheap checks first, before any token work.
        2. Videos must not pass through the gateway (it buffers bodies).
        3. Public routes skip authentication.
        4. Verify the cookie's JWT; raises 401 if it is missing or invalid.

    Output:
        The target service's response.

        Errors:
            HTTPException: 400 for a bad path or a video upload sent here,
                403 for a cross-site write, 401 when the token is missing or
                invalid on a protected route.
    """
    # 1. Cheap checks first, before any token work.
    check_path(request.url.path)
    check_origin(request, ALLOWED_ORIGINS)

    # 2. Videos must not pass through the gateway (it buffers bodies).
    path = request.url.path.rstrip("/") or "/"
    if (request.method, path) in DIRECT_UPLOAD_ROUTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Upload videos directly to the inference service, not through the gateway",
        )

    # 3. Public routes skip authentication.
    if _is_public_route(request.url.path):
        return await forward_request(request)

    # 4. Verify the cookie's JWT; raises 401 if it is missing or invalid.
    user_claims = await validate_user(request)

    # forward_request reads these and sends them as X-User-Id / X-User-Role,
    # the only identity the private services see.
    request.state.user_id = user_claims.get("user_id")
    request.state.role = user_claims.get("role")

    return await forward_request(request)
