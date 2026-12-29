"""Thumbnails and title cards drawn locally with Pillow."""
from __future__ import annotations
import io
import re
import textwrap
import uuid
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
from app.core.job_queue import PermanentError
from app.production.engine import CACHE, FORMATS, MEDIA, THUMBNAILS, run_ffmpeg

Image.MAX_IMAGE_PIXELS = 80_000_000
YOUTUBE_THUMBNAIL_LIMIT = 2_000_000
FONTS = ('C:/Windows/Fonts/arialbd.ttf', 'C:/Windows/Fonts/segoeuib.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')


# Arial has no Nepali or Hindi letters, so those texts use a font that does.
DEVANAGARI = ('C:/Windows/Fonts/NirmalaB.ttf', 'C:/Windows/Fonts/Nirmala.ttc', 'C:/Windows/Fonts/Nirmala.ttf', '/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf', '/System/Library/Fonts/Kohinoor.ttc')


def font(size: int, text: str = '') -> ImageFont.ImageFont:
    for path in (*(DEVANAGARI if re.search('[\u0900-\u097f]', text) else ()), *FONTS):
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def _fit(draw: ImageDraw.ImageDraw, text: str, width: int, height: int, largest: int) -> tuple[str, ImageFont.ImageFont]:
    """Largest size at which the wrapped text fits the box without splitting a word."""
    for size in range(largest, 19, -4):
        face = font(size, text)
        for chars in range(max(8, len(text)), 5, -1):
            wrapped = textwrap.fill(text, chars, break_long_words=False)
            box = draw.multiline_textbbox((0, 0), wrapped, font=face, spacing=size // 6)
            if box[2] <= width and box[3] <= height:
                return wrapped, face
    raise PermanentError('The text is too long to fit. Use a shorter headline.')


def text_overlay(text: str, width: int, size: int, color: str, background: str = '', align: str = 'center') -> Image.Image:
    """Wrapped text on a transparent picture no wider than `width`."""
    face, probe = font(size, text), ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    lines: list[str] = []
    for paragraph in text.splitlines() or ['']:
        line = ''
        for word in paragraph.split():
            if line and probe.textlength(f'{line} {word}', font=face) > width:
                lines.append(line)
                line = word
            else:
                line = f'{line} {word}'.strip()
        lines.append(line)
    body, stroke, pad = '\n'.join(lines), 0 if background else max(1, size // 16), max(4, size // 3)
    x0, y0, x1, y1 = probe.multiline_textbbox((0, 0), body, font=face, spacing=size // 5, align=align, stroke_width=stroke)
    im = Image.new('RGBA', (int(x1 - x0) + 2 * pad, int(y1 - y0) + 2 * pad), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    if background:
        draw.rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=pad // 2, fill=background)
    draw.multiline_text((pad - x0, pad - y0), body, font=face, fill=color, spacing=size // 5, align=align, stroke_width=stroke, stroke_fill='#000000')
    return im


def frame_from_video(path: Path, at: float) -> Image.Image:
    tmp = CACHE / f'frame_{uuid.uuid4().hex}.png'
    try:
        run_ffmpeg(['-ss', f'{at}', '-i', str(path), '-frames:v', '1', str(tmp)])
        if not tmp.is_file():
            raise PermanentError('No video frame exists at that time.')
        with Image.open(tmp) as im:
            return im.convert('RGB')
    finally:
        tmp.unlink(missing_ok=True)


def make_thumbnail(headline: str, background: Image.Image, style: str = 'bold_left') -> Path:
    im = ImageOps.fit(background.convert('RGB'), (1280, 720), Image.Resampling.LANCZOS)
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.15)).enhance(1.12)
    shade = Image.new('L', (1280, 720), 0)
    d = ImageDraw.Draw(shade)
    if style == 'bottom_bar':
        for y in range(720):
            d.line([(0, y), (1280, y)], fill=int(max(0, (y - 300) / 420) * 235))
        box = (60, 400, 1160, 270)
    elif style == 'split':
        d.rectangle([0, 0, 620, 720], fill=245)
        box = (50, 80, 520, 560)
    else:
        for x in range(1280):
            d.line([(x, 0), (x, 720)], fill=int(max(0, 1 - x / 900) * 225))
        box = (60, 90, 760, 540)
    im = Image.composite(Image.new('RGB', im.size, (9, 12, 20)), im, shade)
    draw = ImageDraw.Draw(im)
    x, y, w, h = box
    text, face = _fit(draw, headline.upper(), w, h, 150)
    draw.rectangle([x, y - 26, x + 110, y - 14], fill=(255, 196, 0))
    draw.multiline_text((x, y), text, font=face, fill='white', stroke_width=max(2, face.size // 28), stroke_fill=(0, 0, 0), spacing=face.size // 6)
    out = THUMBNAILS / f'thumb_{uuid.uuid4().hex[:12]}.jpg'
    for quality in (92, 85, 75, 60):
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=quality, optimize=True)
        if buf.tell() < YOUTUBE_THUMBNAIL_LIMIT:
            out.write_bytes(buf.getvalue())
            return out
    raise PermanentError('The thumbnail could not be reduced below the 2 MB YouTube limit.')


def make_title_card(title: str, subtitle: str, fmt: str, index: int = 0) -> Path:
    """An original graphic used when a scene has no footage. Needs no third-party rights."""
    w, h = FORMATS[fmt]
    top, bottom = [((18, 28, 48), (6, 9, 18)), ((44, 24, 32), (12, 7, 12)), ((16, 42, 42), (5, 12, 14)), ((40, 36, 20), (12, 10, 6))][index % 4]
    im = Image.linear_gradient('L').resize((w, h))
    im = ImageOps.colorize(im, top, bottom)
    glow = Image.new('L', (w, h), 0)
    ImageDraw.Draw(glow).ellipse([w * .55, -h * .25, w * 1.2, h * .5], fill=60)
    im = Image.composite(Image.new('RGB', (w, h), (90, 120, 170)), im, glow.filter(ImageFilter.GaussianBlur(w // 8)))
    draw = ImageDraw.Draw(im)
    margin = w // 11
    text, face = _fit(draw, title or 'Untitled scene', w - 2 * margin, h // 3, w // 14 if w > h else w // 9)
    y = int(h * .36)
    draw.rectangle([margin, y - 40, margin + w // 12, y - 30], fill=(255, 196, 0))
    draw.multiline_text((margin, y), text, font=face, fill='white', spacing=face.size // 6)
    if subtitle:
        bottom_y = y + draw.multiline_textbbox((0, 0), text, font=face, spacing=face.size // 6)[3] + face.size // 2
        sub, small = _fit(draw, textwrap.shorten(subtitle, 160), w - 2 * margin, h // 5, max(24, face.size // 2))
        draw.multiline_text((margin, bottom_y), sub, font=small, fill=(190, 200, 220), spacing=small.size // 5)
    out = MEDIA / f'card_{uuid.uuid4().hex[:12]}.png'
    im.save(out)
    return out


def verify_image(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as im:
            size = im.size
            im.verify()
        return size
    except Exception as exc:
        raise ValueError('The file is not a readable image.') from exc
