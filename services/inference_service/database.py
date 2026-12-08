import logging
import os

import dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base


dotenv.load_dotenv()
logging.basicConfig(level=logging.INFO)

SERVICE_NAME = os.getenv("INFERENCE_SERVICE_NAME", "inference_service")
DATABASE_URL = os.getenv(f"{SERVICE_NAME.upper()}_DB_URL")

logging.info("Connecting inference service database at %s", DATABASE_URL)
engine = create_engine(DATABASE_URL)
Base = declarative_base()
