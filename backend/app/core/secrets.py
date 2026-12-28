"""Encryption at rest for API keys and OAuth tokens, plus redaction of anything logged or returned."""
from __future__ import annotations
import logging
import os
import re
import threading
from cryptography.fernet import Fernet, InvalidToken
from app.config import settings

_lock = threading.Lock()
_known: set[str] = set()

_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"AIza[A-Za-z0-9_\-]{20,}"),
    re.compile(r"ya29\.[A-Za-z0-9_\-.]+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9_\-.=]{8,}"),
    re.compile(r"(?i)((?:api[_-]?key|access_token|refresh_token|client_secret|code|state|key|token)[\"']?\s*[=:]\s*[\"']?)[A-Za-z0-9_\-./%]{8,}"),
]


class SecretError(RuntimeError):
    pass


def _local_key() -> bytes:
    path = settings.config_path / "secret.key"
    with _lock:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(Fernet.generate_key())
        return path.read_bytes().strip()


def fernet() -> Fernet:
    """Use the owner-supplied key when set, otherwise a key generated on this computer."""
    raw = os.getenv("GOOGLE_TOKEN_ENCRYPTION_KEY", "").strip()
    try:
        return Fernet(raw.encode() if raw else _local_key())
    except (ValueError, TypeError) as exc:
        raise SecretError("The configured encryption key is not a valid Fernet key.") from exc


def encrypt(value: str) -> str:
    return fernet().encrypt(value.encode()).decode() if value else ""


def decrypt(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        value = fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise SecretError("A stored credential cannot be decrypted with the current key. Enter it again.") from exc
    remember(value)
    return value


def remember(value: str) -> None:
    """Register a live secret so it is always redacted, whatever its format."""
    if value and len(value) >= 8:
        _known.add(value)


def mask(value: str) -> str:
    return f"••••{value[-4:]}" if len(value) >= 12 else ("••••" if value else "")


def redact(text: str) -> str:
    text = str(text)
    for secret in list(_known):
        text = text.replace(secret, "[redacted]")
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "[redacted]", text)
    return text


class RedactingArgsFilter(logging.Filter):
    """For loggers whose formatter needs its arguments, such as uvicorn's access log with full request URLs."""
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        return True


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        if record.exc_info and not record.exc_text:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
        return True
