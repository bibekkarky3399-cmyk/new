"""Measured checks on a finished video. Nothing here is an opinion; each check reads the file."""
from __future__ import annotations
import re
from pathlib import Path
from app.production.engine import probe, run_ffmpeg


def _check(name: str, passed: bool, detail: str, blocking: bool = True) -> dict:
    return {"check": name, "passed": passed, "detail": detail, "blocking": blocking}


def inspect(path: Path, expected_seconds: float) -> list[dict]:
    meta = probe(path)
    kinds = {s.get("codec_type") for s in meta.get("streams", [])}
    duration = float(meta["format"]["duration"])
    args = ["-i", str(path), "-vf", "blackdetect=d=2:pix_th=0.10"]
    if "audio" in kinds:
        args += ["-af", "silencedetect=n=-50dB:d=4,ebur128=peak=true"]
    log = run_ffmpeg([*args, "-f", "null", "-"], total=duration)
    out = [_check("duration", abs(duration - expected_seconds) <= max(1, expected_seconds * .02), f"{duration:.1f}s, expected {expected_seconds:.1f}s")]
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)]
    out.append(_check("black_video", not black, "No black section over 2 seconds." if not black else "Black at " + ", ".join(f"{a:.0f}s to {b:.0f}s" for a, b in black[:5])))
    if "audio" not in kinds:
        return [*out, _check("audio_present", False, "The video has no audio track.")]
    quiet = [(float(end) - float(length), float(length)) for end, length in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", log)]
    out.append(_check("silence", not quiet, "No silence over 4 seconds." if not quiet else "Silence at " + ", ".join(f"{a:.0f}s ({n:.0f}s)" for a, n in quiet[:5]), False))
    loud, peak = re.findall(r"I:\s+(-?[\d.]+) LUFS", log), re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
    if loud:
        value = float(loud[-1])
        out.append(_check("loudness", -20 <= value <= -10, f"{value:.1f} LUFS. YouTube plays at about -14."))
    if peak:
        out.append(_check("clipping", float(peak[-1]) <= 0, f"True peak {peak[-1]} dBFS.", False))
    return out
