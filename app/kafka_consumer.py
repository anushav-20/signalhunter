"""Kafka source adapter. `run` works with any iterable of messages that expose `.value` (bytes), so it is testable
without a broker; `main` wires it to a real broker with kafka-python (pip install -r requirements-kafka.txt).

    python -m app.kafka_consumer
"""
import json

from .config import settings
from .db import SessionLocal, init_db
from .pipeline import _dead_letter, process_with_dlq


def handle_message(db, value: bytes) -> dict:
    try:
        payload = json.loads(value)
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
    except ValueError as e:
        return _dead_letter(db, {"raw": value.decode(errors="replace")[:2000]}, f"undecodable message: {e}", 1, "kafka")
    return process_with_dlq(db, payload, source="kafka")


def run(consumer, session_factory=SessionLocal, max_messages: int | None = None) -> list[dict]:
    results = []
    for msg in consumer:
        with session_factory() as db:
            results.append(handle_message(db, msg.value))
        if max_messages and len(results) >= max_messages:
            break
    return results


def main():  # pragma: no cover - needs a broker
    from kafka import KafkaConsumer

    init_db()
    run(KafkaConsumer(settings.kafka_topic, bootstrap_servers=settings.kafka_bootstrap, group_id="signalhunter",
                      enable_auto_commit=True, auto_offset_reset="earliest"))


if __name__ == "__main__":  # pragma: no cover
    main()
