from datetime import date, datetime, timezone
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core import app_settings
from app.core.app_settings import Platform
from app.core.job_queue import dispatch
from app.database.session import get_db
from app.models.production import ProductionProject, RenderJob
from app.models.studio import PlanEntry, PlatformVersion
from app.orchestrator.pipeline import WorkflowConfig
from app.orchestrator.routes import saved_niche
from app.system import trash
from app.studio import plan, versions
from app.studio.specs import PLATFORMS, spec

router = APIRouter(prefix="/api/studio", tags=["studio"])


def _version(db: Session, version_id: int) -> PlatformVersion:
    row = db.get(PlatformVersion, version_id)
    if not row:
        raise HTTPException(404, "Version not found.")
    return row


def _try(work):
    """Bad input is 422. Work that cannot happen now raises PermanentError, which the app answers with 409."""
    try:
        return work()
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/platforms")
def platforms():
    return [spec(p) for p in PLATFORMS]


@router.delete("/platforms/{platform}/limits")
def reset_limits(platform: Platform):
    kept = app_settings.read("platforms").model_dump()["limits"]
    kept.pop(platform, None)
    app_settings.write("platforms", {"limits": kept})
    return spec(platform)


@router.put("/platforms/{platform}/limits")
def set_limits(platform: Platform, body: app_settings.PlatformLimit):
    app_settings.write("platforms", {"limits": {**app_settings.read("platforms").model_dump()["limits"], platform: body.model_dump()}})
    return spec(platform)


class VersionsIn(BaseModel):
    project_id: int
    platforms: list[Platform] = Field(min_length=1, max_length=6)


class VersionEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    caption: str | None = Field(default=None, max_length=25_000)
    hashtags: list[str] | None = Field(default=None, max_length=30)
    scene_ids: list[str] | None = Field(default=None, max_length=400)
    format: Literal["landscape", "vertical"] | None = None
    fit: Literal["fit", "fill", "blur"] | None = None
    burn_subtitles: bool | None = None
    cover_at: float | None = Field(default=None, ge=0, le=43_200)


class ApproveIn(BaseModel):
    phrase: str = ""
    approved_by: str = Field(default="", max_length=160)


class UploadIn(BaseModel):
    privacy_status: Literal["private", "unlisted", "public"] = "private"


class PostedIn(BaseModel):
    url: str = Field(max_length=500)


class ViewsIn(BaseModel):
    views: int = Field(ge=0)


@router.get("/versions")
def list_versions(project_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(PlatformVersion)
    if project_id:
        q = q.filter_by(project_id=project_id)
    return [versions.view(db, r) for r in q.order_by(PlatformVersion.id.desc()).limit(300)]


@router.post("/versions", status_code=201)
def create_versions(body: VersionsIn, db: Session = Depends(get_db)):
    project = db.get(ProductionProject, body.project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    return [versions.view(db, versions.prepare(db, project, p)) for p in dict.fromkeys(body.platforms)]


@router.patch("/versions/{version_id}")
def edit_version(version_id: int, body: VersionEdit, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    return versions.view(db, _try(lambda: versions.update(db, row, body.model_dump(exclude_none=True))))


@router.delete("/versions/{version_id}")
def delete_version(version_id: int, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    if reason := versions.locked(db, row):
        raise HTTPException(409, reason)
    if db.query(RenderJob).filter(RenderJob.version_id == row.id, RenderJob.status.in_(("queued", "rendering"))).count():
        raise HTTPException(409, "Cancel the render of this version first.")
    versions.drop_upload(db, row)
    trash.put(db, "platform version", row.title or row.platform, [row])
    return {"deleted": True, "id": version_id, "note": "Rendered files were kept on disk."}


@router.post("/versions/{version_id}/render")
def render_version(version_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    _, job = _try(lambda: versions.queue(db, row))
    dispatch(background, job)
    return {**versions.view(db, row), "job_id": job.id}


@router.post("/versions/{version_id}/approve")
def approve_version(version_id: int, body: ApproveIn, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    return versions.view(db, _try(lambda: versions.approve(db, row, body.phrase, body.approved_by)))


@router.get("/versions/{version_id}/kit")
def download_kit(version_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    path = versions.export_kit(db, row)
    background.add_task(path.unlink, missing_ok=True)
    return FileResponse(path, filename=f"{row.platform}_version_{row.id}.zip", media_type="application/zip", background=background)


@router.post("/versions/{version_id}/youtube-upload", status_code=201)
def youtube_upload(version_id: int, body: UploadIn, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    versions.to_youtube(db, row, body.privacy_status)
    return versions.view(db, row)


@router.post("/versions/{version_id}/posted")
def posted(version_id: int, body: PostedIn, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    return versions.view(db, _try(lambda: versions.mark_posted(db, row, body.url)))


@router.put("/versions/{version_id}/views")
def set_views(version_id: int, body: ViewsIn, db: Session = Depends(get_db)):
    row = _version(db, version_id)
    if versions.view(db, row)["state"] != "posted":
        raise HTTPException(409, "Only a posted version has views.")
    row.views, row.views_at = body.views, datetime.now(timezone.utc)
    db.commit()
    return versions.view(db, row)


@router.get("/results")
def results(db: Session = Depends(get_db)):
    return versions.results(db)


# ---------- content plan ----------
class PlanIn(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=100)
    niche: str = Field(default="", max_length=200)
    first_date: date
    every_days: int = Field(default=2, ge=0, le=90)
    config: WorkflowConfig = Field(default_factory=WorkflowConfig)


class PlanEdit(BaseModel):
    topic: str | None = Field(default=None, min_length=3, max_length=240)
    publish_on: date | None = None


def _entry(db: Session, entry_id: int) -> PlanEntry:
    row = db.get(PlanEntry, entry_id)
    if not row:
        raise HTTPException(404, "That topic is not on the plan.")
    return row


@router.get("/plan")
def list_plan(db: Session = Depends(get_db)):
    return {"automation": plan.automation(db), "entries": [plan.view(db, e) for e in db.query(PlanEntry).order_by(PlanEntry.publish_on, PlanEntry.id).limit(500)]}


@router.post("/plan", status_code=201)
def add_to_plan(body: PlanIn, db: Session = Depends(get_db)):
    niche = body.niche.strip() or saved_niche(db)
    if len(niche) < 2:
        raise HTTPException(422, "Enter the subject area of this channel, or save it under Settings first.")
    return plan.add(db, body.topics, niche, body.first_date, body.every_days, body.config.model_dump(exclude_unset=True))


@router.patch("/plan/{entry_id}")
def edit_plan(entry_id: int, body: PlanEdit, db: Session = Depends(get_db)):
    row = _entry(db, entry_id)
    if row.started_at:
        raise HTTPException(409, "This topic was already started. Change its workflow instead.")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(row, k, v)
    db.commit()
    return plan.view(db, row)


@router.delete("/plan/{entry_id}")
def delete_plan(entry_id: int, db: Session = Depends(get_db)):
    entry = _entry(db, entry_id)
    trash.put(db, "planned video", entry.topic, [entry])
    return {"deleted": True, "id": entry_id, "note": "A workflow that was already started is kept."}


@router.post("/plan/{entry_id}/start")
def start_plan(entry_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    row = _entry(db, entry_id)
    _, job = plan.start(db, row)
    dispatch(background, job)
    return plan.view(db, row)
