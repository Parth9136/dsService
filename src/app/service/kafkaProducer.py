import json
import os
import logging

from kafka import KafkaProducer

logger = logging.getLogger(__name__)


class KafkaExpenseProducer:
    """Publishes extracted expenses to the Kafka topic consumed by expenseService."""

    def __init__(self):
        host = os.getenv("KAFKA_HOST", "localhost")
        port = os.getenv("KAFKA_PORT", "9092")
        self.topic = os.getenv("KAFKA_TOPIC_EXPENSE", "expense_service")
        self.producer = KafkaProducer(
            bootstrap_servers=f"{host}:{port}",
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            key_serializer=lambda k: (k or "").encode("utf-8"),
        )

    def publish_expense(self, expense, user_id="default"):
        payload = expense.model_dump()
        if not payload.get("user_id"):
            payload["user_id"] = user_id
        self.producer.send(self.topic, key=payload["user_id"], value=payload)
        self.producer.flush()
        logger.info("Published expense event to topic=%s key=%s", self.topic, payload["user_id"])
        return payload
