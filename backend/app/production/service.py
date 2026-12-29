"""Operations shared by the HTTP routes and the workflow pipeline."""
from __future__ import annotations
import uuid
from pathlib import Path
from app.config import settings
from app.core.job_queue import DurableJob, enqueue_job
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.production.engine import AUDIO, MEDIA, approval_problem, asset_problem, demo_file, draft_problem, duration_of, probe, storage_path
from app.production.images import verify_image
from app.production.schemas import CLEARED, Timeline

UPLOAD_TYPES = {'.mp4': 'video', '.mov': 'video', '.mkv': 'video', '.webm': 'video', '.jpg': 'image', '.jpeg': 'image', '.png': 'image', '.webp': 'image', '.mp3': 'audio', '.wav': 'audio', '.m4a': 'audio', '.ogg': 'audio', '.flac': 'audio'}
OWNED = ('upload_', 'narration_', 'card_', 'thumb_', 'footage_', 'generated_', 'edited_', 'animation_')  # files this app created
DEMO_BASIS = 'Original synthetic test media generated locally for this software demonstration. No third-party footage, music or recordings.'
DEMO_CREDIT = 'YouTube AI Studio demo asset — generated locally; no external attribution required.'

def iso(value) -> str | None:
    return value.isoformat() + ('' if value.tzinfo else '+00:00') if value else None

def project_dict(p: ProductionProject) -> dict:
    return {'id': p.id, 'title': p.title, 'format': p.format, 'duration_type': p.duration_type, 'script': p.script, 'timeline': Timeline.model_validate(p.timeline_json or {}).model_dump(), 'status': p.status, 'created_at': iso(p.created_at), 'updated_at': iso(p.updated_at)}

def asset_dict(a: MediaAsset) -> dict:
    try:
        exists = storage_path(a.path, must_exist=False).is_file()
    except ValueError:
        exists = False
    return {'id': a.id, 'name': a.name, 'path': a.path, 'media_type': a.media_type, 'duration': a.duration, 'rights_status': a.rights_status, 'rights_basis': a.rights_basis, 'source_url': a.source_url, 'attribution': a.attribution, 'approved': a.approved, 'creator': a.creator, 'license': a.license, 'license_expires': a.license_expires.isoformat() if a.license_expires else None, 'commercial_use': a.commercial_use, 'proof': a.proof, 'ai_generated': a.ai_generated, 'realistic': a.realistic, 'parent_id': a.parent_id, 'meta': a.meta_json or {}, 'problem': asset_problem(a), 'file_exists': exists, 'file_url': f'/api/production/assets/{a.id}/file', 'created_at': iso(a.created_at)}

def render_dict(j: RenderJob) -> dict:
    return {'id': j.id, 'project_id': j.project_id, 'status': j.status, 'progress': j.progress, 'draft': bool((j.options_json or {}).get('draft')), 'version_id': j.version_id, 'output_path': j.output_path, 'error': j.error, 'validation': j.validation_json or {}, 'download_url': f'/api/production/renders/{j.id}/download' if j.status == 'completed' else '', 'created_at': iso(j.created_at), 'completed_at': iso(j.completed_at)}

def register_asset(db, name: str, path: Path, media_type: str, rights_status='unverified', rights_basis='', source_url='', attribution='', approved=False) -> MediaAsset:
    asset = MediaAsset(name=name[:240], path=str(path), media_type=media_type, duration=None if media_type == 'image' else duration_of(path), rights_status=rights_status, rights_basis=rights_basis, source_url=source_url, attribution=attribution, approved=approved and rights_status in CLEARED)
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return asset

def check_media(path: Path, expected: str) -> None:
    """Confirm the content matches the declared type; a file extension proves nothing."""
    if expected == 'image':
        verify_image(path)
        return
    kinds = {s.get('codec_type') for s in probe(path).get('streams', [])}
    if expected not in kinds:
        raise ValueError(f'The file has no {expected} stream.')

def save_upload(stream, filename: str) -> tuple[Path, str]:
    """Copy an upload to storage under a generated name, enforcing size, type and real content."""
    suffix = Path(filename or '').suffix.lower()
    kind = UPLOAD_TYPES.get(suffix)
    if not kind:
        raise ValueError(f'Unsupported file type. Allowed: {", ".join(sorted(UPLOAD_TYPES))}')
    target = (AUDIO if kind == 'audio' else MEDIA) / f'upload_{uuid.uuid4().hex[:16]}{suffix}'
    limit, size = settings.max_upload_mb * 1_000_000, 0
    try:
        with target.open('wb') as out:
            while chunk := stream.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise ValueError(f'The file is larger than the {settings.max_upload_mb} MB limit.')
                out.write(chunk)
        check_media(target, kind)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target, kind

def busy_workflow(db, project_id: int) -> str:
    """Title of the running workflow that owns this project, or an empty string."""
    from app.models.orchestration import WorkflowProject
    for job in db.query(DurableJob).filter(DurableJob.job_type == 'workflow_run', DurableJob.status.in_(('queued', 'running'))):
        row = db.get(WorkflowProject, job.ref_id or 0)
        if row and (row.context_json or {}).get('project_id') == project_id:
            return row.title
    return ''

def queue_render(db, project: ProductionProject, options: dict | None = None, version_id: int | None = None) -> tuple[RenderJob, DurableJob]:
    """Queue the project itself, or one platform version of it. `options` is a snapshot, so later edits cannot change it."""
    own = Timeline.model_validate(options['timeline']) if options and options.get('timeline') else None
    if problem := draft_problem(own or Timeline.model_validate(project.timeline_json or {}), db) if (options or {}).get('draft') else approval_problem(project, db, own):
        raise ValueError(problem)
    active = db.query(RenderJob).filter(RenderJob.project_id == project.id, RenderJob.version_id == version_id, RenderJob.status.in_(('queued', 'rendering'))).first()
    if active:
        job = db.query(DurableJob).filter(DurableJob.job_type == 'production_render', DurableJob.ref_id == active.id, DurableJob.status.in_(('queued', 'running'))).first()
        if job:
            return active, job
        active.status, active.error = 'failed', 'The background job for this render no longer exists.'
    render = RenderJob(project_id=project.id, version_id=version_id, options_json=options or {})
    db.add(render)
    db.commit()
    db.refresh(render)
    return render, enqueue_job(db, 'production_render', {'render_job_id': render.id}, ref_id=render.id, max_attempts=2, idempotency_key=f'render:{render.id}')

def install_samples(db) -> dict:
    def asset(name, file, kind):
        path = demo_file(file)
        return db.query(MediaAsset).filter_by(path=str(path), rights_basis=DEMO_BASIS, approved=True).first() or register_asset(db, name, path, kind, 'permission_granted', DEMO_BASIS, '', DEMO_CREDIT, True)

    files = [('Synthetic field report', 'archive_field_report.mp4'), ('Synthetic operations map', 'command_map.mp4'), ('Synthetic timeline', 'historical_timeline.mp4'), ('Synthetic evidence review', 'evidence_review.mp4'), ('Synthetic vertical field report', 'archive_field_report_vertical.mp4'), ('Synthetic vertical timeline', 'historical_timeline_vertical.mp4')]
    videos = [asset(n, f, 'video') for n, f in files]
    narration, music = asset('Synthetic demo narration', 'demo_narration.mp3', 'audio'), asset('Synthetic ambient bed', 'demo_ambient.mp3', 'audio')
    lines = ['This demonstration opens with a synthetic field report created only to test the production engine.', 'An operations map shows how locations and movements can be presented without third-party footage.', 'A timeline places each event in order so that viewers can follow the sequence.', 'The evidence review closes the sample by separating what is documented from what remains uncertain.']
    projects = []
    for title, fmt, kind, clips, words in (('Documentary Production Engine — Long-form Sample', 'landscape', 'long_form', videos[:4], lines), ('Documentary Production Engine — Shorts Sample', 'vertical', 'shorts', videos[4:], [lines[0], lines[2]])):
        timeline = Timeline(script_approved=True, narration_path=str(narration.path), narration_approved=True, music_path=str(music.path), music_approved=True, scenes=[{'id': f'scene-{i}', 'title': a.name, 'asset_id': a.id, 'duration': 15, 'narration': w, 'transition': 'fade', 'approved': True} for i, (a, w) in enumerate(zip(clips, words), 1)])
        p = ProductionProject(title=title, format=fmt, duration_type=kind, script='\n\n'.join(words), timeline_json=timeline.model_dump(), status='ready')
        db.add(p)
        projects.append(p)
    db.commit()
    return {'projects': [project_dict(p) for p in projects], 'assets': [asset_dict(a) for a in (*videos, narration, music)], 'note': 'All sample media is synthetic and was generated for this demonstration.'}

def safe_unlink(asset: MediaAsset, db) -> bool:
    """Delete an asset's file only when the app created it and nothing else refers to it."""
    path = storage_path(asset.path, must_exist=False)
    owned = path.name.startswith(OWNED)
    if owned and path.is_file() and db.query(MediaAsset).filter(MediaAsset.path == asset.path, MediaAsset.id != asset.id).count() == 0:
        path.unlink()
        return True
    return False

__all__ = ['relative', 'shutil']
