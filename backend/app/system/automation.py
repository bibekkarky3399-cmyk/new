"""Owner-controlled maintenance that runs on the worker's timer."""
import logging
import shutil
from datetime import date, datetime, timedelta, timezone
from app.ai import gateway
from app.compliance import policies
from app.core import app_settings
from app.core.job_queue import enqueue_job, register_handler
from app.database.session import SessionLocal
from app.models.analytics import VideoPerformance
from app.models.jobs import DurableJob
from app.models.publishing import YouTubeChannel
from app.production.engine import prune_cache
from app.studio import plan
from app.config import settings
from app.orchestrator import builder
from app.system import backups, control, trash
from app.system.notify import notify

logger = logging.getLogger(__name__)
_last_check = datetime.min.replace(tzinfo=timezone.utc)


def _sync(payload: dict) -> dict:
    from app.analytics.routes import sync_period
    with SessionLocal() as db:
        return sync_period(payload["start"], payload["end"], db)


register_handler("analytics_sync", _sync, lane="general")


def tick() -> None:
    global _last_check
    now = datetime.now(timezone.utc)
    if now - _last_check < timedelta(minutes=10):
        return
    _last_check = now
    auto = app_settings.read("automation")
    if auto.auto_backup and (made := backups.automatic_backup(auto.backup_every_hours, auto.backups_to_keep)):
        logger.info("Automatic backup created: %s", made["name"])
    prune_cache(auto.render_cache_gb * 1_000_000_000)
    plan.auto_start()
    builder.auto_start()
    trash.auto_empty()
    store = app_settings.read("storage")
    if store.draft_days:
        with SessionLocal() as db:
            control.remove_drafts(db, store.draft_days)
    if (free := shutil.disk_usage(settings.storage_path).free) < store.warn_free_gb * 1_000_000_000:
        notify("error", "Disk space is low", f"Only {free / 1e9:.1f} GB is free. Clean up under Storage.", "Storage", "low-disk")
    gateway.prune_cache()
    policies.auto_check()
    if auto.analytics_sync:
        with SessionLocal() as db:
            recent = now - timedelta(hours=auto.analytics_every_hours)
            tried = db.query(DurableJob).filter(DurableJob.job_type == "analytics_sync", DurableJob.created_at > recent).first()
            if not tried and db.query(YouTubeChannel).filter_by(connected=True).first() and not db.query(VideoPerformance).filter(VideoPerformance.data_source == "youtube_analytics_api", VideoPerformance.fetched_at > recent).first():
                end = date.today() - timedelta(days=2)
                enqueue_job(db, "analytics_sync", {"start": (end - timedelta(days=27)).isoformat(), "end": end.isoformat()}, idempotency_key="analytics_sync")
