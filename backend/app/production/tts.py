"""Narration providers. Every call returns a new audio file inside application storage."""
from __future__ import annotations
import asyncio
import importlib.util
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from app.config import settings
from app.core.job_queue import PermanentError, RetryableError
from app.production.engine import AUDIO, NO_WINDOW, run_ffmpeg

SAPI_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "if($env:YTAI_TTS_VOICE){$s.SelectVoice($env:YTAI_TTS_VOICE)};$s.SetOutputToWaveFile($env:YTAI_TTS_OUT);"
    "$s.Speak([IO.File]::ReadAllText($env:YTAI_TTS_TEXT,[Text.Encoding]::UTF8));$s.Dispose()"
)


def providers() -> list[dict]:
    piper, model = shutil.which('piper'), os.getenv('PIPER_VOICE_MODEL', '')
    return [
        {'id': 'edge_tts', 'name': 'Microsoft Edge voices', 'available': 'edge_tts' in sys.modules or importlib.util.find_spec('edge_tts') is not None, 'local': False, 'note': 'Free, needs internet. Narration text is sent to Microsoft.'},
        {'id': 'piper', 'name': 'Piper (local neural)', 'available': bool(piper and Path(model).is_file()), 'local': True, 'note': 'Free and offline. Needs piper on PATH and PIPER_VOICE_MODEL set to an .onnx voice.'},
        {'id': 'windows_sapi', 'name': 'Windows built-in voices', 'available': sys.platform == 'win32', 'local': True, 'note': 'Free and offline, basic quality. Windows only.'},
        {'id': 'espeak', 'name': 'eSpeak NG', 'available': bool(shutil.which('espeak-ng')), 'local': True, 'note': 'Free and offline, robotic quality.'},
    ]


def _edge(text: str, voice: str, out: Path) -> None:
    import edge_tts
    try:
        asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice or settings.tts_voice).save(str(out)), 300))
    except ValueError as exc:
        raise PermanentError(f'Edge TTS rejected the request: {exc}') from exc
    except Exception as exc:
        raise RetryableError(f'Edge TTS is unreachable: {type(exc).__name__}: {str(exc)[:200]}') from exc


def _command(cmd: list[str], env: dict | None = None, stdin: str | None = None) -> None:
    done = subprocess.run(cmd, input=stdin, env={**os.environ, **(env or {})}, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900, creationflags=NO_WINDOW)
    if done.returncode:
        raise PermanentError(f'Narration command failed: {done.stderr.strip()[-300:]}')


def synthesize(text: str, provider: str = 'edge_tts', voice: str = '') -> Path:
    info = next((p for p in providers() if p['id'] == provider), None)
    if not info:
        raise PermanentError(f'Unknown narration provider: {provider}')
    if not info['available']:
        raise PermanentError(f"{info['name']} is not available on this computer. {info['note']}")
    text = text.strip()
    if not text:
        raise PermanentError('There is no text to narrate.')
    out = AUDIO / f'narration_{uuid.uuid4().hex[:12]}.mp3'
    if provider == 'edge_tts':
        _edge(text, voice, out)
    else:
        wav, txt = out.with_suffix('.wav'), out.with_suffix('.txt')
        try:
            if provider == 'windows_sapi':
                txt.write_text(text, encoding='utf-8')
                _command(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', SAPI_SCRIPT], {'YTAI_TTS_VOICE': voice, 'YTAI_TTS_OUT': str(wav), 'YTAI_TTS_TEXT': str(txt)})
            elif provider == 'piper':
                _command(['piper', '--model', os.environ['PIPER_VOICE_MODEL'], '--output_file', str(wav)], stdin=' '.join(text.split()))
            else:
                _command(['espeak-ng', '-w', str(wav), *(['-v', voice] if voice else []), '--stdin'], stdin=text)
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
