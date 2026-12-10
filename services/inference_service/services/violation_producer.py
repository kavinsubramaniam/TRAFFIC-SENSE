"""
MODULE: violation_producer.py

Purpose:
    Publish violation events to Kafka for the challan service.

    Why Kafka: the inference service doesn't need to know about challans or wait
    for them. If the challan service is down, events wait in the topic and are
    stored when its consumer comes back.

Responsibilities:
    - Send violation events to the violation_events topic
      (ViolationEventProducer).
"""

import json
import logging
import os

from confluent_kafka import Producer

from schemas import ViolationEvent

logger = logging.getLogger(__name__)

FLUSH_TIMEOUT_SECONDS = 15  # longest wait for Kafka to acknowledge one event


class ViolationEventProducer:
    """
    Purpose:
        Send violation events to the violation_events topic.

    Attributes:
        topic:
            The Kafka topic (VIOLATION_TOPIC).

        producer:
            The confluent-kafka producer (connects lazily).

    Main operations:
        - publish(): send one event as JSON and wait until Kafka has
          acknowledged it.

    Lifecycle:
        Created once inside the shared InferenceService and kept for the life
        of the process; the Kafka producer keeps its broker connection open
        between events.
    """
    def __init__(self):
        """
        Purpose:
            Read the topic and create the Kafka producer.

        Inputs:
            None.

        Process:
            1. Read VIOLATION_TOPIC.
            2. Create a producer for KAFKA_BOOTSTRAP_SERVERS (it connects
               lazily).

        Output:
            None.
        """
        self.topic = os.getenv("VIOLATION_TOPIC", "violation_events")
        self.producer = Producer({"bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")})

    def publish(self, event: ViolationEvent) -> None:
        """
        Purpose:
            Send one event as JSON and wait until Kafka has acknowledged it.

            flush() waits at most FLUSH_TIMEOUT_SECONDS. Without a timeout an
            unreachable Kafka would block the job forever (stuck "running"); with it,
            the job fails with a clear error instead.

        Inputs:
            event:
                The violation to publish.

        Process:
            1. Serialize the event to JSON bytes.
            2. Queue it on the topic.
            3. Wait up to FLUSH_TIMEOUT_SECONDS for Kafka's acknowledgement;
               raise if it is still undelivered.
            4. Log the published event.

        Output:
            None.

            Errors:
                RuntimeError: When Kafka does not acknowledge in time.
        """
        payload = json.dumps(event.model_dump(mode="json")).encode("utf-8")
        self.producer.produce(self.topic, payload)
        if self.producer.flush(FLUSH_TIMEOUT_SECONDS) > 0:
            raise RuntimeError(f"Kafka did not acknowledge the violation event within {FLUSH_TIMEOUT_SECONDS}s")
        logger.info("Published %s violation from %s to %s", event.violation_type, event.source, self.topic)
