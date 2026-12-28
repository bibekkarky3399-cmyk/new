from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session
from app.core import app_settings, security
from app.core.audit import audit
from app.core.job_queue import PermanentError, job_dict
from app.database.session import get_db
from app.models.jobs import DurableJob, JobLog
from app.models.system import AuditLog
from app.system import backups, monitor

router = APIRouter(prefix="/api", tags=["system"])


class Login(BaseModel):
    key: str = Field(min_length=1, max_length=400)


class RestoreIn(BaseModel):
    confirmation: str


@router.get("/auth/status")
def auth_status(request: Request):
    return {"required": security.auth_enabled(), "authenticated": security.is_authenticated(request)}


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response):
    if security.rate_limited(f"login:{request.client.host if request.client else '-'}", 10):
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
    if not security.key_matches(body.key):
        audit("auth.login_failed", "owner")
        raise HTTPException(401, "That key is not correct.")
    response.set_cookie(security.SESSION_COOKIE, security.session_token(), httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=7 * 86400, path="/")
    audit("auth.login", "owner")
    return {"authenticated": True}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(security.SESSION_COOKIE, path="/")
    return {"authenticated": False}


@router.get("/settings/{name}")
def read_settings(name: str):
    if name not in app_settings.SCHEMAS:
        raise HTTPException(404, "Unknown settings group.")
    return app_settings.read(name)


@router.put("/settings/{name}")
def write_settings(name: str, value: dict = Body(...)):
    if name not in app_settings.SCHEMAS:
        raise HTTPException(404, "Unknown settings group.")
    try:
        return app_settings.write(name, value)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:6]))


@router.get("/system/resources")
def resources():
    return monitor.resources()


@router.get("/system/jobs/{job_id}")
def job_detail(job_id: int, db: Session = Depends(get_db)):
    job = db.get(DurableJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    logs = db.query(JobLog).filter_by(job_id=job_id).order_by(JobLog.id.desc()).limit(500).all()
    return {**job_dict(job), "logs": [{"id": x.id, "level": x.level, "message": x.message, "at": x.at.isoformat()} for x in reversed(logs)]}


@router.get("/system/audit")
def audit_log(limit: int = 200, db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(max(1, min(limit, 1000)))
    return [{c.name: (v.isoformat() if hasattr(v := getattr(r, c.name), "isoformat") else v) for c in AuditLog.__table__.columns} for r in rows]


@router.get("/system/backups")
def list_backups():
    return backups.list_all()


@router.post("/system/backups", status_code=201)
def create_backup():
    return backups.create()


@router.get("/system/backups/{name}/verify")
def verify_backup(name: str):
    return backups.verify(backups.path_for(name))


@router.get("/system/backups/{name}/download")
def download_backup(name: str):
    return FileResponse(backups.path_for(name), filename=name)


@router.delete("/system/backups/{name}")
def delete_backup(name: str):
    backups.path_for(name).unlink()
    return {"deleted": True, "name": name}


@router.post("/system/backups/{name}/restore")
def restore_backup(name: str, body: RestoreIn):
    if body.confirmation != "RESTORE BACKUP":
        raise HTTPException(400, "Type exactly: RESTORE BACKUP")
    return backups.restore(name)
