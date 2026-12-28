"""Append-only record of state-changing requests and sensitive decisions. Bodies are never stored."""
import logging
from app.core.secrets import redact
from app.database.session import SessionLocal
from app.models.system import AuditLog

logger = logging.getLogger(__name__)


def audit(action: str, target: str = "", detail: str = "", actor: str = "owner", request_id: str = "") -> None:
    try:
        with SessionLocal.begin() as db:
            db.add(AuditLog(action=action[:80], target=target[:240], detail=redact(detail)[:2000], actor=actor[:160], request_id=request_id))
    except Exception:
        # An unavailable audit table must be visible, but must not break the user's request.
        logger.exception("Could not write audit entry for %s %s", action, target)


def record_request(method: str, path: str, status: int, rid: str) -> None:
    audit(f"http.{method.lower()}", path, f"status={status}", request_id=rid)
