"""Which signals actually predict conversion? Simple lift analysis over recorded outcomes."""
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Account, Event, Outcome


def signal_frequency(db: Session) -> dict[str, int]:
    return dict(db.execute(select(Event.kind, func.count()).group_by(Event.kind)).all())


def conversion_by_signal(db: Session) -> dict[str, dict]:
    outcomes = {o.account_id: o.converted for o in db.scalars(select(Outcome))}
    if not outcomes:
        return {}
    base = sum(outcomes.values()) / len(outcomes)
    seen = defaultdict(set)
    for aid, kind in db.execute(select(Event.account_id, Event.kind).distinct()):
        if aid in outcomes:
            seen[kind].add(aid)
    out = {}
    for kind, ids in seen.items():
        rate = sum(outcomes[i] for i in ids) / len(ids)
        out[kind] = {"accounts": len(ids), "conversion_rate": round(rate, 3),
                     "lift": round(rate / base, 2) if base else None}
    return out


def scoring_performance(db: Session, threshold: float = 55.0) -> dict:
    tp = fp = fn = tn = 0
    for o in db.scalars(select(Outcome)):
        acct = db.get(Account, o.account_id)
        pred = acct.score >= threshold
        tp += pred and o.converted
        fp += pred and not o.converted
        fn += (not pred) and o.converted
        tn += (not pred) and not o.converted
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": prec, "recall": rec}
