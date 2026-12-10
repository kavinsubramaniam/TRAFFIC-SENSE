"""
MODULE: request_guards.py

Purpose:
    Cheap checks the gateway runs before authenticating or forwarding.

    Called first by handle_gateway_request.py (check_path, check_origin) and by
    forward_request.py (read_limited_body), so obviously bad requests are refused
    before any token work or network call:

        - paths with "." / ".." or empty segments (400),
        - state-changing requests from other websites (403),
        - request bodies over MAX_GATEWAY_BODY_KB (413).

Responsibilities:
    - Refuse paths such as /challan_service/../user_service/x or //x
      (check_path).
    - Block state-changing requests sent by another website's page (CSRF)
      (check_origin).
    - Read the whole request body, refusing anything over MAX_BODY_BYTES
      (read_limited_body).
"""

import os

from fastapi import HTTPException, Request, status

# Only small JSON bodies pass through the gateway (videos go directly to the
# inference service), so anything bigger is refused instead of buffered.
MAX_BODY_BYTES = int(os.getenv("MAX_GATEWAY_BODY_KB", "1024")) * 1024

# Methods that only read data; browsers send these cross-site freely, and they
# must never change state on the server.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def check_path(path: str) -> None:
    """
    Purpose:
        Refuse paths such as /challan_service/../user_service/x or //x.

        The gateway picks the target service from the first path segment, and
        httpx collapses "." and ".." when it forwards. Refusing them here means
        the path the gateway checked is exactly the path the service receives.

    Inputs:
        path:
            The request's URL path.

    Process:
        1. Split the path into segments.
        2. Raise 400 if any segment is empty, "." or ".." (the root path "/" is
           allowed).

    Output:
        None.

        Errors:
            HTTPException: 400 when any segment is empty, "." or "..".
    """
    segments = path.strip("/").split("/")
    if any(segment in {"", ".", ".."} for segment in segments) and path != "/":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path")


def check_origin(request: Request, allowed_origins: list[str]) -> None:
    """
    Purpose:
        Block state-changing requests sent by another website's page (CSRF).

        The auth cookie is SameSite=Lax, which already stops most cross-site
        requests from carrying it. Browsers always send an Origin header on
        cross-origin POST/PUT/DELETE, so checking it also covers same-site pages
        on other ports (SameSite ignores ports). Requests without an Origin
        (curl, server-to-server) are not from a browser page and pass.

    Inputs:
        request:
            The incoming request.

        allowed_origins:
            The frontend origins, e.g. "http://localhost:5173".

    Process:
        1. Read the Origin header.
        2. Raise 403 when the method can change state, an Origin is present,
           and it is not a frontend origin.

    Output:
        None.

        Errors:
            HTTPException: 403 for a non-safe method with a foreign Origin.
    """
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin and origin not in allowed_origins:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not allowed")


async def read_limited_body(request: Request) -> bytes:
    """
    Purpose:
        Read the whole request body, refusing anything over MAX_BODY_BYTES.

    Inputs:
        request:
            The incoming request.

    Process:
        1. Refuse early from Content-Length when the client declares it.
        2. Count bytes while streaming too: a chunked body declares no length,
           and a client can lie about it.

    Output:
        The body bytes (empty for requests without a body).

        Errors:
            HTTPException: 413 when the body is larger than the limit.
    """
    # 1. Refuse early from Content-Length when the client declares it.
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Request body too large")

    # 2. Count bytes while streaming too: a chunked body declares no length,
    # and a client can lie about it.
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Request body too large")
    return bytes(body)
