"""Platform versions: choose scenes, render, review, then upload to YouTube or export for posting by hand."""
from __future__ import annotations
import hashlib
import json
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from sqlalchemy.orm import Session
from app.content import scripts
from app.core.audit import audit
from app.core.job_queue import PermanentError
from app.models.content import SeoPackage
from app.models.production import ProductionProject, RenderJob
from app.models.publishing import RevenueRecord, UploadRequest
from app.models.studio import PlatformVersion
from app.production import engine, images, service
from app.production.schemas import Timeline
from app.studio.specs import spec

PHRASE = "APPROVE THIS VERSION"
VISUAL = {"scene_ids", "format", "fit", "burn_subtitles"}


def get(db: Session, version_id: int) -> PlatformVersion:
    row = db.get(PlatformVersion, version_id)
    if not row:
        raise PermanentError("That version no longer exists.")
    return row


def _project(db: Session, row: PlatformVersion) -> ProductionProject:
    project = db.get(ProductionProject, row.project_id)
    if not project:
        raise PermanentError("The project of this version was deleted.")
    return project


def credit_text(db: Session, scenes: list[dict]) -> str:
    lines = scripts.credits(db, {"scenes": scenes})
    return "Credits: " + "; ".join(lines) if lines else ""


def clean_hashtags(tags: list[str], limit: int) -> list[str]:
    return [t for t in dict.fromkeys(re.sub(r"\W", "", x) for x in tags) if t][:limit]


def _chosen(project: ProductionProject, row: PlatformVersion) -> list[dict]:
    return [s for s in (project.timeline_json or {}).get("scenes", []) if s["id"] in row.scene_ids]


def full_caption(db: Session, row: PlatformVersion, scenes: list[dict]) -> str:
    """The post text. Credits the licences require are added here, so an edit cannot drop them."""
    return "\n\n".join(x for x in (row.caption.strip(), " ".join(f"#{t}" for t in row.hashtags), credit_text(db, scenes)) if x)


def prepare(db: Session, project: ProductionProject, platform: str, title: str = "", caption: str = "", hashtags: list[str] | None = None, scenes: list[int] | None = None) -> PlatformVersion:
    """Create the version of a project for a platform, or rewrite the one that has not been posted yet."""
    s, planned = spec(platform), (project.timeline_json or {}).get("scenes", [])
    if not planned:
        raise PermanentError("Build the timeline of this project first.")
    if any(not x.get("id") for x in planned) or len({x["id"] for x in planned}) != len(planned):
        planned = [{**x, "id": f"scene-{n + 1}"} for n, x in enumerate(planned)]
        project.timeline_json = {**project.timeline_json, "scenes": planned}
    if scenes is None:  # as many opening scenes as fit
        scenes, used = [], 0.0
        for n, x in enumerate(planned):
            if used + x["duration"] > s["max_seconds"]:
                break
            scenes, used = [*scenes, n], used + x["duration"]
    seo = db.query(SeoPackage).filter_by(project_id=project.id).order_by(SeoPackage.id.desc()).first()
    row = next((r for r in db.query(PlatformVersion).filter_by(project_id=project.id, platform=platform).order_by(PlatformVersion.id.desc()) if not locked(db, r)), None)
    if not row:
        row = PlatformVersion(project_id=project.id, platform=platform, format=s["format"], fit="blur", burn_subtitles=platform != "youtube")
        db.add(row)
    row.title = (title or (seo.title if seo else project.title))[:100]
    row.caption = caption or (seo.description.split("\n\n")[0] if seo else "")
    row.hashtags = clean_hashtags(hashtags or [], s["hashtags"])
    row.scene_ids = [planned[n]["id"] for n in scenes]
    row.approved_at, row.approved_by = None, ""
    db.commit()
    db.refresh(row)
    return row


def locked(db: Session, row: PlatformVersion) -> str:
    """Why a version can no longer change, or an empty string."""
    if row.posted_at:
        return "This version has been posted. Create a new one for changes."
    upload = db.get(UploadRequest, row.upload_id or 0)
    if upload and upload.upload_status in ("uploading", "uploaded", "unknown"):
        return f"Upload #{upload.id} of this version is {upload.upload_status}."
    return ""


def drop_upload(db: Session, row: PlatformVersion) -> None:
    """An upload request made from earlier choices must not stay approvable."""
    if upload := db.get(UploadRequest, row.upload_id or 0):
        db.delete(upload)
    row.upload_id = None


def update(db: Session, row: PlatformVersion, values: dict) -> PlatformVersion:
    if reason := locked(db, row):
        raise PermanentError(reason)
    if "scene_ids" in values:
        order = [s["id"] for s in (_project(db, row).timeline_json or {}).get("scenes", [])]
        if not values["scene_ids"] or set(values["scene_ids"]) - set(order):
            raise ValueError("Choose at least one scene of this project.")
        values["scene_ids"] = [x for x in order if x in values["scene_ids"]]
    if "hashtags" in values:
        values["hashtags"] = clean_hashtags(values["hashtags"], 30)
    if any(getattr(row, k) != v for k, v in values.items()):
        for k, v in values.items():
            setattr(row, k, v)
        row.approved_at, row.approved_by = None, ""  # approval covered the earlier choices only
        drop_upload(db, row)
        db.commit()
    return row


def options(project: ProductionProject, row: PlatformVersion) -> dict:
    """Everything the renderer needs, including which parts of the narration belong to the chosen scenes."""
    t = Timeline.model_validate(project.timeline_json or {})
    cuts, kept, at = [], [], 0.0
    for scene in t.scenes:
        if scene.id in row.scene_ids:
            kept.append(scene)
            if cuts and abs(cuts[-1][0] + cuts[-1][1] - at) < 0.001:
                cuts[-1][1] = round(cuts[-1][1] + scene.duration, 3)
            else:
                cuts.append([round(at, 3), scene.duration])
        at += scene.duration
    whole = len(kept) == len(t.scenes)
    t = t.model_copy(update={"scenes": kept, "fit": row.fit, "subtitles_enabled": t.subtitles_enabled or row.burn_subtitles, "burn_subtitles": row.burn_subtitles})
    return {"format": row.format, "tag": row.platform, "timeline": t.model_dump(), "narration_cuts": [] if whole or not t.narration_path else cuts}


def _key(opts: dict) -> str:
    return hashlib.sha256(json.dumps(opts, sort_keys=True).encode()).hexdigest()


def queue(db: Session, row: PlatformVersion):
    if reason := locked(db, row):
        raise PermanentError(reason)
    project, s = _project(db, row), spec(row.platform)
    opts = options(project, row)
    seconds = sum(x["duration"] for x in opts["timeline"]["scenes"])
    if not seconds:
        raise PermanentError("The chosen scenes are no longer in the project. Choose scenes again.")
    if seconds > s["max_seconds"]:
        raise PermanentError(f"The chosen scenes last {seconds:.0f} seconds. {s['name']} allows {s['max_seconds']}. Choose fewer scenes.")
    render, job = service.queue_render(db, project, opts, row.id)
    row.render_id, row.render_key = render.id, _key(render.options_json)
    row.approved_at, row.approved_by = None, ""
    drop_upload(db, row)
    db.commit()
    db.refresh(render)
    return render, job


def problems(db: Session, row: PlatformVersion, scenes: list[dict]) -> list[str]:
    s, out = spec(row.platform), []
    seconds = sum(x["duration"] for x in scenes)
    if not scenes:
        out.append("The chosen scenes are no longer in the project.")
    if seconds > s["max_seconds"]:
        out.append(f"{seconds:.0f} seconds is over the {s['max_seconds']}-second limit.")
    if len(full_caption(db, row, scenes)) > s["caption_chars"]:
        out.append(f"The post text with hashtags and credits is over {s['caption_chars']} characters.")
    if len(row.hashtags) > s["hashtags"]:
        out.append(f"Use at most {s['hashtags']} hashtags.")
    if not row.title.strip():
        out.append("A title is missing.")
    return out


def _finished(db: Session, row: PlatformVersion) -> RenderJob:
    render = db.get(RenderJob, row.render_id or 0)
    if not render or render.status != "completed" or not Path(render.output_path).is_file():
        raise PermanentError("Render this version first.")
    if problem := engine.release_problem(render.output_path, db):
        raise PermanentError(f"{problem} Fix the rights record or render again.")
    return render


def view(db: Session, row: PlatformVersion) -> dict:
    project = db.get(ProductionProject, row.project_id)
    render, upload = db.get(RenderJob, row.render_id or 0), db.get(UploadRequest, row.upload_id or 0)
    scenes = _chosen(project, row) if project else []
    outdated = bool(project and render and row.render_key != _key(options(project, row)))
    uploaded = bool(upload and upload.upload_status == "uploaded")
    if row.posted_at or uploaded:
        state = "posted"
    elif not render:
        state = "draft"
    elif render.status != "completed":
        state = render.status
    else:
        state = "outdated" if outdated else "approved" if row.approved_at else "needs_review"
    return {**{k: getattr(row, k) for k in ("id", "project_id", "platform", "title", "caption", "hashtags", "scene_ids", "format", "fit", "burn_subtitles", "cover_at", "render_id", "approved_by", "upload_id", "views")},
            "project_title": project.title if project else "Deleted project", "platform_name": spec(row.platform)["name"], "posting": spec(row.platform)["posting"], "state": state, "seconds": round(sum(s["duration"] for s in scenes), 1),
            "full_caption": full_caption(db, row, scenes), "problems": problems(db, row, scenes) if state != "posted" else [], "locked": locked(db, row), "phrase": PHRASE,
            "progress": render.progress if render else None, "render_error": render.error if render else "", "download_url": f"/api/production/renders/{render.id}/download" if render and render.status == "completed" else "",
            "upload_status": upload.upload_status if upload else "", "post_url": row.post_url or (f"https://youtu.be/{upload.youtube_video_id}" if uploaded else ""),
            "posted_at": service.iso(row.posted_at) or (service.iso(upload.updated_at) if uploaded else None), "views_at": service.iso(row.views_at), "created_at": service.iso(row.created_at)}


def approve(db: Session, row: PlatformVersion, phrase: str, by: str) -> PlatformVersion:
    state = view(db, row)
    if phrase != PHRASE:
        raise ValueError(f"Type exactly: {PHRASE}")
    if not by.strip():
        raise ValueError("Enter your name for the approval record.")
    if state["state"] != "needs_review":
        raise PermanentError("Render the current version again before approving it." if state["state"] == "outdated" else f"This version is {state['state'].replace('_', ' ')}, so there is nothing to approve.")
    if state["problems"]:
        raise PermanentError(" ".join(state["problems"]))
    _finished(db, row)
    row.approved_at, row.approved_by = datetime.now(timezone.utc), by.strip()[:160]
    db.commit()
    audit("version.approved", f"version:{row.id}", f"{row.platform}, render {row.render_id}", by)
    return row


def _approved(db: Session, row: PlatformVersion) -> RenderJob:
    if not row.approved_at:
        raise PermanentError("Review and approve this version first.")
    return _finished(db, row)


CHECKLIST = """Before you post
[ ] Watch the whole video once on a phone.
[ ] Paste the text from caption.txt. It includes credits that the footage licences require.
[ ] Use the platform's label for AI-generated or altered content where its rules ask for it. The narration is a synthetic voice unless you recorded your own.
[ ] Check that the video adds something original. Platforms refuse to pay for mass-produced or repetitive videos.
[ ] After posting, enter the link in the app under Platforms.
"""


def export_kit(db: Session, row: PlatformVersion) -> Path:
    """A zip with everything needed to post by hand. The caller deletes it after sending."""
    render, s = _approved(db, row), spec(row.platform)
    video, scenes = Path(render.output_path), _chosen(_project(db, row), row)
    target = engine.CACHE / f"kit_{uuid.uuid4().hex}.zip"
    cover = engine.CACHE / f"cover_{uuid.uuid4().hex}.jpg"
    try:
        images.frame_from_video(video, min(row.cover_at, max(0, (render.validation_json or {}).get("duration_seconds", 1) - 0.5))).save(cover, quality=92)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as z:
            z.write(video, "video.mp4")
            z.write(cover, "cover.jpg")
            z.write(video.with_suffix(".rights.json"), "rights.json")
            z.writestr("title.txt", row.title)
            z.writestr("caption.txt", full_caption(db, row, scenes))
            z.writestr("checklist.txt", f"{s['name']}: {row.title}\nLimits checked {s['checked']}: {s['max_seconds']} seconds, {s['caption_chars']} characters.\n{s['note']}\n\n{CHECKLIST}")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        cover.unlink(missing_ok=True)
    return target


def to_youtube(db: Session, row: PlatformVersion, privacy: str) -> UploadRequest:
    """Prepare the normal upload request. It still needs its own approval before anything is sent."""
    from app.publishing import routes as pub
    if spec(row.platform)["posting"] != "app":
        raise PermanentError("This app can only upload to YouTube. Download the kit and post it yourself.")
    if reason := locked(db, row):
        raise PermanentError(reason)
    render = _approved(db, row)
    drop_upload(db, row)
    db.commit()
    seo = db.query(SeoPackage).filter_by(project_id=row.project_id).order_by(SeoPackage.id.desc()).first()
    made = pub.create_upload(pub.UploadCreateRequest(idempotency_key=f"version-{row.id}-{uuid.uuid4().hex[:12]}", video_path=render.output_path, title=row.title, description=full_caption(db, row, _chosen(_project(db, row), row)), tags=seo.tags if seo else [], privacy_status=privacy), db)
    row.upload_id = made["id"]
    db.commit()
    return db.get(UploadRequest, row.upload_id)


def mark_posted(db: Session, row: PlatformVersion, url: str) -> PlatformVersion:
    s = spec(row.platform)
    if s["posting"] == "app":
        raise PermanentError("YouTube versions are recorded when their upload finishes. Settle them under Publishing.")
    if row.posted_at:
        raise PermanentError("This version is already recorded as posted.")
    _approved(db, row)
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not any(host == h or host.endswith(f".{h}") for h in s["hosts"]) or len(parts.path) < 2:
        raise ValueError(f"Enter the https link of the post on {s['hosts'][0]}.")
    row.post_url, row.posted_at = url.strip(), datetime.now(timezone.utc)
    db.commit()
    return row


def results(db: Session) -> list[dict]:
    """Totals of what was posted, entered or reported. Nothing here is estimated."""
    rows = [view(db, r) for r in db.query(PlatformVersion)]
    money: dict[str, dict[str, float]] = {}
    for r in db.query(RevenueRecord):
        where = r.platform or ("youtube" if r.source == "youtube_ads" else "")
        money.setdefault(where, {})[r.currency] = round(money.get(where, {}).get(r.currency, 0) + r.amount, 2)
    out = []
    for platform in [*dict.fromkeys([*(r["platform"] for r in rows), *(p for p in money if p)])]:
        mine = [r for r in rows if r["platform"] == platform]
        counted = [r["views"] for r in mine if r["views"] is not None]
        out.append({"platform": platform, "name": spec(platform)["name"], "posted": sum(r["state"] == "posted" for r in mine), "in_progress": sum(r["state"] != "posted" for r in mine), "views": sum(counted) if counted else None, "revenue": money.get(platform, {})})
    if "" in money:
        out.append({"platform": "", "name": "Not linked to a platform", "posted": 0, "in_progress": 0, "views": None, "revenue": money[""]})
    return out
