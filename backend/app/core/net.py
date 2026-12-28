"""Outbound HTTP for research and footage. Every hop of a redirect is checked against private addresses."""
from __future__ import annotations
import ipaddress
import logging
import os
import socket
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import httpx
from app.config import APP_VERSION
from app.core.job_queue import PermanentError, RetryableError, check_cancelled

logger = logging.getLogger(__name__)
USER_AGENT = f"YouTubeAIStudio/{APP_VERSION} (local research tool)"


def require_public_https(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username:
        raise ValueError("Only public HTTPS addresses are accepted.")
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError("The hostname could not be resolved.") from None
    if any(not ipaddress.ip_address(item[4][0]).is_global for item in found):
        raise ValueError("Private or non-public network addresses are not allowed.")


def _raise_status(res: httpx.Response) -> None:
    host = urlsplit(str(res.url)).hostname
    if res.status_code in (408, 425, 429) or res.status_code >= 500:
        after = res.headers.get("retry-after", "")
        raise RetryableError(f"{host} returned HTTP {res.status_code}.", float(after) if after.isdigit() else None)
    if res.status_code != 200:
        raise PermanentError(f"{host} returned HTTP {res.status_code}.")


def fetch(url: str, max_bytes: int, *, params: dict | None = None, headers: dict | None = None, to: Path | None = None, timeout: float = 20) -> tuple[bytes, str]:
    """GET a public URL. Returns (body, content type), or streams the body to ``to`` and returns an empty body."""
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=10), headers={"User-Agent": USER_AGENT}) as http:
        for _ in range(6):
            require_public_https(url)
            try:
                with http.stream("GET", url, params=params, headers=headers) as res:
                    if res.is_redirect:
                        # Never carry an API key header or query to a different host.
                        url, old = urljoin(str(res.url), res.headers["location"]), urlsplit(url).hostname
                        params = None
                        if urlsplit(url).hostname != old:
                            headers = None
                        continue
                    _raise_status(res)
                    size, chunks = 0, []
                    out = to.open("wb") if to else None
                    try:
                        for chunk in res.iter_bytes(1 << 18):
                            size += len(chunk)
                            if size > max_bytes:
                                if to:
                                    raise PermanentError(f"The file is larger than the {max_bytes // 1_000_000} MB limit.")
                                break
                            out.write(chunk) if out else chunks.append(chunk)
                            if to:
                                check_cancelled()
                    finally:
                        if out:
                            out.close()
                    return b"".join(chunks), res.headers.get("content-type", "")
            except httpx.HTTPError as exc:
                raise RetryableError(f"{urlsplit(url).hostname} did not respond ({type(exc).__name__}).") from exc
    raise PermanentError("Too many redirects.")


def fetch_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict:
    import json
    body, _ = fetch(url, 8_000_000, params=params, headers=headers)
    try:
        return json.loads(body)
    except ValueError as exc:
        raise RetryableError(f"{urlsplit(url).hostname} returned an unreadable reply.") from exc


def env_key(name: str) -> str:
    from app.core.secrets import remember
    value = os.getenv(name, "").strip()
    remember(value)
    return value
