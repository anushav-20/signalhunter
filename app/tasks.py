from celery import Celery

from .config import settings
from .db import SessionLocal
from .pipeline import process_with_dlq

celery = Celery("signalhunter", broker=settings.redis_url, backend=settings.redis_url)
celery.conf.task_acks_late = True  # a worker crash re-delivers the message instead of losing the event


@celery.task(name="signalhunter.process_event", bind=True)
def process_event_task(self, raw: dict):
    """Retries with backoff happen inside process_with_dlq; exhausted events land in the dead-letter table."""
    with SessionLocal() as db:
        return process_with_dlq(db, raw, source="celery")
