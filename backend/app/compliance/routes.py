from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.compliance import checks, policies, ypp
from app.core.job_queue import PermanentError, dispatch, enqueue_job
from app.database.session import get_db
from app.models.control import ComplianceReport
from app.models.production import ProductionProject
from app.models.publishing import UploadRequest

router = APIRouter(prefix="/api/compliance", tags=["compliance"])


class PreviewIn(BaseModel):
    project_id: int
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=6000)
    tags: list[str] = Field(default_factory=list, max_length=100)
    synthetic_media: bool | None = None


@router.get("/ypp")
def ypp_tracker(db: Session = Depends(get_db)):
    return ypp.tracker(db)


@router.post("/ypp/fetch")
def ypp_fetch(db: Session = Depends(get_db)):
    try:
        return ypp.fetch_figures(db)
    except PermanentError as exc:
        raise HTTPException(409, str(exc))


@router.get("/policies")
def list_policies(db: Session = Depends(get_db)):
    return {"policies": policies.view(db), "not_confirmed_for_90_days": policies.stale(db)}


@router.post("/policies/check", status_code=202)
def check_policies(background: BackgroundTasks, db: Session = Depends(get_db)):
    job = enqueue_job(db, "policy_check", {}, max_attempts=1, idempotency_key="policy_check")
    dispatch(background, job)
    return {"job_id": job.id}


@router.post("/policies/{key}/confirm")
def confirm_policy(key: str, db: Session = Depends(get_db)):
    if key not in policies.BY_KEY:
        raise HTTPException(404, "Policy not found.")
    policies.confirm(db, key)
    return next(p for p in policies.view(db) if p["key"] == key)


@router.post("/preview")
def preview(body: PreviewIn, db: Session = Depends(get_db)):
    """Check a project before anything is rendered or queued. Nothing is stored."""
    project = db.get(ProductionProject, body.project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    found = checks.assess(checks.Subject(db, body.title or project.title, body.description, body.tags, synthetic=body.synthetic_media, project_id=project.id))
    return {"project_id": project.id, "status": max((c["status"] for c in found), key=checks.RANK.get), "checks": found}


@router.get("/uploads/{upload_id}")
def upload_report(upload_id: int, fresh: bool = False, db: Session = Depends(get_db)):
    row = db.get(UploadRequest, upload_id)
    if not row:
        raise HTTPException(404, "Upload request not found.")
    try:
        return checks.report_dict(checks.run_for_upload(db, row, fresh), row)
    except (ValueError, PermanentError) as exc:
        raise HTTPException(409, str(exc))


@router.get("/reports")
def reports(db: Session = Depends(get_db)):
    rows = db.query(ComplianceReport).order_by(ComplianceReport.id.desc()).limit(100).all()
    return [checks.report_dict(r, db.get(UploadRequest, r.upload_id) if r.upload_id else None) for r in rows]
