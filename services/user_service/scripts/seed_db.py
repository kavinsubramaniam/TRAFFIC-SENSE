from database import engine, Base
from models import Citizen, StaffUser
from sqlalchemy import text
from faker import Faker
from utils.security import hash_password

import logging

logging.basicConfig(level=logging.INFO)

Base.metadata.create_all(bind=engine)

def seed_db(seed_method: str = "cold"):
    from sqlalchemy.orm import sessionmaker
    session = sessionmaker(bind=engine)()

    if seed_method == "cold":
        try:    
            session.execute(text("TRUNCATE TABLE staff_users RESTART IDENTITY CASCADE"))
            session.execute(text("TRUNCATE TABLE citizens RESTART IDENTITY CASCADE"))
            faker = Faker()
            citizens = []
            staff_users = []
            for _ in range(10):
                citizens.append(
                    Citizen(
                        name=faker.name(),
                        email=faker.email(),
                        driving_license_number=faker.bothify(text='??######'),
                    )
                )
            for role in ["admin", "validator", "validator"]:
                staff_users.append(
                    StaffUser(
                        name=faker.name(),
                        email=faker.unique.email(),
                        password_hash=hash_password("password123"),
                        role=role,
                    )
                )
            session.add_all(citizens)
            session.add_all(staff_users)
            logging.info("Database seeded with %s citizens and %s staff users.", len(citizens), len(staff_users))
        except Exception as e:
            logging.error(f"Error seeding database: {e}")
            session.rollback()
        finally:
            session.commit()
            session.close()
    else:
        existing_citizens = session.query(Citizen).count()
        existing_staff_users = session.query(StaffUser).count()
        if existing_citizens > 0 or existing_staff_users > 0:
            logging.info(
                "Database already has %s citizens and %s staff users. Skipping seeding.",
                existing_citizens,
                existing_staff_users,
            )
            return
