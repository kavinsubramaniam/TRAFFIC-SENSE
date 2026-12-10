"""
MODULE: test_consumer.py

Purpose:
    Kafka message parsing tests: valid messages become events, bad ones are skipped.

    Run from services/challan_service: python -m pytest

Responsibilities:
    - Check that valid Kafka messages become events.
    - Check that bad JSON and missing fields are skipped instead of crashing
      the consumer.
"""

import json

from conftest import event
from consumer import parse_violation


def test_valid_message():
    """A valid JSON message becomes a ViolationEvent."""
    payload = json.dumps(event(), default=str).encode()
    parsed = parse_violation(payload)
    assert parsed.vehicle_number is None and parsed.confidence_score == 0.9  # plate added by the verifier


def test_invalid_json_is_skipped():
    """A message that isn't JSON returns None instead of crashing."""
    assert parse_violation(b"not json") is None


def test_missing_field_is_skipped():
    """A message missing a required field returns None."""
    data = event()
    del data["evidence_url"]
    assert parse_violation(json.dumps(data, default=str).encode()) is None
