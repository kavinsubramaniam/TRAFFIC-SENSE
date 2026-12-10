"""
MODULE: app.py

Purpose:
    Inference service entry point: video uploads, DeepStream jobs, evidence images.

    Port 8004 is published, unlike the other services: browsers upload videos
    here directly so large files never pass through the gateway. Because of that
    this service does its own checks that the gateway would otherwise do:

        - CORS with cookies for the frontend origin,
        - the cookie's JWT (auth.py),
        - refusing cross-site writes (reject_cross_site_writes below).

    Job and evidence requests from the dashboard still go through the gateway.

Responsibilities:
    - Prepare the service before it accepts requests (lifespan).
    - Refuse POST/PUT/DELETE requests sent by another website's page (CSRF)
      (reject_cross_site_writes).
    - Report that the service is running (liveness check, public) (health).
"""

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# Load .env before importing database.py and routes.py, which read settings on import.
load_dotenv()

from database import create_tables  # noqa: E402
from routes import get_inference_service, router  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Purpose:
        Prepare the service before it accepts requests.

    Inputs:
        app:
            The FastAPI application.

    Process:
        1. Create missing database tables and the MinIO evidence bucket.
        2. Mark jobs a previous run left "queued" or "running" as failed: their
           background task died with the old process, so they can never finish.

    Output:
        Yields Control to FastAPI while the service runs.
    """
    create_tables()
    service = get_inference_service()
    service.evidence_storage.ensure_bucket()
    interrupted = service.job_service.fail_unfinished_jobs()
    if interrupted:
        logging.getLogger(__name__).warning("Marked %s interrupted job(s) as failed", interrupted)
    yield


is_production = os.getenv("ENVIRONMENT") == "production"

app = FastAPI(
    title="TrafficSense Inference Service",
    description="Video upload, DeepStream processing jobs and violation evidence.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None,
    openapi_url=None if is_production else "/openapi.json",
)

# Frontend origins allowed to call this service with cookies (same list as the gateway).
allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,  # the browser sends the access_token cookie
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/inference_service")


# Cross-site request check, same rule as the gateway's request_guards.check_origin.
# This service is public (direct uploads), so it can't rely on the gateway for it.
@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    """
    Purpose:
        Refuse POST/PUT/DELETE requests sent by another website's page (CSRF).

        Browsers send Origin on every cross-origin POST. A multipart upload is a
        "simple" request that CORS does not preflight, so without this check a page
        on another localhost port (same site, so the Lax cookie is sent) could start
        jobs as the signed-in staff member.

    Inputs:
        request:
            The incoming request.

        call_next:
            The rest of the app.

    Process:
        1. Read the Origin header.
        2. Return 403 when the method can change state, an Origin is present,
           and it is not a frontend origin.
        3. Otherwise pass the request on to the app.

    Output:
        403 JSON for a foreign origin, otherwise the app's response.
    """
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in allowed_origins:
        return JSONResponse(status_code=403, content={"detail": "Origin not allowed"})
    return await call_next(request)


@app.get("/health")
def health():
    """
    Purpose:
        Report that the service is running (liveness check, public).

    Inputs:
        None.

    Process:
        1. Return a fixed status payload; no dependency is checked.

    Output:
        A status payload: {"status": "ok", "service": <name>}.
    """
    return {"status": "ok", "service": "inference_service"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host="0.0.0.0",  # run from this folder: python app.py
        port=int(os.getenv("INFERENCE_SERVICE_PORT", "8004")),
        reload=os.getenv("ENVIRONMENT", "local") == "local",
    )
