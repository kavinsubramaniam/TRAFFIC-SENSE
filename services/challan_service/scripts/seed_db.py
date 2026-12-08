import logging

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from database import Base, engine


logging.basicConfig(level=logging.INFO)

Base.metadata.create_all(bind=engine)


def seed_db(seed_method: str = "cold"):
    session = sessionmaker(bind=engine)()

    try:
        session.execute(text("TRUNCATE TABLE challans RESTART IDENTITY CASCADE"))
        session.execute(text("TRUNCATE TABLE violations RESTART IDENTITY CASCADE"))
        session.commit()
        logging.info(
            "Challan service database cleared successfully. Tables truncated and primary keys reset. seed_method=%s",
            seed_method,
        )
    except Exception as exc:
        session.rollback()
        logging.error("Error clearing challan service database: %s", exc)
        raise
    finally:
        session.close()
