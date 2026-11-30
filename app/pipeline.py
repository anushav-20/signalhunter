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
