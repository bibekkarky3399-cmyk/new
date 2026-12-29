"""Executes workflow stages: the 20 built-in ones, and the extra steps of the owner's own workflows. A stage is completed only when its operation has really happened.

One background job runs a workflow from its first unfinished stage. It stops, keeping everything done so far,
when a person must decide, an input is missing, the owner pauses or cancels, or a stage fails.
"""
from __future__ import annotations
import hashlib
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy.orm import Session
from app.ai import gateway
from app.content import footage, scripts
from app.core import app_settings
from app.core.app_settings import WorkflowDefaults
from app.core.job_queue import ACTIVE, JobCancelled, PermanentError, RetryableError, check_cancelled, current_job, enqueue_job, job_log, register_handler
from app.core.secrets import redact
from app.database.session import SessionLocal
from app.models.analytics import VideoPerformance
from app.models.content import FootageCandidate, ScriptClaim, SeoPackage
from app.models.jobs import DurableJob
from app.models.orchestration import WorkflowEvent, WorkflowProject
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.models.publishing import UploadRequest, YouTubeChannel
from app.orchestrator import agents
from app.orchestrator.registry import STAGES
from app.production import engine, images, quality, service, tts
from app.production.schemas import Timeline
from app.system.notify import notify

logger = logging.getLogger(__name__)
DONE = ("completed", "approved", "skipped")
UNSENT = ("awaiting_approval", "approved", "failed")


class WorkflowConfig(WorkflowDefaults):
    topic: str = Field(default="", max_length=300)
    source_urls: list[str] = Field(default_factory=list, max_length=20)
    privacy_status: str = Field(default="private", pattern="^(private|unlisted|public)$")


class Blocked(Exception):
    """Work cannot continue until the owner supplies something."""


class Waiting(Exception):
    """Work is done and needs a person's decision before the next stage."""

    def __init__(self, message: str, ref: str = ""):
        super().__init__(message)
        self.ref = ref


class Ctx:
    def __init__(self, db: Session, row: WorkflowProject):
        self.db, self.row = db, row
        self.config = WorkflowConfig.model_validate(row.config_json or {})
        self.data: dict = dict(row.context_json or {})

    @property
    def guided(self) -> bool:
        return self.config.review_mode == "guided"

    def need(self, key: str, message: str):
        if self.data.get(key) in (None, "", [], {}):
            raise Blocked(message)
        return self.data[key]

    def put(self, **values) -> None:
        self.data = {**self.data, **values}
        self.row.context_json = self.data
        self.db.commit()

    def agent(self, agent_id: str, **data) -> dict:
        redone = self.data.get("redo_count")
        return agents.run_now(agent_id, data, self.row.id, f"redo-{self.row.id}-{redone}" if redone else "")

    def project(self) -> ProductionProject:
        self.db.expire_all()
        project = self.db.get(ProductionProject, self.need("project_id", "This workflow has no production project. Run idea selection first."))
        if not project:
            raise Blocked("The production project was deleted. Redo idea selection to create a new one.")
        return project


# Each stage returns (artifact reference, one-line result).
def channel_setup(c: Ctx):
    missing = [name for name in ("ffmpeg", "ffprobe") if not engine.shutil.which(name)]
    if missing:
        raise Blocked(f"Install FFmpeg before starting: {', '.join(missing)} not found.")
    ai = gateway.status()
    if not ai["configured"]:
        raise Blocked(ai["message"])
    voice = next((p for p in tts.providers() if p["id"] == c.config.tts_provider), None)
    if not voice or not voice["available"]:
        raise Blocked(f"The chosen narration voice provider is not available. {voice['note'] if voice else ''}")
    channel = c.db.query(YouTubeChannel).filter_by(connected=True).first()
    c.put(channel_id=channel.channel_id if channel else "")
    return "", f"AI: {ai['provider_name']} ({ai['model']}). Voice: {voice['name']}. YouTube: {channel.title if channel else 'not connected; publishing will wait'}."


def audience_definition(c: Ctx):
    out = c.agent("audience_researcher", niche=c.row.niche)
    c.put(audience={k: out[k] for k in ("segments", "viewer_questions", "content_gaps")})
    return "", f"{len(out['segments'])} audience segments and {len(out['viewer_questions'])} viewer questions."


def topic_discovery(c: Ctx):
    out = c.agent("trend_analyst", niche=c.row.niche, topic=c.config.topic or c.row.title)
    c.put(trends=out["topics"], trend_summary=out["summary"])
    return "", f"{len(out['topics'])} topics assessed from {len(out['signals'])} measured signals."


def research(c: Ctx):
    questions = c.need("audience", "Define the audience first.")["viewer_questions"][:3]
    out = c.agent("investigative_researcher", topic=c.config.topic or c.row.title, research_question=" ".join(questions), source_urls=c.config.source_urls, niche=c.row.niche)
    c.put(report_id=out["report_id"])
    return str(out["report_id"]), f"{len(out['findings'])} findings with verified quotes from {len(out['sources'])} readable sources."


def idea_generation(c: Ctx):
    out = c.agent("idea_strategist", niche=c.row.niche, topic_seed=c.config.topic or c.row.title, report_id=c.need("report_id", "Research must finish first."), trend_notes=[{"topic": t["topic"], "interest": t["interest"]} for t in c.data.get("trends", [])][:8])
    c.put(batch_id=out["batch_id"], ideas=out["ideas"], idea=None)
    return str(out["batch_id"]), f"{len(out['ideas'])} ideas ranked."


def idea_selection(c: Ctx):
    ideas = c.need("ideas", "Generate ideas first.")
    if not c.data.get("idea"):
        if c.guided:
            raise Waiting("Choose the idea to produce.")
        c.put(idea=ideas[0])
    idea = c.data["idea"]
    project = c.db.get(ProductionProject, c.data.get("project_id") or 0)
    if not project:
        project = ProductionProject(title=idea["title"], format=c.config.format, duration_type="shorts" if c.config.format == "vertical" else "long_form", timeline_json=Timeline(fit="blur" if c.config.format == "vertical" else "fit").model_dump())
        c.db.add(project)
    project.title = idea["title"]
    c.db.commit()
    c.put(project_id=project.id)
    return str(project.id), f"Selected “{idea['title']}”."


def script_generation(c: Ctx):
    idea, project = c.need("idea", "Select an idea first."), c.project()
    out = c.agent("scriptwriter", project_id=project.id, title=idea["title"], angle=idea["angle"], hook=idea["hook"], report_id=c.data.get("report_id"), target_minutes=c.config.target_minutes, language=c.config.language, tone=c.config.tone, niche=c.row.niche)
    m = out["metrics"]
    return str(out["id"]), f"Script version {out['version']}: {m['scenes']} scenes, {m['words']} words, about {m['estimated_seconds'] / 60:.1f} minutes."


def fact_checking(c: Ctx):
    version = scripts.latest(c.db, c.project().id)
    if not version:
        raise Blocked("There is no script to check.")
    if c.data.get("checked_version_id") != version.id or not c.db.query(ScriptClaim).filter_by(script_version_id=version.id).count():
        c.agent("fact_checker", script_version_id=version.id)
        c.put(checked_version_id=version.id)
    c.db.expire_all()
    # Unsupported claims always stop the workflow, whatever the review mode.
    if open_claims := scripts.unresolved_claims(c.db, version.id):
        raise Blocked(f"{len(open_claims)} claims are not fully supported by the sources. In Fact-check, edit the script or accept each one with a reason, then continue.")
    total = c.db.query(ScriptClaim).filter_by(script_version_id=version.id).count()
    return str(version.id), f"{total} claims checked; none is unresolved."


def footage_research(c: Ctx):
    project = c.project()
    if not c.config.footage_providers:
        c.db.query(FootageCandidate).filter_by(project_id=project.id).update({"selected": False})
        c.db.commit()
        return "", "Archive search is off; title cards will be used."
    out = c.agent("footage_researcher", project_id=project.id, providers=c.config.footage_providers)
    c.db.expire_all()
    failed = []
    for item in c.db.query(FootageCandidate).filter_by(project_id=project.id, selected=True).all():
        check_cancelled()
        try:
            footage.download(c.db, item)
        except (PermanentError, RetryableError, ValueError) as exc:
            c.db.rollback()
            item.selected = False
            c.db.commit()
            failed.append(item.title)
            job_log(f"Could not download “{item.title}”: {exc}", "warning")
    count = c.db.query(FootageCandidate).filter_by(project_id=project.id, selected=True).count()
    return str(project.id), f"{out['candidates']} candidates found, {count} selected and downloaded" + (f", {len(failed)} downloads failed" if failed else "") + "."


def rights_verification(c: Ctx):
    project = c.project()
    out = c.agent("rights_specialist", project_id=project.id)
    ids = [r["asset_id"] for r in out["register"]]
    c.put(rights_asset_ids=ids)
    if not ids and not c.config.allow_title_cards:
        raise Blocked("No usable footage was found and title cards are switched off. Add footage or allow title cards.")
    held = sum(r["rights_decision"] != "clear" for r in out["register"])
    raise Waiting((f"{len(ids)} items await your rights decision; {held} of them have a concern and will be left out unless you clear them individually." if ids else "No third-party media is used. Confirm that this is correct."), str(project.id))


def on_rights_approved(db: Session, row: WorkflowProject, approver: str) -> None:
    """The owner's approval clears only items the licence rules found clean; the rest need individual approval."""
    project_id = (row.context_json or {}).get("project_id")
    for c in db.query(FootageCandidate).filter_by(project_id=project_id, selected=True).all() if project_id else []:
        if c.rights_decision == "clear" and c.asset_id:
            footage.clear_asset(db, c, approver)


def script_approved(row: WorkflowProject, version) -> bool:
    """Approval covers the exact wording the owner approved or typed. Later AI wording needs a new look."""
    if (row.config_json or {}).get("review_mode") == "autopilot":
        return True
    return version.id == (row.context_json or {}).get("approved_version_id") or version.source in ("manual", "restore")


def production_planning(c: Ctx):
    project = c.project()
    out = c.agent("production_planner", project_id=project.id)
    if out["title_cards"] and not c.config.allow_title_cards:
        raise Blocked(f"{out['title_cards']} scenes have no approved footage and title cards are switched off.")
    c.put(planned_version_id=out["script_version_id"], voice={})
    return str(project.id), f"{len(out['scenes'])} scenes planned, {out['title_cards']} with title cards, about {out['estimated_seconds']:.0f}s."


def voice_generation(c: Ctx):
    project, cfg = c.project(), c.config
    t = Timeline.model_validate(project.timeline_json or {})
    if not t.scenes:
        raise Blocked("Plan the production first.")
    done: dict = dict(c.data.get("voice") or {})
    for n, scene in enumerate(t.scenes, 1):
        key = hashlib.sha256(json.dumps([cfg.tts_provider, cfg.tts_voice, scene.narration]).encode()).hexdigest()[:24]
        if scene.narration.strip() and not (key in done and Path(done[key]).is_file()):
            done[key] = str(tts.synthesize(scene.narration, cfg.tts_provider, cfg.tts_voice, project_id=project.id))
            c.put(voice=done)  # each scene is saved, so a restart continues from the next one
        scene.audio_path = done.get(key, "")
        if scene.audio_path:
            seconds = engine.duration_of(scene.audio_path)
            if not seconds:
                raise RetryableError(f"The narration for scene {n} is not playable audio.")
            scene.duration = min(600, max(2, round(seconds + 0.6, 2)))
        if ctx := current_job():
            ctx.progress(round(n / len(t.scenes) * 95), f"Narrating scene {n} of {len(t.scenes)}")
    if not any(s.audio_path for s in t.scenes):
        raise Blocked("The script has no narration to read.")
    fresh = Timeline.model_validate(c.project().timeline_json or {})
    if [s.narration for s in fresh.scenes] != [s.narration for s in t.scenes]:
        raise Blocked("The narration text changed while it was being recorded. Continue to record the changed scenes.")
    silent = engine.AUDIO / "silence.mp3"
    if not silent.is_file():
        engine.run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "1", str(silent)])
    path = tts.join_with_gaps([(Path(s.audio_path) if s.audio_path else silent, s.duration) for s in t.scenes])
    asset = service.register_asset(c.db, f"Narration: {project.title}", path, "audio", "permission_granted", f"Synthetic narration of this project's own script, made with {cfg.tts_provider}. Confirm the voice provider's terms allow your use.", "", "", not c.guided)
    # Only the narration results are written, so music, subtitle and transition edits made meanwhile survive.
    fresh = Timeline.model_validate(c.project().timeline_json or {})
    for scene, spoken in zip(fresh.scenes, t.scenes):
        scene.duration, scene.audio_path = spoken.duration, spoken.audio_path
    fresh.narration_path, fresh.narration_approved = asset.path, not c.guided
    project = c.project()
    project.timeline_json = fresh.model_dump()
    c.db.commit()
    summary = f"{sum(s.duration for s in t.scenes):.0f}s of narration for {len(t.scenes)} scenes."
    if c.guided:
        raise Waiting(f"{summary} Listen to it, then approve.", str(asset.id))
    return str(asset.id), summary


def video_rendering(c: Ctx):
    project = c.project()
    if c.data.get("planned_version_id") != scripts.latest(c.db, project.id).id:
        raise Blocked("The script changed after production planning. Redo production planning so the video matches it.")
    if problem := engine.approval_problem(project, c.db):
        raise Blocked(f"{problem} Fix or approve it on the Production page, then continue.")
    c.db.query(RenderJob).filter(RenderJob.project_id == project.id, RenderJob.version_id.is_(None), RenderJob.status.in_(("queued", "rendering"))).update({"status": "failed", "error": "Replaced by a newer render."})
    render = RenderJob(project_id=project.id)
    c.db.add(render)
    c.db.commit()
    engine.render_job(render.id)
    c.put(render_id=render.id)
    c.db.refresh(render)
    v = render.validation_json
    return str(render.id), f"{v['width']}x{v['height']}, {v['duration_seconds']:.0f}s, {v['file_size_bytes'] / 1e6:.1f} MB, validated with FFprobe."


def _render(c: Ctx) -> RenderJob:
    render = c.db.get(RenderJob, c.need("render_id", "Render the video first."))
    if not render or render.status != "completed" or not Path(render.output_path).is_file():
        raise Blocked("The rendered video is missing. Render it again.")
    return render


def thumbnail_generation(c: Ctx):
    project, render = c.project(), _render(c)
    out = c.agent("scriptwriter", task="thumbnails", project_id=project.id, title=project.title)
    scenes = project.timeline_json["scenes"]
    made = []
    for concept in out["concepts"]:
        n = min(concept["scene_index"], len(scenes) - 1)
        frame = images.frame_from_video(Path(render.output_path), sum(s["duration"] for s in scenes[:n]) + scenes[n]["duration"] / 2)
        asset = c.db.get(MediaAsset, scenes[n]["asset_id"])
        path = images.make_thumbnail(concept["headline"], frame, concept["style"])
        thumb = service.register_asset(c.db, f"Thumbnail: {concept['headline']}", path, "image", asset.rights_status, f"Made from scene {n + 1}. {asset.rights_basis}", asset.source_url, asset.attribution, True)
        made.append(thumb.id)
    c.put(thumbnail_ids=made, thumbnail_id=made[0])
    return str(made[0]), f"{len(made)} thumbnails made from rendered frames. The first is selected."


def seo_packaging(c: Ctx):
    out = c.agent("scriptwriter", task="seo", project_id=c.project().id, language=c.config.language)
    c.put(seo_id=out["id"])
    made, failed = platform_versions(c)
    extra = (f" Preparing versions for {', '.join(made)}; review them under Platforms." if made else "") + (f" Not prepared: {'; '.join(failed)}" if failed else "")
    return str(out["id"]), f"“{out['title']}”, {len(out['tags'])} tags, {len(out['description'])}-character description.{extra}"


def platform_versions(c: Ctx) -> tuple[list[str], list[str]]:
    """Write and queue the extra versions the owner chose. One that fails is reported and does not stop the main video."""
    from app.studio import versions
    from app.studio.specs import PLATFORMS
    made, failed = [], []
    for platform in c.config.platforms:
        name = PLATFORMS[platform]["name"]
        try:
            out = c.agent("scriptwriter", task="platform", platform=platform, project_id=c.project().id, language=c.config.language)
            c.db.expire_all()
            versions.queue(c.db, versions.get(c.db, out["id"]))
            made.append(name)
        except (PermanentError, ValueError, HTTPException) as exc:
            c.db.rollback()
            failed.append(f"{name} ({getattr(exc, 'detail', None) or exc})")
            job_log(f"The {name} version was not prepared: {failed[-1]}", "warning")
    return made, failed


def quality_control(c: Ctx):
    project, render = c.project(), _render(c)
    t = Timeline.model_validate(project.timeline_json)
    version = scripts.latest(c.db, project.id)
    checks = quality.inspect(Path(render.output_path), sum(s.duration for s in t.scenes))
    add = lambda name, ok, detail, blocking=True: checks.append({"check": name, "passed": bool(ok), "detail": detail, "blocking": blocking})
    add("script_unchanged", version and version.id == c.data.get("checked_version_id") == c.data.get("planned_version_id"), "The checked, planned and current scripts must be the same version.")
    add("claims_resolved", version and not scripts.unresolved_claims(c.db, version.id), "Every factual claim is supported or accepted with a reason.")
    add("media_rights", not engine.approval_problem(project, c.db), engine.approval_problem(project, c.db) or "Every asset has an approved rights record.")
    seo = c.db.query(SeoPackage).filter_by(project_id=project.id).order_by(SeoPackage.id.desc()).first()
    add("metadata", seo and 0 < len(seo.title) <= 100 and len(seo.description) <= 5000, "Title and description are within YouTube limits.")
    if seo:
        missing = [x for x in scripts.credits(c.db, project.timeline_json) if x not in seo.description]
        add("credits_included", not missing, "All required credits are in the description." if not missing else f"{len(missing)} credits are missing from the description.")
        c.put(seo_id=seo.id)
    thumb = c.db.get(MediaAsset, c.data.get("thumbnail_id") or 0)
    add("thumbnail", thumb and Path(thumb.path).is_file() and Path(thumb.path).stat().st_size < images.YOUTUBE_THUMBNAIL_LIMIT, "The thumbnail exists and is under 2 MB.")
    c.put(quality=checks)
    if failed := [x for x in checks if not x["passed"] and x["blocking"]]:
        raise Blocked("Quality checks failed: " + "; ".join(f"{x['check']} ({x['detail']})" for x in failed))
    warnings = sum(not x["passed"] for x in checks)
    raise Waiting(f"All {len(checks)} blocking checks passed" + (f" with {warnings} warnings" if warnings else "") + ". Watch the video, then approve.", str(render.id))


def human_approval(c: Ctx):
    raise Waiting("Final release decision. Review the video, thumbnail and metadata.", str(_render(c).id))


def youtube_publishing(c: Ctx):
    from app.publishing import routes as pub
    render = _render(c)
    if not c.db.query(YouTubeChannel).filter_by(connected=True).first():
        raise Blocked("Connect your YouTube channel under Publishing, then continue.")
    upload = c.db.get(UploadRequest, c.data.get("upload_id") or 0)
    if not upload or upload.upload_status in UNSENT:
        seo = c.db.get(SeoPackage, c.need("seo_id", "Create the SEO package first."))
        thumb = c.db.get(MediaAsset, c.need("thumbnail_id", "Create a thumbnail first."))
        key = f"workflow-{c.row.id}-render-{render.id}-seo-{seo.id}-thumb-{thumb.id}-{c.config.privacy_status}"
        # A request built from an older choice must not stay approvable next to the current one.
        for old in c.db.query(UploadRequest).filter(UploadRequest.idempotency_key.like(f"workflow-{c.row.id}-%"), UploadRequest.idempotency_key != key, UploadRequest.upload_status.in_(UNSENT)).all():
            c.db.delete(old)
        c.db.commit()
        upload = c.db.query(UploadRequest).filter_by(idempotency_key=key).first()
        if not upload:
            pub.create_upload(pub.UploadCreateRequest(idempotency_key=key, video_path=render.output_path, title=seo.title, description=seo.description, tags=seo.tags, privacy_status=c.config.privacy_status, thumbnail_path=thumb.path), c.db)
            upload = c.db.query(UploadRequest).filter_by(idempotency_key=key).one()
        c.put(upload_id=upload.id)
    c.db.refresh(upload)
    if upload.upload_status in ("awaiting_approval", "failed"):
        raise Waiting(f"Approve upload #{upload.id} ({upload.privacy_status}) to send it to YouTube." + (f" Last attempt: {upload.error}" if upload.error else ""), str(upload.id))
    if upload.upload_status == "approved":
        pub.start_upload(upload, c.db)
        pub.perform_upload(upload.id)
        c.db.refresh(upload)
    if upload.upload_status != "uploaded":
        raise Blocked(f"Upload #{upload.id} is {upload.upload_status}. {upload.error}")
    return str(upload.id), f"Uploaded as {upload.privacy_status}: https://youtu.be/{upload.youtube_video_id}" + (f" Note: {upload.error}" if upload.error else "")


def analytics(c: Ctx):
    from app.analytics.routes import sync_period
    upload = c.db.get(UploadRequest, c.need("upload_id", "Publish the video first."))
    find = lambda: c.db.query(VideoPerformance).filter_by(video_id=upload.youtube_video_id).first()
    if not find():
        end = date.today()
        sync_period((end - timedelta(days=27)).isoformat(), end.isoformat(), c.db)
    if not find():
        raise Blocked("YouTube has not reported results for this video yet. This usually takes two to three days, and private videos may never have any. Continue later, or import results under Analytics.")
    out = c.agent("analytics_analyst", video_id=upload.youtube_video_id)
    c.put(performance_report_id=out["report_id"])
    return str(out["report_id"]), f"Analysed measured results for {out['videos_measured']} videos."


def learning(c: Ctx):
    lessons = c.agent("learning_analyst", report_id=c.need("performance_report_id", "Collect analytics first."))
    out = c.agent("strategy_planner")
    return str(out["report_id"]), f"{len(lessons['lessons'])} provisional lessons and {len(out['experiments'])} proposed experiments."


RUNNERS = {fn.__name__: fn for fn in (channel_setup, audience_definition, topic_discovery, research, idea_generation, idea_selection, script_generation, fact_checking, footage_research, rights_verification, production_planning,
                                      voice_generation, video_rendering, thumbnail_generation, seo_packaging, quality_control, human_approval, youtube_publishing, analytics, learning)}
# In guided mode these stop for review after the work is done.
REVIEW = {"script_generation": "Read the script and edit it if needed, then approve it."}
assert list(RUNNERS) == [s[0] for s in STAGES]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def set_stage(db: Session, row: WorkflowProject, stage_id: str, status: str, event: str = "", actor: str = "pipeline", **values) -> None:
    stages = [dict(s) for s in row.stages_json]
    stage = next(s for s in stages if s["id"] == stage_id)
    stage.update(status=status, **values)
    row.stages_json = stages
    if event:
        db.add(WorkflowEvent(workflow_id=row.id, stage_id=stage_id, action=event, actor=actor, notes=redact(str(values.get("notes") or ""))[:4000]))
    db.commit()


def reset_from(db: Session, row: WorkflowProject, stage_id: str) -> None:
    """Clear a stage and everything after it, because later work was built on it."""
    index = [s["id"] for s in row.stages_json].index(stage_id)
    row.stages_json = [s if i < index else {**s, "status": "not_started", "artifact_ref": "", "notes": "", "approved_by": "", "approved_at": "", "started_at": "", "completed_at": ""} for i, s in enumerate(row.stages_json)]
    produced = [("idea_generation", ("ideas", "idea", "batch_id")), ("idea_selection", ("idea",)), ("script_generation", ("approved_version_id",)), ("fact_checking", ("checked_version_id",)), ("production_planning", ("planned_version_id",)), ("video_rendering", ("render_id",)),
                ("thumbnail_generation", ("thumbnail_ids", "thumbnail_id")), ("seo_packaging", ("seo_id",)), ("quality_control", ("quality",)), ("youtube_publishing", ("upload_id",)), ("analytics", ("performance_report_id",))]
    order = [s["id"] for s in row.stages_json]
    context = dict(row.context_json or {})
    for sid, keys in produced:
        if sid in order and order.index(sid) >= index:
            for k in keys:
                context.pop(k, None)
    redone = row.stages_json[index:]
    if any(s.get("kind") == "visuals" for s in redone) or "production_planning" in order[index:]:
        context.pop("visuals", None)
    if any(s.get("kind") == "compliance" for s in redone):
        context.pop("compliance", None)
    # A redo must ask the model again; without this the cache would return the rejected answer.
    context["redo_count"] = context.get("redo_count", 0) + 1
    row.context_json = context
    row.status = "active"
    db.commit()


def active_job(db: Session, workflow_id: int) -> DurableJob | None:
    return db.query(DurableJob).filter(DurableJob.job_type == "workflow_run", DurableJob.ref_id == workflow_id, DurableJob.status.in_(ACTIVE)).first()


def start(db: Session, row: WorkflowProject) -> DurableJob:
    if row.status == "completed":
        raise HTTPException(409, "This workflow is already complete.")
    if job := active_job(db, row.id):
        if row.run_state == "pausing":
            row.run_state = "running"
            db.commit()
        return job
    row.run_state = "queued"
    db.commit()
    return enqueue_job(db, "workflow_run", {"workflow_id": row.id}, ref_id=row.id, max_attempts=4, idempotency_key=f"workflow:{row.id}")


def run(payload: dict) -> dict:
    workflow_id = int(payload["workflow_id"])
    with SessionLocal() as db:
        row = db.get(WorkflowProject, workflow_id)
        if not row:
            raise PermanentError("Workflow not found.")
        row.status = "active"
        if row.run_state != "pausing":  # a pause asked for while the job was queued still counts
            row.run_state = "running"
        db.commit()
        while True:
            db.refresh(row)
            stage = next((s for s in row.stages_json if s["status"] not in DONE), None)
            if not stage:
                row.status, row.run_state = "completed", "idle"
                db.commit()
                return {"state": "completed"}
            if row.run_state == "pausing":
                row.run_state = "paused"
                db.commit()
                return {"state": "paused", "next_stage": stage["id"]}
            sid = stage["id"]
            set_stage(db, row, sid, "in_progress", "started", notes="", started_at=now(), completed_at="")
            job_log(f"Stage started: {stage['name']}")
            state, note, ref = "", "", ""
            try:
                if ctx := current_job():
                    ctx.progress(None, stage["name"])  # raises when the owner cancelled between two stages
                c = Ctx(db, row)
                step = stage.get("step") or {}
                if step:
                    from app.orchestrator import builder
                    if reason := builder.unmet(c, step):
                        set_stage(db, row, sid, "skipped", "skipped", notes=reason, completed_at=now())
                        continue
                work = RUNNERS[sid] if sid in RUNNERS else lambda ctx: builder.EXTRA[stage["kind"]](ctx, step)
                ref, note = with_retries(work, c, step.get("retries", 0))
                if c.guided and sid in REVIEW:
                    raise Waiting(f"{note} {REVIEW[sid]}", ref)
            except Waiting as exc:
                state, note, ref = "awaiting_approval", str(exc), exc.ref
            except (Blocked, gateway.NotConfigured, gateway.BudgetExceeded) as exc:
                state, note = "blocked", str(exc)
            except HTTPException as exc:
                state, note = "blocked", str(exc.detail)
            except JobCancelled:
                db.rollback()
                set_stage(db, row, sid, "not_started", "cancelled", notes="Cancelled by owner.")
                row.run_state = "cancelled"
                db.commit()
                raise
            except Exception as exc:
                db.rollback()
                job = db.get(DurableJob, current_job().job_id) if current_job() else None
                again = isinstance(exc, RetryableError) and job and job.attempts < job.max_attempts
                set_stage(db, row, sid, "failed", "failed", notes=redact(str(exc) or type(exc).__name__)[:2000], completed_at=now())
                db.refresh(row)
                paused = again and row.run_state == "pausing"
                row.run_state = "paused" if paused else "queued" if again else "failed"
                db.commit()
                if paused:
                    return {"state": "paused", "next_stage": sid}
                raise
            db.refresh(row)
            if state:
                notify("action", f"{stage['name']}: {'waiting for you' if state == 'awaiting_approval' else 'blocked'}", f"{row.title}. {note}", "Workflows", f"workflow-{row.id}")
                set_stage(db, row, sid, state, state, notes=note, artifact_ref=ref, completed_at="")
                row.run_state, row.status = state, "blocked" if state == "blocked" else "active"
                db.commit()
                job_log(f"{stage['name']}: {note}", "warning" if state == "blocked" else "info")
                return {"state": state, "stage": sid, "message": note}
            set_stage(db, row, sid, "completed", "completed", notes=note, artifact_ref=ref, completed_at=now())
            job_log(f"Stage completed: {stage['name']}. {note}")


def with_retries(work, c: Ctx, retries: int):
    """Try a step again after a temporary failure, as often as the owner chose, before the workflow stops."""
    for attempt in range(retries + 1):
        try:
            return work(c)
        except RetryableError as exc:
            if attempt == retries:
                raise
            pause = min(60, max(exc.retry_after or 0, 3 * 2 ** attempt))
            job_log(f"Attempt {attempt + 1} failed: {exc}. Trying again in {pause:.0f} seconds.", "warning")
            c.db.rollback()
            until = time.monotonic() + pause
            while time.monotonic() < until:
                check_cancelled()
                time.sleep(min(1, pause))


def on_stale(payload: dict, final: bool) -> None:
    with SessionLocal() as db:
        row = db.get(WorkflowProject, int(payload["workflow_id"]))
        if not row:
            return
        cancelled = payload.get("_cancelled")
        from app.publishing.routes import mark_interrupted
        mark_interrupted(db, (row.context_json or {}).get("upload_id"))
        for s in row.stages_json:
            if s["status"] == "in_progress":
                set_stage(db, row, s["id"], "not_started" if not final or cancelled else "failed", "interrupted", notes="Interrupted by an application restart.")
        row.run_state = "cancelled" if cancelled else "failed" if final else "queued"
        db.commit()


register_handler("workflow_run", run, lane="workflow", on_stale=on_stale)
register_handler("agent_run", lambda payload: {"run_id": payload["run_id"], "done": bool(agents.execute(int(payload["run_id"])) or True)}, lane="ai", on_stale=agents.on_run_stale)
