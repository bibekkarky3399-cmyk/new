"""Durable, SQLite-backed background jobs for a single-process local application.

Handlers run in one worker thread per lane, so at most one render and one model call run at a time.
A handler can use ``current_job()`` for progress, logs, checkpoints and cooperative cancellation.
"""
from __future__ import annotations
import logging
import random
import threading
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Callable
from fastapi import HTTPException
from sqlalchemy import or_, update
from sqlalchemy.orm import Session
from app.core.secrets import redact
from app.database.session import SessionLocal
from app.models.jobs import DurableJob, JobLog

logger = logging.getLogger(__name__)
HANDLERS: dict[str, Callable[[dict], dict | None]] = {}
JOB_LANES: dict[str, str] = {}
STALE_HOOKS: dict[str, Callable[[dict, bool], None]] = {}
LANES = ("general", "media", "ai", "workflow", "upload")
ACTIVE = ("queued", "running")
STALE_AFTER = timedelta(seconds=60)
_current: ContextVar["JobContext | None"] = ContextVar("current_job", default=None)


class PermanentError(RuntimeError):
    """A failure that a retry cannot fix, such as missing input or bad configuration."""


class RetryableError(RuntimeError):
    """A transient failure. ``retry_after`` (seconds) overrides the computed backoff."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class JobCancelled(RuntimeError):
    pass


def register_handler(job_type: str, fn: Callable[[dict], dict | None], lane: str = "general",
                     on_stale: Callable[[dict, bool], None] | None = None) -> None:
    HANDLERS[job_type] = fn
    JOB_LANES[job_type] = lane
    if on_stale:
        STALE_HOOKS[job_type] = on_stale


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def _iso(value: datetime | None) -> str | None:
    return _aware(value).isoformat() if value else None


class JobContext:
    def __init__(self, job_id: int, checkpoint: dict):
        self.job_id = job_id
        self.checkpoint = checkpoint

    def _set(self, **values) -> None:
        with SessionLocal.begin() as db:
            db.execute(update(DurableJob).where(DurableJob.id == self.job_id).values(heartbeat_at=_utcnow(), **values))

    def progress(self, percent: int | None, message: str = "") -> None:
        """Report measured progress. Pass None when the amount of work is not known."""
        self.check_cancelled()
        self._set(progress=None if percent is None else max(0, min(99, int(percent))), message=redact(message)[:500])

    def log(self, message: str, level: str = "info") -> None:
        with SessionLocal.begin() as db:
            db.add(JobLog(job_id=self.job_id, level=level, message=redact(message)[:4000]))

    def save_checkpoint(self, **values) -> None:
        self.checkpoint = {**self.checkpoint, **values}
        self._set(checkpoint_json=self.checkpoint)

    def cancelled(self) -> bool:
        with SessionLocal() as db:
            row = db.get(DurableJob, self.job_id)
            return row is None or row.cancel_requested or row.status == "cancelled"

    def check_cancelled(self) -> None:
        if self.cancelled():
            raise JobCancelled("Cancelled by owner.")


def current_job() -> JobContext | None:
    return _current.get()


def check_cancelled() -> None:
    if (ctx := current_job()) is not None:
        ctx.check_cancelled()


def job_log(message: str, level: str = "info") -> None:
    if (ctx := current_job()) is not None:
        ctx.log(message, level)


def job_dict(j: DurableJob) -> dict:
    return {
        "id": j.id,
        "job_type": j.job_type,
        "ref_id": j.ref_id,
        "lane": j.lane,
        "status": "cancelling" if j.cancel_requested and j.status == "running" else j.status,
        "attempts": j.attempts,
        "max_attempts": j.max_attempts,
        "progress": 100 if j.status == "completed" else j.progress,
        "message": j.message,
        "error": j.error,
        "result": j.result_json or {},
        "run_after": _iso(j.run_after),
        "created_at": _iso(j.created_at),
        "started_at": _iso(j.started_at),
        "completed_at": _iso(j.completed_at),
    }


def enqueue_job(
    db: Session,
    job_type: str,
    payload: dict,
    ref_id: int | None = None,
    max_attempts: int = 3,
    idempotency_key: str | None = None,
) -> DurableJob:
    """Queue a job. An active job with the same idempotency key is returned instead of a duplicate."""
    if idempotency_key:
        existing = db.query(DurableJob).filter(DurableJob.idempotency_key == idempotency_key, DurableJob.status.in_(ACTIVE)).first()
        if existing:
            return existing
    job = DurableJob(
        job_type=job_type,
        ref_id=ref_id,
        status="queued",
        attempts=0,
        max_attempts=max(1, min(10, max_attempts)),
        payload_json=payload,
        lane=JOB_LANES.get(job_type, "general"),
        idempotency_key=idempotency_key,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    worker.wake()
    return job


def dispatch(background, job: DurableJob) -> None:
    """Hand a queued job to the worker, or run it after the response when no worker is running."""
    if worker.running:
        worker.wake()
    else:
        background.add_task(run_job_by_id, job.id)


def recover_stale_jobs() -> int:
    """Re-queue jobs whose process died. A live job keeps its heartbeat fresh and is left alone."""
    cutoff = _utcnow() - STALE_AFTER
    hooks: list[tuple[Callable, dict, bool]] = []
    with SessionLocal() as db:
        stale = [j for j in db.query(DurableJob).filter_by(status="running").all()
                 if j.heartbeat_at is None or _aware(j.heartbeat_at) < cutoff]
        for job in stale:
            final = True
            if job.cancel_requested:
                job.status, job.completed_at = "cancelled", _utcnow()
            elif job.attempts < job.max_attempts:
                job.status = "queued"
                job.error = "Recovered after unexpected restart; re-queued."
                final = False
            else:
                job.status = "failed"
                job.error = "Exceeded max attempts during restart recovery."
                job.completed_at = _utcnow()
            db.add(JobLog(job_id=job.id, level="warning", message=job.error or "Cancelled during recovery."))
            if job.job_type in STALE_HOOKS:
                hooks.append((STALE_HOOKS[job.job_type], dict(job.payload_json or {}), final))
        db.commit()
    for hook, payload, final in hooks:
        hook(payload, final)
    if stale:
        logger.warning("Recovered %d stale running job(s).", len(stale))
    return len(stale)


def backoff_seconds(attempt: int) -> float:
    return min(300.0, 2.0 * 2 ** max(0, attempt - 1)) * random.uniform(0.8, 1.2)


def _classify(exc: Exception) -> tuple[bool, float | None]:
    if isinstance(exc, RetryableError):
        return True, exc.retry_after
    return not isinstance(exc, (PermanentError, ValueError, KeyError, TypeError, FileNotFoundError, HTTPException)), None


def is_retryable(exc: Exception) -> bool:
    return _classify(exc)[0]


def _heartbeat(job_id: int, stop: threading.Event) -> None:
    while not stop.wait(10):
        try:
            with SessionLocal.begin() as db:
                db.execute(update(DurableJob).where(DurableJob.id == job_id).values(heartbeat_at=_utcnow()))
        except Exception:
            logger.exception("Heartbeat failed for job %s", job_id)


def run_job_by_id(job_id: int) -> dict | None:
    """Claim and execute one queued job. The conditional update makes double execution impossible."""
    now = _utcnow()
    with SessionLocal.begin() as db:
        claimed = db.execute(
            update(DurableJob)
            .where(DurableJob.id == job_id, DurableJob.status == "queued")
            .values(status="running", attempts=DurableJob.attempts + 1, started_at=now, heartbeat_at=now,
                    completed_at=None, error="", message="", progress=None)
        ).rowcount
    if not claimed:
        return None
    with SessionLocal() as db:
        job = db.get(DurableJob, job_id)
        handler, payload = HANDLERS.get(job.job_type), dict(job.payload_json or {})
        ctx = JobContext(job_id, dict(job.checkpoint_json or {}))
        ctx.log(f"Attempt {job.attempts} of {job.max_attempts} started.")

    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(job_id, stop), daemon=True, name=f"heartbeat-{job_id}").start()
    token = _current.set(ctx)
    result, error, retry, retry_after, cancelled = {}, "", False, None, False
    try:
        if not handler:
            raise PermanentError(f"No handler registered for job_type={job.job_type}")
        result = handler(payload) or {}
    except JobCancelled:
        cancelled = True
    except Exception as exc:
        retry, retry_after = _classify(exc)
        error = redact(exc.detail if isinstance(exc, HTTPException) else (str(exc) or type(exc).__name__))[:2000]
        logger.log(logging.ERROR if not retry else logging.WARNING, "Durable job %s failed: %s", job_id, error, exc_info=not isinstance(exc, (PermanentError, RetryableError)))
    finally:
        _current.reset(token)
        stop.set()

    with SessionLocal() as db:
        job = db.get(DurableJob, job_id)
        if not job:
            return None
        if cancelled or job.status == "cancelled":
            job.status, job.completed_at, job.error = "cancelled", _utcnow(), ""
            note, level = "Cancelled.", "warning"
        elif not error:
            job.status, job.result_json, job.progress, job.completed_at = "completed", result, 100, _utcnow()
            note, level = "Completed.", "info"
        elif retry and job.attempts < job.max_attempts and not job.cancel_requested:
            delay = retry_after if retry_after is not None else backoff_seconds(job.attempts)
            job.status, job.error, job.run_after = "queued", error, _utcnow() + timedelta(seconds=delay)
            note, level = f"Attempt failed: {error} Retrying in {delay:.0f}s.", "warning"
        else:
            job.status, job.error, job.completed_at = "failed", error, _utcnow()
            note, level = f"Failed: {error}", "error"
        db.add(JobLog(job_id=job_id, level=level, message=note))
        db.commit()
        db.refresh(job)
        if job.status == "failed":
            from app.system.notify import notify
            notify("error", f"Failed: {job.job_type.replace('_', ' ')}", job.error, "Jobs & system", f"job-failed-{job.job_type}")
        return job_dict(job)


def request_cancel(db: Session, job: DurableJob) -> None:
    """Cancel a queued job at once; ask a running one to stop at its next checkpoint."""
    changed = db.execute(update(DurableJob).where(DurableJob.id == job.id, DurableJob.status == "queued")
                         .values(status="cancelled", cancel_requested=True, completed_at=_utcnow())).rowcount
    if not changed:
        db.execute(update(DurableJob).where(DurableJob.id == job.id, DurableJob.status == "running").values(cancel_requested=True))
    db.commit()
    db.refresh(job)
    if changed and job.job_type in STALE_HOOKS:
        STALE_HOOKS[job.job_type]({**(job.payload_json or {}), "_cancelled": True}, True)


def reset_for_retry(db: Session, job: DurableJob) -> None:
    job.status, job.error, job.attempts = "queued", "", 0
    job.completed_at = job.run_after = None
    job.cancel_requested = False
    db.commit()


def _due(lane: str | None = None, limit: int = 1) -> list[int]:
    with SessionLocal() as db:
        q = db.query(DurableJob.id).filter(DurableJob.status == "queued", or_(DurableJob.run_after.is_(None), DurableJob.run_after <= _utcnow()))
        if lane:
            q = q.filter(DurableJob.lane == lane)
        return [r[0] for r in q.order_by(DurableJob.id.asc()).limit(limit).all()]


def process_pending_jobs(max_jobs: int = 10) -> int:
    ids = _due(limit=max_jobs)
    for jid in ids:
        run_job_by_id(jid)
    return len(ids)


class Worker:
    """One daemon thread per lane, woken by enqueue and polling for due retries."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._threads: list[threading.Thread] = []
        self._ticks: list[Callable[[], None]] = []

    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads) and not self._stop.is_set()

    def every_tick(self, fn: Callable[[], None]) -> None:
        if fn not in self._ticks:
            self._ticks.append(fn)

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._threads = [threading.Thread(target=self._loop, args=(lane,), daemon=True, name=f"worker-{lane}") for lane in LANES]
        self._threads.append(threading.Thread(target=self._maintenance, daemon=True, name="worker-maintenance"))
        for thread in self._threads:
            thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self.wake()
        for thread in self._threads:
            thread.join(timeout)
        self._threads = []

    def wake(self) -> None:
        with self._cond:
            self._cond.notify_all()

    def _loop(self, lane: str) -> None:
        while not self._stop.is_set():
            try:
                due = _due(lane)
                if due:
                    run_job_by_id(due[0])
                    continue
            except Exception:
                logger.exception("Worker lane %s hit an unexpected error", lane)
            with self._cond:
                self._cond.wait(2.0)

    def _maintenance(self) -> None:
        while not self._stop.wait(20):
            for fn in (recover_stale_jobs, *self._ticks):
                try:
                    fn()
                except Exception:
                    logger.exception("Maintenance task %s failed", getattr(fn, "__name__", fn))


worker = Worker()
