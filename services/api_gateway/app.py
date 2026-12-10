"""
MODULE: app.py

Purpose:
    API Gateway entry point: the single public door to the private services.

    Every browser request except video uploads arrives here (port 8000). The
    gateway authenticates the JWT cookie, then forwards the request to the user
    or challan service on the private Docker network. Those services have no
    published ports, so this is the only way in.

    This file only wires things together: the shared HTTP client, CORS, and one
    catch-all route. The logic lives in utils/handle_gateway_request.py.

Responsibilities:
    - Create one shared HTTP client at startup and close it at shutdown
      (lifespan).
    - Report that the gateway is running (public, used by health checks)
      (health).
    - Catch every other path and hand it to the gateway pipeline (gateway).
"""

from dotenv import load_dotenv

# Load .env before the imports below: they read settings (ports, secret key)
# from the environment when they are imported.
load_dotenv()

import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from utils.handle_gateway_request import handle_gateway_request


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Purpose:
        Create one shared HTTP client at startup and close it at shutdown.

        Reusing one client lets requests share pooled connections to the services
        instead of opening a new TCP connection for every forwarded request.
        Route code reads it from request.app.state.http_client.

    Inputs:
        app:
            The FastAPI application.

    Process:
        1. Create one httpx.AsyncClient with connection, read, write and pool
           timeouts and a connection limit.
        2. Store it on app.state so forward_request.py can reuse it.
        3. Yield while the gateway serves requests.
        4. Close the client at shutdown, releasing its pooled connections.

    Output:
        Yields Control to FastAPI while the application serves requests.
    """
    app.state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            connect=5.0,  # seconds to open a connection to a service
            read=30.0,    # seconds to wait for a service's response
            write=60.0,   # seconds to send the request body
            pool=5.0,     # seconds to wait for a free pooled connection
        ),
        limits=httpx.Limits(
            max_connections=100,          # concurrent connections to all services
            max_keepalive_connections=20,  # idle connections kept for reuse
        ),
        # A redirect from a service is passed back to the browser unchanged
        # rather than followed inside the private network.
        follow_redirects=False,
    )

    try:
        yield
    finally:
        await app.state.http_client.aclose()


is_production = os.getenv("ENVIRONMENT") == "production"

# The interactive API docs are switched off in production so the public
# gateway does not advertise its routes.
app = FastAPI(
    title="TrafficSense API Gateway",
    description="Central entry point for TrafficSense microservices.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)

# Frontend origins allowed to call the gateway from a browser. Comma-separated
# in CORS_ALLOWED_ORIGINS; the same list is used by the cross-site write check
# in utils/request_guards.py.
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

# allow_credentials lets the browser send the auth cookie cross-origin
# (frontend :5173 -> gateway :8000). It requires exact origins, never "*".
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
    allow_headers=["*"],
)

# Methods the catch-all route accepts; anything else gets 405 from FastAPI.
ALL_METHODS = [
    "GET",
    "POST",
    "PUT",
    "DELETE",
    "PATCH",
    "OPTIONS",
    "HEAD"
]


@app.get("/")
@app.get("/health")
async def health():
    """
    Purpose:
        Report that the gateway is running (public, used by health checks).

    Inputs:
        None.

    Process:
        1. Return a fixed status payload; no other service is contacted.

    Output:
        A status payload: {"status": "ok", "service": <name>}.
    """
    return {"status": "ok", "service": "api_gateway"}


@app.api_route("/{path:path}", methods=ALL_METHODS)
async def gateway(request: Request, path: str):
    """
    Purpose:
        Catch every other path and hand it to the gateway pipeline.

    Inputs:
        request:
            The incoming request.

        path:
            The rest of the URL, e.g. "user_service/vehicles". Unused here:
            handle_gateway_request reads request.url.path itself.

    Process:
        1. Pass the request to handle_gateway_request(), which guards,
           authenticates and forwards it.

    Output:
        The response from the target service, or a gateway error response.
    """
    return await handle_gateway_request(request)


if __name__ == "__main__":

    import uvicorn

    # Run from this folder: python app.py
    # Bind to all interfaces; API_GATEWAY_NAME is the Docker hostname other
    # services use to reach this one, not an address to bind to.
    environment = os.getenv("ENVIRONMENT", "local")
    port = int(os.getenv("API_GATEWAY_PORT", "8000"))

    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=port,
        reload=(environment == "local")  # auto-restart on code changes locally
    )
