"""Request-level protection for a local-first, single-owner application."""
import hashlib
import hmac
import ipaddress
import logging
import os
import time
import uuid
from collections import deque
from urllib.parse import urlsplit
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from app.config import settings
from app.core.logging_config import request_id

logger = logging.getLogger(__name__)
EXEMPT_PATHS = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/publishing/oauth/callback"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SESSION_COOKIE = "ytai_session"
CSP = (
    "default-src 'self'; img-src 'self' data: blob: https:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
_hits: dict[str, deque] = {}


def owner_key() -> str:
    return os.getenv("YTAI_OWNER_API_KEY", "").strip()


def auth_enabled() -> bool:
    return bool(owner_key())


def session_token() -> str:
    """Cookie value derived from the owner key, so the key itself is never stored in the browser."""
    return hmac.new(owner_key().encode(), b"ytai-session-v1", hashlib.sha256).hexdigest()


def key_matches(candidate: str) -> bool:
    return bool(candidate) and hmac.compare_digest(candidate.encode(), owner_key().encode())


def is_authenticated(request: Request) -> bool:
    if not auth_enabled():
        return True
    header = request.headers.get("authorization", "")
    bearer = header[7:].strip() if header.lower().startswith("bearer ") else ""
    if key_matches(bearer or request.headers.get("x-api-key", "").strip()):
        return True
    cookie = request.cookies.get(SESSION_COOKIE, "")
    return bool(cookie) and hmac.compare_digest(cookie.encode(), session_token().encode())


def allowed_origins() -> set[str]:
    return {o.rstrip("/") for o in settings.cors_origin_list}


def _is_remote(request: Request) -> bool:
    if request.headers.get("x-forwarded-for") or request.headers.get("forwarded"):
        return True
    try:
        return not ipaddress.ip_address(request.client.host if request.client else "").is_loopback
    except ValueError:
        return False  # in-process clients have no IP address


def _hostname(value: str) -> str:
    return value.rsplit(":", 1)[0].lower() if not value.endswith("]") else value.lower()


def rate_limited(bucket: str, limit: int, window: float = 60.0) -> bool:
    now = time.monotonic()
    hits = _hits.setdefault(bucket, deque())
    while hits and now - hits[0] > window:
        hits.popleft()
    if len(hits) >= limit:
        return True
    hits.append(now)
    return False


def _reject(request: Request) -> JSONResponse | None:
    path, method = request.url.path, request.method
    host = request.headers.get("host", "")
    if _hostname(host) not in settings.allowed_host_list:
        return JSONResponse(status_code=400, content={"detail": "Host not allowed. Add it to ALLOWED_HOSTS to serve this name."})
    if _is_remote(request) and not auth_enabled():
        return JSONResponse(status_code=403, content={"detail": "Remote access is disabled until YTAI_OWNER_API_KEY is configured."})
    if path.startswith("/api/") and rate_limited(f"api:{request.client.host if request.client else '-'}", settings.rate_limit_per_minute):
        return JSONResponse(status_code=429, content={"detail": "Too many requests. Slow down and retry."}, headers={"Retry-After": "10"})
    if method not in SAFE_METHODS:
        origin = request.headers.get("origin", "").strip().rstrip("/")
        same_origin = origin and urlsplit(origin).netloc.lower() == host.lower()
        if origin and not same_origin and origin not in allowed_origins():
            return JSONResponse(status_code=403, content={"detail": "Origin rejected by CSRF policy."})
        if not origin and request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse(status_code=403, content={"detail": "Cross-site request rejected by CSRF policy."})
    protected = path.startswith("/api/") or path in ("/docs", "/redoc", "/openapi.json")
    if protected and method != "OPTIONS" and path not in EXEMPT_PATHS and not is_authenticated(request):
        return JSONResponse(status_code=401, content={"detail": "Valid owner API key required."})
    return None


class SecurityMiddleware(BaseHTTPMiddleware):
    """Host allowlist, remote-access lock, rate limit, Origin CSRF check, owner auth, audit trail and headers."""

    async def dispatch(self, request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        token = request_id.set(rid)
        try:
            response = _reject(request)
            if response is not None:
                logger.warning("Rejected %s %s with %s", request.method, request.url.path, response.status_code)
            else:
                response = await call_next(request)
            if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
                from app.core.audit import record_request
                await run_in_threadpool(record_request, request.method, request.url.path, response.status_code, rid)
        finally:
            request_id.reset(token)
        response.headers["X-Request-ID"] = rid
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.setdefault("Content-Security-Policy", CSP)
        return response
