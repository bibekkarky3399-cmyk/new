import hmac
import os
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

EXEMPT_PATHS = {"/", "/api/health", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def auth_enabled() -> bool:
    return bool(os.getenv("YTAI_OWNER_API_KEY", "").strip())


def allowed_origins() -> set[str]:
    from app.config import settings
    return {o.strip().rstrip("/") for o in settings.cors_origin_list if o.strip()}


class SecurityMiddleware(BaseHTTPMiddleware):
    """Adds security headers, optional owner API-key auth, and Origin CSRF checks."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Optional CSRF Origin verification on state-changing requests
        if request.method not in SAFE_METHODS:
            origin = (request.headers.get("origin") or "").strip().rstrip("/")
            if origin and origin not in allowed_origins():
                return JSONResponse(status_code=403, content={"detail": "Origin rejected by CSRF policy."})

        # Optional owner API-key enforcement when YTAI_OWNER_API_KEY is configured
        owner_key = os.getenv("YTAI_OWNER_API_KEY", "").strip()
        if owner_key and request.method != "OPTIONS" and path not in EXEMPT_PATHS and not path.startswith("/api/publishing/oauth/callback"):
            auth_header = request.headers.get("authorization", "")
            bearer = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            header_key = request.headers.get("x-api-key", "").strip()
            candidate = bearer or header_key
            if not candidate or not hmac.compare_digest(candidate, owner_key):
                return JSONResponse(status_code=401, content={"detail": "Valid owner API key required."})

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response
