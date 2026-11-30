from types import SimpleNamespace

from app import claude, pipeline
from app.config import settings
from app.events import IncomingEvent


class FakeAnthropic:
    def __init__(self):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="Acme just raised $20M and is hiring 15: call the VP today.")])


def test_alert_uses_claude_interpretation_when_configured(db, monkeypatch):
    fake = FakeAnthropic()
    monkeypatch.setattr(settings, "anthropic_api_key", "k")
    monkeypatch.setattr(claude, "_client", lambda: fake)
    monkeypatch.setattr(settings, "slack_webhook_url", None)
    for ev in ({"kind": "funding", "payload": {"amount_usd": 20e6}}, {"kind": "hiring", "payload": {"roles": 15}},
               {"kind": "tech_posting", "payload": {"t": 1}}):
        r = pipeline.process_event(db, IncomingEvent(domain="acme.com", company_name="Acme", **ev))
    assert r["alert"].startswith("Acme just raised") and fake.calls
    assert "funding" in fake.calls[0]["messages"][0]["content"] and fake.calls[0]["model"] == settings.claude_model
