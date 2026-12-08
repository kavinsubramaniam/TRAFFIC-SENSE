from confluent_kafka import Producer
from datetime import datetime
import json



conf = {
    "bootstrap.servers": "localhost:9092"
}

producer = Producer(conf)

topic = "violation_events"

data = {
    "vehicle_number": "TN01CB1240",
    "violation_type": "no_helmet",
    "source": "camera_2",
    "evidence_url": "http://example.com/evidence/violation123.jpg",
    "confidence_score": 0.85,
    "timestamp": datetime.now().isoformat()
}


producer.produce(topic, json.dumps(data).encode("utf-8"))
producer.flush()

print("Message sent")