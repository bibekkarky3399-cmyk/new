import shutil
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.job_queue import ACTIVE, PermanentError, RetryableError, dispatch, register_handler, request_cancel
from app.database.session import get_db
from app.models.jobs import DurableJob
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.models.studio import PlatformVersion
from app.production import engine, images, service, tts
from app.production.schemas import CLEARED, Format, AssetApprove, AssetCreate, AssetDetails, ProjectCreate, ThumbnailRequest, Timeline, TimelineUpdate, TTSRequest
from app.system import trash
from app.production.subtitles import build_proportional_srt, whisper_available

router = APIRouter(prefix='/api/production', tags=['production'])
register_handler('production_render', lambda payload: engine.render_job(int(payload['render_job_id'])), lane='media', on_stale=engine.on_render_stale)


def _get(db: Session, model, row_id: int, label: str):
    row = db.get(model, row_id)
    if not row:
        raise HTTPException(404, f'{label} not found.')
    return row


@router.get('/capabilities')
def capabilities():
    ffmpeg = bool(shutil.which('ffmpeg'))
    voices = tts.providers()
    return {
        'ffmpeg': ffmpeg, 'ffprobe': bool(shutil.which('ffprobe')), 'encoder': engine.video_encoder() if ffmpeg else None,
        'formats': {k: list(v) for k, v in engine.FORMATS.items()}, 'whisper_available': whisper_available(),
        'tts_providers': ['edge_tts_optional', *(p['id'] for p in voices if p['available'])], 'tts': voices,
    }


@router.post('/samples/install')
def install_samples(db: Session = Depends(get_db)):
    return service.install_samples(db)


@router.get('/projects')
def list_projects(db: Session = Depends(get_db)):
    return [service.project_dict(p) for p in db.query(ProductionProject).order_by(ProductionProject.id.desc()).all()]


@router.post('/projects')
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    if not body.title.strip():
        raise HTTPException(422, 'Project title is required.')
    p = ProductionProject(title=body.title.strip(), format=body.format, duration_type=body.duration_type, script=body.script, timeline_json=Timeline(script_approved=body.script_approved and bool(body.script.strip())).model_dump())
    db.add(p)
    db.commit()
    db.refresh(p)
    return service.project_dict(p)


@router.get('/projects/{project_id}')
def get_project(project_id: int, db: Session = Depends(get_db)):
    return service.project_dict(_get(db, ProductionProject, project_id, 'Project'))


@router.delete('/projects/{project_id}')
def delete_project(project_id: int, db: Session = Depends(get_db)):
    p = _get(db, ProductionProject, project_id, 'Project')
    if db.query(RenderJob).filter(RenderJob.project_id == p.id, RenderJob.status.in_(('queued', 'rendering'))).count():
        raise HTTPException(409, 'Cancel the active render before deleting this project.')
    if db.query(PlatformVersion).filter(PlatformVersion.project_id == p.id, PlatformVersion.posted_at.isnot(None)).count():
        rows = [r for r in trash.project_rows(db, p) if not (isinstance(r, PlatformVersion) and r.posted_at)]  # what was posted stays on record
    else:
        rows = trash.project_rows(db, p)
    item = trash.put(db, 'project', p.title, rows)
    return {'deleted': True, 'id': project_id, 'trash_id': item.id, 'note': 'The project is in the trash and can be restored. Exported video files were kept on disk.'}


@router.put('/projects/{project_id}/timeline')
def save_timeline(project_id: int, body: TimelineUpdate, db: Session = Depends(get_db)):
    p = _get(db, ProductionProject, project_id, 'Project')
    if title := service.busy_workflow(db, project_id):
        raise HTTPException(409, f'The workflow “{title}” is working on this project. Pause it before editing.')
    data = body.model_dump(exclude={'script'})
    for path in filter(None, (body.narration_path, body.music_path)):
        try:
            engine.storage_path(path)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    ids = {i for s in body.scenes for i in (s.asset_id, *(x.asset_id for x in [*s.overlays, *s.sounds])) if i}
    missing = ids - {a.id for a in db.query(MediaAsset).filter(MediaAsset.id.in_(ids))}
    if missing:
        raise HTTPException(422, f'Unknown media asset: {sorted(missing)[0]}')
    if body.script is not None:
        if body.script.strip() != (p.script or '').strip() and p.script and (p.timeline_json or {}).get('script_approved'):
            data['script_approved'] = False  # approval covered the earlier wording only
        p.script = body.script
    p.timeline_json = data
    db.commit()
    return service.project_dict(p)


@router.post('/projects/{project_id}/render')
def start_render(project_id: int, background: BackgroundTasks, draft: bool = False, db: Session = Depends(get_db)):
    p = _get(db, ProductionProject, project_id, 'Project')
    try:
        render, job = service.queue_render(db, p, {'draft': True} if draft else None)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    dispatch(background, job)
    return {**service.render_dict(render), 'job_id': job.id}


@router.post('/projects/{project_id}/subtitles/preview')
def preview_subtitles(project_id: int, db: Session = Depends(get_db)):
    p = _get(db, ProductionProject, project_id, 'Project')
    return {'srt': build_proportional_srt((p.timeline_json or {}).get('scenes', [])), 'timing': 'proportional_estimate'}


@router.get('/renders')
def list_renders(db: Session = Depends(get_db)):
    return [service.render_dict(j) for j in db.query(RenderJob).order_by(RenderJob.id.desc()).limit(200)]


@router.get('/renders/{render_id}')
def get_render(render_id: int, db: Session = Depends(get_db)):
    return service.render_dict(_get(db, RenderJob, render_id, 'Render'))


@router.post('/renders/{render_id}/retry')
def retry_render(render_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    old = _get(db, RenderJob, render_id, 'Render')
    if old.status not in ('failed', 'cancelled'):
        raise HTTPException(409, 'Only failed or cancelled renders can be retried.')
    if not old.version_id:
        return start_render(old.project_id, background, bool((old.options_json or {}).get('draft')), db)
    from app.studio import versions
    render, job = versions.queue(db, versions.get(db, old.version_id))
    dispatch(background, job)
    return {**service.render_dict(render), 'job_id': job.id}


@router.post('/renders/{render_id}/cancel')
def cancel_render(render_id: int, db: Session = Depends(get_db)):
    r = _get(db, RenderJob, render_id, 'Render')
    if r.status not in ('queued', 'rendering'):
        raise HTTPException(409, f'Render is already {r.status}.')
    job = db.query(DurableJob).filter(DurableJob.job_type == 'production_render', DurableJob.ref_id == r.id, DurableJob.status.in_(ACTIVE)).first()
    if job:
        request_cancel(db, job)
    elif engine.render_lock.locked() and r.status == 'rendering':
        raise HTTPException(409, 'A workflow is running this render. Cancel the workflow instead.')
    else:
        r.status, r.error = 'cancelled', 'Cancelled by owner.'
        db.commit()
    db.refresh(r)
    return service.render_dict(r)


@router.get('/renders/{render_id}/download')
def download_render(render_id: int, inline: bool = False, db: Session = Depends(get_db)):
    r = _get(db, RenderJob, render_id, 'Render')
    if r.status != 'completed':
        raise HTTPException(409, 'This render has not completed.')
    return _file(r.output_path, inline)


def _file(raw: str, inline: bool = True) -> FileResponse:
    try:
        path = engine.storage_path(raw)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    return FileResponse(path, filename=path.name, content_disposition_type='inline' if inline else 'attachment')


@router.get('/assets')
def list_assets(db: Session = Depends(get_db)):
    return [service.asset_dict(a) for a in db.query(MediaAsset).order_by(MediaAsset.id.desc()).all()]


@router.post('/assets')
def create_asset(body: AssetCreate, db: Session = Depends(get_db)):
    if body.approved and (body.rights_status not in CLEARED or not body.rights_basis.strip()):
        raise HTTPException(422, 'Approval requires a cleared rights status and a written rights basis.')
    try:
        path = engine.storage_path(body.path)
        service.check_media(path, body.media_type)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return service.asset_dict(service.register_asset(db, body.name.strip(), path, body.media_type, body.rights_status, body.rights_basis, body.source_url, body.attribution, body.approved))


@router.post('/assets/upload')
def upload_asset(file: UploadFile = File(...), db: Session = Depends(get_db)):
    try:
        path, kind = service.save_upload(file.file, file.filename or '')
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return service.asset_dict(service.register_asset(db, Path(file.filename).stem, path, kind))


@router.post('/assets/{asset_id}/approve')
def approve_asset(asset_id: int, body: AssetApprove, db: Session = Depends(get_db)):
    a = _get(db, MediaAsset, asset_id, 'Asset')
    if body.rights_status not in CLEARED:
        raise HTTPException(422, 'Fair-use or unverified material cannot be approved. Record a licence, permission or public-domain basis.')
    a.rights_status, a.rights_basis, a.approved = body.rights_status, body.rights_basis.strip(), True
    if body.attribution is not None:
        a.attribution = body.attribution
    db.commit()
    return service.asset_dict(a)


@router.patch('/assets/{asset_id}')
def edit_asset(asset_id: int, body: AssetDetails, db: Session = Depends(get_db)):
    """Complete the rights record of a file. A change that makes it unusable withdraws nothing silently: the reason is shown."""
    a = _get(db, MediaAsset, asset_id, 'Asset')
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None or k == 'license_expires':
            setattr(a, k, v)
    db.commit()
    return service.asset_dict(a)


@router.post('/projects/{project_id}/duplicate')
def duplicate_project(project_id: int, db: Session = Depends(get_db)):
    p = _get(db, ProductionProject, project_id, 'Project')
    copy = ProductionProject(title=f'{p.title[:230]} (copy)', format=p.format, duration_type=p.duration_type, script=p.script, timeline_json=dict(p.timeline_json or {}))
    db.add(copy)
    db.commit()
    return service.project_dict(copy)


class ProjectEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    format: Format | None = None


@router.patch('/projects/{project_id}')
def edit_project(project_id: int, body: ProjectEdit, db: Session = Depends(get_db)):
    p = _get(db, ProductionProject, project_id, 'Project')
    if title := service.busy_workflow(db, project_id):
        raise HTTPException(409, f'The workflow “{title}” is working on this project. Pause it before editing.')
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    db.commit()
    return service.project_dict(p)


@router.post('/assets/{asset_id}/revoke')
def revoke_asset(asset_id: int, db: Session = Depends(get_db)):
    a = _get(db, MediaAsset, asset_id, 'Asset')
    a.approved = False
    db.commit()
    return service.asset_dict(a)


@router.delete('/assets/{asset_id}')
def delete_asset(asset_id: int, db: Session = Depends(get_db)):
    a = _get(db, MediaAsset, asset_id, 'Asset')
    for p in db.query(ProductionProject).all():
        t = p.timeline_json or {}
        if any(a.id in (s.get('asset_id'), *(o.get('asset_id') for o in [*s.get('overlays', []), *s.get('sounds', [])])) for s in t.get('scenes', [])) or a.path in (t.get('narration_path'), t.get('music_path')):
            raise HTTPException(409, f'This asset is used by "{p.title}". Remove it there first.')
    files = trash.asset_files(db, a)
    item = trash.put(db, 'asset', a.name, [a], files)
    return {'deleted': True, 'id': asset_id, 'file_deleted': bool(files), 'trash_id': item.id}


@router.get('/assets/{asset_id}/file')
def asset_file(asset_id: int, db: Session = Depends(get_db)):
    return _file(_get(db, MediaAsset, asset_id, 'Asset').path)


@router.post('/tts/synthesize')
def synthesize(body: TTSRequest, db: Session = Depends(get_db)):
    try:
        path = tts.synthesize(body.text, body.provider, body.voice, body.rate, body.pitch, body.style)
    except PermanentError as exc:
        raise HTTPException(409, str(exc))
    except RetryableError as exc:
        raise HTTPException(503, str(exc))
    asset = service.register_asset(db, f'Narration {path.stem[-6:]}', path, 'audio', rights_basis=f'Generated with {body.provider} from the owner\'s script. Confirm the voice provider\'s terms before release.')
    return {'path': str(path), 'provider': body.provider, 'duration': asset.duration, 'asset': service.asset_dict(asset)}


@router.post('/thumbnails')
def create_thumbnail(body: ThumbnailRequest, db: Session = Depends(get_db)):
    try:
        if body.render_id:
            src = engine.storage_path(_get(db, RenderJob, body.render_id, 'Render').output_path)
            image = images.frame_from_video(src, body.at_seconds)
        elif body.asset_id:
            a = _get(db, MediaAsset, body.asset_id, 'Asset')
            src = engine.storage_path(a.path)
            if a.media_type == 'audio':
                raise ValueError('Choose an image or video as the background.')
            if a.media_type == 'video':
                image = images.frame_from_video(src, body.at_seconds)
            else:
                with images.Image.open(src) as im:
                    image = im.convert('RGB')
        else:
            raise ValueError('Choose a rendered video or a media asset as the background.')
        out = images.make_thumbnail(body.headline, image, body.style)
    except (ValueError, PermanentError) as exc:
        raise HTTPException(400, str(exc))
    asset = service.register_asset(db, f'Thumbnail: {body.headline}', out, 'image', rights_basis='Composed locally from project media. Rights follow the background image.')
    return service.asset_dict(asset)
