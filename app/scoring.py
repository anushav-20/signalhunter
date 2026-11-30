"""Weighted, time-decayed intent scoring with weak-signal combination."""
import math
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Account, Event, ScoreHistory

WEIGHTS = {"funding": 30, "hiring": 18, "expansion": 15, "tech_posting": 22,
           "web_visit": 6, "product_usage": 10, "crm_activity": 8}
HALF_LIFE_DAYS = {"funding": 45, "hiring": 30, "expansion": 60, "tech_posting": 30,
                  "web_visit": 7, "product_usage": 14, "crm_activity": 14}
# A kind's contribution saturates: ten visits aren't ten times one visit.
MAX_PER_KIND = 2.0
COMBO_BONUS = {frozenset({"funding", "hiring"}): 12, frozenset({"hiring", "web_visit"}): 8,
               frozenset({"tech_posting", "web_visit"}): 10, frozenset({"funding", "expansion"}): 8}


def _magnitude(ev: Event) -> float:
    p = ev.payload or {}
    if ev.kind == "funding":
        return min(max(float(p.get("amount_usd", 5e6)) / 20e6, 0.3), 1.5)
    if ev.kind == "hiring":
        return min(max(float(p.get("roles", 1)) / 10, 0.2), 1.5)
    return 1.0


def compute(events: list[Event], now: datetime | None = None) -> tuple[float, list[str]]:
    now = now or datetime.now(timezone.utc)
    per_kind: dict[str, float] = {}
    for ev in events:
        occurred = ev.occurred_at if ev.occurred_at.tzinfo else ev.occurred_at.replace(tzinfo=timezone.utc)
        age = max((now - occurred).total_seconds() / 86400, 0)
        decay = math.pow(0.5, age / HALF_LIFE_DAYS.get(ev.kind, 30))
        per_kind[ev.kind] = per_kind.get(ev.kind, 0) + decay * _magnitude(ev)
    score, reasons = 0.0, []
    for kind, v in per_kind.items():
        pts = WEIGHTS.get(kind, 5) * min(v, MAX_PER_KIND)
        if pts >= 1:
            score += pts
            reasons.append(f"{kind}: +{pts:.0f}")
    active = {k for k, v in per_kind.items() if v > 0.25}
    for combo, bonus in COMBO_BONUS.items():
        if combo <= active:
            score += bonus
            reasons.append(f"combo {'+'.join(sorted(combo))}: +{bonus}")
    return round(min(score, 100.0), 1), reasons


def rescore(db: Session, acct: Account, now: datetime | None = None) -> ScoreHistory:
    events = list(db.scalars(select(Event).where(Event.account_id == acct.id)))
    score, reasons = compute(events, now)
    acct.score = score
    row = ScoreHistory(account_id=acct.id, score=score, reasons=reasons)
    db.add(row)
    db.flush()
    return row
