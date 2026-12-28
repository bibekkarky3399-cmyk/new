import json
import logging
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from app.config import settings
from app.core.secrets import RedactingArgsFilter, RedactingFilter

request_id: ContextVar[str] = ContextVar("request_id", default="-")


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {"time": self.formatTime(record), "level": record.levelname, "logger": record.name, "request_id": getattr(record, "request_id", "-"), "message": record.getMessage()}
        if record.exc_text:
            data["exception"] = record.exc_text
        return json.dumps(data, ensure_ascii=False)


def configure_logging() -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    # HTTP clients log full URLs, which can carry API keys in the query string.
    for noisy in ("httpx", "httpcore", "httpx2", "googleapiclient.discovery", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # The server's own loggers bypass the handlers below. Its access log contains OAuth codes from the callback URL.
    for name, cls in (("uvicorn.access", RedactingArgsFilter), ("uvicorn.error", RedactingFilter)):
        if not any(isinstance(f, cls) for f in logging.getLogger(name).filters):
            logging.getLogger(name).addFilter(cls())
    if any(getattr(h, "_ytai", False) for h in root.handlers):
        return
    settings.log_path.mkdir(parents=True, exist_ok=True)
    formatter = JsonFormatter() if settings.log_format == "json" else logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(request_id)s | %(message)s")
    for handler in (
        RotatingFileHandler(settings.log_path / "app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"),
        logging.StreamHandler(),
    ):
        handler._ytai = True
        handler.setFormatter(formatter)
        handler.addFilter(RedactingFilter())
        handler.addFilter(ContextFilter())
        root.addHandler(handler)
