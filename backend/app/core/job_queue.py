from __future__ import annotations
import logging
from datetime import datetime, timezone
from typing import Callable
from sqlalchemy.orm import Session
from app.database.session import SessionLocal
from app.models.jobs import DurableJob

logger = logging.getLogger(__name__)
HANDLERS: dict[str, Callable[[dict], dict | None]] = {}


def register_handler(job_type: str, fn: Callable[[dict], dict | None]) -> None:
    HANDLERS[job_type] = fn


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def job_dict(j: DurableJob) -> dict:
    return {
        "id": j.id,
        "job_type": j.job_type,
        "ref_id": j.ref_id,
        "status": j.status,
        "attempts": j.attempts,
        "max_attempts": j.max_attempts,
        "error": j.error,
        "result": j.result_json or {},
        "created_at": j.created_at.isoformat() if j.created_at else None,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "completed_at": j.completed_at.isoformat() if j.completed_at else None,
    }


def enqueue_job(
    db: Session,
    job_type: str,
    payload: dict,
    ref_id: int | None = None,
    max_attempts: int = 3,
) -> DurableJob:
    job = DurableJob(
        job_type=job_type,
        ref_id=ref_id,
        status="queued",
        attempts=0,
        max_attempts=max(1, min(10, max_attempts)),
        payload_json=payload,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def recover_stale_jobs() -> int:
    """Reset any jobs stranded in 'running' state after an abrupt process restart."""
    db = SessionLocal()
    try:
        stale = db.query(DurableJob).filter_by(status="running").all()
        for job in stale:
            if job.attempts < job.max_attempts:
                job.status = "queued"
                job.error = "Recovered after unexpected restart; re-queued."
            else:
                job.status = "failed"
                job.error = "Exceeded max attempts during restart recovery."
                job.completed_at = _utcnow()
        if stale:
            db.commit()
            logger.warning("Recovered %d stale running job(s) on startup.", len(stale))
        return len(stale)
    finally:
        db.close()


def run_job_by_id(job_id: int) -> dict | None:
    """Execute one durable job atomically with attempt counting and error capture."""
    db = SessionLocal()
    try:
        job = db.get(DurableJob, job_id)
        if not job or job.status in ("completed", "cancelled"):
            return None
        handler = HANDLERS.get(job.job_type)
        if not handler:
            job.status = "failed"
            job.error = f"No handler registered for job_type={job.job_type}"
            job.completed_at = _utcnow()
            db.commit()
            return job_dict(job)
        job.status = "running"
        job.attempts += 1
        job.started_at = _utcnow()
        job.error = ""
        db.commit()
        payload = dict(job.payload_json or {})
    finally:
        db.close()

    try:
        result = handler(payload) or {}
        status = "completed"
        err = ""
    except Exception as exc:
        logger.exception("Durable job %s failed", job_id)
        result = {}
        err = str(exc)[:2000]
        status = "failed"

    db = SessionLocal()
    try:
        job = db.get(DurableJob, job_id)
        if not job:
            return None
        if job.status == "cancelled":
            return job_dict(job)
        job.status = status
        job.result_json = result
        job.error = err
        if status == "completed" or job.attempts >= job.max_attempts:
            job.completed_at = _utcnow()
        db.commit()
        return job_dict(job)
    finally:
        db.close()


def process_pending_jobs(max_jobs: int = 10) -> int:
    db = SessionLocal()
    try:
        ids = [
            row.id
            for row in db.query(DurableJob)
            .filter_by(status="queued")
            .order_by(DurableJob.id.asc())
            .limit(max_jobs)
            .all()
        ]
    finally:
        db.close()
    for jid in ids:
        run_job_by_id(jid)
    return len(ids)


# Register default production render handler
def _handle_production_render(payload: dict) -> dict:
    from app.production.engine import render_job
    render_job_id = int(payload["render_job_id"])
    render_job(render_job_id)
    return {"render_job_id": render_job_id}


register_handler("production_render", _handle_production_render)
