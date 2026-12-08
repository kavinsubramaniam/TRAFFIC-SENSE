from confluent_kafka import Consumer
from services import ViolationService
from models import Violation

import json

class KafkaService:
    def __init__(self):
        self.conf = {
            "bootstrap.servers": "localhost:9092",
            "group.id": "violation-consumers",
            "auto.offset.reset": "earliest"
        }
        self.consumer = Consumer(self.conf)
        self.violation_service = ViolationService()

    def consume_violations(self):

        self.consumer.subscribe(["violation_events"])

        print("Waiting for messages...")

        while True:
            msg = self.consumer.poll(1.0)

            if msg is None:
                continue

            if msg.error():
                print("Error:", msg.error())
                continue

            data = json.loads(msg.value().decode("utf-8"))
            print("Received:", data)

            violation = Violation(
                vehicle_number=data["vehicle_number"],
                violation_type=data["violation_type"],
                source=data["source"],
                evidence_url=data["evidence_url"],
                confidence_score=data["confidence_score"],
                timestamp=data["timestamp"]
            )
            
            self.violation_service.add_violation(violation)

if __name__ == "__main__":
    kafka_service = KafkaService()
    kafka_service.consume_violations()
