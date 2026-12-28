"""FFmpeg rendering: normalise each scene, join, mix audio, add subtitles, then verify the result."""
from __future__ import annotations
import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from app.config import PROJECT_ROOT, settings
from app.core.job_queue import JobCancelled, PermanentError, check_cancelled, current_job, job_log
from app.database.session import SessionLocal
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.production.schemas import CLEARED, Timeline
from app.production.subtitles import build_proportional_srt

logger = logging.getLogger(__name__)
STORAGE = settings.storage_path
MEDIA, EXPORTS, AUDIO, THUMBNAILS, CACHE = (STORAGE / n for n in ('media', 'exports', 'audio', 'thumbnails', 'cache'))
FORMATS = {'landscape': (1920, 1080), 'vertical': (1080, 1920)}
SUBTITLE_STYLES = {
    'documentary': 'FontName=Georgia,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H90000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=28',
    'clean': 'FontName=Arial,FontSize=16,PrimaryColour=&H00FFFFFF,BackColour=&H80000000,BorderStyle=3,Outline=1,Shadow=0,MarginV=24',
}
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# One encode at a time keeps a laptop responsive and stays inside NVENC session limits.
render_lock = threading.Lock()


def ensure_dirs() -> None:
    for path in (MEDIA, EXPORTS, AUDIO, THUMBNAILS, CACHE):
        path.mkdir(parents=True, exist_ok=True)


ensure_dirs()


def tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise PermanentError(f'{name} was not found. Install FFmpeg and make sure it is on PATH.')
    return path


def storage_path(raw: str | Path, must_exist: bool = True) -> Path:
    """Resolve a path and refuse anything outside application storage, including via links."""
    if not str(raw).strip() or '\0' in str(raw):
        raise ValueError('A media path is required.')
    # Resolving a network path makes Windows contact that server and send it the user's login hash.
    if re.match(r'[\\/]{2}', str(raw).strip()) and not str(raw).startswith(str(STORAGE)):
        raise ValueError('Network paths are not allowed.')
    path = Path(str(raw).replace('\\', '/') if '\\' in str(raw) and not Path(str(raw)).exists() else str(raw)).expanduser()
    path = (path if path.is_absolute() else STORAGE / path).resolve()
    if not path.is_relative_to(STORAGE.resolve()):
        raise ValueError('Media files must be inside the application storage directory.')
    if must_exist and not path.is_file():
        raise ValueError(f'Media file not found: {path.name}')
    return path


def relative(path: str | Path) -> str:
    return Path(path).resolve().relative_to(STORAGE.resolve()).as_posix()


def probe(path: str | Path) -> dict:
    result = subprocess.run([tool('ffprobe'), '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60, creationflags=NO_WINDOW)
    if result.returncode:
        raise ValueError(f'FFprobe could not read {Path(path).name}: {result.stderr.strip()[-300:]}')
    return json.loads(result.stdout)


def duration_of(path: str | Path) -> float | None:
    """Media length in seconds, or None when the file cannot be measured."""
    try:
        return round(float(probe(path)['format']['duration']), 3)
    except (KeyError, ValueError, PermanentError, subprocess.SubprocessError) as exc:
        logger.warning('No duration for %s: %s', Path(path).name, exc)
        return None


@lru_cache(maxsize=1)
def video_encoder() -> str:
    """Use NVENC only after a real test encode succeeds; listing the encoder is not proof the GPU works."""
    if settings.video_encoder == 'libx264':
        return 'libx264'
    test = subprocess.run([tool('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=320x240:d=0.2', '-c:v', 'h264_nvenc', '-f', 'null', '-'],
                          capture_output=True, timeout=30, creationflags=NO_WINDOW)
    if test.returncode == 0:
        return 'h264_nvenc'
    if settings.video_encoder == 'h264_nvenc':
        raise PermanentError('VIDEO_ENCODER=h264_nvenc is set, but a test encode failed. Update the NVIDIA driver or use auto.')
    return 'libx264'


def _encode_args(crf: int) -> list[str]:
    if video_encoder() == 'h264_nvenc':
        return ['-c:v', 'h264_nvenc', '-preset', 'p5', '-rc', 'vbr', '-cq', str(crf), '-b:v', '0', '-pix_fmt', 'yuv420p']
    return ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(crf), '-pix_fmt', 'yuv420p']


def run_ffmpeg(args: list[str], cwd: Path | None = None, total: float = 0, on_progress=None, timeout: float = 7200) -> str:
    """Run FFmpeg with an argument list (never a shell), reporting measured progress and honouring cancellation."""
    cmd = [tool('ffmpeg'), '-y', '-hide_banner', '-nostdin', '-nostats', '-progress', 'pipe:1', *(['-threads', str(settings.ffmpeg_threads)] if settings.ffmpeg_threads else []), *args]
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=err, text=True, encoding='utf-8', errors='replace', creationflags=NO_WINDOW)
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            for line in proc.stdout:
                if line.startswith('out_time_us=') and line[12:].strip().isdigit():
                    if on_progress and total:
                        on_progress(min(1.0, int(line[12:]) / 1e6 / total))
                elif line.startswith('progress='):
                    check_cancelled()
            proc.wait()
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        finally:
            timer.cancel()
            proc.stdout.close()
        err.seek(0)
        log = err.read().decode('utf-8', 'replace')
    if proc.returncode:
        raise PermanentError(f'FFmpeg failed: {log.strip()[-900:]}')
    return log


def approval_problem(project: ProductionProject, db, t: Timeline | None = None) -> str:
    """First reason this project may not be rendered, or an empty string."""
    t = t or Timeline.model_validate(project.timeline_json or {})
    if not t.scenes:
        return 'Add at least one scene before rendering.'
    if not t.script_approved:
        return 'The script has not been approved.'
    for i, scene in enumerate(t.scenes, 1):
        name = scene.title or f'Scene {i}'
        if not scene.approved:
            return f'{name} is not approved.'
        asset = db.get(MediaAsset, scene.asset_id) if scene.asset_id else None
        if not asset:
            return f'{name} has no media asset.'
        if not asset.approved or asset.rights_status not in CLEARED:
            return f'Asset "{asset.name}" is not approved for release rights.'
        try:
            storage_path(asset.path)
        except ValueError as exc:
            return f'{name}: {exc}'
    for label, path, ok in (('narration', t.narration_path, t.narration_approved), ('music', t.music_path, t.music_approved)):
        if not path:
            continue
        if not ok:
            return f'The {label} track has not been reviewed and approved.'
        try:
            asset = audio_asset(path, db)
        except ValueError as exc:
            return f'The {label} track cannot be used: {exc}'
        if not asset or not asset.approved or asset.rights_status not in CLEARED:
            return f'The {label} track has no approved rights record.'
    return ''


def audio_asset(path: str, db) -> MediaAsset | None:
    target = storage_path(path)
    for asset in db.query(MediaAsset).filter_by(media_type='audio').order_by(MediaAsset.approved.desc(), MediaAsset.id.desc()):
        try:
            if storage_path(asset.path, must_exist=False) == target:
                return asset
        except ValueError:
            continue
    return None


def release_problem(video: str | Path, db) -> str:
    """Compare a finished render's rights manifest with the current rights records. Empty when nothing was withdrawn."""
    path = storage_path(video)
    sidecar = path.with_suffix('.rights.json')
    if not sidecar.is_file():
        ours = db.query(RenderJob).filter_by(output_path=str(path)).first()
        return 'The rights manifest of this render is missing.' if ours else ''
    try:
        manifest = json.loads(sidecar.read_text(encoding='utf-8'))
    except ValueError:
        return 'The rights manifest of this render cannot be read.'
    for item in [*manifest.get('assets', []), *manifest.get('audio_assets', [])]:
        if item.get('asset_id'):
            rows = [a for a in [db.get(MediaAsset, item['asset_id'])] if a]
        else:  # manifests written before 2.2 name the file only
            rows = [a for a in db.query(MediaAsset) if Path(a.path).name == Path(item.get('media_path', '')).name]
            if not rows:
                continue  # an old demo export whose library entries were never installed here
        if not any(a.approved and a.rights_status in CLEARED for a in rows):
            return f'Rights for "{item.get("name") or item.get("media_path")}" are no longer approved.'
    return ''


def _shape_differs(src: Path, size: tuple[int, int]) -> bool:
    from PIL import Image
    with Image.open(src) as im:
        return (im.width > im.height) != (size[0] > size[1])


def _segment(asset: MediaAsset, scene, size: tuple[int, int], t: Timeline, total: float, done: float, report) -> Path:
    """Render one scene, reusing an identical earlier result so a resumed render skips finished work."""
    src = storage_path(asset.path)
    stat = src.stat()
    key = hashlib.sha256(json.dumps([str(src), stat.st_size, stat.st_mtime_ns, size, scene.duration, scene.transition, t.fps, t.crf, video_encoder(), t.fit, 3]).encode()).hexdigest()[:32]
    out = CACHE / f'{key}.mp4'
    if out.is_file():
        out.touch()
        return out
    w, h = size
    # The same picture, blurred, fills the edges. Blurring a small copy is much faster and looks the same.
    blur = (f'split[a][b];[a]scale={w // 8}:{h // 8}:force_original_aspect_ratio=increase,crop={w // 8}:{h // 8},boxblur=6:2,scale={w}:{h},eq=brightness=-0.12[bg];'
            f'[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={t.fps}')
    if asset.media_type == 'image' and t.fit == 'blur' and _shape_differs(src, size):
        source, vf = ['-loop', '1', '-framerate', str(t.fps), '-i', str(src)], blur
    elif asset.media_type == 'image':
        frames = max(1, round(scene.duration * t.fps))
        source = ['-loop', '1', '-framerate', str(t.fps), '-i', str(src)]
        # Oversample before zooming, otherwise zoompan visibly jitters.
        vf = (f'scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},'
              f"zoompan=z='1+0.06*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={w}x{h}:fps={t.fps}")
    else:
        source = ['-stream_loop', '-1', '-i', str(src)]
        vf = {'fit': f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,fps={t.fps}',
              'fill': f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={t.fps}', 'blur': blur}[t.fit]
    vf += ',setsar=1,format=yuv420p'
    if scene.transition == 'fade':
        fade = min(0.5, scene.duration / 4)
        vf += f',fade=t=in:st=0:d={fade},fade=t=out:st={scene.duration - fade}:d={fade}'
    tmp = out.with_suffix('.part.mp4')
    try:
        run_ffmpeg([*source, '-t', f'{scene.duration}', '-an', '-sn', '-vf', vf, '-r', str(t.fps), *_encode_args(t.crf), '-video_track_timescale', '90000', str(tmp)],
                   total=scene.duration, on_progress=lambda f: report((done + f * scene.duration) / total))
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return out


def _mix_audio(t: Timeline, total: float, inputs: list[str], first: int, cuts: list | None = None) -> tuple[list[str], str]:
    """`cuts` lists (start, length) of the narration to use when only some scenes are rendered."""
    parts, labels = [], []
    if t.narration_path and cuts:
        path, stereo = storage_path(t.narration_path), 'aformat=sample_rates=48000:channel_layouts=stereo'
        spoken = duration_of(path) or 0
        for n, (start, length) in enumerate(cuts):
            if start < spoken - 0.05:
                inputs += ['-ss', f'{start}', '-t', f'{length}', '-i', str(path)]
                parts.append(f'[{first}:a]{stereo},apad,atrim=0:{length},asetpts=N/SR/TB[n{n}]')
                first += 1
            else:
                parts.append(f'anullsrc=r=48000:cl=stereo,atrim=0:{length},{stereo}[n{n}]')
        parts.append(''.join(f'[n{n}]' for n in range(len(cuts))) + f'concat=n={len(cuts)}:v=0:a=1,apad[n]')
        labels.append('[n]')
        first -= 1  # the music input index below counts one narration label
    elif t.narration_path:
        inputs += ['-i', str(storage_path(t.narration_path))]
        parts.append(f'[{first}:a]aresample=48000,apad[n]')
        labels.append('[n]')
    if t.music_path:
        inputs += ['-stream_loop', '-1', '-i', str(storage_path(t.music_path))]
        parts.append(f'[{first + len(labels)}:a]aresample=48000,volume={t.music_volume}[m]')
        labels.append('[m]')
    if not labels:
        return [], ''
    parts.append(f'{"".join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,atrim=0:{total},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]')
    return ['[a]'], ';'.join(parts)


def validate_output(path: Path, size: tuple[int, int], expected: float, want_audio: bool, want_subs: bool) -> dict:
    meta = probe(path)
    streams = meta.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    has = lambda kind: any(s.get('codec_type') == kind for s in streams)
    duration = float(meta.get('format', {}).get('duration') or 0)
    problems = []
    if [video.get('width'), video.get('height')] != list(size):
        problems.append('Unexpected frame size.')
    if abs(duration - expected) > max(1.0, expected * 0.02):
        problems.append(f'Duration is {duration:.1f}s, expected {expected:.1f}s.')
    if want_audio and not has('audio'):
        problems.append('Audio track is missing.')
    if want_subs and not has('subtitle'):
        problems.append('Subtitle track is missing.')
    return {
        'file_exists': path.is_file(), 'file_size_bytes': path.stat().st_size, 'duration_seconds': round(duration, 3),
        'video_codec': video.get('codec_name', ''), 'width': video.get('width'), 'height': video.get('height'),
        'has_video': bool(video), 'has_audio': has('audio'), 'has_subtitles': has('subtitle'),
        'expected_dimensions': list(size), 'expected_duration_seconds': round(expected, 3), 'problems': problems,
        'passed': bool(video) and not problems,
    }


def _manifest(project: ProductionProject, t: Timeline, output: Path, validation: dict, db) -> dict:
    assets = {s.asset_id: db.get(MediaAsset, s.asset_id) for s in t.scenes}
    audio = []
    for path, approved in ((t.narration_path, t.narration_approved), (t.music_path, t.music_approved)):
        if path:
            a = audio_asset(path, db)
            audio.append({'asset_id': a.id if a else None, 'media_path': relative(storage_path(path)), 'approved': approved, 'rights_status': a.rights_status if a else 'unverified', 'rights_basis': a.rights_basis if a else '', 'attribution': a.attribution if a else ''})
    return {
        'project': project.title, 'output': output.name, 'rendered_at': datetime.now(timezone.utc).isoformat(), 'validation': validation,
        'assets': [{'asset_id': a.id, 'name': a.name, 'media_path': relative(storage_path(a.path)), 'source_url': a.source_url, 'rights_status': a.rights_status, 'rights_basis': a.rights_basis, 'attribution': a.attribution} for a in assets.values()],
        'audio_assets': audio,
    }


def _update(render_id: int, **values) -> None:
    with SessionLocal.begin() as db:
        job = db.get(RenderJob, render_id)
        if job:
            for key, value in values.items():
                setattr(job, key, value)


def render_job(render_job_id: int) -> dict:
    """Render one job. Failures are recorded on the render row and re-raised so the queue sees them."""
    try:
        with render_lock:
            return _render(render_job_id)
    except JobCancelled:
        _update(render_job_id, status='cancelled', error='Cancelled by owner.', completed_at=datetime.now(timezone.utc))
        raise
    except Exception as exc:
        _update(render_job_id, status='failed', error=str(exc)[:2000], completed_at=datetime.now(timezone.utc))
        raise


def _render(render_job_id: int) -> dict:
    ctx = current_job()
    with SessionLocal() as db:
        job = db.get(RenderJob, render_job_id)
        project = db.get(ProductionProject, job.project_id) if job else None
        if not project:
            raise PermanentError('The render or its project no longer exists.')
        if job.status == 'completed':
            return {'render_job_id': job.id, 'output_path': job.output_path}
        options = dict(job.options_json or {})
        t = Timeline.model_validate(options.get('timeline') or project.timeline_json or {})
        fmt, cuts = options.get('format') or project.format, options.get('narration_cuts')
        if problem := approval_problem(project, db, t):
            raise PermanentError(problem)
        assets = {s.asset_id: db.get(MediaAsset, s.asset_id) for s in t.scenes}
        db.expunge_all()
    size = FORMATS[fmt]
    total = sum(s.duration for s in t.scenes)
    free = shutil.disk_usage(EXPORTS).free
    if free < 500_000_000 + total * 2_000_000:
        raise PermanentError(f'Not enough free disk space to render safely ({free / 1e9:.1f} GB left).')
    _update(render_job_id, status='rendering', progress=0, error='', completed_at=None)
    job_log(f'Rendering {len(t.scenes)} scenes, {total:.1f}s, {size[0]}x{size[1]}, encoder {video_encoder()}.')
    last = [-1]

    def report(fraction: float) -> None:
        pct = min(99, int(fraction * 100))
        if pct > last[0]:
            last[0] = pct
            _update(render_job_id, progress=pct)
            if ctx:
                ctx.progress(pct, 'Rendering video')

    segments, done = [], 0.0
    for i, scene in enumerate(t.scenes, 1):
        check_cancelled()
        media, card = assets[scene.asset_id], None
        if fmt != project.format and Path(media.path).name.startswith('card_'):
            from app.production.images import make_title_card
            card = make_title_card(scene.title, '', fmt, i)  # a cropped title card would lose its text
            media = MediaAsset(path=str(card), media_type='image')
        try:
            segments.append(_segment(media, scene, size, t, total, done, lambda f: report(f * 0.75)))
        finally:
            if card:
                card.unlink(missing_ok=True)
        done += scene.duration
        job_log(f'Scene {i}/{len(t.scenes)} ready.')

    safe = re.sub(r'[^\w\-]+', '_', project.title.replace('—', ' '), flags=re.ASCII).strip('_')[:80] or 'video'
    output = EXPORTS / f'{safe}_{options.get("tag") or fmt}_{datetime.now():%Y%m%d-%H%M%S}_{render_job_id}.mp4'
    partial = output.with_suffix('.part.mp4')
    try:
        with tempfile.TemporaryDirectory(dir=CACHE) as raw:
            work = Path(raw)
            (work / 'list.txt').write_text(''.join(f"file '{p.as_posix()}'\n" for p in segments), encoding='utf-8')
            tall = size[1] > size[0]
            style = SUBTITLE_STYLES[t.subtitle_style] + (',FontSize=10,MarginV=64' if tall else '')  # clear of the buttons apps draw at the bottom
            srt = build_proportional_srt([s.model_dump() for s in t.scenes], 26 if tall else 42) if t.subtitles_enabled else ''
            inputs = ['-f', 'concat', '-safe', '0', '-i', 'list.txt']
            soft = bool(srt) and not t.burn_subtitles
            if srt:
                (work / 'subs.srt').write_text(srt, encoding='utf-8')
            if soft:
                inputs += ['-i', 'subs.srt']
            audio, graph = _mix_audio(t, total, inputs, 2 if soft else 1, cuts)
            args = [*inputs, *(['-filter_complex', graph] if graph else []), '-map', '0:v']
            args += ['-map', audio[0], '-c:a', 'aac', '-b:a', '192k'] if audio else []
            args += ['-map', '1:s', '-c:s', 'mov_text', '-metadata:s:s:0', 'language=eng'] if soft else []
            # Running inside the work folder avoids escaping Windows drive letters in the filter string.
            args += ['-vf', f"subtitles=subs.srt:force_style='{style}'", *_encode_args(t.crf)] if srt and t.burn_subtitles else ['-c:v', 'copy']
            run_ffmpeg([*args, '-t', f'{total}', '-movflags', '+faststart', str(partial)], cwd=work, total=total, on_progress=lambda f: report(0.75 + f * 0.24))
        validation = validate_output(partial, size, total, bool(audio), soft)
        narration = duration_of(storage_path(t.narration_path)) if t.narration_path and not cuts else None
        validation['warnings'] = [f'Narration is {narration:.1f}s but the timeline is {total:.1f}s, so the end was cut.'] if narration and narration > total + 0.5 else []
        if not validation['passed']:
            raise PermanentError('The rendered file failed validation: ' + ' '.join(validation['problems'] or ['no video stream']))
        partial.replace(output)
    finally:
        partial.unlink(missing_ok=True)
    with SessionLocal() as db:
        manifest = _manifest(db.get(ProductionProject, project.id), t, output, validation, db)
    output.with_suffix('.rights.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    _update(render_job_id, status='completed', progress=100, output_path=str(output), validation_json=validation, completed_at=datetime.now(timezone.utc))
    job_log(f'Verified output: {output.name}')
    return {'render_job_id': render_job_id, 'output_path': str(output)}


def on_render_stale(payload: dict, final: bool) -> None:
    """Keep the render row truthful when its background job was interrupted or cancelled while queued."""
    if payload.get('_cancelled'):
        _update(int(payload['render_job_id']), status='cancelled', error='Cancelled by owner.', completed_at=datetime.now(timezone.utc))
    else:
        _update(int(payload['render_job_id']), status='failed' if final else 'queued', error='Interrupted by an application restart.')


def prune_cache(max_bytes: int = 5_000_000_000) -> int:
    """Delete the least recently used scene segments above the size limit."""
    if not render_lock.acquire(blocking=False):
        return 0  # a running render still needs its finished segments
    try:
        files = sorted(CACHE.glob('*.mp4'), key=lambda p: p.stat().st_mtime, reverse=True)
        used = freed = 0
        for path in files:
            size = path.stat().st_size
            used += size
            if used > max_bytes and not path.name.endswith('.part.mp4'):
                path.unlink(missing_ok=True)
                freed += size
        return freed
    finally:
        render_lock.release()


def clean_partials() -> int:
    """Remove half-written files left by a crash or power cut. Skipped while any job is still alive."""
    from app.models.jobs import DurableJob
    with SessionLocal() as db:
        if db.query(DurableJob).filter_by(status='running').count():
            return 0
    leftovers = [*EXPORTS.glob('*.part.mp4'), *CACHE.glob('*.part.mp4'), *(p for p in CACHE.glob('tmp*') if p.is_dir())]
    for path in leftovers:
        shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
    return len(leftovers)


def demo_file(name: str) -> Path:
    """Return a shipped demo file from storage, copying it in when storage lives elsewhere."""
    target = MEDIA / name
    if not target.is_file():
        source = PROJECT_ROOT / 'storage' / 'media' / name
        if not source.is_file():
            raise PermanentError(f'Demo file {name} is missing from this installation.')
        shutil.copyfile(source, target)
    return target
