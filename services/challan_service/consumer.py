"""
MODULE: consumer.py

Purpose:
    Kafka consumer: store the violations reported by the inference service.

        inference_service --(violation_events topic)--> this consumer
            --> violations table (status "pending") --> staff review in the UI

    It runs as its own process (the challan_consumer container), separate from
    the API, so a slow database never blocks HTTP requests and vice versa.

    Run from this folder: python consumer.py

Responsibilities:
    - Turn one Kafka message into a validated ViolationEvent
      (parse_violation).
    - Poll the topic forever and store each valid violation (run).
"""

import json
import logging
import os

from confluent_kafka import Consumer
from dotenv import load_dotenv
from pydantic import ValidationError

# Load .env before importing database.py, which reads the database URL on import.
load_dotenv()

from dao import DataAccessObject  # noqa: E402
from database import create_tables  # noqa: E402
from schemas import ViolationEvent  # noqa: E402
from services import VehicleServiceClient, ViolationService  # noqa: E402

logger = logging.getLogger("challan_consumer")

TOPIC = os.getenv("VIOLATION_TOPIC", "violation_events")


def parse_violation(payload: bytes) -> ViolationEvent | None:
    """
    Purpose:
        Turn one Kafka message into a validated ViolationEvent.

    Inputs:
        payload:
            The raw message bytes (JSON).

    Process:
        1. Decode the bytes as JSON.
        2. Validate the result against ViolationEvent.
        3. On bad JSON, bad encoding or missing fields, log the error and
           return None.

    Output:
        The event, or None when the message is not valid JSON or is missing
        fields (it is logged and skipped instead of crashing the consumer).
    """
    try:
        return ViolationEvent.model_validate(json.loads(payload))
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
        logger.error("Skipping invalid violation message: %s", exc)
        return None


def run() -> None:
    """
    Purpose:
        Poll the topic forever and store each valid violation.

        At-least-once delivery: the offset is committed only after the violation is
        stored. If storing fails (database down), the exception stops the consumer,
        Docker restarts it, and Kafka hands the same message out again, so nothing
        is lost. A message delivered twice is recognised by its unique evidence_url
        and skipped.

        The consumer group lets several consumers share the work; "earliest" means
        a new group starts from the oldest message.

    Inputs:
        None.

    Process:
        1. Create missing tables and build the ViolationService.
        2. Create a Kafka consumer in the consumer group with auto-commit off,
           and subscribe to the topic.
        3. Poll for messages; skip empty polls and Kafka errors.
        4. Parse each message and store the violation (a duplicate returns None
           and is logged).
        5. Commit the message's offset only after it was handled; invalid
           messages are committed too, since retrying can't fix them.
        6. Close the consumer on shutdown.

    Output:
        None.
    """
    create_tables()
    violation_service = ViolationService(DataAccessObject(), VehicleServiceClient())
    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        "group.id": os.getenv("KAFKA_CONSUMER_GROUP", "violation-consumers"),
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,  # commit by hand, after the row is stored
    })
    consumer.subscribe([TOPIC])
    logger.info("Listening on topic %s", TOPIC)
    try:
        while True:
            message = consumer.poll(1.0)  # wait up to 1 s; None means no new message
            if message is None:
                continue
            if message.error():
                logger.error("Kafka error: %s", message.error())
                continue
            event = parse_violation(message.value())
            if event is not None:
                violation = violation_service.add_violation(event)
                if violation is None:
                    logger.info("Skipped duplicate event for %s", event.evidence_url)
                else:
                    logger.info("Stored %s violation %s (pending review)",
                                violation.violation_type, violation.violation_id)
            # Invalid messages are committed too: retrying them would never succeed.
            consumer.commit(message=message, asynchronous=False)
    except KeyboardInterrupt:
        logger.info("Stopping consumer")
    finally:
        consumer.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    run()
