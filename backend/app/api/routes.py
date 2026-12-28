import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.project import Project
from app.models.task import Task
from app.schemas.project import ProjectCreate, ProjectRead

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

@router.get("/health")
def health():
    return {"status": "ok", "service": "youtube-ai-studio", "version": "1.0.0"}

@router.get("/system/readiness")
def system_readiness():
    import os
    import shutil
    from pathlib import Path
    from app.orchestrator.registry import AGENTS, STAGES
    from app.orchestrator.runner import provider_status
    from app.core.security import auth_enabled
    from app.database.migrations import get_schema_version
    from app.database.session import engine
    from app.production.subtitles import whisper_available
    from app.config import settings
    secrets_path = os.getenv("GOOGLE_CLIENT_SECRETS_FILE", "").strip()
    agent_prov = provider_status()
    schema_info = get_schema_version(engine)
    return {
        "application": "YouTube AI Studio",
        "version": "1.2.0",
        "backend": "available",
        "orchestrator": "workflow_state_and_gate_engine",
        "workflow_stages": len(STAGES),
        "specialized_agent_contracts": len(AGENTS),
        "agent_execution": f"provider_backed:{agent_prov['active_provider']}" if agent_prov["configured"] else "prepared_task_packets_only_no_autonomous_model_worker",
        "agent_provider": agent_prov,
        "durable_job_queue": True,
        "auth_enabled": auth_enabled(),
        "csrf_origin_check": True,
        "schema_version": schema_info["current_version"],
        "migrations_applied": schema_info["applied_count"],
        "database": "configured",
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "whisper_available": whisper_available(),
        "storage_directory": settings.storage_dir,
        "youtube_oauth_configured": bool(secrets_path and Path(secrets_path).expanduser().is_file()),
        "youtube_oauth_env_set": bool(secrets_path),
        "brave_search_configured": bool(os.getenv("BRAVE_SEARCH_API_KEY", "").strip()),
        "youtube_api_key_configured": bool(os.getenv("YOUTUBE_API_KEY", "").strip()),
        "token_encryption_configured": bool(os.getenv("GOOGLE_TOKEN_ENCRYPTION_KEY", "").strip()),
        "frontend_build": "verified_local_build",
        "windows_acceptance": "verified_python_3_12_local",
    }


@router.get("/system/jobs")
def list_system_jobs(db: Session = Depends(get_db)):
    from app.core.job_queue import job_dict
    from app.models.jobs import DurableJob
    rows = db.query(DurableJob).order_by(DurableJob.id.desc()).limit(100).all()
    return [job_dict(j) for j in rows]


@router.post("/system/jobs/{job_id}/retry")
def retry_system_job(job_id: int, db: Session = Depends(get_db)):
    from app.core.job_queue import job_dict, run_job_by_id
    from app.models.jobs import DurableJob
    job = db.get(DurableJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.status not in ("failed", "cancelled"):
        raise HTTPException(status_code=409, detail="Only failed or cancelled jobs can be retried.")
    job.status = "queued"
    job.error = ""
    job.attempts = 0
    job.completed_at = None
    db.commit()
    result = run_job_by_id(job_id)
    return result or job_dict(job)


@router.post("/system/jobs/{job_id}/cancel")
def cancel_system_job(job_id: int, db: Session = Depends(get_db)):
    from datetime import datetime, timezone
    from app.core.job_queue import job_dict
    from app.models.jobs import DurableJob
    job = db.get(DurableJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.status in ("completed", "cancelled"):
        raise HTTPException(status_code=409, detail=f"Job is already {job.status}.")
    job.status = "cancelled"
    job.completed_at = datetime.now(timezone.utc)
    db.commit()
    return job_dict(job)

@router.get("/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db)):
    from app.models.intelligence import IdeaBatch, ResearchReport
    from app.models.orchestration import WorkflowProject
    from app.models.production import MediaAsset, ProductionProject, RenderJob
    from app.models.publishing import UploadRequest
    from app.orchestrator.registry import AGENTS

    legacy_projects = db.scalar(select(func.count()).select_from(Project)) or 0
    prod_projects = db.scalar(select(func.count()).select_from(ProductionProject)) or 0
    workflows = db.scalar(select(func.count()).select_from(WorkflowProject)) or 0
    active_renders = db.scalar(select(func.count()).select_from(RenderJob).where(RenderJob.status.in_(["queued", "rendering"]))) or 0
    completed_renders = db.scalar(select(func.count()).select_from(RenderJob).where(RenderJob.status == "completed")) or 0
    legacy_active = db.scalar(select(func.count()).select_from(Task).where(Task.status.in_(["queued", "running"]))) or 0
    legacy_done = db.scalar(select(func.count()).select_from(Task).where(Task.status == "completed")) or 0
    pending_uploads = db.scalar(select(func.count()).select_from(UploadRequest).where(UploadRequest.upload_status.in_(["awaiting_approval", "approved", "uploading"]))) or 0
    uploaded_videos = db.scalar(select(func.count()).select_from(UploadRequest).where(UploadRequest.upload_status == "uploaded")) or 0
    research_reports = db.scalar(select(func.count()).select_from(ResearchReport)) or 0
    idea_batches = db.scalar(select(func.count()).select_from(IdeaBatch)) or 0
    media_assets = db.scalar(select(func.count()).select_from(MediaAsset)) or 0

    return {
        "projects": legacy_projects + prod_projects + workflows,
        "active_tasks": legacy_active + active_renders + pending_uploads,
        "completed_tasks": legacy_done + completed_renders + uploaded_videos,
        "system_status": "Operational",
        "breakdown": {
            "legacy_projects": legacy_projects,
            "production_projects": prod_projects,
            "workflows": workflows,
            "research_reports": research_reports,
            "idea_batches": idea_batches,
            "media_assets": media_assets,
            "active_renders": active_renders,
            "completed_renders": completed_renders,
            "pending_uploads": pending_uploads,
            "uploaded_videos": uploaded_videos,
            "agent_contracts": len(AGENTS),
        },
    }

@router.get("/projects", response_model=list[ProjectRead])
def list_projects(db: Session = Depends(get_db)):
    return list(db.scalars(select(Project).order_by(Project.created_at.desc())).all())

@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(title=payload.title.strip(), description=payload.description)
    if not project.title:
        raise HTTPException(status_code=422, detail="Project title cannot be blank.")
    db.add(project)
    db.commit()
    db.refresh(project)
    logger.info("Created project id=%s", project.id)
    return project

@router.delete("/projects/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    db.delete(project)
    db.commit()
    return {"deleted": True, "id": project_id}

@router.get("/tasks")
def list_tasks(db: Session = Depends(get_db)):
    tasks = db.scalars(select(Task).order_by(Task.created_at.desc()).limit(50)).all()
    return [{"id": t.id, "name": t.name, "agent": t.agent, "status": t.status, "details": t.details, "created_at": t.created_at} for t in tasks]
