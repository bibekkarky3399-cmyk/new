"""The voice studio: narration kept sentence by sentence, joined, levelled and checked."""
from __future__ import annotations
import hashlib
import json
import re
import uuid
from pathlib import Path
from sqlalchemy.orm import Session
from app.core import app_settings
from app.core.job_queue import PermanentError, current_job, job_log, register_handler
from app.database.session import SessionLocal
from app.models.control import VoiceTrack
from app.models.production import MediaAsset, ProductionProject
from app.production import engine, service, tts
from app.production.schemas import Timeline


def sentences(text: str) -> list[str]:
    """Split narration at sentence ends (including the Devanagari danda) without breaking initials and decimals."""
    pieces = re.split(r"(?<=[.!?।])([\"'”’)]*)\s+(?=[\"'“‘(\[]?[^\sa-z])", " ".join((text or "").split()))
    parts = [a + b for a, b in zip(pieces[::2], [*pieces[1::2], ""])]
    out: list[str] = []
    for part in parts:
        if out and (re.search(r"(?:\b[A-Z]|\b(?:Mr|Mrs|Ms|Dr|St|No|vs|Prof|Gen|Lt|Col))\.$", out[-1]) or len(part) < 2):
            out[-1] += " " + part
        elif part.strip():
            out.append(part.strip())
    return out


def line(text: str, scene: int | None, gap: float) -> dict:
    return {"id": uuid.uuid4().hex[:10], "scene": scene, "text": text, "gap": gap, "voice": "", "rate": None, "pitch": None, "style": "", "path": "", "key": "", "seconds": 0}


def lines_from(texts: list[tuple[int | None, str]]) -> list[dict]:
    own, out = app_settings.read("voice"), []
    for scene, text in texts:
        found = sentences(text)
        out += [line(s, scene, own.paragraph_gap if n == len(found) - 1 else own.sentence_gap) for n, s in enumerate(found)]
    if not out:
        raise PermanentError("There is no text to narrate.")
    return out


def _how(track: VoiceTrack, x: dict) -> dict:
    s = track.settings_json or {}
    return {"voice": x.get("voice") or track.voice, "rate": x["rate"] if x.get("rate") is not None else s.get("rate"), "pitch": x["pitch"] if x.get("pitch") is not None else s.get("pitch"), "style": x.get("style") or s.get("style", "")}


def key_of(track: VoiceTrack, x: dict) -> str:
    return hashlib.sha256(json.dumps([track.provider, tts.pronounce(x["text"]), _how(track, x), x.get("take", 0), app_settings.read("voice").model_dump(include={"rate", "pitch", "style"})], sort_keys=True).encode()).hexdigest()[:24]


def ready(track: VoiceTrack, x: dict) -> bool:
    return bool(x.get("path")) and x.get("key") == key_of(track, x) and Path(x["path"]).is_file()


def view(track: VoiceTrack, full: bool = True) -> dict:
    lines = track.lines_json or []
    data = {"id": track.id, "project_id": track.project_id, "title": track.title, "provider": track.provider, "voice": track.voice, "settings": track.settings_json or {}, "asset_id": track.asset_id, "lines_total": len(lines), "lines_ready": sum(ready(track, x) for x in lines),
            "seconds": round(sum(x["seconds"] + x["gap"] for x in lines if x.get("seconds")), 1), "updated_at": track.updated_at.isoformat()}
    return {**data, "lines": [{**{k: v for k, v in x.items() if k not in ("path", "key")}, "ready": ready(track, x)} for x in lines]} if full else data


def record(db: Session, track: VoiceTrack, only: str = "") -> int:
    """Record every line whose text or settings changed. Finished lines are saved one by one, so a restart continues."""
    lines, made = [dict(x) for x in track.lines_json], 0
    todo = [x for x in lines if (not only or x["id"] == only) and not ready(track, x)]
    for n, x in enumerate(todo, 1):
        if ctx := current_job():
            ctx.progress(round(n / len(todo) * 85), f"Recording sentence {n} of {len(todo)}")
        path = tts.synthesize(x["text"], track.provider, project_id=track.project_id, **_how(track, x))
        old, x["path"], x["key"] = x["path"], str(path), key_of(track, x)
        x["seconds"] = engine.duration_of(path) or 0
        track.lines_json = [dict(v) for v in lines]
        db.commit()
        made += 1
        if old and Path(old).name.startswith("narration_"):
            Path(old).unlink(missing_ok=True)
    return made


def merge(db: Session, track: VoiceTrack) -> MediaAsset:
    """Join the sentences with their gaps, without the silence each recording brings along, at an even level."""
    lines = track.lines_json
    if missing := [n for n, x in enumerate(lines, 1) if not ready(track, x)]:
        raise PermanentError(f"Sentence {missing[0]} is not recorded yet.")
    out = engine.AUDIO / f"narration_track_{uuid.uuid4().hex[:12]}.mp3"
    args, graph = [], ""
    for n, x in enumerate(lines):
        args += ["-i", x["path"]]
        trim = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03"
        graph += f"[{n}:a]aresample=48000,aformat=channel_layouts=mono,{trim},areverse,{trim},areverse,apad=pad_dur={x['gap']}[l{n}];"
    level = ",loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000" if app_settings.read("voice").normalize else ""
    graph += "".join(f"[l{n}]" for n in range(len(lines))) + f"concat=n={len(lines)}:v=0:a=1{level}[a]"
    # A long script would pass the command-line limit of Windows, so the graph goes into a file.
    script = engine.CACHE / f"{out.stem}.txt"
    script.write_text(graph, encoding="utf-8")
    try:
        engine.run_ffmpeg([*args, engine.graph_option(engine.tool("ffmpeg")), str(script), "-map", "[a]", "-c:a", "libmp3lame", "-b:a", "192k", str(out)])
    finally:
        script.unlink(missing_ok=True)
    asset = service.register_asset(db, f"Narration: {track.title}", out, "audio", "permission_granted", f"Generated with {track.provider} from this studio's own script. Confirm that the voice provider's terms allow your use, then approve.")
    asset.meta_json = {"voice_track_id": track.id}
    track.asset_id = asset.id
    db.commit()
    return asset


def apply(db: Session, track: VoiceTrack) -> dict:
    """Use the track in its project: scene lengths follow the recorded sentences."""
    project = db.get(ProductionProject, track.project_id or 0)
    asset = db.get(MediaAsset, track.asset_id or 0)
    if not project or not asset:
        raise PermanentError("Record and join the track first, and make it from a project.")
    t = Timeline.model_validate(project.timeline_json or {})
    spoken = {n: " ".join(x["text"] for x in track.lines_json if x["scene"] == n) for n in {x["scene"] for x in track.lines_json}}
    if any(" ".join(s.narration.split()) != spoken.get(n, "") for n, s in enumerate(t.scenes)):
        raise PermanentError("The project's narration text is different from this track. Make a new track from the project, or change its script.")
    total, lengths = sum(x["seconds"] + x["gap"] for x in track.lines_json), {}
    for x in track.lines_json:
        lengths[x["scene"]] = lengths.get(x["scene"], 0) + x["seconds"] + x["gap"]
    # Trimmed silence makes the joined file a little shorter than its parts, so lengths are scaled to the real file.
    scale = (asset.duration or total) / total
    for n, s in enumerate(t.scenes):
        s.duration = round(min(600, max(0.5, lengths.get(n, 0) * scale)), 3) if n in lengths else s.duration
    if any(n not in lengths for n in range(len(t.scenes))):
        raise PermanentError("Some scenes have no narration. Give each scene a sentence, or place the audio by hand in the editor.")
    t.narration_path, t.narration_approved = asset.path, asset.approved
    project.timeline_json = t.model_dump()
    db.commit()
    return {"project_id": project.id, "scenes": len(t.scenes), "seconds": round(sum(s.duration for s in t.scenes), 1)}


def job(payload: dict) -> dict:
    with SessionLocal() as db:
        track = db.get(VoiceTrack, int(payload["track_id"]))
        if not track:
            raise PermanentError("The voice track was deleted.")
        made = record(db, track, payload.get("line_id", ""))
        job_log(f"{made} sentences recorded.")
        result = {"track_id": track.id, "recorded": made}
        if payload.get("merge") and all(ready(track, x) for x in track.lines_json):
            result["asset_id"] = merge(db, track).id
        return result


register_handler("voice_track", job, lane="ai")


# ---------- checking and cleaning ----------
def inspect(path: Path) -> dict:
    """Measured facts about a recording, and what they mean for a listener."""
    log = engine.run_ffmpeg(["-i", str(path), "-af", "silencedetect=noise=-45dB:d=0.7,astats=metadata=0:measure_perchannel=none,loudnorm=print_format=json", "-f", "null", "-"], timeout=600)
    seconds = engine.duration_of(path) or 0
    gaps = [(float(a), float(b)) for a, b in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", log)]
    number = lambda name: next((float(x) for x in re.findall(rf"{name}: (-?[\d.]+)", log)), None)
    loud = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    level, peak, floor = float(loud["input_i"]) if loud["input_i"] != "-inf" else None, number("Peak level dB"), number("Noise floor dB")
    long = [(round(end - length, 1), round(length, 1)) for end, length in gaps if length >= 1.5 and end < seconds - 0.1]
    problems = []
    if level is None:
        problems.append("The recording is silent.")
    elif level < -28:
        problems.append(f"The voice is quiet ({level:.0f} LUFS). Even out the volume.")
    if peak is not None and peak > -0.1:
        problems.append("The loudest moments reach the limit and may crackle.")
    if long:
        problems.append(f"{len(long)} gaps are longer than 1.5 seconds, the first at {long[0][0]} seconds.")
    if floor is not None and floor > -45 and level is not None:
        problems.append(f"There is constant background noise (about {floor:.0f} dB).")
    return {"seconds": seconds, "loudness_lufs": level, "peak_db": peak, "noise_floor_db": floor, "silences": [{"at": round(e - d, 2), "seconds": round(d, 2)} for e, d in gaps][:100], "problems": problems}


def clean(db: Session, asset: MediaAsset, denoise: bool, shorten: bool, normalize: bool) -> MediaAsset:
    """A cleaned copy. The original stays, and the copy needs its own approval when the original had none."""
    steps = [x for on, x in ((denoise, "highpass=f=70,afftdn=nf=-25"), (shorten, "silenceremove=stop_periods=-1:stop_duration=0.7:stop_threshold=-45dB"), (normalize, "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000")) if on]
    if asset.media_type != "audio" or not steps:
        raise PermanentError("Choose an audio file and at least one improvement.")
    out = engine.AUDIO / f"narration_clean_{uuid.uuid4().hex[:12]}.mp3"
    engine.run_ffmpeg(["-i", str(engine.storage_path(asset.path)), "-af", ",".join(steps), "-c:a", "libmp3lame", "-b:a", "192k", str(out)])
    return child(db, asset, out, f"{asset.name} (cleaned)", {"steps": steps})


def child(db: Session, parent: MediaAsset, path: Path, name: str, meta: dict, kind: str = "") -> MediaAsset:
    """A changed copy of a file carries the rights record of its original."""
    row = service.register_asset(db, name, path, kind or parent.media_type, parent.rights_status, parent.rights_basis, parent.source_url, parent.attribution, parent.approved)
    for k in ("creator", "license", "license_expires", "commercial_use", "proof", "ai_generated", "realistic"):
        setattr(row, k, getattr(parent, k))
    row.parent_id, row.meta_json = parent.id, meta
    db.commit()
    return row
