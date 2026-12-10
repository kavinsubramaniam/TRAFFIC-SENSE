"""
MODULE: database.py

Purpose:
    Database connection for the user service (SQLAlchemy + Postgres).

    The service owns user_service_db (citizens and staff accounts); no other
    service reads its tables. The URL comes from USER_SERVICE_DB_URL: localhost
    on the host machine, the postgres container's name inside Docker.

Responsibilities:
    - Create the tables that do not exist yet (called at service startup)
      (create_tables).
"""

import os
import logging

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base

load_dotenv()

logger = logging.getLogger(__name__)

# Fail at startup with a clear message rather than on the first query.
DATABASE_URL = os.getenv("USER_SERVICE_DB_URL")

if not DATABASE_URL:
    raise RuntimeError(
        "USER_SERVICE_DB_URL environment variable is not configured"
    )

# The engine connects lazily: importing this module never opens a connection.
# pool_pre_ping tests a pooled connection before use, so a Postgres restart
# does not surface as errors on the next requests.
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)

# Parent class of every ORM model in models.py.
Base = declarative_base()

# The URL is deliberately not logged: it contains the database password.
logger.info("User Service database engine configured")


def create_tables():
    """
    Purpose:
        Create the tables that do not exist yet (called at service startup).

        create_all never alters an existing table: a changed column needs a
        manual ALTER TABLE or a reseed (see services/README.md).

    Inputs:
        None.

    Process:
        1. Ask SQLAlchemy to issue CREATE TABLE for every model on Base whose
           table is missing.

    Output:
        None.
    """
    Base.metadata.create_all(bind=engine)
