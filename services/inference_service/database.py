"""
MODULE: database.py

Purpose:
    Database connection for the inference service (SQLAlchemy + Postgres).

    Each service owns its own database (inference_service_db); no other service reads
    its tables. The URL comes from INFERENCE_SERVICE_DB_URL: localhost on the host
    machine, the postgres container's name inside Docker (docker-compose.yaml).

Responsibilities:
    - Create the tables that do not exist yet (called at service startup)
      (create_tables).
"""

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base

load_dotenv()

# Fail at startup with a clear message rather than on the first query.
DATABASE_URL = os.getenv("INFERENCE_SERVICE_DB_URL")
if not DATABASE_URL:
    raise RuntimeError("INFERENCE_SERVICE_DB_URL environment variable is not configured")

# The engine connects lazily: importing this module never opens a connection.
# pool_pre_ping tests a pooled connection before use, so a Postgres restart
# does not surface as errors on the next requests.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

# Parent class of every ORM model in models.py.
Base = declarative_base()


def create_tables() -> None:
    """
    Purpose:
        Create the tables that do not exist yet (called at service startup).

        create_all never alters an existing table: a changed column needs a
        manual ALTER TABLE or a reseed (see services/README.md).

    Inputs:
        None.

    Process:
        1. Import models so every table class is registered on Base.
        2. Ask SQLAlchemy to issue CREATE TABLE for each registered table that
           is missing.

    Output:
        None.
    """
    import models  # noqa: F401  (registers the ORM models on Base)

    Base.metadata.create_all(bind=engine)
