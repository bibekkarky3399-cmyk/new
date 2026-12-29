"""The control centre: search, notifications, trash, configuration files, costs, storage and readiness."""
from __future__ import annotations
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.ai import gateway
from app.compliance import policies
from app.config import APP_VERSION, settings
from app.core import app_settings, job_queue
from app.core.audit import audit
from app.core.job_queue import PermanentError, check_cancelled, current_job, dispatch, enqueue_job, register_handler
from app.core.security import auth_enabled
from app.core.secrets import SecretError, decrypt, encrypt
from app.database.session import SessionLocal, engine as database, get_db
from app.models.ai import AgentConfig, AIProvider, AIUsage
from app.models.control import Animation, ContentOpportunity, Notification, ServiceProvider, ServiceUsage, ThumbnailDesign, TrashItem, VoiceTrack, WorkflowTemplate
from app.models.intelligence import NicheProfile, ResearchReport
from app.models.jobs import DurableJob
from app.models.orchestration import AgentRun, WorkflowProject
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.models.publishing import UploadRequest, YouTubeChannel
from app.models.studio import PlanEntry
from app.production import animation, engine, images, tts
from app.system import backups, trash

router = APIRouter(prefix="/api/control", tags=["control centre"])
iso = lambda d: d.isoformat() + ("" if d.tzinfo else "+00:00") if d else None


# ---------- search ----------
@router.get("/search")
def search(q: str, db: Session = Depends(get_db)):
    text = q.strip()
    if len(text) < 2:
        return []
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    places = [(ProductionProject, ("title", "script"), "title", "Project", "Scripts"), (WorkflowProject, ("title", "niche"), "title", "Workflow", "Workflows"), (ResearchReport, ("topic", "question"), "topic", "Research", "Research"),
              (ContentOpportunity, ("topic", "pillar"), "topic", "Opportunity", "Strategy"), (MediaAsset, ("name", "creator", "attribution"), "name", "Asset", "Library"), (UploadRequest, ("title", "description"), "title", "Upload", "Publishing"),
              (Animation, ("title",), "title", "Animation", "Animation"), (ThumbnailDesign, ("title",), "title", "Thumbnail", "Thumbnails"), (VoiceTrack, ("title",), "title", "Voice track", "Voice"), (PlanEntry, ("topic",), "topic", "Planned video", "Content plan"), (WorkflowTemplate, ("name", "description"), "name", "Workflow template", "Automation")]
    out = []
    for model, fields, label, kind, page in places:
        cond = getattr(model, fields[0]).ilike(like, escape="\\")
        for f in fields[1:]:
            cond = cond | getattr(model, f).ilike(like, escape="\\")
        out += [{"kind": kind, "id": r.id, "title": getattr(r, label), "page": page} for r in db.query(model).filter(cond).order_by(model.id.desc()).limit(6)]
    return out


# ---------- notifications ----------
@router.get("/notifications")
def notifications(db: Session = Depends(get_db)):
    rows = db.query(Notification).order_by(Notification.id.desc()).limit(100).all()
    return {"unread": db.query(Notification).filter_by(read=False).count(), "items": [{"id": n.id, "level": n.level, "title": n.title, "body": n.body, "page": n.link, "read": n.read, "created_at": iso(n.created_at)} for n in rows]}


@router.post("/notifications/read")
def read_notifications(notification_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Notification).filter_by(read=False)
    count = (q.filter_by(id=notification_id) if notification_id else q).update({"read": True})
    db.commit()
    return {"read": count}


@router.delete("/notifications")
def clear_notifications(db: Session = Depends(get_db)):
    count = db.query(Notification).filter_by(read=True).delete()
    db.commit()
    return {"deleted": count}


# ---------- trash ----------
def _trash(db: Session, item_id: int) -> TrashItem:
    row = db.get(TrashItem, item_id)
    if not row:
        raise HTTPException(404, "This item is no longer in the trash.")
    return row


@router.get("/trash")
def list_trash(db: Session = Depends(get_db)):
    return [trash.view(x) for x in db.query(TrashItem).order_by(TrashItem.id.desc())]


@router.post("/trash/{item_id}/restore")
def restore_trash(item_id: int, db: Session = Depends(get_db)):
    try:
        return trash.restore(db, _trash(db, item_id))
    except PermanentError as exc:
        raise HTTPException(409, str(exc))


@router.delete("/trash/{item_id}")
def erase_trash(item_id: int, confirm: str = "", db: Session = Depends(get_db)):
    if confirm != "ERASE":
        raise HTTPException(403, "Erasing cannot be undone. Type exactly: ERASE")
    item = _trash(db, item_id)
    audit("trash.erased", f"{item.kind} {item.title}")
    trash.erase(db, item)
    return {"erased": item_id}


# ---------- configuration files ----------
PROVIDER_FIELDS = ("name", "kind", "base_url", "default_model", "enabled", "timeout_seconds", "max_retries", "requests_per_minute", "context_tokens", "input_price", "output_price")
SERVICE_FIELDS = ("kind", "driver", "name", "base_url", "model", "unit_price", "options_json", "enabled")
TEMPLATE_FIELDS = ("name", "description", "steps_json", "config_json", "trigger_json", "enabled")
NICHE_FIELDS = ("name", "description", "target_audience", "viewer_interests", "viewer_questions", "recurring_problems", "content_gaps", "competitor_channels")
pick = lambda row, fields: {f: getattr(row, f) for f in fields if hasattr(row, f)}


@router.get("/config")
def export_config(db: Session = Depends(get_db)):
    """Every setting in one file. API keys and sign-ins are never included."""
    names = {p.id: p.name for p in db.query(AIProvider)}
    ai = app_settings.read("ai").model_dump()
    for tier in ("light", "standard", "heavy"):
        ai[tier]["provider"] = names.get(ai[tier].pop("provider_id"))
    niche = db.query(NicheProfile).order_by(NicheProfile.id).first()
    return {"format": "youtube-ai-studio-config", "version": 1, "app_version": APP_VERSION, "exported_at": datetime.now(timezone.utc).isoformat(), "note": "API keys, passwords and YouTube sign-ins are not included.",
            "settings": {k: ai if k == "ai" else app_settings.read(k).model_dump(mode="json") for k in app_settings.SCHEMAS}, "ai_providers": [pick(p, PROVIDER_FIELDS) for p in db.query(AIProvider)], "services": [pick(p, SERVICE_FIELDS) for p in db.query(ServiceProvider)],
            "agents": [{"agent_id": a.agent_id, "enabled": a.enabled, "provider": names.get(a.provider_id), "model": a.model, "max_output_tokens": a.max_output_tokens, "instructions": a.instructions} for a in db.query(AgentConfig)],
            "workflow_templates": [pick(t, TEMPLATE_FIELDS) for t in db.query(WorkflowTemplate)], "channel_profile": pick(niche, NICHE_FIELDS) if niche else None}


class ConfigIn(BaseModel):
    config: dict
    apply: bool = False


@router.post("/config")
def import_config(body: ConfigIn, db: Session = Depends(get_db)):
    """Check a file and list what would change. With `apply`, change it after a database backup."""
    from app.ai.routes import ProviderIn
    from app.orchestrator.builder import TemplateIn
    from app.orchestrator.registry import AGENT_BY_ID
    from app.production.studio_routes import ServiceIn
    c = body.config
    if c.get("format") != "youtube-ai-studio-config" or c.get("version") != 1:
        raise HTTPException(422, "This is not a configuration file from this studio.")
    have = {p.name: p.id for p in db.query(AIProvider)}
    services = {p.name for p in db.query(ServiceProvider)}
    templates = {t.name for t in db.query(WorkflowTemplate)}
    try:
        providers = [ProviderIn.model_validate(p) for p in c.get("ai_providers", []) if p.get("name") not in have]
        more = [ServiceIn.model_validate({**p, "options": p.get("options_json") or {}}) for p in c.get("services", []) if p.get("name") not in services]
        flows = [TemplateIn.model_validate({"name": t.get("name"), "description": t.get("description", ""), "steps": t.get("steps_json"), "config": t.get("config_json") or {}, "trigger": t.get("trigger_json") or {}, "enabled": False}) for t in c.get("workflow_templates", []) if t.get("name") not in templates]
        values = {}
        for name, data in (c.get("settings") or {}).items():
            if name not in app_settings.SCHEMAS:
                continue
            data = dict(data)
            if name == "ai":
                for tier in ("light", "standard", "heavy"):
                    data[tier] = {k: v for k, v in (data.get(tier) or {}).items() if k not in ("provider", "provider_id")}
            if name == "brand" and data.get("logo_asset_id") and not db.get(MediaAsset, data["logo_asset_id"]):
                data["logo_asset_id"] = None
            values[name] = app_settings.SCHEMAS[name].model_validate(data)
        agents = [a for a in c.get("agents", []) if a.get("agent_id") in AGENT_BY_ID]
        for a in agents:
            if not isinstance(a.get("instructions", ""), str) or len(a.get("instructions", "")) > 4000:
                raise ValueError("Agent instructions are too long.")
    except (ValidationError, ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, f"The file has an invalid value: {str(exc)[:400]}")
    changes = [f"Settings: {k}" for k, v in values.items() if v != app_settings.read(k)] + [f"New AI provider: {p.name} (enter its key again)" for p in providers] + [f"New service: {p.name} (enter its key again)" for p in more] + [f"New workflow template: {t.name} (switched off)" for t in flows] + ([f"Settings of {len(agents)} agents"] if agents else [])
    if body.apply:
        safety = backups.create("before-config-import")
        for p in providers:
            db.add(AIProvider(**p.model_dump(exclude={"api_key"})))
        for p in more:
            db.add(ServiceProvider(**p.model_dump(exclude={"api_key", "options"}), options_json=p.options))
        for t in flows:
            db.add(WorkflowTemplate(name=t.name, description=t.description, steps_json=[s.model_dump() for s in t.steps], config_json=t.config, trigger_json=t.trigger.model_dump(), enabled=False))
        db.commit()
        ids = {p.name: p.id for p in db.query(AIProvider)}
        for name, value in values.items():
            data = value.model_dump()
            if name == "ai":
                for tier in ("light", "standard", "heavy"):
                    data[tier]["provider_id"] = ids.get(((c["settings"]["ai"].get(tier)) or {}).get("provider"))
            app_settings.write(name, data)
        for a in agents:
            db.merge(AgentConfig(agent_id=a["agent_id"], enabled=bool(a.get("enabled", True)), provider_id=ids.get(a.get("provider")), model=str(a.get("model", ""))[:160], max_output_tokens=a.get("max_output_tokens"), instructions=a.get("instructions", "")))
        db.commit()
        audit("config.imported", detail="; ".join(changes))
        return {"applied": True, "changes": changes, "backup": safety["name"]}
    return {"applied": False, "changes": changes}


@router.post("/settings/{name}/reset")
def reset_settings(name: str):
    """Put one group of settings back to its defaults. The old values are kept in the audit log."""
    if name not in app_settings.SCHEMAS:
        raise HTTPException(404, "Unknown settings group.")
    audit("settings.reset", name, app_settings.read(name).model_dump_json())
    return app_settings.write(name, app_settings.SCHEMAS[name]().model_dump())


# ---------- costs ----------
@router.get("/costs")
def costs(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    projects: dict[int, dict] = {}
    names = {p.id: p.title for p in db.query(ProductionProject)}
    slot = lambda pid: projects.setdefault(pid, {"project_id": pid, "title": names.get(pid, "Deleted project"), "ai": 0.0, "image": 0.0, "voice": 0.0, "render_minutes": 0.0, "tokens": 0, "unknown_prices": 0})
    flows = {w.id: (w.context_json or {}).get("project_id") for w in db.query(WorkflowProject)}
    runs = {r.id: (r.input_json or {}).get("project_id") for r in db.query(AgentRun).filter(AgentRun.workflow_id.is_(None))}
    for u in db.query(AIUsage).filter(AIUsage.status != "cached"):
        if pid := flows.get(u.workflow_id) or runs.get(u.agent_run_id):
            s = slot(pid)
            s["ai"] += u.cost_usd or 0
            s["tokens"] += u.input_tokens + u.output_tokens
            s["unknown_prices"] += u.cost_usd is None and u.input_tokens > 0
    for u in db.query(ServiceUsage).filter(ServiceUsage.project_id.isnot(None)):
        s = slot(u.project_id)
        if u.kind in ("image", "voice"):
            s[u.kind] += u.cost_usd or 0
            s["unknown_prices"] += u.cost_usd is None
        else:
            s["render_minutes"] += u.seconds / 60
    videos = dict(db.query(RenderJob.project_id, func.count()).filter(RenderJob.status == "completed").group_by(RenderJob.project_id).all())
    out = [{**s, "total": round(s["ai"] + s["image"] + s["voice"], 4), "render_minutes": round(s["render_minutes"], 1), "videos": videos.get(pid, 0)} for pid, s in projects.items()]
    by_kind = [{"kind": k, "count": n, "cost_usd": round(cost or 0, 4), "minutes": round((sec or 0) / 60, 1)} for k, n, cost, sec in db.query(ServiceUsage.kind, func.count(), func.sum(ServiceUsage.cost_usd), func.sum(ServiceUsage.seconds)).filter(ServiceUsage.at >= month).group_by(ServiceUsage.kind)]
    ai = app_settings.read("ai")
    return {"month": gateway.usage_summary()["month"], "today": gateway.usage_summary()["today"], "limits": {"day": ai.max_cost_usd_per_day, "month": ai.max_cost_usd_per_month}, "services_this_month": by_kind, "projects": sorted(out, key=lambda x: -x["total"]),
            "note": "Costs come from the prices you entered and the usage each service reported. Local models and rendering cost only electricity, so their time is shown instead."}


@router.get("/costs/estimate")
def estimate(agent_id: str = "", db: Session = Depends(get_db)):
    """What similar work used before. Nothing is guessed when there is no history."""
    if agent_id:
        rows = db.query(AgentRun).filter_by(agent_id=agent_id, status="completed").order_by(AgentRun.id.desc()).limit(20).all()
        used = [(r.input_tokens + r.output_tokens, r.cost_usd) for r in rows]
    else:
        done = [w.id for w in db.query(WorkflowProject).filter_by(status="completed").order_by(WorkflowProject.id.desc()).limit(10)]
        used = [(int(t or 0), c) for t, c in db.query(func.sum(AIUsage.input_tokens + AIUsage.output_tokens), func.sum(AIUsage.cost_usd)).filter(AIUsage.workflow_id.in_(done)).group_by(AIUsage.workflow_id)] if done else []
    if not used:
        return {"known": False, "message": "There is no finished run to compare with yet. Your spending limits still apply."}
    prices = [c for _, c in used if c is not None]
    return {"known": True, "runs": len(used), "average_tokens": round(sum(t for t, _ in used) / len(used)), "average_cost_usd": round(sum(prices) / len(prices), 4) if prices else None, "highest_cost_usd": round(max(prices), 4) if prices else None, "message": "Average of your own earlier runs."}


# ---------- storage ----------
@router.get("/storage")
def storage_view(db: Session = Depends(get_db)):
    return {k: v for k, v in storage(db).items() if k != "_loose"}


def storage(db: Session) -> dict:
    def measure(folder: Path) -> dict:
        files = [f for f in folder.rglob("*") if f.is_file()] if folder.is_dir() else []
        return {"files": len(files), "bytes": sum(f.stat().st_size for f in files)}
    known = {Path(a.path).name for a in db.query(MediaAsset)} | {Path(t["path"]).name for v in db.query(VoiceTrack) for t in v.lines_json if t.get("path")}
    known |= {Path(s["audio_path"]).name for p in db.query(ProductionProject) for s in (p.timeline_json or {}).get("scenes", []) if s.get("audio_path")}
    known |= {Path(x).name for w in db.query(WorkflowProject) for x in ((w.context_json or {}).get("voice") or {}).values()}
    old = datetime.now().timestamp() - 86400
    from app.production.service import OWNED
    loose = [f for d in (engine.MEDIA, engine.AUDIO, engine.THUMBNAILS) for f in d.iterdir() if f.is_file() and f.name.startswith(OWNED) and f.name not in known and f.stat().st_mtime < old]
    drafts = [r for r in db.query(RenderJob).filter_by(status="completed") if (r.options_json or {}).get("draft") and Path(r.output_path).is_file()]
    disk = shutil.disk_usage(settings.storage_path)
    return {"folders": {n: measure(p) for n, p in (("videos", engine.EXPORTS), ("media", engine.MEDIA), ("audio", engine.AUDIO), ("thumbnails", engine.THUMBNAILS), ("render cache", engine.CACHE), ("trash", trash.FOLDER), ("backups", settings.backup_path))},
            "disk": {"total": disk.total, "free": disk.free, "warn_below": app_settings.read("storage").warn_free_gb * 1_000_000_000}, "unused": {"files": len(loose), "bytes": sum(f.stat().st_size for f in loose)}, "drafts": {"files": len(drafts), "bytes": sum(Path(r.output_path).stat().st_size for r in drafts)}, "_loose": [str(f) for f in loose]}


@router.post("/storage/clean")
def clean_storage(what: str, db: Session = Depends(get_db)):
    if what == "cache":
        return {"freed": _clear_cache()}
    if what == "drafts":
        return {"freed": remove_drafts(db, 0)}
    if what == "unused":
        files = [Path(f) for f in storage(db)["_loose"]]
        if not files:
            return {"freed": 0}
        item = trash.put(db, "unused files", f"{len(files)} files that nothing refers to", [], files)
        return {"freed": 0, "moved_to_trash": trash.size_of(item)}
    raise HTTPException(422, "Choose cache, drafts or unused.")


def _clear_cache() -> int:
    if engine.render_lock.locked():
        raise HTTPException(409, "Wait until the running render has finished.")
    freed = 0
    for f in engine.CACHE.glob("*.mp4"):
        freed += f.stat().st_size
        f.unlink(missing_ok=True)
    return freed


def remove_drafts(db: Session, days: int) -> int:
    freed, cutoff = 0, datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    for r in db.query(RenderJob).filter_by(status="completed").all():
        path = Path(r.output_path)
        if (r.options_json or {}).get("draft") and r.created_at < cutoff:
            for f in (path, path.with_suffix(".srt"), path.with_suffix(".rights.json")):
                if f.is_file():
                    freed += f.stat().st_size
                    f.unlink()
            db.delete(r)
    db.commit()
    return freed


# ---------- readiness ----------
@router.get("/readiness")
def readiness(db: Session = Depends(get_db)):
    out = []
    add = lambda area, name, state, detail, page="": out.append({"area": area, "name": name, "state": state, "detail": detail, "page": page})
    missing = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    add("Production", "Video tools", "critical" if missing else "ok", f"Not found: {', '.join(missing)}. Install FFmpeg." if missing else f"FFmpeg works with the {engine.video_encoder()} encoder.", "Readiness")
    ai = gateway.status()
    tested = db.query(AIProvider).filter_by(enabled=True, last_test_ok=False).first()
    add("AI", "Language model", "critical" if not ai["configured"] else "warning" if tested else "ok", ai["message"] or (f"The last test of {tested.name} failed: {tested.last_test_message}" if tested else f"{ai['provider_name']} with {ai['model']}."), "AI providers")
    voices = [p["name"] for p in tts.providers() if p["available"]]
    add("AI", "Voices", "ok" if voices else "critical", ", ".join(voices) or "No narration voice is available.", "Voice")
    pictures = db.query(ServiceProvider).filter_by(kind="image", enabled=True).count()
    add("AI", "Image generation", "ok" if pictures else "optional", f"{pictures} services saved." if pictures else "Not set up. Uploads, archive footage and the drawing tools work without it.", "AI providers")
    add("Production", "3D animation", "ok" if animation.blender_path() else "optional", "Blender was found." if animation.blender_path() else "Blender is not installed. 2D animation works without it.", "Animation")
    channel = db.query(YouTubeChannel).filter_by(connected=True).first()
    add("Publishing", "YouTube channel", "ok" if channel else "warning", f"Connected to {channel.title}." if channel else "Not connected, so uploads and analytics are unavailable.", "Publishing")
    stuck = db.query(UploadRequest).filter_by(upload_status="unknown").count()
    if stuck:
        add("Publishing", "Unsettled uploads", "critical", f"{stuck} uploads were interrupted. Check YouTube Studio and settle them.", "Publishing")
    shown = policies.view(db)
    changed, unread = [p["name"] for p in shown if p["state"] == "changed"], [p for p in shown if p["state"] in ("unread", "unreachable")]
    add("Compliance", "YouTube policies", "warning" if changed or unread else "ok", f"Changed pages to read: {'; '.join(changed)}" if changed else f"{len(unread)} official pages have not been read from this computer." if unread else "All official pages were read and still match.", "Compliance")
    try:
        ok = decrypt(encrypt("check")) == "check"
        bad = [p.name for p in [*db.query(AIProvider), *db.query(ServiceProvider)] if p.api_key_ciphertext and not _readable(p.api_key_ciphertext)]
    except SecretError:
        ok, bad = False, []
    add("Security", "Saved keys", "critical" if not ok else "warning" if bad else "ok", "Encryption works." if ok and not bad else f"These keys cannot be read; enter them again: {', '.join(bad)}" if ok else "The encryption key is not usable.", "AI providers")
    local = all(h in ("127.0.0.1", "localhost", "[::1]", "::1") for h in settings.allowed_host_list)
    add("Security", "Access", "ok" if local or auth_enabled() else "critical", "Only this computer can open the studio." if local else "Other computers can connect and must sign in with the owner key." if auth_enabled() else "Other addresses are allowed, but no owner key is set (YTAI_OWNER_API_KEY).", "Readiness")
    with database.connect() as c:
        state = c.exec_driver_sql("PRAGMA quick_check").scalar()
    add("Data", "Database", "ok" if state == "ok" else "critical", "The database is healthy." if state == "ok" else f"Problem found: {state}", "Readiness")
    made = backups.list_all()
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(made[0]["created_at"])).total_seconds() / 86400 if made else None
    add("Data", "Backups", "ok" if age is not None and age < 8 else "warning", f"The newest backup is {age:.0f} days old." if age is not None else "There is no backup yet.", "Readiness")
    disk, floor = shutil.disk_usage(settings.storage_path), app_settings.read("storage").warn_free_gb
    add("Data", "Free disk space", "critical" if disk.free < 2e9 else "warning" if disk.free < floor * 1e9 else "ok", f"{disk.free / 1e9:.0f} GB free.", "Storage")
    lost = [a.name for a in db.query(MediaAsset) if not Path(a.path).is_file()]
    add("Data", "Media files", "warning" if lost else "ok", f"{len(lost)} library files are missing, such as {lost[0]}." if lost else "Every library file exists.", "Library")
    failed = db.query(DurableJob).filter(DurableJob.status == "failed", DurableJob.created_at > datetime.now(timezone.utc) - timedelta(days=7)).count()
    add("Operation", "Background jobs", "warning" if failed else "ok", f"{failed} {'job' if failed == 1 else 'jobs'} failed in the last 7 days." if failed else "No job failed in the last 7 days.", "Jobs & system")
    add("Operation", "Worker", "ok" if job_queue.worker.running else "critical", "Running." if job_queue.worker.running else "The background worker is not running, so nothing queued will start.", "Jobs & system")
    halted = db.query(WorkflowProject).filter(WorkflowProject.run_state.in_(("blocked", "failed"))).count()
    if halted:
        add("Operation", "Workflows", "warning", f"{halted} workflows are stopped and need attention.", "Workflows")
    test = db.query(DurableJob).filter_by(job_type="self_test").order_by(DurableJob.id.desc()).first()
    result = (test.result_json or {}) if test else {}
    add("Operation", "Self-test", "warning" if not test or test.status in ("queued", "running") else "critical" if test.status != "completed" or result.get("failed") else "ok", "Not run yet on this computer." if not test else f"Last run {test.status}." if test.status != "completed" else f"{result.get('passed', 0)} passed, {result.get('failed', 0)} failed.", "Readiness")
    critical = sum(x["state"] == "critical" for x in out)
    return {"ready": critical == 0, "critical": critical, "warnings": sum(x["state"] == "warning" for x in out), "checks": out, "self_test": {"status": test.status, "at": iso(test.created_at), **result} if test else None, "version": APP_VERSION}


def _readable(ciphertext: str) -> bool:
    try:
        return bool(decrypt(ciphertext))
    except SecretError:
        return False


def self_test(payload: dict) -> dict:
    """Really run each local building block once and check what comes out."""
    results, work = [], []

    def step(name: str, fn) -> None:
        check_cancelled()
        started = time.monotonic()
        try:
            detail, ok = fn(), True
        except Exception as exc:
            detail, ok = f"{type(exc).__name__}: {str(exc)[:300]}", False
        results.append({"name": name, "ok": ok, "detail": str(detail), "seconds": round(time.monotonic() - started, 1)})
        if ctx := current_job():
            ctx.progress(min(95, len(results) * 14), name)

    def store():
        with SessionLocal() as db:
            row = Notification(title="self-test", level="info", key="self-test")
            db.add(row)
            db.commit()
            found = db.get(Notification, row.id) is not None
            db.delete(row)
            db.commit()
        assert found
        return "A record was written, read and removed."

    def card():
        work.append(images.make_title_card("Self-test", "Titles, colour and motion", "landscape"))
        return "A title card was drawn."

    def video():
        out = engine.CACHE / "self_test.part.mp4"
        work.append(out)
        engine.run_ffmpeg(["-loop", "1", "-t", "1", "-i", str(work[0]), "-f", "lavfi", "-t", "1", "-i", "sine=440", "-r", "30", "-c:v", engine.video_encoder(), "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], timeout=120)
        check = engine.validate_output(out, (1920, 1080), 1, True, False)
        assert check["passed"], check["problems"]
        return f"A {check['width']}x{check['height']} video was encoded with {engine.video_encoder()} and checked."

    def motion():
        s = animation.Scene2D.model_validate(animation.templates()["title"]["spec"])
        animation.frame(s, 1.0, (640, 360), {}, animation._backdrop(s, (640, 360)))
        return "An animation frame was drawn."

    def voice():
        local = next((p for p in tts.providers() if p["available"] and p["local"] and not p["id"].startswith("service:")), None)
        if not local:
            return "Skipped: no offline voice is installed. Online voices are tested in the Voice studio."
        path = tts.synthesize("Self test.", local["id"])
        work.append(path)
        return f"{local['name']} recorded {engine.duration_of(path)} seconds."

    def secret():
        assert decrypt(encrypt("self-test")) == "self-test"
        return "Encryption and decryption match."

    def backup():
        made = backups.create("self-test")
        path = settings.backup_path / made["name"]
        check = backups.verify(path)
        path.unlink(missing_ok=True)
        assert check["valid"], check["problem"]
        return "A database backup was made, verified and removed."

    try:
        for name, fn in (("Database", store), ("Graphics", card), ("Video encoding", video), ("Animation", motion), ("Voice", voice), ("Encryption", secret), ("Backup", backup)):
            step(name, fn)
    finally:
        for f in work:
            Path(f).unlink(missing_ok=True)
    return {"passed": sum(r["ok"] for r in results), "failed": sum(not r["ok"] for r in results), "results": results}


register_handler("self_test", self_test, lane="media")


@router.post("/self-test", status_code=202)
def start_self_test(background: BackgroundTasks, db: Session = Depends(get_db)):
    job = enqueue_job(db, "self_test", {}, max_attempts=1, idempotency_key="self_test")
    dispatch(background, job)
    return {"job_id": job.id}
