import logging
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.config import APP_VERSION
from app.database.session import get_db
from app.core.job_queue import job_dict, request_cancel, reset_for_retry, run_job_by_id, worker
from app.models.jobs import DurableJob
from app.models.project import Project
from app.models.task import Task
from app.schemas.project import ProjectCreate, ProjectRead

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

@router.get("/health")
def health():
    return {"status": "ok", "service": "youtube-ai-studio", "version": APP_VERSION}

@router.get("/system/readiness")
def system_readiness():
    import os
    import sys
    import shutil
    from pathlib import Path
    from app.orchestrator.registry import AGENTS, STAGES
    from app.ai.gateway import status as provider_status
    from app.core.job_queue import worker
    from app.production.tts import providers as tts_providers
    from app.core.security import auth_enabled
    from app.database.migrations import get_schema_version
    from app.database.session import engine
    from app.production.subtitles import whisper_available
    from app.config import PROJECT_ROOT, settings
    secrets_path = os.getenv("GOOGLE_CLIENT_SECRETS_FILE", "").strip()
    agent_prov = provider_status()
    schema_info = get_schema_version(engine)
    return {
        "application": "YouTube AI Studio",
        "version": APP_VERSION,
        "backend": "available",
        "orchestrator": "workflow_state_and_gate_engine",
        "workflow_stages": len(STAGES),
        "specialized_agent_contracts": len(AGENTS),
        "agent_execution": f"provider_backed:{agent_prov['active_provider']}" if agent_prov["configured"] else "prepared_task_packets_only_no_autonomous_model_worker",
        "agent_provider": agent_prov,
        "durable_job_queue": True,
        "worker_running": worker.running,
        "narration_available": any(p["available"] for p in tts_providers()),
        "auth_enabled": auth_enabled(),
        "csrf_origin_check": True,
        "schema_version": schema_info["current_version"],
        "migrations_applied": schema_info["applied_count"],
        "database": "configured",
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "whisper_available": whisper_available(),
        "storage_directory": str(settings.storage_path),
        "youtube_oauth_configured": bool(secrets_path and Path(secrets_path).expanduser().is_file()),
        "youtube_oauth_env_set": bool(secrets_path),
        "brave_search_configured": bool(os.getenv("BRAVE_SEARCH_API_KEY", "").strip()),
        "youtube_api_key_configured": bool(os.getenv("YOUTUBE_API_KEY", "").strip()),
        "token_encryption_configured": True,
        "frontend_build": "built" if (PROJECT_ROOT / "frontend" / "dist" / "index.html").is_file() else "not_built",
        "platform": sys.platform,
        "python": sys.version.split()[0],
    }


@router.get("/system/jobs")
def list_system_jobs(status: str | None = None, db: Session = Depends(get_db)):
    q = db.query(DurableJob)
    if status:
        q = q.filter_by(status=status)
    return [job_dict(j) for j in q.order_by(DurableJob.id.desc()).limit(200)]


def _job(db: Session, job_id: int) -> DurableJob:
    job = db.get(DurableJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.post("/system/jobs/{job_id}/retry")
def retry_system_job(job_id: int, db: Session = Depends(get_db)):
    job = _job(db, job_id)
    if job.status not in ("failed", "cancelled"):
        raise HTTPException(status_code=409, detail="Only failed or cancelled jobs can be retried.")
    if job.job_type in ("youtube_upload", "production_render", "workflow_run"):
        where = {"youtube_upload": "Publishing", "production_render": "Production", "workflow_run": "Workflows"}[job.job_type]
        raise HTTPException(status_code=409, detail=f"Retry this from {where}, where its safety checks run again.")
    reset_for_retry(db, job)
    if worker.running:
        worker.wake()
        return job_dict(job)
    return run_job_by_id(job_id) or job_dict(job)


@router.post("/system/jobs/{job_id}/cancel")
def cancel_system_job(job_id: int, db: Session = Depends(get_db)):
    job = _job(db, job_id)
    if job.status in ("completed", "cancelled", "failed"):
        raise HTTPException(status_code=409, detail=f"Job is already {job.status}.")
    if job.job_type == "youtube_upload" and job.status == "running":
        raise HTTPException(status_code=409, detail="A running upload cannot be cancelled safely. Let it finish, then manage the video in YouTube Studio.")
    request_cancel(db, job)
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

    running = db.scalar(select(func.count()).select_from(DurableJob).where(DurableJob.status.in_(["queued", "running"]))) or 0
    failed = db.scalar(select(func.count()).select_from(DurableJob).where(DurableJob.status == "failed", DurableJob.completed_at >= datetime.now(timezone.utc) - timedelta(hours=24))) or 0
    waiting = db.scalar(select(func.count()).select_from(WorkflowProject).where(WorkflowProject.run_state == "awaiting_approval")) or 0
    blocked = db.scalar(select(func.count()).select_from(WorkflowProject).where(WorkflowProject.run_state.in_(["blocked", "failed"]))) or 0
    attention = failed or blocked or waiting

    return {
        "projects": legacy_projects + prod_projects + workflows,
        "active_tasks": legacy_active + active_renders + pending_uploads,
        "completed_tasks": legacy_done + completed_renders + uploaded_videos,
        "system_status": "Needs attention" if attention else "Running" if running else "Idle",
        "running_jobs": running,
        "failed_jobs_24h": failed,
        "workflows_waiting": waiting,
        "workflows_blocked": blocked,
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
