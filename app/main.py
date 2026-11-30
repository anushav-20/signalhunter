from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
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
from .pipeline import process_event

EVENTS = Counter("signalhunter_events_total", "Events received", ["kind", "status"])
ALERTS = Counter("signalhunter_alerts_total", "Alerts created")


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


@app.post("/webhooks/events")
def ingest(ev: IncomingEvent, db: Session = Depends(get_db)):
    result = process_event(db, ev)
    EVENTS.labels(ev.kind, result["status"]).inc()
    if result.get("alert"):
        ALERTS.inc()
    return result


@app.post("/webhooks/events/batch")
def ingest_batch(evs: list[IncomingEvent], db: Session = Depends(get_db)):
    out = [process_event(db, e) for e in evs]
    for e, r in zip(evs, out):
        EVENTS.labels(e.kind, r["status"]).inc()
    return {"processed": sum(r["status"] == "processed" for r in out),
            "duplicates": sum(r["status"] == "duplicate" for r in out)}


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
