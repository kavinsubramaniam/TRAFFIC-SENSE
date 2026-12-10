"""
MODULE: app.py

Purpose:
    User service entry point: citizen and staff login, JWT cookies, profile.

    Private service on port 8001, reachable only through the API gateway on the
    Docker network. Routes are mounted under /user_service, so the gateway can
    forward the full path unchanged.

Responsibilities:
    - Create any missing database tables before the service accepts requests
      (lifespan).
    - Report that the service is running (liveness check, public) (health).
"""

import os

from dotenv import load_dotenv
from fastapi import FastAPI
from contextlib import asynccontextmanager

# Load .env before importing application modules: database.py and
# utils/jwt_auth.py read their settings when they are imported.
load_dotenv()

from routes import router
from database import create_tables


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Purpose:
        Create any missing database tables before the service accepts requests.

        Done at startup rather than at import, so importing the app (as the tests
        do) never needs a running database.

    Inputs:
        app:
            The FastAPI application.

    Process:
        1. Create any missing tables (create_tables).
        2. Yield while the service handles requests.

    Output:
        Yields Control to FastAPI while the service runs.
    """
    create_tables()
    yield


is_production = os.getenv("ENVIRONMENT") == "production"

# Interactive API docs are switched off in production.
app = FastAPI(
    title="TrafficSense User Service",
    description="Handles citizen and staff authentication and user operations.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json"
)

app.include_router(router, prefix="/user_service")


@app.get("/health")
def health():
    """
    Purpose:
        Report that the service is running (liveness check, public).

    Inputs:
        None.

    Process:
        1. Return a fixed status payload; the database is not checked.

    Output:
        A status payload: {"status": "ok", "service": <name>}.
    """
    return {"status": "ok", "service": "user_service"}


if __name__ == "__main__":
    import uvicorn

    environment = os.getenv("ENVIRONMENT", "local")
    port = int(os.getenv("USER_SERVICE_PORT", "8001"))

    uvicorn.run(
        "app:app",
        host="0.0.0.0",  # run from this folder: python app.py
        port=port,
        reload=(environment == "local"),  # auto-restart on code changes locally
    )
