"""API of the voice, image, thumbnail and animation studios, and of the services they use."""
from __future__ import annotations
import io
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from app.ai.routes import ProviderIn
from app.core.job_queue import ACTIVE, PermanentError, RetryableError, dispatch, enqueue_job, request_cancel
from app.core.secrets import SecretError, decrypt, encrypt, mask, remember
from app.database.session import get_db
from app.models.control import Animation, ServiceProvider, ThumbnailDesign, VoiceTrack
from app.models.jobs import DurableJob
from app.models.production import MediaAsset, ProductionProject
from app.production import animation, engine, pictures, service, services, tts, voice
from app.system import trash

router = APIRouter(prefix="/api/create", tags=["creative studios"])


def _get(db: Session, model, row_id: int, name: str):
    row = db.get(model, row_id)
    if not row:
        raise HTTPException(404, f"{name} not found.")
    return row


def _project(db: Session, project_id: int | None) -> None:
    if project_id is not None:
        _get(db, ProductionProject, project_id, "Project")


def _queue(db: Session, background: BackgroundTasks, kind: str, payload: dict, ref: int | None = None, key: str | None = None, attempts: int = 1) -> dict:
    job = enqueue_job(db, kind, payload, ref_id=ref, max_attempts=attempts, idempotency_key=key)
    dispatch(background, job)
    return {"job_id": job.id, "status": job.status}


# ---------- services ----------
class ServiceIn(BaseModel):
    kind: Literal["image", "voice"]
    driver: Literal["openai_images", "automatic1111", "comfyui", "openai_speech", "elevenlabs"]
    name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(default="", max_length=400)
    api_key: str | None = Field(default=None, max_length=1000)  # leave out to keep, "" to delete
    model: str = Field(default="", max_length=300)
    unit_price: float | None = Field(default=None, ge=0, le=1000)
    options: dict = Field(default_factory=dict)
    enabled: bool = True

    @model_validator(mode="after")
    def _check(self):
        spec = services.DRIVERS[self.driver]
        if spec["kind"] != self.kind:
            raise ValueError(f"{spec['name']} is a {spec['kind']} service.")
        self.base_url = ProviderIn._url(self.base_url) or spec["url"]
        if self.driver in ("openai_images", "openai_speech") and not self.model.strip():
            raise ValueError("Enter the model name.")
        if len(str(self.options)) > 60_000:
            raise ValueError("The options are too long.")
        return self


def service_dict(p: ServiceProvider) -> dict:
    try:
        hint, problem = mask(decrypt(p.api_key_ciphertext)), ""
    except SecretError as exc:
        hint, problem = "", str(exc)
    return {"id": p.id, "kind": p.kind, "driver": p.driver, "name": p.name, "base_url": p.base_url, "api_key_set": bool(p.api_key_ciphertext), "api_key_hint": hint, "key_problem": problem, "model": p.model, "unit_price": p.unit_price, "unit": services.DRIVERS[p.driver]["unit"],
            "local": services.is_local(p), "options": p.options_json or {}, "enabled": p.enabled, "last_test_ok": p.last_test_ok, "last_test_message": p.last_test_message, "blocked_because": services.spend_problem(services.price_of(p, 1), p.name)}


def _fill(p: ServiceProvider, body: ServiceIn) -> None:
    if p.base_url and urlsplit(p.base_url).netloc != urlsplit(body.base_url).netloc and body.api_key is None and p.api_key_ciphertext:
        raise HTTPException(422, "Enter the API key again when changing the address, so a saved key is never sent to a new server.")
    for k, v in body.model_dump(exclude={"api_key", "options"}).items():
        setattr(p, k, v)
    p.options_json, p.last_test_ok, p.last_test_message = body.options, None, ""
    if body.api_key is not None:
        remember(body.api_key.strip())
        p.api_key_ciphertext = encrypt(body.api_key.strip())


@router.get("/services")
def list_services(db: Session = Depends(get_db)):
    return {"drivers": services.DRIVERS, "services": [service_dict(p) for p in db.query(ServiceProvider).order_by(ServiceProvider.id)]}


@router.post("/services", status_code=201)
def add_service(body: ServiceIn, db: Session = Depends(get_db)):
    p = ServiceProvider(kind=body.kind, driver=body.driver, name=body.name, base_url="")
    _fill(p, body)
    db.add(p)
    db.commit()
    return service_dict(p)


@router.put("/services/{service_id}")
def edit_service(service_id: int, body: ServiceIn, db: Session = Depends(get_db)):
    p = _get(db, ServiceProvider, service_id, "Service")
    _fill(p, body)
    db.commit()
    return service_dict(p)


@router.delete("/services/{service_id}")
def delete_service(service_id: int, db: Session = Depends(get_db)):
    p = _get(db, ServiceProvider, service_id, "Service")
    item = trash.put(db, "service", p.name, [p])  # the key stays encrypted, as it was
    return {"deleted": True, "id": service_id, "trash_id": item.id}


@router.post("/services/{service_id}/test")
def test_service(service_id: int, db: Session = Depends(get_db)):
    p = _get(db, ServiceProvider, service_id, "Service")
    try:
        p.last_test_ok, p.last_test_message = True, services.test(p)[:1000]
    except (PermanentError, RetryableError, SecretError, ValueError, KeyError, TypeError) as exc:
        p.last_test_ok, p.last_test_message = False, (str(exc) if isinstance(exc, RuntimeError) else "The server answered in an unexpected form.")[:1000]
    db.commit()
    return service_dict(p)


# ---------- voice ----------
class VoiceHow(BaseModel):
    rate: int | None = Field(default=None, ge=-50, le=100)
    pitch: int | None = Field(default=None, ge=-50, le=50)
    style: str = Field(default="", max_length=300)


class PreviewIn(VoiceHow):
    text: str = Field(min_length=1, max_length=400)
    provider: str = Field(default="edge_tts", max_length=40)
    voice: str = Field(default="", max_length=200)


class TrackIn(VoiceHow):
    title: str = Field(default="", max_length=240)
    project_id: int | None = None
    text: str = Field(default="", max_length=400_000)
    provider: str = Field(default="edge_tts", max_length=40)
    voice: str = Field(default="", max_length=200)


class TrackEdit(VoiceHow):
    title: str = Field(min_length=1, max_length=240)
    provider: str = Field(max_length=40)
    voice: str = Field(default="", max_length=200)


class LineIn(VoiceHow):
    id: str = Field(default="", max_length=40)
    text: str = Field(min_length=1, max_length=4000)
    gap: float = Field(default=0.25, ge=0, le=10)
    voice: str = Field(default="", max_length=200)


class RecordIn(BaseModel):
    line_id: str = Field(default="", max_length=40)
    again: bool = False  # record this line once more although nothing changed
    merge: bool = True


@router.get("/voice/voices")
def list_voices(provider: str):
    return tts.voices(provider)


@router.post("/voice/preview")
def preview_voice(body: PreviewIn):
    path = tts.synthesize(body.text, body.provider, body.voice, body.rate, body.pitch, body.style)
    return FileResponse(path, media_type="audio/mpeg", background=BackgroundTask(path.unlink, missing_ok=True))


@router.get("/voice/tracks")
def list_tracks(project_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(VoiceTrack)
    return [voice.view(t, False) for t in (q.filter_by(project_id=project_id) if project_id else q).order_by(VoiceTrack.id.desc())]


@router.post("/voice/tracks", status_code=201)
def create_track(body: TrackIn, db: Session = Depends(get_db)):
    title, texts = body.title, [(None, part) for part in body.text.split("\n") if part.strip()]
    if body.project_id:
        p = _get(db, ProductionProject, body.project_id, "Project")
        title = title or p.title
        if not body.text.strip():
            scenes = (p.timeline_json or {}).get("scenes", [])
            texts = [(n, s.get("narration", "")) for n, s in enumerate(scenes)] or [(None, part) for part in p.script.split("\n") if part.strip()]
    t = VoiceTrack(project_id=body.project_id, title=title or "Narration", provider=body.provider, voice=body.voice, settings_json={"rate": body.rate, "pitch": body.pitch, "style": body.style}, lines_json=voice.lines_from(texts))
    db.add(t)
    db.commit()
    return voice.view(t)


@router.get("/voice/tracks/{track_id}")
def get_track(track_id: int, db: Session = Depends(get_db)):
    return voice.view(_get(db, VoiceTrack, track_id, "Voice track"))


def _idle_track(db: Session, track_id: int) -> VoiceTrack:
    t = _get(db, VoiceTrack, track_id, "Voice track")
    if db.query(DurableJob).filter(DurableJob.job_type == "voice_track", DurableJob.ref_id == track_id, DurableJob.status.in_(ACTIVE)).count():
        raise HTTPException(409, "This track is being recorded. Wait, or cancel the job first.")
    return t


@router.patch("/voice/tracks/{track_id}")
def edit_track(track_id: int, body: TrackEdit, db: Session = Depends(get_db)):
    t = _idle_track(db, track_id)
    t.title, t.provider, t.voice, t.settings_json = body.title, body.provider, body.voice, {"rate": body.rate, "pitch": body.pitch, "style": body.style}
    db.commit()
    return voice.view(t)


@router.put("/voice/tracks/{track_id}/lines")
def edit_lines(track_id: int, body: list[LineIn], db: Session = Depends(get_db)):
    """The complete list in its new order. Recordings of unchanged lines are kept."""
    if not 0 < len(body) <= 2000:
        raise HTTPException(422, "A track needs between 1 and 2,000 lines.")
    t = _idle_track(db, track_id)
    old = {x["id"]: x for x in t.lines_json}
    new = []
    for item in body:
        base = old.get(item.id) or voice.line(item.text, new[-1]["scene"] if new else None, item.gap)
        new.append({**base, **item.model_dump(exclude={"id"}), "id": base["id"]})
    if len({x["id"] for x in new}) != len(new):
        raise HTTPException(422, "A line appears twice.")
    t.lines_json = new
    db.commit()
    return voice.view(t)


@router.post("/voice/tracks/{track_id}/record", status_code=202)
def record_track(track_id: int, body: RecordIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    t = _idle_track(db, track_id)
    if body.line_id:
        lines = [dict(x) for x in t.lines_json]
        mine = next((x for x in lines if x["id"] == body.line_id), None)
        if not mine:
            raise HTTPException(404, "Line not found.")
        if body.again:
            mine["take"] = mine.get("take", 0) + 1
            t.lines_json = lines
            db.commit()
    return _queue(db, background, "voice_track", {"track_id": t.id, "line_id": body.line_id, "merge": body.merge}, t.id, f"voice_track:{t.id}", 3)


@router.get("/voice/tracks/{track_id}/lines/{line_id}/audio")
def line_audio(track_id: int, line_id: str, db: Session = Depends(get_db)):
    t = _get(db, VoiceTrack, track_id, "Voice track")
    mine = next((x for x in t.lines_json if x["id"] == line_id), None)
    if not mine or not mine["path"] or not Path(mine["path"]).is_file():
        raise HTTPException(404, "This line is not recorded.")
    return FileResponse(engine.storage_path(mine["path"]), media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.post("/voice/tracks/{track_id}/apply")
def apply_track(track_id: int, db: Session = Depends(get_db)):
    t = _idle_track(db, track_id)
    if t.project_id and (title := service.busy_workflow(db, t.project_id)):
        raise HTTPException(409, f"The workflow “{title}” is working on this project. Pause it first.")
    return voice.apply(db, t)


@router.post("/voice/tracks/{track_id}/duplicate", status_code=201)
def duplicate_track(track_id: int, db: Session = Depends(get_db)):
    old = _get(db, VoiceTrack, track_id, "Voice track")
    t = VoiceTrack(project_id=old.project_id, title=f"{old.title[:230]} (copy)", provider=old.provider, voice=old.voice, settings_json=old.settings_json, lines_json=[{**x, "path": "", "key": "", "seconds": 0} for x in old.lines_json])
    db.add(t)
    db.commit()
    return voice.view(t)


@router.delete("/voice/tracks/{track_id}")
def delete_track(track_id: int, db: Session = Depends(get_db)):
    t = _idle_track(db, track_id)
    item = trash.put(db, "voice track", t.title, [t], [Path(x["path"]) for x in t.lines_json if x.get("path")])
    return {"deleted": True, "id": track_id, "trash_id": item.id}


class CleanIn(BaseModel):
    denoise: bool = True
    shorten_silence: bool = False
    normalize: bool = True


def _audio(db: Session, asset_id: int) -> MediaAsset:
    a = _get(db, MediaAsset, asset_id, "Audio file")
    if a.media_type != "audio":
        raise HTTPException(422, "Choose an audio file.")
    return a


@router.get("/audio/{asset_id}/inspect")
def inspect_audio(asset_id: int, db: Session = Depends(get_db)):
    return voice.inspect(engine.storage_path(_audio(db, asset_id).path))


@router.post("/audio/{asset_id}/clean", status_code=201)
def clean_audio(asset_id: int, body: CleanIn, db: Session = Depends(get_db)):
    return service.asset_dict(voice.clean(db, _audio(db, asset_id), body.denoise, body.shorten_silence, body.normalize))


# ---------- pictures ----------
@router.get("/images/options")
def image_options():
    return {"sizes": pictures.SIZES, "ai_cutout": pictures.cutout_available()}


@router.post("/images/generate", status_code=202)
def generate_images(body: pictures.ImageRequest, background: BackgroundTasks, db: Session = Depends(get_db)):
    p = services.get(db, body.provider_id, "image")
    _project(db, body.project_id)
    cost = services.price_of(p, body.count)
    if problem := services.spend_problem(cost, p.name):
        raise HTTPException(409, problem)
    return {**_queue(db, background, "image_generate", {"request": body.model_dump()}, attempts=2), "estimated_cost_usd": cost}


@router.post("/images/{asset_id}/edit", status_code=201)
def edit_image(asset_id: int, body: pictures.ImageEdit, db: Session = Depends(get_db)):
    return service.asset_dict(pictures.edit(db, asset_id, body))


@router.get("/images/{asset_id}/history")
def image_history(asset_id: int, db: Session = Depends(get_db)):
    """The versions this file came from and those made from it."""
    first = _get(db, MediaAsset, asset_id, "Picture")
    seen = {first.id}
    while first.parent_id and first.parent_id not in seen and (up := db.get(MediaAsset, first.parent_id)):
        first = up
        seen.add(up.id)
    family, level = [first], [first.id]
    while level:
        found = [a for a in db.query(MediaAsset).filter(MediaAsset.parent_id.in_(level)) if a.id not in {x.id for x in family}]
        family, level = family + found, [a.id for a in found]
    return [service.asset_dict(a) for a in family]


# ---------- thumbnails ----------
class DesignIn(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    project_id: int | None = None
    template: bool = False
    design: pictures.Design


class StarterIn(BaseModel):
    headline: str = Field(min_length=1, max_length=60)
    background_asset_id: int | None = None
    style: Literal["clean", "banner", "boxed"] = "clean"


def design_dict(db: Session, d: ThumbnailDesign) -> dict:
    return {"id": d.id, "title": d.title, "project_id": d.project_id, "template": d.template, "design": d.spec_json, "asset_id": d.asset_id, "analysis": d.analysis_json, "updated_at": d.updated_at.isoformat()}


@router.post("/thumbnails/starter")
def starter(body: StarterIn):
    return pictures.starter(body.headline, body.background_asset_id, body.style)


@router.post("/thumbnails/preview")
def preview_design(design: pictures.Design, db: Session = Depends(get_db)):
    im, _ = pictures.draw(db, design)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return Response(buf.getvalue(), media_type="image/jpeg")


@router.post("/thumbnails/analyse")
def analyse_design(design: pictures.Design, db: Session = Depends(get_db)):
    return pictures.analyse(db, design)


@router.get("/thumbnails")
def list_designs(project_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(ThumbnailDesign)
    return [design_dict(db, d) for d in (q.filter((ThumbnailDesign.project_id == project_id) | ThumbnailDesign.template) if project_id else q).order_by(ThumbnailDesign.id.desc())]


@router.post("/thumbnails", status_code=201)
def create_design(body: DesignIn, db: Session = Depends(get_db)):
    _project(db, body.project_id)
    d = ThumbnailDesign(title=body.title, project_id=body.project_id, template=body.template, spec_json=body.design.model_dump(), analysis_json=pictures.analyse(db, body.design))
    db.add(d)
    db.commit()
    return design_dict(db, d)


@router.put("/thumbnails/{design_id}")
def update_design(design_id: int, body: DesignIn, db: Session = Depends(get_db)):
    d = _get(db, ThumbnailDesign, design_id, "Design")
    _project(db, body.project_id)
    d.title, d.project_id, d.template, d.spec_json, d.analysis_json = body.title, body.project_id, body.template, body.design.model_dump(), pictures.analyse(db, body.design)
    db.commit()
    return design_dict(db, d)


@router.post("/thumbnails/{design_id}/duplicate", status_code=201)
def duplicate_design(design_id: int, db: Session = Depends(get_db)):
    old = _get(db, ThumbnailDesign, design_id, "Design")
    d = ThumbnailDesign(title=f"{old.title[:230]} (copy)", project_id=old.project_id, spec_json=old.spec_json, analysis_json=old.analysis_json)
    db.add(d)
    db.commit()
    return design_dict(db, d)


@router.post("/thumbnails/{design_id}/render", status_code=201)
def render_design(design_id: int, db: Session = Depends(get_db)):
    d = _get(db, ThumbnailDesign, design_id, "Design")
    asset = pictures.render_design(db, d)
    return {**design_dict(db, d), "asset": service.asset_dict(asset)}


@router.delete("/thumbnails/{design_id}")
def delete_design(design_id: int, db: Session = Depends(get_db)):
    d = _get(db, ThumbnailDesign, design_id, "Design")
    return {"deleted": True, "id": design_id, "trash_id": trash.put(db, "thumbnail design", d.title, [d]).id, "note": "Thumbnails already made from it stay in the library."}


# ---------- animations ----------
class AnimationIn(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    project_id: int | None = None
    engine: Literal["2d", "3d"] = "2d"
    spec: dict


def _spec(kind: str, spec: dict) -> dict:
    try:
        return animation.MODELS[kind].model_validate(spec).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:6]))


def animation_dict(a: Animation) -> dict:
    return {"id": a.id, "title": a.title, "project_id": a.project_id, "engine": a.engine, "spec": a.spec_json, "asset_id": a.asset_id, "status": a.status, "progress": a.progress, "error": a.error, "updated_at": a.updated_at.isoformat()}


@router.get("/animations/options")
def animation_options(format: Literal["landscape", "vertical", "square"] = "landscape"):
    program = animation.blender_path()
    return {"templates": animation.templates(format), "blender": bool(program), "blender_note": "Blender was found." if program else "3D scenes need Blender, which is free: install it from blender.org, then reopen this page. 2D animation works without it."}


@router.get("/animations")
def list_animations(db: Session = Depends(get_db)):
    return [animation_dict(a) for a in db.query(Animation).order_by(Animation.id.desc())]


@router.post("/animations", status_code=201)
def create_animation(body: AnimationIn, db: Session = Depends(get_db)):
    _project(db, body.project_id)
    a = Animation(title=body.title, project_id=body.project_id, engine=body.engine, spec_json=_spec(body.engine, body.spec))
    db.add(a)
    db.commit()
    return animation_dict(a)


def _idle_animation(db: Session, animation_id: int) -> Animation:
    a = _get(db, Animation, animation_id, "Animation")
    if a.status in ("queued", "rendering"):
        raise HTTPException(409, "This animation is being rendered. Wait, or cancel it first.")
    return a


@router.put("/animations/{animation_id}")
def update_animation(animation_id: int, body: AnimationIn, db: Session = Depends(get_db)):
    a = _idle_animation(db, animation_id)
    _project(db, body.project_id)
    a.title, a.project_id, a.engine, a.spec_json, a.status, a.error = body.title, body.project_id, body.engine, _spec(body.engine, body.spec), "draft", ""
    db.commit()
    return animation_dict(a)


@router.post("/animations/preview")
def preview_animation(body: AnimationIn, t: float = 0, db: Session = Depends(get_db)):
    if body.engine != "2d":
        raise HTTPException(422, "3D scenes have no instant preview. Render them at 480p with few samples instead.")
    im = animation.still(db, Animation(engine="2d", spec_json=_spec("2d", body.spec)), max(0, t))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/jpeg")


@router.post("/animations/{animation_id}/render", status_code=202)
def render_animation(animation_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    a = _idle_animation(db, animation_id)
    if a.engine == "3d" and not animation.blender_path():
        raise HTTPException(409, animation_options()["blender_note"])
    a.status, a.progress, a.error = "queued", 0, ""
    db.commit()
    return {**_queue(db, background, "animation_render", {"animation_id": a.id}, a.id), "animation": animation_dict(a)}


@router.post("/animations/{animation_id}/cancel")
def cancel_animation(animation_id: int, db: Session = Depends(get_db)):
    a = _get(db, Animation, animation_id, "Animation")
    job = db.query(DurableJob).filter(DurableJob.job_type == "animation_render", DurableJob.ref_id == a.id, DurableJob.status.in_(ACTIVE)).first()
    if not job:
        raise HTTPException(409, "This animation is not being rendered.")
    request_cancel(db, job)
    db.refresh(a)
    return animation_dict(a)


@router.post("/animations/{animation_id}/duplicate", status_code=201)
def duplicate_animation(animation_id: int, db: Session = Depends(get_db)):
    old = _get(db, Animation, animation_id, "Animation")
    a = Animation(title=f"{old.title[:230]} (copy)", project_id=old.project_id, engine=old.engine, spec_json=old.spec_json)
    db.add(a)
    db.commit()
    return animation_dict(a)


@router.delete("/animations/{animation_id}")
def delete_animation(animation_id: int, db: Session = Depends(get_db)):
    a = _idle_animation(db, animation_id)
    return {"deleted": True, "id": animation_id, "trash_id": trash.put(db, "animation", a.title, [a]).id, "note": "Rendered clips stay in the library."}


