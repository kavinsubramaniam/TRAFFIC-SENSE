"""
MODULE: app.py

Purpose:
    Challan service entry point: violations under review and issued challans.

    Private service on port 8005, reachable only through the API gateway. Its
    Kafka consumer (consumer.py) runs as a separate process/container and writes
    to the same database. Routes are mounted under /challan_service, so the
    gateway forwards the full path unchanged.

Responsibilities:
    - Create any missing database tables before the service accepts requests
      (lifespan).
    - Report that the service is running (liveness check, public) (health).
"""

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI

# Load .env before importing database.py, which reads the database URL on import.
load_dotenv()

from database import create_tables  # noqa: E402
from routes import router  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Purpose:
        Create any missing database tables before the service accepts requests.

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

app = FastAPI(
    title="TrafficSense Challan Service",
    description="Violations under review and issued challans.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_production else "/docs",
    redoc_url=None,
    openapi_url=None if is_production else "/openapi.json",
)

app.include_router(router, prefix="/challan_service")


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
    return {"status": "ok", "service": "challan_service"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app:app",
        host="0.0.0.0",  # run from this folder: python app.py
        port=int(os.getenv("CHALLAN_SERVICE_PORT", "8005")),
        reload=os.getenv("ENVIRONMENT", "local") == "local",
    )
