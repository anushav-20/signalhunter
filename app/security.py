"""Optional API-key authentication. Set API_KEY to require an `X-API-Key` header on every route
except /health and /metrics (the interactive docs stay readable; use the Authorize button there)."""
import hmac

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

from .config import settings

PUBLIC_PATHS = {"/health", "/metrics"}
_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="Required only when API_KEY is configured")


def require_api_key(request: Request, supplied: str | None = Depends(_header)) -> None:
    key = settings.api_key
    if not key or request.url.path in PUBLIC_PATHS:
        return
    if not supplied or not hmac.compare_digest(supplied.encode(), key.encode()):
        raise HTTPException(401, "invalid or missing API key", headers={"WWW-Authenticate": "ApiKey"})
