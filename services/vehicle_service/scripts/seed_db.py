import logging
import os
import random

import dotenv
from faker import Faker
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from database import Base, engine
from models import Vehicle


dotenv.load_dotenv()
logging.basicConfig(level=logging.INFO)

Base.metadata.create_all(bind=engine)

user_engine = create_engine(os.getenv("USER_SERVICE_DB_URL"))


def _get_citizen_dl_numbers() -> list[str]:
    with user_engine.connect() as connection:
        result = connection.execute(text("SELECT driving_license_number FROM citizens"))
        return [row[0] for row in result.fetchall()]


def _generate_vehicle_number(faker: Faker) -> str:
    return (
        f"{faker.random_uppercase_letter()}{faker.random_uppercase_letter()}"
        f"{faker.random_int(min=1, max=99):02d}"
        f"{faker.random_uppercase_letter()}{faker.random_uppercase_letter()}"
        f"{faker.random_int(min=0, max=9999):04d}"
    )


def seed_db(seed_method: str = "cold"):
    session = sessionmaker(bind=engine)()
    citizen_dl_numbers = _get_citizen_dl_numbers()

    if not citizen_dl_numbers:
        logging.error("No citizens found in user_service database. Seed citizens before seeding vehicles.")
        session.close()
        return

    if seed_method == "cold":
        try:
            session.execute(text("TRUNCATE TABLE vehicles RESTART IDENTITY CASCADE"))
            faker = Faker()
            vehicles = []
            for _ in range(20):
                vehicles.append(
                    Vehicle(
                        vehicle_number=_generate_vehicle_number(faker),
                        owner_dl=random.choice(citizen_dl_numbers),
                    )
                )

            session.add_all(vehicles)
            logging.info(
                "Database seeded with %s vehicles linked to %s citizen DL numbers.",
                len(vehicles),
                len(citizen_dl_numbers),
            )
        except Exception as exc:
            logging.error("Error seeding vehicle database: %s", exc)
            session.rollback()
        finally:
            session.commit()
            session.close()
    else:
        existing_vehicles = session.query(Vehicle).count()
        if existing_vehicles > 0:
            logging.info("Database already has %s vehicles. Skipping seeding.", existing_vehicles)
            session.close()
            return

        try:
            faker = Faker()
            vehicles = []
            for _ in range(10):
                vehicles.append(
                    Vehicle(
                        vehicle_number=_generate_vehicle_number(faker),
                        owner_dl=random.choice(citizen_dl_numbers),
                    )
                )

            session.add_all(vehicles)
            session.commit()
            logging.info(
                "Warm-seeded database with %s vehicles linked to citizen DL numbers.",
                len(vehicles),
            )
        except Exception as exc:
            logging.error("Error warm-seeding vehicle database: %s", exc)
            session.rollback()
        finally:
            session.close()
