from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import Response

from . import analytics
from .alerts import daily_report
from .security import require_api_key
from .db import get_db, init_db
from .events import IncomingEvent
from .models import Account, Alert, Event, Outcome, ScoreHistory
from .config import settings
from .models import DeadLetter
from .pipeline import process_with_dlq, replay_dead_letter
from .security import verify_webhook

EVENTS = Counter("signalhunter_events_total", "Events received", ["kind", "status"])
ALERTS = Counter("signalhunter_alerts_total", "Alerts created")
DEAD = Counter("signalhunter_dead_letters_total", "Events moved to the dead-letter table", ["source"])


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(title="SignalHunter", description="Real-time buying intent detection", lifespan=lifespan,
              dependencies=[Depends(require_api_key)])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _handle(db: Session, ev: IncomingEvent) -> tuple[dict, int]:
    payload = ev.model_dump(mode="json")
    if settings.async_mode == "celery":
        from .tasks import process_event_task

        task = process_event_task.delay(payload)
        return {"status": "queued", "task_id": task.id}, 202
    result = process_with_dlq(db, payload)
    EVENTS.labels(ev.kind, result["status"]).inc()
    if result["status"] == "dead_lettered":
        DEAD.labels("api").inc()
    if result.get("alert"):
        ALERTS.inc()
    return result, 200


@app.post("/webhooks/events", dependencies=[Depends(verify_webhook)])
def ingest(ev: IncomingEvent, db: Session = Depends(get_db)):
    body, code = _handle(db, ev)
    return JSONResponse(body, status_code=code)


@app.post("/webhooks/events/batch", dependencies=[Depends(verify_webhook)])
def ingest_batch(evs: list[IncomingEvent], db: Session = Depends(get_db)):
    out = [_handle(db, e)[0] for e in evs]
    return {"processed": sum(r["status"] == "processed" for r in out),
            "duplicates": sum(r["status"] == "duplicate" for r in out),
            "queued": sum(r["status"] == "queued" for r in out),
            "dead_lettered": sum(r["status"] == "dead_lettered" for r in out)}


@app.get("/dead-letters")
def dead_letters(status: str = "pending", db: Session = Depends(get_db)):
    return [{"id": d.id, "source": d.source, "error": d.error, "attempts": d.attempts, "status": d.status,
             "payload": d.payload, "created_at": d.created_at.isoformat()}
            for d in db.scalars(select(DeadLetter).where(DeadLetter.status == status).order_by(DeadLetter.id))]


@app.post("/dead-letters/{dl_id}/replay")
def replay(dl_id: int, db: Session = Depends(get_db)):
    dl = db.get(DeadLetter, dl_id)
    if not dl:
        raise HTTPException(404, "dead letter not found")
    try:
        return replay_dead_letter(db, dl)
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/dead-letters/{dl_id}/discard")
def discard(dl_id: int, db: Session = Depends(get_db)):
    from .models import utcnow

    dl = db.get(DeadLetter, dl_id)
    if not dl:
        raise HTTPException(404, "dead letter not found")
    if dl.status != "pending":
        raise HTTPException(409, f"dead letter already {dl.status}")
    dl.status, dl.resolved_at = "discarded", utcnow()
    db.commit()
    return {"status": "discarded"}


@app.get("/accounts")
def accounts(db: Session = Depends(get_db)):
    return [{"id": a.id, "domain": a.domain, "name": a.name, "score": a.score}
            for a in db.scalars(select(Account).order_by(Account.score.desc()))]


@app.get("/accounts/{domain}/history")
def history(domain: str, db: Session = Depends(get_db)):
    a = db.scalar(select(Account).where(Account.domain == domain))
    if not a:
        raise HTTPException(404, "unknown account")
    return {
        "scores": [{"score": s.score, "reasons": s.reasons, "at": s.created_at.isoformat()}
                   for s in db.scalars(select(ScoreHistory).where(ScoreHistory.account_id == a.id).order_by(ScoreHistory.id))],
        "events": [{"kind": e.kind, "payload": e.payload, "at": e.occurred_at.isoformat()}
                   for e in db.scalars(select(Event).where(Event.account_id == a.id).order_by(Event.occurred_at))],
    }


@app.get("/alerts")
def alerts(db: Session = Depends(get_db)):
    return [{"account_id": a.account_id, "score": a.score, "message": a.message, "sent": bool(a.sent)}
            for a in db.scalars(select(Alert).order_by(Alert.id.desc()).limit(50))]


@app.get("/reports/daily")
def report(db: Session = Depends(get_db)):
    return daily_report(db)


class OutcomeIn(BaseModel):
    domain: str
    converted: bool


@app.post("/outcomes")
def outcome(o: OutcomeIn, db: Session = Depends(get_db)):
    a = db.scalar(select(Account).where(Account.domain == o.domain))
    if not a:
        raise HTTPException(404, "unknown account")
    existing = db.scalar(select(Outcome).where(Outcome.account_id == a.id))
    if existing:
        existing.converted = int(o.converted)
    else:
        db.add(Outcome(account_id=a.id, converted=int(o.converted)))
    db.commit()
    return {"ok": True}


@app.get("/analytics")
def analytics_view(db: Session = Depends(get_db)):
    return {"signal_frequency": analytics.signal_frequency(db),
            "conversion_by_signal": analytics.conversion_by_signal(db),
            "scoring_performance": analytics.scoring_performance(db)}
