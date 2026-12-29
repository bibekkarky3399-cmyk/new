"""Narration providers. Every call returns a new audio file inside application storage."""
from __future__ import annotations
import asyncio
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from app.config import settings
from app.core import app_settings
from app.core.job_queue import PermanentError, RetryableError
from app.production.subtitles import PAUSE, spoken  # noqa: F401
from app.production.engine import AUDIO, NO_WINDOW, duration_of, run_ffmpeg

SAPI_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "if($env:YTAI_TTS_VOICE){$s.SelectVoice($env:YTAI_TTS_VOICE)};$s.Rate=[int]$env:YTAI_TTS_RATE;$s.SetOutputToWaveFile($env:YTAI_TTS_OUT);"
    "$s.Speak([IO.File]::ReadAllText($env:YTAI_TTS_TEXT,[Text.Encoding]::UTF8));$s.Dispose()"
)


def pronounce(text: str) -> str:
    """Replace words from the owner's pronunciation dictionary before a voice reads them."""
    for item in sorted(app_settings.read('voice').dictionary, key=lambda x: -len(x.written)):
        text = re.sub(rf'(?<!\w){re.escape(item.written)}(?!\w)', lambda _: item.spoken, text)
    return text


def _saved() -> list[dict]:
    from app.database.session import SessionLocal
    from app.models.control import ServiceProvider
    from app.production.services import DRIVERS, is_local
    with SessionLocal() as db:
        return [{'id': f'service:{p.id}', 'name': p.name, 'available': True, 'local': is_local(p), 'note': DRIVERS[p.driver]['note'], 'controls': ['rate', *(['style'] if p.driver == 'openai_speech' else [])]} for p in db.query(ServiceProvider).filter_by(kind='voice', enabled=True)]


def voices(provider: str) -> list[dict]:
    """The voices one provider offers on this computer."""
    if provider.startswith('service:'):
        from app.database.session import SessionLocal
        from app.production import services
        with SessionLocal() as db:
            return services.voices(services.get(db, int(provider[8:]), 'voice'))
    if provider == 'edge_tts':
        import edge_tts
        try:
            found = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), 30))
        except Exception as exc:
            raise RetryableError(f'The voice list could not be loaded: {type(exc).__name__}') from exc
        return [{'id': v['ShortName'], 'name': f"{v['ShortName'].split('-')[-1].removesuffix('Neural')} ({v['Gender']})", 'language': v['Locale']} for v in found]
    if provider == 'windows_sapi':
        script = 'Add-Type -AssemblyName System.Speech;(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices()|%{$_.VoiceInfo.Name+"|"+$_.VoiceInfo.Culture.Name}'
        done = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)
        return [{'id': a, 'name': a, 'language': b} for a, _, b in (x.strip().partition('|') for x in done.stdout.splitlines()) if a]
    if provider == 'espeak':
        rows = [x.split() for x in subprocess.run(['espeak-ng', '--voices'], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout.splitlines()[1:]]
        return [{'id': r[1], 'name': r[3].replace('_', ' '), 'language': r[1]} for r in rows if len(r) > 3]
    return []


def providers() -> list[dict]:
    piper, model = shutil.which('piper'), os.getenv('PIPER_VOICE_MODEL', '')
    return [
        {'id': 'edge_tts', 'name': 'Microsoft Edge voices', 'available': 'edge_tts' in sys.modules or importlib.util.find_spec('edge_tts') is not None, 'local': False, 'controls': ['rate', 'pitch'], 'note': 'Free, needs internet. Narration text is sent to Microsoft.'},
        {'id': 'piper', 'name': 'Piper (local neural)', 'available': bool(piper and Path(model).is_file()), 'local': True, 'controls': ['rate'], 'note': 'Free and offline. Needs piper on PATH and PIPER_VOICE_MODEL set to an .onnx voice.'},
        {'id': 'windows_sapi', 'name': 'Windows built-in voices', 'available': sys.platform == 'win32', 'local': True, 'controls': ['rate'], 'note': 'Free and offline, basic quality. Windows only.'},
        {'id': 'espeak', 'name': 'eSpeak NG', 'available': bool(shutil.which('espeak-ng')), 'local': True, 'controls': ['rate', 'pitch'], 'note': 'Free and offline, robotic quality.'},
        *_saved(),
    ]


def _edge(text: str, voice: str, out: Path, rate: int = 0, pitch: int = 0) -> None:
    import edge_tts
    try:
        asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice or settings.tts_voice, rate=f'{rate:+d}%', pitch=f'{pitch:+d}Hz').save(str(out)), 300))
    except ValueError as exc:
        raise PermanentError(f'Edge TTS rejected the request: {exc}') from exc
    except Exception as exc:
        raise RetryableError(f'Edge TTS is unreachable: {type(exc).__name__}: {str(exc)[:200]}') from exc


def _command(cmd: list[str], env: dict | None = None, stdin: str | None = None) -> None:
    done = subprocess.run(cmd, input=stdin, env={**os.environ, **(env or {})}, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900, creationflags=NO_WINDOW)
    if done.returncode:
        raise PermanentError(f'Narration command failed: {done.stderr.strip()[-300:]}')


def synthesize(text: str, provider: str = 'edge_tts', voice: str = '', rate: int | None = None, pitch: int | None = None, style: str = '', project_id: int | None = None) -> Path:
    """Read a text aloud. Left-out settings come from the voice settings; [pause 0.8] adds silence."""
    info = next((p for p in providers() if p['id'] == provider), None)
    if not info:
        raise PermanentError(f'Unknown narration provider: {provider}')
    if not info['available']:
        raise PermanentError(f"{info['name']} is not available on this computer. {info['note']}")
    own = app_settings.read('voice')
    how = (own.rate if rate is None else rate, own.pitch if pitch is None else pitch, style or own.style, project_id)
    pieces = PAUSE.split(pronounce(text))
    if len(pieces) == 1:
        return _speak(text and pieces[0], provider, voice, *how)
    parts, made = [], []
    try:
        for n in range(0, len(pieces), 2):
            gap = min(10.0, float(pieces[n + 1] or 0.6)) if n + 1 < len(pieces) else 0.0
            if re.search(r'\w', pieces[n]):
                made.append(_speak(pieces[n], provider, voice, *how))
                parts.append((made[-1], (duration_of(made[-1]) or 0) + gap))
            elif parts:
                parts[-1] = (parts[-1][0], parts[-1][1] + gap)
        if not parts:
            raise PermanentError('There is no text to narrate.')
        return join_with_gaps(parts)
    finally:
        for path in made:
            path.unlink(missing_ok=True)


def _speak(text: str, provider: str, voice: str, rate: int, pitch: int, style: str, project_id: int | None) -> Path:
    text = text.strip()
    if not text:
        raise PermanentError('There is no text to narrate.')
    out = AUDIO / f'narration_{uuid.uuid4().hex[:12]}.mp3'
    if provider == 'edge_tts':
        _edge(text, voice, out, rate, pitch)
    elif provider.startswith('service:'):
        from app.database.session import SessionLocal
        from app.production import services
        with SessionLocal() as db:
            p = services.get(db, int(provider[8:]), 'voice')
        out.write_bytes(services.speak(p, text, voice, rate, style, project_id))
    else:
        wav, txt = out.with_suffix('.wav'), out.with_suffix('.txt')
        try:
            if provider == 'windows_sapi':
                txt.write_text(text, encoding='utf-8')
                _command(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', SAPI_SCRIPT], {'YTAI_TTS_VOICE': voice, 'YTAI_TTS_RATE': str(max(-10, min(10, round(rate / 10)))), 'YTAI_TTS_OUT': str(wav), 'YTAI_TTS_TEXT': str(txt)})
            elif provider == 'piper':
                _command(['piper', '--model', os.environ['PIPER_VOICE_MODEL'], '--length_scale', f'{100 / (100 + rate):.3f}', '--output_file', str(wav)], stdin=' '.join(text.split()))
            else:
                _command(['espeak-ng', '-s', str(round(165 * (1 + rate / 100))), '-p', str(50 + max(-49, min(49, pitch))), '-w', str(wav), *(['-v', voice] if voice else []), '--stdin'], stdin=text)
            run_ffmpeg(['-i', str(wav), '-c:a', 'libmp3lame', '-b:a', '160k', str(out)])
        finally:
            wav.unlink(missing_ok=True)
            txt.unlink(missing_ok=True)
    if not out.is_file() or not out.stat().st_size:
        raise RetryableError('The narration provider returned no audio.')
    return out


def join_with_gaps(parts: list[tuple[Path, float]]) -> Path:
    """Join scene narrations, padding each one with silence to its scene length."""
    out = AUDIO / f'narration_full_{uuid.uuid4().hex[:12]}.mp3'
    args: list[str] = []
    for path, _ in parts:
        args += ['-i', str(path)]
    graph = ''.join(f'[{i}:a]aresample=48000,aformat=channel_layouts=mono,apad,atrim=0:{length},asetpts=N/SR/TB[p{i}];' for i, (_, length) in enumerate(parts))
    graph += ''.join(f'[p{i}]' for i in range(len(parts))) + f'concat=n={len(parts)}:v=0:a=1[a]'
    run_ffmpeg([*args, '-filter_complex', graph, '-map', '[a]', '-c:a', 'libmp3lame', '-b:a', '160k', str(out)])
    return out
