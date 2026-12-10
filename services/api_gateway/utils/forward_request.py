"""
MODULE: forward_request.py

Purpose:
    Forward an authenticated gateway request to its private microservice.

    Called by handle_gateway_request.py after the guards and the token check.
    The first path segment names the service (/user_service/vehicles ->
    user_service). The request is replayed to that service on the private
    Docker network with:

        - connection-specific headers removed (they belong to the browser's
          connection, not to the new one),
        - client-sent X-User-* headers removed and replaced by the identity the
          gateway verified, so nobody can claim another user's ID or role,
        - the same method, path, query string and body.

    The service's response (status, body, headers, cookies) is relayed back.

Responsibilities:
    - Build the internal base URL of a microservice (get_service_url).
    - Build the headers to send to the target service
      (get_forwarded_headers).
    - Pick the service's response headers that are safe to relay
      (get_response_headers).
    - Send the request to its microservice and return that service's
      response (forward_request).
"""

import os
import logging

import httpx
from fastapi import Request, Response

from utils.request_guards import read_limited_body

logger = logging.getLogger(__name__)

# Only these services can receive requests through the gateway.
AVAILABLE_SERVICES = {
    "user_service",
    "inference_service",
    "challan_service",
}

# The identity headers private services trust (see each service's auth.py).
IDENTITY_HEADERS = (
    "X-User-Id",
    "X-User-Role",
)

# Headers that belong to one HTTP connection and should not
# be forwarded to another connection.
HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


def get_service_url(service_name: str, service_port: str) -> str:
    """
    Purpose:
        Build the internal base URL of a microservice.

        The host comes from <SERVICE>_HOST (e.g. CHALLAN_SERVICE_HOST):
        "localhost" when running with python app.py (the .env default), and the
        compose service name inside Docker's private network (set by the
        x-docker-env block in docker-compose.yaml).

    Inputs:
        service_name:
            Target service, e.g. "challan_service".

        service_port:
            Port the service listens on, e.g. "8005".

    Process:
        1. Read <SERVICE>_HOST from the environment, defaulting to localhost.
        2. Combine it with the port into an http:// URL.

    Output:
        A base URL such as "http://challan_service:8005".
    """
    host = os.getenv(f"{service_name.upper()}_HOST", "localhost")

    return f"http://{host}:{service_port}"


def get_forwarded_headers(
    request: Request,
    include_identity: bool = True
) -> httpx.Headers:
    """
    Purpose:
        Build the headers to send to the target service.

    Inputs:
        request:
            The request the gateway received.

        include_identity:
            Whether to add the verified X-User-Id and X-User-Role (False for
            public routes, which have no identity).

    Process:
        1. Drop hop-by-hop headers, plus any extra ones the client listed in its
           Connection header (HTTP/1.1 lets a client mark more as hop-by-hop).
        2. These headers are generated for the new downstream connection: Host
           must be the service's address, and httpx sets Content-Length from the
           body.
        3. Never trust identity information supplied directly by the client: the
           private services believe these headers without checking a token.
        4. Add the identity the gateway verified from the JWT.

    Output:
        A cleaned copy of the client's headers.
    """
    headers = httpx.Headers(request.headers)

    # 1. Drop hop-by-hop headers, plus any extra ones the client listed in
    # its Connection header (HTTP/1.1 lets a client mark more as hop-by-hop).
    connection_headers = headers.get("Connection", "")
    connection_tokens = {
        name.strip().lower()
        for name in connection_headers.split(",")
        if name.strip()
    }

    for name in HOP_BY_HOP_HEADERS | connection_tokens:
        headers.pop(name, None)

    # 2. These headers are generated for the new downstream connection: Host must
    # be the service's address, and httpx sets Content-Length from the body.
    for name in ("Host", "Content-Length"):
        headers.pop(name, None)

    # 3. Never trust identity information supplied directly by the client:
    # the private services believe these headers without checking a token.
    for name in IDENTITY_HEADERS:
        headers.pop(name, None)

    # 4. Add the identity the gateway verified from the JWT.
    if include_identity:
        user_id = getattr(request.state, "user_id", None)
        role = getattr(request.state, "role", None)

        if user_id is not None:
            headers["X-User-Id"] = str(user_id)

        if role is not None:
            headers["X-User-Role"] = str(role)

    return headers


def get_response_headers(response: httpx.Response) -> list[tuple[str, str]]:
    """
    Purpose:
        Pick the service's response headers that are safe to relay.

    Inputs:
        response:
            The target service's response.

    Process:
        1. Collect the hop-by-hop headers, including any named in the service's
           Connection header.
        2. Add content-length and content-encoding, which no longer describe
           the decoded body.
        3. Return every other header as (name, value) pairs, keeping repeated
           ones.

    Output:
        (name, value) pairs. A list, not a dict, so repeated headers such as
        several Set-Cookie lines are all kept.
    """
    connection_headers = response.headers.get("Connection", "")
    connection_tokens = {
        name.strip().lower()
        for name in connection_headers.split(",")
        if name.strip()
    }

    # httpx has already decompressed the body, so the original encoding and
    # length would describe bytes the browser never receives.
    excluded_headers = (
        HOP_BY_HOP_HEADERS
        | connection_tokens
        | {"content-length", "content-encoding"}
    )

    return [
        (name, value)
        for name, value in response.headers.multi_items()
        if name.lower() not in excluded_headers
    ]


async def forward_request(request: Request) -> Response:
    """
    Purpose:
        Send the request to its microservice and return that service's response.

    Inputs:
        request:
            The request the gateway received. request.state.user_id and
            request.state.role are set when the caller is signed in.

    Process:
        1. The first path segment names the target service.
        2. Its port comes from <SERVICE>_PORT, e.g. CHALLAN_SERVICE_PORT.
        3. Keep the full path: services mount their routes under their own name
           (e.g. /user_service/vehicles), so nothing is stripped.
        4. Public routes do not have authenticated identity claims.
        5. Reuse the shared client created in app.py's lifespan.
        6. Relay status, body and headers. append() (not item assignment) keeps
           every Set-Cookie header the service sent.

    Output:
        The service's response, or a plain-text error: 404 for an unknown
        service, 503 when its port is not configured, 504 on timeout, 502
        when the service cannot be reached.

        Errors:
            HTTPException: 413 when the body is too large (read_limited_body).
    """
    # 1. The first path segment names the target service.
    service_name = request.url.path.strip("/").split("/", 1)[0]

    if not service_name or service_name not in AVAILABLE_SERVICES:
        return Response(
            content="Service not found",
            status_code=404,
            media_type="text/plain",
        )

    # 2. Its port comes from <SERVICE>_PORT, e.g. CHALLAN_SERVICE_PORT.
    service_port = os.getenv(f"{service_name.upper()}_PORT")

    if not service_port:
        logger.error("Port configuration missing for %s", service_name)

        return Response(
            content="Service temporarily unavailable",
            status_code=503,
            media_type="text/plain",
        )

    # 3. Keep the full path: services mount their routes under their own
    # name (e.g. /user_service/vehicles), so nothing is stripped.
    base_url = get_service_url(service_name, service_port)

    downstream_url = base_url + request.url.path

    if request.url.query:
        downstream_url += f"?{request.url.query}"

    # 4. Public routes do not have authenticated identity claims.
    include_identity = getattr(request.state, "user_id", None) is not None

    headers = get_forwarded_headers(request, include_identity)
    # Bodies are buffered (small JSON only), with a size cap: see request_guards.
    body = await read_limited_body(request)

    logger.info(
        "Forwarding %s request to %s",
        request.method,
        service_name,
    )

    try:
        # 5. Reuse the shared client created in app.py's lifespan.
        client: httpx.AsyncClient = request.app.state.http_client

        downstream_response = await client.request(
            method=request.method,
            url=downstream_url,
            headers=headers,
            content=body,
        )

        # 6. Relay status, body and headers. append() (not item assignment)
        # keeps every Set-Cookie header the service sent.
        gateway_response = Response(
            content=downstream_response.content,
            status_code=downstream_response.status_code,
        )
        for name, value in get_response_headers(downstream_response):
            gateway_response.headers.append(name, value)
        return gateway_response

    except httpx.TimeoutException:
        logger.warning("Request to %s timed out", service_name)

        return Response(
            content="Downstream service timed out",
            status_code=504,
            media_type="text/plain",
        )

    except httpx.RequestError as error:
        # Log only the error type: the message can contain internal URLs.
        logger.error(
            "Communication with %s failed: %s",
            service_name,
            type(error).__name__,
        )

        return Response(
            content="Unable to communicate with downstream service",
            status_code=502,
            media_type="text/plain",
        )
