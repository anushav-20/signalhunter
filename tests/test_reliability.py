import json
from types import SimpleNamespace

import httpx
import pytest

from app import alerts as alerts_mod
from app import pipeline
from app.config import settings
from app.kafka_consumer import run
from app.models import Account, Alert, DeadLetter, Event
from app.security import sign

EV = {"domain": "acme.com", "company_name": "Acme", "kind": "funding", "payload": {"amount_usd": 20_000_000}}


def flaky(real, fail_times):
    state = {"n": 0}

    def wrapper(db, ev):
        state["n"] += 1
        if state["n"] <= fail_times:
            raise ConnectionError("database connection lost")
        return real(db, ev)
    return wrapper, state


def test_retry_then_success(db, monkeypatch):
    w, state = flaky(pipeline.process_event, 2)
    monkeypatch.setattr(pipeline, "process_event", w)
    r = pipeline.process_with_dlq(db, EV, max_attempts=3, sleep=lambda s: None)
    assert r["status"] == "processed" and r["attempts"] == 3 and state["n"] == 3
    assert db.query(DeadLetter).count() == 0


def test_exhausted_retries_go_to_dead_letter_and_can_be_replayed(db, monkeypatch):
    w, _ = flaky(pipeline.process_event, 99)
    monkeypatch.setattr(pipeline, "process_event", w)
    r = pipeline.process_with_dlq(db, EV, max_attempts=3, sleep=lambda s: None)
    assert r["status"] == "dead_lettered" and r["attempts"] == 3
    dl = db.query(DeadLetter).one()
    assert dl.status == "pending" and dl.payload["domain"] == "acme.com" and "connection lost" in dl.error
    assert db.query(Event).count() == 0  # nothing half-written
    # still broken: replay fails and the attempt count grows
    assert pipeline.replay_dead_letter(db, dl)["status"] == "failed" and db.get(DeadLetter, dl.id).attempts == 4
    # fixed: replay succeeds exactly once
    monkeypatch.undo()
    assert pipeline.replay_dead_letter(db, db.get(DeadLetter, dl.id))["status"] == "replayed"
    assert db.query(Event).count() == 1 and db.get(DeadLetter, dl.id).status == "replayed"
    with pytest.raises(ValueError):
        pipeline.replay_dead_letter(db, db.get(DeadLetter, dl.id))


def test_malformed_payload_is_dead_lettered_without_retrying(db):
    sleeps = []
    r = pipeline.process_with_dlq(db, {"domain": "nodot", "kind": "bogus"}, sleep=sleeps.append)
    assert r["status"] == "dead_lettered" and r["attempts"] == 1 and sleeps == []


def test_dead_letter_api_replay_and_discard(client, db, monkeypatch):
    w, _ = flaky(pipeline.process_event, 99)
    monkeypatch.setattr(pipeline, "process_event", w)
    monkeypatch.setattr(settings, "max_attempts", 1)
    assert client.post("/webhooks/events", json=EV).json()["status"] == "dead_lettered"
    other = {**EV, "domain": "globex.io"}
    client.post("/webhooks/events", json=other)
    items = client.get("/dead-letters").json()
    assert len(items) == 2
    monkeypatch.undo()
    assert client.post(f"/dead-letters/{items[0]['id']}/replay").json()["status"] == "replayed"
    assert client.post(f"/dead-letters/{items[0]['id']}/replay").status_code == 409
    assert client.post(f"/dead-letters/{items[1]['id']}/discard").json()["status"] == "discarded"
    assert client.get("/dead-letters").json() == [] and client.post("/dead-letters/999/replay").status_code == 404


def test_celery_mode_queues_and_worker_task_processes(client, db, monkeypatch):
    from app import tasks
    sent = []
    monkeypatch.setattr(settings, "async_mode", "celery")
    monkeypatch.setattr(tasks.process_event_task, "delay", lambda payload: sent.append(payload) or SimpleNamespace(id="t-1"))
    r = client.post("/webhooks/events", json=EV)
    assert r.status_code == 202 and r.json() == {"status": "queued", "task_id": "t-1"} and sent[0]["domain"] == "acme.com"
    assert db.query(Event).count() == 0  # the API did not process it inline
    # what the worker runs:
    monkeypatch.setattr(tasks, "SessionLocal", lambda: _Ctx(db))
    out = tasks.process_event_task.run(sent[0])
    assert out["status"] == "processed" and db.query(Event).count() == 1


class _Ctx:
    def __init__(self, db): self.db = db
    def __enter__(self): return self.db
    def __exit__(self, *a): return False


def test_signed_webhooks(client, monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", "topsecret")
    monkeypatch.setattr(settings, "api_key", "k")  # signed webhooks need no API key
    body = json.dumps(EV).encode()
    h = {"content-type": "application/json"}
    assert client.post("/webhooks/events", content=body, headers=h).status_code == 401
    assert client.post("/webhooks/events", content=body, headers={**h, "X-Signature": "sha256=bad"}).status_code == 401
    assert client.post("/webhooks/events", content=body, headers={**h, "X-Signature": sign("topsecret", body)}).status_code == 200
    assert client.get("/accounts").status_code == 401  # non-webhook routes still need the key


def test_kafka_consumer_processes_and_dead_letters_bad_messages(db):
    msgs = [SimpleNamespace(value=json.dumps(EV).encode()), SimpleNamespace(value=b"not json{"),
            SimpleNamespace(value=json.dumps({"domain": "x.io", "kind": "hiring", "payload": {"roles": 9}}).encode())]
    out = run(iter(msgs), session_factory=lambda: _Ctx(db))
    assert [o["status"] for o in out] == ["processed", "dead_lettered", "processed"]
    dl = db.query(DeadLetter).one()
    assert dl.source == "kafka" and "undecodable" in dl.error


def test_slack_alert_is_posted_and_failures_do_not_crash(db, monkeypatch):
    posted = []
    monkeypatch.setattr(settings, "slack_webhook_url", "https://hooks.slack.test/x")
    monkeypatch.setattr(alerts_mod.httpx, "post", lambda url, json, timeout: posted.append((url, json)) or httpx.Response(200))
    for ev in (EV, {"domain": "acme.com", "kind": "hiring", "payload": {"roles": 15}},
               {"domain": "acme.com", "kind": "tech_posting", "payload": {"t": 1}}):
        pipeline.process_event(db, pipeline.IncomingEvent(**ev))
    db.commit()
    assert posted and posted[0][0] == "https://hooks.slack.test/x" and "Acme" in posted[0][1]["text"]
    assert all(a.sent == 1 for a in db.query(Alert))

    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(alerts_mod.httpx, "post", boom)
    pipeline.process_event(db, pipeline.IncomingEvent(domain="b.com", kind="funding", payload={"amount_usd": 30e6}))
    pipeline.process_event(db, pipeline.IncomingEvent(domain="b.com", kind="hiring", payload={"roles": 20}))
    assert db.query(Alert).filter_by(sent=0).count() >= 1
