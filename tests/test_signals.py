from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.events import IncomingEvent
from app.models import Event
from app.scoring import compute

NOW = datetime.now(timezone.utc)


def ev(kind, days_ago=0, **payload):
    return Event(kind=kind, payload=payload, occurred_at=NOW - timedelta(days=days_ago))


def test_validation_and_domain_normalisation():
    assert IncomingEvent(domain="https://www.Acme.com/x", kind="funding").domain == "acme.com"
    with pytest.raises(ValidationError):
        IncomingEvent(domain="nodot", kind="funding")
    with pytest.raises(ValidationError):
        IncomingEvent(domain="a.com", kind="bogus")


def test_time_decay_reduces_score():
    fresh, _ = compute([ev("funding", 0, amount_usd=20e6)], NOW)
    old, _ = compute([ev("funding", 120, amount_usd=20e6)], NOW)
    assert fresh > old * 3


def test_weak_signals_combine_into_strong_and_saturate():
    single, _ = compute([ev("hiring", 1, roles=5)], NOW)
    combo, reasons = compute([ev("funding", 1, amount_usd=20e6), ev("hiring", 1, roles=15),
                              ev("web_visit", 0)], NOW)
    assert combo > single * 2 and any("combo" in r for r in reasons)
    spam, _ = compute([ev("web_visit", 0) for _ in range(50)], NOW)
    assert spam <= 12  # repeated weak signal saturates


def test_duplicate_events_and_alert_suppression(client):
    body = {"domain": "acme.com", "company_name": "Acme", "kind": "funding", "payload": {"amount_usd": 20_000_000}}
    assert client.post("/webhooks/events", json=body).json()["status"] == "processed"
    assert client.post("/webhooks/events", json=body).json()["status"] == "duplicate"
    r = client.post("/webhooks/events", json={"domain": "acme.com", "kind": "hiring", "payload": {"roles": 15}}).json()
    assert r["score"] > 40
    client.post("/webhooks/events", json={"domain": "acme.com", "kind": "tech_posting", "payload": {"title": "Needs X"}})
    n_alerts = len(client.get("/alerts").json())
    assert n_alerts >= 1
    # same web visit again in same hour: duplicate, no new alert
    visit = {"domain": "acme.com", "kind": "web_visit", "payload": {"visitor": "v1"}}
    client.post("/webhooks/events", json=visit)
    client.post("/webhooks/events", json=visit)
    assert len(client.get("/alerts").json()) <= n_alerts + 1


def test_history_report_and_analytics(client):
    for d, conv in (("win.com", True), ("lose.com", False)):
        client.post("/webhooks/events", json={"domain": d, "kind": "funding", "payload": {"amount_usd": 25e6}})
        client.post("/webhooks/events", json={"domain": d, "kind": "hiring", "payload": {"roles": 12}})
    client.post("/webhooks/events", json={"domain": "win.com", "kind": "tech_posting", "payload": {"t": 1}})
    client.post("/outcomes", json={"domain": "win.com", "converted": True})
    client.post("/outcomes", json={"domain": "lose.com", "converted": False})
    h = client.get("/accounts/win.com/history").json()
    assert len(h["scores"]) == 3 and len(h["events"]) == 3
    assert client.get("/accounts/missing.com/history").status_code == 404
    a = client.get("/analytics").json()
    assert a["signal_frequency"]["funding"] == 2
    assert a["conversion_by_signal"]["tech_posting"]["conversion_rate"] == 1.0
    assert client.get("/reports/daily").json()[0]["domain"] == "win.com"
