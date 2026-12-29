"""The image and thumbnail studios: generation, editing, layered designs and measured readability."""
from __future__ import annotations
import importlib.util
import io
import uuid
from typing import Literal
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps, ImageStat
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core import app_settings
from app.core.job_queue import PermanentError, register_handler
from app.database.session import SessionLocal
from app.models.control import ThumbnailDesign
from app.models.production import MediaAsset
from app.production import engine, images, service, services
from app.production.voice import child

SIZES = {"16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024), "4:3": (1152, 896), "3:4": (896, 1152)}
Hexed = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")


class ImageRequest(BaseModel):
    provider_id: int
    prompt: str = Field(min_length=3, max_length=4000)
    negative: str = Field(default="", max_length=2000)
    aspect: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = "16:9"
    count: int = Field(default=1, ge=1, le=6)
    seed: int | None = Field(default=None, ge=0, le=2**31)
    reference_asset_id: int | None = None
    strength: float = Field(default=0.55, ge=0.05, le=1)
    realistic: bool = True  # treated as realistic until the owner says otherwise, so the disclosure question is asked
    project_id: int | None = None


def open_image(db: Session, asset_id: int) -> tuple[MediaAsset, Image.Image]:
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.media_type != "image":
        raise PermanentError("Choose a picture from the library.")
    with Image.open(engine.storage_path(asset.path)) as im:
        return asset, ImageOps.exif_transpose(im).convert("RGBA")


def generate_job(payload: dict) -> dict:
    r = ImageRequest.model_validate(payload["request"])
    made = []
    with SessionLocal() as db:
        p, reference = services.get(db, r.provider_id, "image"), b""
        if r.reference_asset_id:
            source, im = open_image(db, r.reference_asset_id)
            if not source.approved:
                raise PermanentError("The reference picture has no approved rights. Approve it in the library first.")
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "PNG")
            reference = buf.getvalue()
        for n in range(r.count):
            raw, seed = services.make_image(p, r.prompt, r.negative, *SIZES[r.aspect], None if r.seed is None else r.seed + n, reference, r.strength, r.project_id)
            path = engine.MEDIA / f"generated_{uuid.uuid4().hex[:12]}.png"
            try:
                with Image.open(io.BytesIO(raw)) as im:
                    im.convert("RGB").save(path)
            except OSError as exc:
                raise PermanentError(f"{p.name} did not return a picture.") from exc
            row = service.register_asset(db, r.prompt[:120], path, "image", rights_basis=f"Generated with {p.name}{f' ({p.model})' if p.model else ''}. Confirm that its terms allow commercial use, then approve.")
            row.ai_generated, row.realistic, row.creator, row.parent_id = True, r.realistic, f"AI-generated with {p.name}", r.reference_asset_id
            row.meta_json = {**r.model_dump(), "seed": seed, "provider": p.name, "model": p.model}
            db.commit()
            made.append(row.id)
    return {"asset_ids": made}


register_handler("image_generate", generate_job, lane="media")


class ImageEdit(BaseModel):
    crop: tuple[float, float, float, float] | None = None  # left, top, right, bottom as fractions
    aspect: Literal["", "16:9", "9:16", "1:1", "4:3", "3:4"] = ""
    width: int | None = Field(default=None, ge=16, le=7680)
    rotate: float = Field(default=0, ge=-360, le=360)
    flip: Literal["", "horizontal", "vertical"] = ""
    brightness: float = Field(default=1, ge=0, le=3)
    contrast: float = Field(default=1, ge=0, le=3)
    saturation: float = Field(default=1, ge=0, le=3)
    sharpness: float = Field(default=1, ge=0, le=4)
    blur: float = Field(default=0, ge=0, le=60)
    remove_background: Literal["", "plain", "ai"] = ""
    tolerance: int = Field(default=28, ge=1, le=120)


def cut_plain_background(im: Image.Image, tolerance: int) -> Image.Image:
    """Remove a plain backdrop by filling inwards from the edges, so the same colour inside the subject stays."""
    rgb = im.convert("RGB")
    canvas = ImageOps.expand(rgb, 1, fill=rgb.getpixel((0, 0)))
    marked = canvas.copy()
    key = (255, 0, 254)
    for spot in {(0, 0), (canvas.width - 1, 0), (0, canvas.height - 1), (canvas.width - 1, canvas.height - 1)}:
        ImageDraw.floodfill(marked, spot, key, thresh=tolerance * 3)
    same = ImageChops.difference(marked, Image.new("RGB", marked.size, key)).convert("L").point(lambda v: 0 if v == 0 else 255).crop((1, 1, im.width + 1, im.height + 1))
    if ImageStat.Stat(same).mean[0] > 252:
        raise PermanentError("No plain background was found at the edges. Raise the tolerance or use the AI cut-out.")
    out = im.copy()
    out.putalpha(ImageChops.multiply(im.getchannel("A"), same.filter(ImageFilter.GaussianBlur(1))))
    return out


def cutout_available() -> bool:
    return importlib.util.find_spec("rembg") is not None and importlib.util.find_spec("onnxruntime") is not None


def edit(db: Session, asset_id: int, e: ImageEdit) -> MediaAsset:
    asset, im = open_image(db, asset_id)
    if e.crop:
        a, b, c, d = e.crop
        if not (0 <= a < c <= 1 and 0 <= b < d <= 1):
            raise PermanentError("The crop must stay inside the picture.")
        im = im.crop((round(a * im.width), round(b * im.height), round(c * im.width), round(d * im.height)))
    if e.rotate:
        im = im.rotate(-e.rotate, Image.Resampling.BICUBIC, expand=True)
    if e.flip:
        im = ImageOps.mirror(im) if e.flip == "horizontal" else ImageOps.flip(im)
    if e.aspect:
        w, h = SIZES[e.aspect]
        ratio = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1, "4:3": 4 / 3, "3:4": 3 / 4}[e.aspect]
        size = (im.width, round(im.width / ratio)) if im.width / im.height < ratio else (round(im.height * ratio), im.height)
        im = ImageOps.fit(im, size, Image.Resampling.LANCZOS)
    if e.remove_background == "plain":
        im = cut_plain_background(im, e.tolerance)
    elif e.remove_background == "ai":
        if not cutout_available():
            raise PermanentError("The AI cut-out needs the optional package rembg. Install it with scripts\\install.ps1 -Extras, or use the plain-background cut-out.")
        from rembg import remove
        im = remove(im)
    alpha, rgb = im.getchannel("A"), im.convert("RGB")
    for kind, value in ((ImageEnhance.Brightness, e.brightness), (ImageEnhance.Contrast, e.contrast), (ImageEnhance.Color, e.saturation), (ImageEnhance.Sharpness, e.sharpness)):
        if value != 1:
            rgb = kind(rgb).enhance(value)
    im = rgb.convert("RGBA")
    im.putalpha(alpha)
    if e.blur:
        im = im.filter(ImageFilter.GaussianBlur(e.blur))
    if e.width:
        im = im.resize((e.width, max(1, round(im.height * e.width / im.width))), Image.Resampling.LANCZOS)
    path = engine.MEDIA / f"edited_{uuid.uuid4().hex[:12]}.png"
    (im if im.getextrema()[3][0] < 255 else im.convert("RGB")).save(path)
    return child(db, asset, path, f"{asset.name.removesuffix(' (edited)')} (edited)", {"edit": e.model_dump(exclude_defaults=True)})


# ---------- thumbnails ----------
class Layer(BaseModel):
    kind: Literal["text", "image", "box"] = "text"
    text: str = Field(default="", max_length=120)
    asset_id: int | None = None
    x: float = Field(default=0.05, ge=-0.5, le=1.5)  # left edge, as a fraction of the width
    y: float = Field(default=0.1, ge=-0.5, le=1.5)
    width: float = Field(default=0.5, ge=0.01, le=2)
    height: float = Field(default=0.2, ge=0.01, le=2)  # boxes only
    size: float = Field(default=0.18, ge=0.03, le=0.6)  # letter height as a fraction of the picture height
    color: str = Hexed
    background: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$")
    rotate: float = Field(default=0, ge=-45, le=45)
    opacity: float = Field(default=1, ge=0.05, le=1)
    outline: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$")  # a glow in this colour around a cut-out


class Design(BaseModel):
    background_asset_id: int | None = None
    background_color: str = Field(default="#101828", pattern=r"^#[0-9a-fA-F]{6}$")
    darken: float = Field(default=0.25, ge=0, le=0.95)
    blur: float = Field(default=0, ge=0, le=40)
    layers: list[Layer] = Field(default_factory=list, max_length=20)
    show_logo: bool = False


W, H = 1280, 720


def _layer(db: Session, layer: Layer) -> Image.Image | None:
    if layer.kind == "text":
        return images.text_overlay(layer.text, round(layer.width * W), round(layer.size * H), layer.color, layer.background, 'left') if layer.text.strip() else None
    if layer.kind == "box":
        return Image.new("RGBA", (round(layer.width * W), round(layer.height * H)), layer.color)
    if not layer.asset_id:
        return None
    _, im = open_image(db, layer.asset_id)
    w = max(8, round(layer.width * W))
    im = im.resize((w, max(1, round(im.height * w / im.width))), Image.Resampling.LANCZOS)
    if layer.outline:
        pad = 14
        big = ImageOps.expand(im, pad, fill=(0, 0, 0, 0))
        ring = Image.new("RGBA", big.size, layer.outline)
        ring.putalpha(big.getchannel("A").filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(1)))
        ring.alpha_composite(big)
        return ring
    return im


def draw(db: Session, d: Design, upto: int | None = None) -> tuple[Image.Image, list[tuple[Layer, tuple[int, int, int, int]]]]:
    canvas = Image.new("RGBA", (W, H), d.background_color)
    if d.background_asset_id:
        canvas = ImageOps.fit(open_image(db, d.background_asset_id)[1], (W, H), Image.Resampling.LANCZOS)
        if d.blur:
            canvas = canvas.filter(ImageFilter.GaussianBlur(d.blur))
        canvas = Image.alpha_composite(Image.new("RGBA", (W, H), d.background_color), canvas)
        canvas = Image.blend(canvas, Image.new("RGBA", (W, H), "#000000"), d.darken)
    boxes, layers = [], list(d.layers if upto is None else d.layers[:upto])
    brand = app_settings.read("brand")
    if d.show_logo and brand.logo_asset_id and upto is None:
        layers.append(Layer(kind="image", asset_id=brand.logo_asset_id, x=0.03, y=0.04, width=0.09))
    for layer in layers:
        im = _layer(db, layer)
        if im is None:
            continue
        if layer.rotate:
            im = im.rotate(-layer.rotate, Image.Resampling.BICUBIC, expand=True)
        if layer.opacity < 1:
            im.putalpha(im.getchannel("A").point(lambda v: round(v * layer.opacity)))
        x, y = round(layer.x * W), round(layer.y * H)
        sheet = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sheet.paste(im, (x, y))
        canvas = Image.alpha_composite(canvas, sheet)
        boxes.append((layer, (x, y, x + im.width, y + im.height)))
    return canvas.convert("RGB"), boxes


def _light(rgb) -> float:
    part = lambda v: v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4
    return 0.2126 * part(rgb[0]) + 0.7152 * part(rgb[1]) + 0.0722 * part(rgb[2])


def contrast(a, b) -> float:
    x, y = sorted((_light(a), _light(b)), reverse=True)
    return round((x + 0.05) / (y + 0.05), 1)


def analyse(db: Session, d: Design) -> dict:
    """Measured properties of the design. They describe readability; they do not predict clicks."""
    final, boxes = draw(db, d)
    texts, issues, good = [], [], []
    for n, layer in enumerate(d.layers):
        if layer.kind != "text" or not layer.text.strip():
            continue
        box = next(b for l, b in boxes if l is layer)
        under, _ = draw(db, d, n)
        area = (max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3]))
        if area[2] <= area[0] or area[3] <= area[1]:
            issues.append(f"“{layer.text}” lies outside the picture.")
            continue
        back = tuple(int(layer.background[i:i + 2], 16) for i in (1, 3, 5)) if layer.background else tuple(round(v) for v in ImageStat.Stat(under.crop(area)).mean)
        ratio, small = contrast(tuple(int(layer.color[i:i + 2], 16) for i in (1, 3, 5)), back), round(layer.size * 94 * 0.72, 1)
        texts.append({"text": layer.text, "contrast": ratio, "letter_height_on_phone_px": small, "words": len(layer.text.split())})
        if ratio < 3:
            issues.append(f"“{layer.text}” has weak contrast ({ratio}:1). Change its colour, darken the background or add a text box.")
        if small < 8:
            issues.append(f"“{layer.text}” is about {small:.0f} pixels tall in a phone list. Make it larger or shorter.")
        if box[0] < 0 or box[1] < 0 or box[2] > W or box[3] > H:
            issues.append(f"“{layer.text}” is cut off at the edge.")
        if box[2] > W * 0.86 and box[3] > H * 0.86:
            issues.append(f"“{layer.text}” reaches the corner where YouTube shows the video length.")
    words = sum(t["words"] for t in texts)
    if words > 6:
        issues.append(f"There are {words} words. Up to about five are easy to read at a glance.")
    if len(texts) > 1:
        sizes = sorted((l.size for l in d.layers if l.kind == "text" and l.text.strip()), reverse=True)
        if sizes[0] / sizes[1] < 1.3:
            issues.append("The two largest texts are nearly the same size, so neither leads.")
        else:
            good.append("One text clearly leads.")
    edges = final.resize((168, 94), Image.Resampling.LANCZOS).convert("L").filter(ImageFilter.FIND_EDGES).crop((2, 2, 166, 92))
    busy = round(ImageStat.Stat(edges).mean[0], 1)
    if busy > 42:
        issues.append("The picture is very detailed at phone size. Blur or darken the background, or use fewer elements.")
    if ImageStat.Stat(final.convert("L")).stddev[0] < 22:
        issues.append("The whole picture has little contrast and may look flat in a list.")
    brand = app_settings.read("brand")
    used = {l.color.lower() for l in d.layers} | {l.background.lower() for l in d.layers if l.background}
    return {"texts": texts, "words": words, "detail": busy, "uses_brand_colour": brand.primary.lower() in used, "issues": issues, "strengths": good, "note": "Measurements of readability. They cannot predict a click-through rate; compare real results in YouTube Studio."}


def render_design(db: Session, row: ThumbnailDesign) -> MediaAsset:
    d = Design.model_validate(row.spec_json)
    im, _ = draw(db, d)
    path = engine.THUMBNAILS / f"thumb_{uuid.uuid4().hex[:12]}.jpg"
    for q in (93, 86, 78, 65):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() < images.YOUTUBE_THUMBNAIL_LIMIT:
            path.write_bytes(buf.getvalue())
            break
    ids = [i for i in dict.fromkeys([d.background_asset_id, *(l.asset_id for l in d.layers if l.kind == "image")]) if i]
    used = [db.get(MediaAsset, i) for i in ids]
    clear = all(a and not engine.asset_problem(a) for a in used)
    text = " ".join(l.text for l in d.layers if l.kind == "text")
    asset = service.register_asset(db, f"Thumbnail: {text or row.title}", path, "image", "permission_granted" if clear else "unverified", "Made in the thumbnail studio" + (f" from: {', '.join(a.name for a in used if a)}. " + " ".join(dict.fromkeys(a.rights_basis for a in used if a)) if used else ". Original graphic without third-party material."),
                                   "; ".join(dict.fromkeys(a.source_url for a in used if a and a.source_url))[:2000], "; ".join(dict.fromkeys(a.attribution for a in used if a and a.attribution)), clear)
    asset.ai_generated, asset.realistic, asset.meta_json = any(a.ai_generated for a in used if a), any(a.realistic for a in used if a), {"design_id": row.id}
    row.asset_id, row.analysis_json = asset.id, analyse(db, d)
    db.commit()
    return asset


def starter(headline: str, background_asset_id: int | None, style: str) -> Design:
    b = app_settings.read("brand")
    big = headline.upper()
    if style == "banner":
        layers = [Layer(kind="box", x=0, y=0.68, width=1, height=0.32, color=b.primary), Layer(text=big, x=0.03, y=0.7, width=0.94, size=0.17, color=b.background)]
    elif style == "boxed":
        layers = [Layer(text=big, x=0.05, y=0.3, width=0.6, size=0.2, color=b.background, background=b.primary)]
    else:
        layers = [Layer(kind="box", x=0.05, y=0.16, width=0.09, height=0.02, color=b.primary), Layer(text=big, x=0.03, y=0.19, width=0.62, size=0.2, color=b.text)]
    return Design(background_asset_id=background_asset_id, background_color=b.background, darken=0.5 if background_asset_id else 0, layers=layers)


