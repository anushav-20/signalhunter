from sqlalchemy.orm import Session

from .alerts import maybe_alert
from .events import IncomingEvent, store_event
from .scoring import rescore


def process_event(db: Session, ev: IncomingEvent) -> dict:
    """Validate -> dedupe -> store -> rescore -> alert. Runs inline or inside a Celery worker."""
    row, acct = store_event(db, ev)
    if row is None:
        db.commit()
        return {"status": "duplicate", "account": acct.domain, "score": acct.score}
    hist = rescore(db, acct)
    alert = maybe_alert(db, acct, hist.score, hist.reasons)
    db.commit()
    return {"status": "processed", "account": acct.domain, "score": hist.score, "reasons": hist.reasons,
            "alert": alert.message if alert else None}


import time  # noqa: E402

from pydantic import ValidationError  # noqa: E402

from .config import settings  # noqa: E402
from .models import DeadLetter, utcnow  # noqa: E402


def process_with_dlq(db: Session, payload: dict, max_attempts: int | None = None, source: str = "api",
                     sleep=time.sleep, backoff: float = 0.2) -> dict:
    """Process one raw event with retries. Malformed payloads go straight to the dead-letter table (retrying cannot fix
    them); processing failures are retried with exponential backoff, then dead-lettered. Never raises."""
    attempts = max_attempts or settings.max_attempts
    try:
        ev = IncomingEvent.model_validate(payload)
    except ValidationError as e:
        return _dead_letter(db, payload, f"invalid payload: {e.error_count()} error(s)", 1, source)
    last = None
    for attempt in range(1, attempts + 1):
        try:
            result = process_event(db, ev)
            result["attempts"] = attempt
            return result
        except Exception as e:  # transient DB/Slack/AI failure
            db.rollback()
            last = f"{type(e).__name__}: {e}"
            if attempt < attempts:
                sleep(backoff * 2 ** (attempt - 1))
    return _dead_letter(db, payload, last or "unknown error", attempts, source)


def _dead_letter(db: Session, payload: dict, error: str, attempts: int, source: str) -> dict:
    dl = DeadLetter(payload=payload, error=error, attempts=attempts, source=source)
    db.add(dl)
    db.commit()
    return {"status": "dead_lettered", "dead_letter_id": dl.id, "error": error, "attempts": attempts}


def replay_dead_letter(db: Session, dl: DeadLetter) -> dict:
    if dl.status != "pending":
        raise ValueError(f"dead letter already {dl.status}")
    try:
        result = process_event(db, IncomingEvent.model_validate(dl.payload))
    except Exception as e:
        db.rollback()
        dl = db.get(DeadLetter, dl.id)
        dl.attempts += 1
        dl.error = f"{type(e).__name__}: {e}"
        db.commit()
        return {"status": "failed", "error": dl.error, "attempts": dl.attempts}
    dl.status, dl.resolved_at = "replayed", utcnow()
    db.commit()
    return {"status": "replayed", "result": result}
