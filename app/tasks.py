from celery import Celery

from .config import settings
from .db import SessionLocal
from .events import IncomingEvent
from .pipeline import process_event

celery = Celery("signalhunter", broker=settings.redis_url, backend=settings.redis_url)


@celery.task(name="signalhunter.process_event", autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def process_event_task(raw: dict):
    with SessionLocal() as db:
        return process_event(db, IncomingEvent.model_validate(raw))
