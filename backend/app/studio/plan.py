"""The content plan: many topics at once, started by hand or automatically within the owner's limits."""
from __future__ import annotations
import logging
import re
from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.ai import gateway
from app.core import app_settings
from app.core.audit import audit
from app.core.job_queue import PermanentError
from app.database.session import SessionLocal
from app.models.orchestration import WorkflowProject
from app.models.studio import PlanEntry

logger = logging.getLogger(__name__)


def _same(text: str) -> str:
    return " ".join(sorted(set(re.sub(r"[^\w]+", " ", text.lower()).split())))


def add(db: Session, topics: list[str], niche: str, first: date, every_days: int, config: dict) -> dict:
    """Add topics on consecutive dates. A topic that is already planned or produced is skipped and reported."""
    known = {_same(x) for (x,) in db.query(PlanEntry.topic)} | {_same(x) for (x,) in db.query(WorkflowProject.title)}
    made, skipped = [], []
    for topic in (" ".join(t.split())[:240] for t in topics):
        if len(topic) < 3:
            continue
        if _same(topic) in known:
            skipped.append(topic)
            continue
        known.add(_same(topic))
        made.append(PlanEntry(topic=topic, niche=niche, publish_on=first + timedelta(days=every_days * len(made)), config_json=config))
    db.add_all(made)
    db.commit()
    return {"added": len(made), "skipped": skipped}


def view(db: Session, e: PlanEntry) -> dict:
    w = db.get(WorkflowProject, e.workflow_id or 0)
    state = "planned" if not e.started_at else "workflow_deleted" if not w else "completed" if w.status == "completed" else w.run_state
    done = sum(s["status"] in ("completed", "approved", "skipped") for s in w.stages_json) if w else 0
    return {"id": e.id, "topic": e.topic, "niche": e.niche, "publish_on": e.publish_on.isoformat(), "config": e.config_json, "workflow_id": e.workflow_id, "started_by": e.started_by, "state": state, "stages_done": done, "stages": len(w.stages_json) if w else 20}


def start(db: Session, e: PlanEntry, by: str = "owner"):
    """Create the workflow of a planned topic and queue it. Returns (workflow, job)."""
    from app.orchestrator import pipeline
    from app.orchestrator.routes import create_workflow
    from app.orchestrator.schemas import WorkflowCreateRequest
    if e.started_at:
        raise PermanentError("This topic was already started.")
    made = create_workflow(WorkflowCreateRequest(title=e.topic, niche=e.niche, config={**e.config_json, "topic": e.topic}), db)
    e.workflow_id, e.started_at, e.started_by = made["id"], datetime.now(timezone.utc), by
    db.commit()
    row = db.get(WorkflowProject, made["id"])
    return row, pipeline.start(db, row)


def automation(db: Session) -> dict:
    """What automatic starting would do now, and what holds it back."""
    s, now = app_settings.read("automation"), datetime.now(timezone.utc)
    due = db.query(PlanEntry).filter(PlanEntry.started_at.is_(None), PlanEntry.publish_on <= date.today() + timedelta(days=s.start_days_before)).order_by(PlanEntry.publish_on, PlanEntry.id).all()
    ids = [i for (i,) in db.query(PlanEntry.workflow_id).filter(PlanEntry.workflow_id.isnot(None))]
    # A finished upload only waits for YouTube's numbers, so it does not hold back the next video.
    busy = [w for w in db.query(WorkflowProject).filter(WorkflowProject.id.in_(ids), WorkflowProject.status != "completed") if w.run_state != "cancelled" and not any(x["id"] == "youtube_publishing" and x["status"] in ("completed", "approved", "skipped") for x in w.stages_json)]
    week = db.query(PlanEntry).filter(PlanEntry.started_by == "automation", PlanEntry.started_at > now - timedelta(days=7)).count()
    reason = ""
    if not s.auto_start_plan:
        reason = "Automatic starting is off."
    elif not due:
        reason = "No planned topic is due yet."
    elif not gateway.status()["configured"]:
        reason = "No AI model is set up."
    elif len(busy) >= s.max_open_workflows:
        reason = f"{len(busy)} planned videos are still open. The limit is {s.max_open_workflows}. Finish or cancel one first."
    elif week >= s.max_starts_per_week:
        reason = f"{week} videos were started automatically in the last seven days, which is the limit."
    return {"enabled": s.auto_start_plan, "due": len(due), "open": len(busy), "started_this_week": week, "waiting_because": reason, "next": due[0].id if due and not reason else None}


def auto_start() -> int | None:
    """Start at most one due topic per check. Every video still stops for the owner's approvals."""
    with SessionLocal() as db:
        state = automation(db)
        if not state["next"]:
            return None
        entry = db.get(PlanEntry, state["next"])
        try:
            row, _ = start(db, entry, "automation")
        except Exception as exc:
            logger.exception("Planned topic %s could not be started", entry.id)
            audit("plan.start_failed", f"plan:{entry.id}", str(getattr(exc, "detail", exc)), "automation")
            return None
        audit("plan.started", f"plan:{entry.id}", f"workflow {row.id}", "automation")
        logger.info("Started planned topic %s as workflow %s", entry.id, row.id)
        return row.id
