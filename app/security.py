"""Authentication.

* `API_KEY` (optional): require an `X-API-Key` header on every route except /health and /metrics.
* `WEBHOOK_SECRET` (optional): require `X-Signature: sha256=<hex HMAC-SHA256 of the raw body>` on /webhooks/*.
  When it is set, signed webhooks do not need the API key (the signature is the credential).
"""
import hashlib
import hmac

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

from .config import settings

PUBLIC_PATHS = {"/health", "/metrics"}
_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Required only when API_KEY is configured")


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def require_api_key(request: Request, supplied: str | None = Depends(_header)) -> None:
    key, path = settings.api_key, request.url.path
    if not key or path in PUBLIC_PATHS:
        return
    if path.startswith("/webhooks/") and settings.webhook_secret:
        return
    if not supplied or not hmac.compare_digest(supplied.encode(), key.encode()):
        raise HTTPException(401, "invalid or missing API key", headers={"WWW-Authenticate": "ApiKey"})


async def verify_webhook(request: Request) -> None:
    secret = settings.webhook_secret
    if not secret:
        return
    body = await request.body()
    if not hmac.compare_digest(sign(secret, body), request.headers.get("X-Signature", "")):
        raise HTTPException(401, "invalid webhook signature")
