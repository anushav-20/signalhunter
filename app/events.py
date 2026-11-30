"""Validation, normalisation and idempotent storage of incoming events."""
import hashlib
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Account, Event

EventKind = Literal["funding", "hiring", "web_visit", "product_usage", "crm_activity", "expansion", "tech_posting"]


class IncomingEvent(BaseModel):
    domain: str
    kind: EventKind
    payload: dict = Field(default_factory=dict)
    occurred_at: datetime | None = None
    company_name: str | None = None

    @field_validator("domain")
    @classmethod
    def clean_domain(cls, v: str) -> str:
        v = v.strip().lower().removeprefix("http://").removeprefix("https://").removeprefix("www.").split("/")[0]
        if "." not in v:
            raise ValueError("invalid domain")
        return v


def dedupe_key(ev: IncomingEvent) -> str:
    ts = (ev.occurred_at or datetime.now(timezone.utc))
    # web visits dedupe per visitor per hour; everything else on full content
    bucket = ts.strftime("%Y%m%d%H") if ev.kind == "web_visit" else ts.strftime("%Y%m%d")
    raw = f"{ev.domain}|{ev.kind}|{bucket}|{sorted(ev.payload.items()) if ev.kind != 'web_visit' else ev.payload.get('visitor')}"
    return hashlib.sha256(raw.encode()).hexdigest()


def store_event(db: Session, ev: IncomingEvent) -> tuple[Event | None, Account]:
    """Returns (event, account); event is None if it was a duplicate."""
    acct = db.scalar(select(Account).where(Account.domain == ev.domain))
    if not acct:
        acct = Account(domain=ev.domain, name=ev.company_name)
        db.add(acct)
        db.flush()
    key = dedupe_key(ev)
    if db.scalar(select(Event.id).where(Event.dedupe_key == key)):
        return None, acct
    occurred = ev.occurred_at or datetime.now(timezone.utc)
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=timezone.utc)
    row = Event(account_id=acct.id, kind=ev.kind, payload=ev.payload, occurred_at=occurred, dedupe_key=key)
    db.add(row)
    db.flush()
    return row, acct
