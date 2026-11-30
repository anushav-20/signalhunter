from app.config import settings

PROTECTED = "/accounts"


def test_auth_is_off_by_default(client):
    assert client.get(PROTECTED).status_code == 200


def test_api_key_required_when_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "s3cret")
    assert client.get(PROTECTED).status_code == 401
    assert client.get(PROTECTED, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get(PROTECTED, headers={"X-API-Key": "s3cret"}).status_code == 200


def test_health_metrics_and_docs_stay_public(client, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "s3cret")
    for path in ("/health", "/metrics", "/docs", "/openapi.json"):
        assert client.get(path).status_code == 200, path
