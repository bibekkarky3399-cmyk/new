"""The animation studio. 2D scenes are drawn here frame by frame; 3D scenes are rendered by Blender when it is installed."""
from __future__ import annotations
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Literal
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field
from app.core.job_queue import JobCancelled, PermanentError, check_cancelled, current_job, job_log, register_handler
from app.database.session import SessionLocal
from app.models.control import Animation
from app.models.production import MediaAsset
from app.production import engine, images, service, services

HEX = r"^#[0-9a-fA-F]{6}$"
Ease = Literal["linear", "smooth", "out", "bounce"]


class Key(BaseModel):
    """The state of an object at one moment. Left-out values keep moving between their neighbours."""
    t: float = Field(ge=0, le=300)
    x: float | None = Field(default=None, ge=-2, le=3)
    y: float | None = Field(default=None, ge=-2, le=3)
    scale: float | None = Field(default=None, ge=0, le=20)
    rotation: float | None = Field(default=None, ge=-3600, le=3600)
    opacity: float | None = Field(default=None, ge=0, le=1)
    value: float | None = None  # counters, bars and lines
    ease: Ease = "smooth"


class Shape(BaseModel):
    id: str = Field(default="", max_length=60)
    kind: Literal["text", "box", "circle", "line", "arrow", "image", "counter", "bar", "character"] = "text"
    text: str = Field(default="", max_length=400)
    asset_id: int | None = None
    x: float = 0.5  # centre, as a fraction of the frame
    y: float = 0.5
    width: float = Field(default=0.4, ge=0.002, le=3)
    height: float = Field(default=0.1, ge=0.002, le=3)
    size: float = Field(default=0.08, ge=0.01, le=0.6)
    color: str = Field(default="#ffffff", pattern=HEX)
    color2: str = Field(default="#ffc400", pattern=HEX)
    radius: float = Field(default=0.02, ge=0, le=0.5)
    scale: float = Field(default=1, ge=0, le=20)
    rotation: float = 0
    opacity: float = Field(default=1, ge=0, le=1)
    value: float = 1
    decimals: int = Field(default=0, ge=0, le=4)
    suffix: str = Field(default="", max_length=20)
    action: Literal["idle", "talk", "wave", "walk", "point"] = "idle"
    typing: bool = False  # text appears letter by letter
    start: float = Field(default=0, ge=0)
    end: float | None = Field(default=None, ge=0)
    fixed: bool = False  # ignores the camera, for captions and logos
    keys: list[Key] = Field(default_factory=list, max_length=60)


class CameraKey(BaseModel):
    t: float = Field(ge=0, le=300)
    x: float = Field(default=0.5, ge=-1, le=2)
    y: float = Field(default=0.5, ge=-1, le=2)
    zoom: float = Field(default=1, ge=0.2, le=10)
    ease: Ease = "smooth"


class Scene2D(BaseModel):
    format: Literal["landscape", "vertical", "square"] = "landscape"
    duration: float = Field(default=6, ge=0.5, le=300)
    fps: int = Field(default=30, ge=12, le=60)
    background: str = Field(default="#101828", pattern=HEX)
    background2: str = Field(default="#050913", pattern=HEX)
    shapes: list[Shape] = Field(default_factory=list, max_length=120)
    camera: list[CameraKey] = Field(default_factory=list, max_length=60)


class Solid(BaseModel):
    """An object of a 3D scene. Units are metres, angles are degrees."""
    id: str = Field(default="", max_length=60)
    kind: Literal["cube", "sphere", "cylinder", "cone", "torus", "plane", "text"] = "cube"
    text: str = Field(default="", max_length=200)
    location: tuple[float, float, float] = (0, 0, 0)
    rotation: tuple[float, float, float] = (0, 0, 0)
    scale: tuple[float, float, float] = (1, 1, 1)
    color: str = Field(default="#4f8cff", pattern=HEX)
    metallic: float = Field(default=0, ge=0, le=1)
    roughness: float = Field(default=0.5, ge=0, le=1)
    glow: float = Field(default=0, ge=0, le=50)
    glass: float = Field(default=0, ge=0, le=1)
    keys: list["SolidKey"] = Field(default_factory=list, max_length=60)


class SolidKey(BaseModel):
    t: float = Field(ge=0, le=300)
    location: tuple[float, float, float] | None = None
    rotation: tuple[float, float, float] | None = None
    scale: tuple[float, float, float] | None = None


class Light(BaseModel):
    kind: Literal["area", "sun", "point", "spot"] = "area"
    location: tuple[float, float, float] = (4, -4, 6)
    target: tuple[float, float, float] = (0, 0, 0)
    power: float = Field(default=800, ge=0, le=100_000)
    color: str = Field(default="#ffffff", pattern=HEX)
    size: float = Field(default=3, ge=0, le=50)


class Camera3D(BaseModel):
    t: float = Field(default=0, ge=0, le=300)
    location: tuple[float, float, float] = (7, -7, 5)
    target: tuple[float, float, float] = (0, 0, 0)
    lens: float = Field(default=45, ge=10, le=300)


class Scene3D(BaseModel):
    format: Literal["landscape", "vertical", "square"] = "landscape"
    duration: float = Field(default=4, ge=0.5, le=120)
    fps: int = Field(default=24, ge=12, le=60)
    background: str = Field(default="#101828", pattern=HEX)
    ambient: float = Field(default=0.6, ge=0, le=5)
    samples: int = Field(default=32, ge=1, le=512)
    renderer: Literal["eevee", "cycles"] = "eevee"  # eevee is fast and needs a graphics card; cycles is slower and works on any computer
    height: Literal[480, 720, 1080] = 720
    objects: list[Solid] = Field(default_factory=list, max_length=200)
    lights: list[Light] = Field(default_factory=lambda: [Light()], max_length=12)
    camera: list[Camera3D] = Field(default_factory=lambda: [Camera3D()], min_length=1, max_length=40)


Solid.model_rebuild()
MODELS = {"2d": Scene2D, "3d": Scene3D}


# ---------- 2D ----------
def eased(p: float, ease: str) -> float:
    if ease == "linear":
        return p
    if ease == "out":
        return 1 - (1 - p) ** 3
    if ease == "bounce":  # a small overshoot that settles
        return 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2
    return p * p * (3 - 2 * p)


def at(keys: list, name: str, t: float, default: float) -> float:
    rows = sorted((k for k in keys if getattr(k, name) is not None), key=lambda k: k.t)
    if not rows:
        return default
    if t <= rows[0].t:
        return getattr(rows[0], name)
    for a, b in zip(rows, rows[1:]):
        if t < b.t:
            return getattr(a, name) + (getattr(b, name) - getattr(a, name)) * eased((t - a.t) / (b.t - a.t), b.ease)
    return getattr(rows[-1], name)


@lru_cache(maxsize=256)
def _text(text: str, width: int, size: int, color: str) -> Image.Image:
    return images.text_overlay(text, max(10, width), max(8, size), color)


def _character(size: int, color: str, skin: str, action: str, t: float) -> Image.Image:
    """An original flat figure. Poses come from the action and the time."""
    s, im = size / 100, Image.new("RGBA", (size, round(size * 1.8)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    p = lambda x, y: (x * s, y * s)
    swing = math.sin(t * 7) if action == "walk" else 0
    bob = abs(math.cos(t * 7)) * 3 if action == "walk" else math.sin(t * 2) * 1.2
    limb = lambda a, b, c, w: (d.line([p(*a), p(*b)], fill=c, width=max(2, round(w * s))), d.ellipse([(b[0] - w / 2) * s, (b[1] - w / 2) * s, (b[0] + w / 2) * s, (b[1] + w / 2) * s], fill=c))
    dark = "#243044"
    for side in (-1, 1):  # legs
        limb((50 + side * 9, 118 - bob), (50 + side * 9 + side * swing * 16, 168), dark, 13)
    arms = {"wave": ((22, 92), (86, 40 + math.sin(t * 9) * 9)), "point": ((24, 104), (97, 74)), "talk": ((26, 100 + math.sin(t * 5) * 4), (76, 88 + math.sin(t * 6 + 1) * 7))}.get(action, ((24 - swing * 12, 106), (76 + swing * 12, 106)))
    limb((36, 72 - bob), arms[0], color, 11)
    limb((64, 72 - bob), arms[1], color, 11)
    d.rounded_rectangle([*p(32, 60 - bob), *p(68, 122 - bob)], radius=14 * s, fill=color)
    d.ellipse([*p(30, 14 - bob), *p(70, 56 - bob)], fill=skin)
    d.pieslice([*p(29, 10 - bob), *p(71, 52 - bob)], 180, 360, fill=dark)
    blink = (t % 3.4) < 0.12
    for x in (43, 57):
        d.ellipse([*p(x - 2.3, (36 if blink else 34) - bob), *p(x + 2.3, (37 if blink else 39) - bob)], fill="#111827")
    mouth = (2 + abs(math.sin(t * 13)) * 5) if action == "talk" else 1.5
    d.ellipse([*p(45, 45 - bob), *p(55, 45 + mouth - bob)], fill="#7f1d1d")
    return im


def _sprite(shape: Shape, w: int, h: int, zoom: float, t: float, media: dict) -> Image.Image | None:
    scale = at(shape.keys, "scale", t, shape.scale) * zoom
    value = at(shape.keys, "value", t, shape.value)
    if scale <= 0.002:
        return None
    sw, sh = max(1, round(shape.width * w * scale)), max(1, round(shape.height * h * scale))
    if max(sw, sh) > 12_000:
        raise PermanentError(f"“{shape.id or shape.kind}” becomes too large. Reduce its size, scale or the camera zoom.")
    if shape.kind in ("text", "counter"):
        text = shape.text
        if shape.kind == "counter":
            text = f"{shape.text}{value:,.{shape.decimals}f}{shape.suffix}"
        elif shape.typing:
            text = text[: max(0, int((t - shape.start) * 22))]
        return _text(text, sw, round(shape.size * h * scale), shape.color) if text.strip() else None
    if shape.kind == "image":
        source = media.get(shape.asset_id)
        return source.resize((sw, max(1, round(source.height * sw / source.width))), Image.Resampling.BILINEAR) if source else None
    if shape.kind == "character":
        return _character(max(20, round(shape.size * h * 2 * scale)), shape.color, shape.color2, shape.action, t)
    if shape.kind in ("line", "arrow"):
        length, thick = max(1, round(sw * max(0, min(1, value)))), max(2, round(shape.size * h * scale * 0.12))
        im = Image.new("RGBA", (sw, thick * 5), (0, 0, 0, 0))
        d, mid = ImageDraw.Draw(im), thick * 2.5
        head = thick * 3 if shape.kind == "arrow" and length > thick * 4 else 0
        d.line([(0, mid), (length - head, mid)], fill=shape.color, width=thick)
        if head:
            d.polygon([(length - head, mid - thick * 1.8), (length, mid), (length - head, mid + thick * 1.8)], fill=shape.color)
        return im
    im = Image.new("RGBA", (sw * 2, sh * 2), (0, 0, 0, 0))  # drawn at twice the size for clean edges
    d = ImageDraw.Draw(im)
    if shape.kind == "circle":
        d.ellipse([0, 0, sw * 2 - 1, sh * 2 - 1], fill=shape.color)
    else:
        r = round(shape.radius * h * scale * 2)
        d.rounded_rectangle([0, 0, sw * 2 - 1, sh * 2 - 1], radius=min(r, sw, sh), fill=shape.color)
        if shape.kind == "bar" and value > 0:
            tall = shape.height > shape.width
            part = [0, round(sh * 2 * (1 - min(1, value))), sw * 2 - 1, sh * 2 - 1] if tall else [0, 0, max(1, round(sw * 2 * min(1, value))) - 1, sh * 2 - 1]
            d.rounded_rectangle(part, radius=min(r, max(0, (part[2] - part[0]) // 2), max(0, (part[3] - part[1]) // 2)), fill=shape.color2)
    return im.resize((sw, sh), Image.Resampling.BILINEAR)


def frame(s: Scene2D, t: float, size: tuple[int, int], media: dict, backdrop: Image.Image) -> Image.Image:
    w, h = size
    im = backdrop.copy()
    zoom, cx, cy = (at(s.camera, k, t, d) for k, d in (("zoom", 1), ("x", 0.5), ("y", 0.5)))
    for shape in s.shapes:
        if t < shape.start or (shape.end is not None and t > shape.end):
            continue
        alpha = at(shape.keys, "opacity", t, shape.opacity)
        if alpha <= 0.004:
            continue
        z = 1 if shape.fixed else zoom
        part = _sprite(shape, w, h, z, t, media)
        if part is None:
            continue
        if turn := at(shape.keys, "rotation", t, shape.rotation):
            part = part.rotate(-turn, Image.Resampling.BICUBIC, expand=True)
        if alpha < 1:
            part = part.copy()
            part.putalpha(part.getchannel("A").point(lambda v: round(v * alpha)))
        x, y = at(shape.keys, "x", t, shape.x), at(shape.keys, "y", t, shape.y)
        if not shape.fixed:
            x, y = (x - cx) * zoom + 0.5, (y - cy) * zoom + 0.5
        left, top = round(x * w - part.width / 2), round(y * h - part.height / 2)
        im.paste(part, (left, top), part)
    return im


def _backdrop(s: Scene2D, size: tuple[int, int]) -> Image.Image:
    from PIL import ImageOps
    return ImageOps.colorize(Image.linear_gradient("L").resize(size), s.background, s.background2)


def _media(db, s: Scene2D) -> dict:
    out = {}
    for i in {x.asset_id for x in s.shapes if x.kind == "image" and x.asset_id}:
        a = db.get(MediaAsset, i)
        if not a or a.media_type != "image":
            raise PermanentError("A picture used in this animation is no longer in the library.")
        with Image.open(engine.storage_path(a.path)) as im:
            out[i] = im.convert("RGBA")
    return out


def still(db, row: Animation, t: float) -> Image.Image:
    """One frame at half size, for the editor preview."""
    s = Scene2D.model_validate(row.spec_json)
    size = tuple(v // 2 for v in engine.frame_size(s.format, 1080))
    return frame(s, min(t, s.duration), size, _media(db, s), _backdrop(s, size))


def _encode(size: tuple[int, int], fps: int, out: Path, frames, total: int, progress) -> None:
    cmd = [engine.tool("ffmpeg"), "-y", "-hide_banner", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, creationflags=engine.NO_WINDOW)
        try:
            for n, im in enumerate(frames, 1):
                proc.stdin.write(im.convert("RGB").tobytes())
                if n % 10 == 0:
                    check_cancelled()
                    progress(n / total)
            proc.stdin.close()
            proc.wait(timeout=300)
        except OSError:
            proc.wait(timeout=30)  # FFmpeg stopped early; its own message is reported below
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        if proc.returncode:
            err.seek(0)
            raise PermanentError(f"FFmpeg failed: {err.read().decode('utf-8', 'replace').strip()[-500:]}")


# ---------- 3D ----------
def blender_path() -> str:
    """The Blender program, or an empty string."""
    if (own := os.getenv("BLENDER_PATH", "").strip()) and Path(own).is_file():
        return own
    if found := shutil.which("blender"):
        return found
    if sys.platform == "win32":
        homes = sorted(Path(os.getenv("ProgramFiles", "C:/Program Files")).glob("Blender Foundation/Blender */blender.exe"), reverse=True)
        return str(homes[0]) if homes else ""
    return ""


def _render_3d(s: Scene3D, out: Path, progress) -> None:
    program = blender_path()
    if not program:
        raise PermanentError("3D scenes need Blender, which is free. Install it from blender.org, or set BLENDER_PATH in .env. 2D animations work without it.")
    size, total = engine.frame_size(s.format, s.height), max(1, round(s.duration * s.fps))
    with tempfile.TemporaryDirectory(dir=engine.CACHE) as raw:
        work = Path(raw)
        (work / "scene.json").write_text(json.dumps({**s.model_dump(), "width": size[0], "pixels_high": size[1], "out": str(work / "f_")}), encoding="utf-8")
        script = Path(__file__).with_name("blender_scene.py")
        cmd = [program, "-b", "--factory-startup", "--python-exit-code", "3", "-P", str(script), "--", str(work / "scene.json")]
        with (work / "log.txt").open("wb") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, creationflags=engine.NO_WINDOW)
            until = time.monotonic() + 7200
            try:
                while proc.poll() is None:
                    check_cancelled()
                    progress(len(list(work.glob("f_*.png"))) / total * 0.95)
                    if time.monotonic() > until:
                        raise PermanentError("Blender took longer than two hours.")
                    time.sleep(0.5)
            except BaseException:
                proc.kill()
                proc.wait()
                raise
        if proc.returncode or len(list(work.glob("f_*.png"))) < total:
            raise PermanentError(f"Blender stopped: {(work / 'log.txt').read_text(encoding='utf-8', errors='replace').strip()[-600:]}")
        engine.run_ffmpeg(["-framerate", str(s.fps), "-start_number", "1", "-i", str(work / "f_%04d.png"), "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)])


def job(payload: dict) -> dict:
    animation_id, started = int(payload["animation_id"]), time.monotonic()

    def put(**values) -> None:
        with SessionLocal.begin() as db:
            if row := db.get(Animation, animation_id):
                for k, v in values.items():
                    setattr(row, k, v)

    def progress(f: float) -> None:
        put(progress=min(99, int(f * 100)))
        if ctx := current_job():
            ctx.progress(min(99, int(f * 100)), "Rendering animation")

    out = engine.MEDIA / f"animation_{uuid.uuid4().hex[:12]}.mp4"
    partial = out.with_suffix(".part.mp4")
    try:
        with SessionLocal() as db:
            row = db.get(Animation, animation_id)
            if not row:
                raise PermanentError("The animation was deleted.")
            title, kind, project_id = row.title, row.engine, row.project_id
            s = MODELS[kind].model_validate(row.spec_json)
            put(status="rendering", progress=0, error="")
            media = _media(db, s) if kind == "2d" else {}
            used = [db.get(MediaAsset, i) for i in media]
            clear, credit = all(not engine.asset_problem(a) for a in used), "; ".join(dict.fromkeys(a.attribution for a in used if a.attribution))
            sources, ai = "; ".join(dict.fromkeys(a.source_url for a in used if a.source_url)), any(a.ai_generated for a in used)
        if kind == "2d":
            size, total = engine.frame_size(s.format, 1080), max(1, round(s.duration * s.fps))
            back = _backdrop(s, size)
            _encode(size, s.fps, partial, (frame(s, n / s.fps, size, media, back) for n in range(total)), total, progress)
        else:
            _render_3d(s, partial, progress)
        check = engine.validate_output(partial, engine.frame_size(s.format, 1080 if kind == "2d" else s.height), s.duration, False, False)
        if not check["passed"]:
            raise PermanentError("The animation failed its check: " + " ".join(check["problems"]))
        partial.replace(out)
        with SessionLocal() as db:
            basis = f"Original {kind.upper()} animation made in this studio" + (f" with: {', '.join(a.name for a in used)}." if used else ". No third-party material.")
            asset = service.register_asset(db, f"Animation: {title}", out, "video", "permission_granted" if clear else "unverified", basis, sources[:2000], credit[:2000], clear)
            asset.ai_generated, asset.meta_json = ai, {"animation_id": animation_id}
            db.commit()
            put(status="completed", progress=100, asset_id=asset.id)
            services.record("animation", "Blender" if kind == "3d" else "Studio", s.duration, "seconds", 0.0, time.monotonic() - started, project_id)
            job_log(f"Animation ready: {out.name}")
            return {"animation_id": animation_id, "asset_id": asset.id}
    except JobCancelled:
        put(status="cancelled", error="Cancelled by owner.")
        raise
    except Exception as exc:
        put(status="failed", error=str(exc)[:2000])
        raise
    finally:
        partial.unlink(missing_ok=True)


def on_stale(payload: dict, final: bool) -> None:
    with SessionLocal.begin() as db:
        row = db.get(Animation, int(payload["animation_id"]))
        if row and row.status in ("queued", "rendering"):
            row.status = "cancelled" if payload.get("_cancelled") else "failed" if final else "queued"
            row.error = "" if row.status == "queued" else "Cancelled by owner." if row.status == "cancelled" else "Interrupted by an application restart."


register_handler("animation_render", job, lane="media", on_stale=on_stale)


# ---------- starting points ----------
def pop(t: float, **extra) -> list[Key]:
    return [Key(t=t, scale=0, opacity=0), Key(t=t + 0.6, scale=1, opacity=1, ease="bounce", **extra)]


def rise(t: float, y: float) -> list[Key]:
    return [Key(t=t, y=y + 0.06, opacity=0), Key(t=t + 0.6, y=y, opacity=1, ease="out")]


def build(fmt: str, seconds: float, layout: str, heading: str, text: str = "", items: list[dict] | None = None, number: float | None = None, unit: str = "") -> dict:
    """A complete, editable 2D scene in one of five layouts, in the owner's brand colours."""
    from app.core import app_settings
    brand, wide, items = app_settings.read("brand"), fmt == "landscape", items or []
    accent, soft, ink = brand.primary, "#cbd5e1", "#ffffff"
    k = seconds / 6  # the pace follows the length
    shapes: list[Shape] = []
    head = lambda y=0.12, size=0.07: Shape(id="title", text=heading, y=y, width=0.9, size=size, color=ink, keys=rise(0, y))
    if layout == "title":
        shapes = [Shape(id="bar", kind="box", x=0.5, y=0.33, width=0.14, height=0.012, color=accent, keys=pop(0.1)), Shape(id="title", text=heading, width=0.86, size=0.12, color=ink, keys=rise(0.3 * k, 0.5))]
        if text:
            shapes.append(Shape(id="sub", text=text, y=0.74, width=0.8, size=0.055, color=soft, keys=rise(0.9 * k, 0.74)))
    elif layout == "chart":
        top, step = max([x["value"] or 0 for x in items] + [0]) or 1, 0.72 / max(1, len(items))
        shapes = [head()]
        for n, x in enumerate(items):
            y, t = 0.25 + step * (n + 0.5), (0.3 + n * 0.3) * k
            shapes += [Shape(id=f"label-{n}", text=x["label"], x=0.15, y=y, width=0.25, size=min(0.055, step * 0.4), color=ink, keys=rise(t, y)), Shape(id=f"bar-{n}", kind="bar", x=0.55, y=y, width=0.5, height=step * 0.5, color="#26324a", color2=accent, value=0, keys=[Key(t=t, value=0), Key(t=t + 1.2 * k, value=x["value"] / top, ease="out")]),
                       Shape(id=f"value-{n}", kind="counter", x=0.9, y=y, width=0.17, size=min(0.055, step * 0.4), color=accent, value=0, decimals=0 if float(x["value"]).is_integer() else 1, suffix=unit, keys=[Key(t=t, value=0), Key(t=t + 1.2 * k, value=x["value"], ease="out")])]
    elif layout == "counter":
        value = number or 0
        shapes = [Shape(id="number", kind="counter", y=0.42, width=0.95, size=0.24, color=accent, value=0, decimals=0 if float(value).is_integer() else 1, suffix=unit, keys=[Key(t=0.3 * k, value=0), Key(t=3 * k, value=value, ease="out")]), Shape(id="label", text=heading, y=0.72, width=0.85, size=0.06, color=ink, keys=rise(0.8 * k, 0.72))]
    elif layout == "timeline":
        shapes = [head(), Shape(id="line", kind="line", x=0.5, y=0.55, width=0.88, size=0.05, color="#4f8cff", value=0, keys=[Key(t=0.2, value=0), Key(t=0.65 * seconds, value=1, ease="linear")])]
        gap = 0.88 / max(1, len(items))
        for n, x in enumerate(items):
            cx, t = 0.06 + gap * (n + 0.5), 0.2 + 0.65 * seconds * (n + 0.5) / len(items) - 0.2
            shapes += [Shape(id=f"dot-{n}", kind="circle", x=cx, y=0.55, width=0.035 if wide else 0.055, height=0.062 if wide else 0.031, color=accent, keys=pop(t)), Shape(id=f"label-{n}", text=x["label"], x=cx, y=0.42, width=gap * 0.95, size=0.07 if wide else 0.045, color=ink, keys=rise(t, 0.42))]
            if x.get("detail"):
                shapes.append(Shape(id=f"detail-{n}", text=x["detail"], x=cx, y=0.69, width=gap * 0.92, size=0.045 if wide else 0.03, color=soft, keys=rise(t + 0.2, 0.69)))
    else:
        spot = dict(x=0.65, y=0.42, width=0.56, height=0.4) if wide else dict(x=0.5, y=0.28, width=0.86, height=0.26)
        shapes = [Shape(id="guide", kind="character", x=0.22 if wide else 0.5, y=0.62 if wide else 0.7, size=0.24 if wide else 0.17, color="#2563eb", color2="#c98a5b", action="talk", keys=[Key(t=0, x=-0.2), Key(t=1, x=0.22 if wide else 0.5, ease="out")]), Shape(id="card", kind="box", **spot, color="#1e293b", keys=pop(0.8)),
                  Shape(id="point", text=heading if not text else f"{heading}\n{text}", x=spot["x"], y=spot["y"], width=spot["width"] - 0.06, size=0.06 if wide else 0.04, color=ink, typing=True, start=1.2)]
    return Scene2D(format=fmt, duration=seconds, background=brand.background, background2="#1b2540", shapes=shapes, camera=[CameraKey(t=0), CameraKey(t=seconds, zoom=1.05, ease="linear")]).model_dump()


def templates(fmt: str = "landscape") -> dict[str, dict]:
    """Complete, editable scenes. Every one renders as it is; the words and figures are examples to replace."""
    two = lambda name, *args, **extra: {"name": name, "engine": "2d", "spec": build(fmt, *args, **extra)}
    return {
        "title": two("Title reveal", 4, "title", "Your title here", "A short second line"),
        "chart": two("Bar chart", 6, "chart", "Example chart: replace the figures", items=[{"label": "First", "value": 90}, {"label": "Second", "value": 65}, {"label": "Third", "value": 35}]),
        "counter": two("Counting number", 5, "counter", "what this number counts", number=1000),
        "timeline": two("Timeline", 6, "timeline", "What happened when", items=[{"label": "Step 1", "detail": "First event"}, {"label": "Step 2", "detail": "Second event"}, {"label": "Step 3", "detail": "Third event"}]),
        "explainer": two("Explainer with a character", 7, "explainer", "One clear idea in a short sentence."),
        "3d_title": {"name": "3D title", "engine": "3d", "spec": Scene3D(format=fmt, objects=[Solid(id="title", kind="text", text="YOUR TITLE", rotation=(90, 0, 0), color="#ffc400", metallic=0.6, roughness=0.3, keys=[SolidKey(t=0, rotation=(90, 0, -35)), SolidKey(t=3, rotation=(90, 0, 0))]), Solid(id="floor", kind="plane", location=(0, 0, -0.6), scale=(20, 20, 1), color="#1b2436", roughness=0.3)], camera=[Camera3D(t=0, location=(3, -9, 2.5)), Camera3D(t=4, location=(-1, -8, 1.5))]).model_dump()},
        "3d_objects": {"name": "3D objects and orbit", "engine": "3d", "spec": Scene3D(format=fmt, objects=[Solid(id="cube", kind="cube", location=(-1.8, 0, 0.5), color="#4f8cff", keys=[SolidKey(t=0, rotation=(0, 0, 0)), SolidKey(t=4, rotation=(0, 0, 180))]), Solid(id="ball", kind="sphere", location=(0.6, 0, 0.6), color="#ef4444", metallic=0.2, roughness=0.15), Solid(id="ring", kind="torus", location=(2.6, 0, 0.6), rotation=(60, 0, 0), color="#ffc400", metallic=0.9, roughness=0.25), Solid(id="floor", kind="plane", location=(0, 0, -0.5), scale=(20, 20, 1), color="#1b2436")], camera=[Camera3D(t=0, location=(6, -6, 3)), Camera3D(t=4, location=(-4, -7, 4))]).model_dump()},
    }
