import hashlib

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .claude import ask_claude
from .config import settings
from .models import Account, Alert, Event

ALERT_THRESHOLD = 55.0


def interpret(acct: Account, events: list[Event], reasons: list[str]) -> str:
    kinds = sorted({e.kind for e in events})
    text = ask_claude(
        "You are a sales-intelligence analyst. In 2-3 sentences: what happened, why it signals buying intent, "
        "and the single best next action.",
        f"Account {acct.name or acct.domain}. Signals: {kinds}. Score reasons: {reasons}. "
        f"Recent payloads: {[e.payload for e in events[-5:]]}",
    )
    if text:
        return text
    return (f"{acct.name or acct.domain} shows {', '.join(kinds)} activity ({'; '.join(reasons)}). "
            f"Multiple recent signals suggest an active buying window — reach out today.")


def post_slack(message: str) -> bool:
    if not settings.slack_webhook_url:
        return False
    try:
        return httpx.post(settings.slack_webhook_url, json={"text": message}, timeout=10).is_success
    except httpx.HTTPError:
        return False


def maybe_alert(db: Session, acct: Account, score: float, reasons: list[str]) -> Alert | None:
    """Alert once per (account, score band, signal set); repeated events don't re-notify."""
    if score < ALERT_THRESHOLD:
        return None
    band = int(score // 10)
    sig = ",".join(sorted(r.split(":")[0] for r in reasons))
    fp = hashlib.sha256(f"{acct.id}|{band}|{sig}".encode()).hexdigest()
    if db.scalar(select(Alert.id).where(Alert.fingerprint == fp)):
        return None
    events = list(db.scalars(select(Event).where(Event.account_id == acct.id).order_by(Event.occurred_at)))
    msg = interpret(acct, events, reasons)
    alert = Alert(account_id=acct.id, fingerprint=fp, message=msg, score=score,
                  sent=int(post_slack(f":rotating_light: *{acct.name or acct.domain}* (score {score})\n{msg}")))
    db.add(alert)
    db.flush()
    return alert


def daily_report(db: Session, limit: int = 10) -> list[dict]:
    rows = db.scalars(select(Account).order_by(Account.score.desc()).limit(limit))
    return [{"domain": a.domain, "name": a.name, "score": a.score, "owner": a.owner} for a in rows if a.score > 0]
