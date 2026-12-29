"""Messages for the owner. One unread message per subject, so a repeating condition does not pile up."""
import logging
from app.core import app_settings
from app.core.secrets import redact
from app.database.session import SessionLocal
from app.models.control import Notification

logger = logging.getLogger(__name__)


def notify(level: str, title: str, body: str = "", link: str = "", key: str = "") -> None:
    try:
        if level not in app_settings.read("notifications").levels:
            return
        key = key or title
        with SessionLocal.begin() as db:
            row = db.query(Notification).filter_by(key=key[:160], read=False).first()
            if row:
                row.body = redact(body)[:4000]
                return
            db.add(Notification(level=level, title=title[:300], body=redact(body)[:4000], link=link, key=key[:160]))
    except Exception:
        logger.exception("Could not store the notification %s", title)
