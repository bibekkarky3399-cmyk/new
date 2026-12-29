from datetime import date
from typing import Literal
from pydantic import BaseModel, Field

RightsStatus = Literal['permission_granted', 'public_domain', 'licensed', 'fair_use_review', 'unverified']
# Statuses that may be approved for release. The other two always need more work first.
CLEARED: set[str] = {'permission_granted', 'public_domain', 'licensed'}


Format = Literal['landscape', 'vertical', 'square']
Colour = Field(default='', pattern=r'^(#[0-9a-fA-F]{6})?$')


class Overlay(BaseModel):
    """Text, a picture or a clip drawn over one scene. Positions are fractions of the frame, times are seconds into the scene."""
    id: str = Field(default='', max_length=80)
    kind: Literal['text', 'media'] = 'text'
    text: str = Field(default='', max_length=400)
    asset_id: int | None = None
    start: float = Field(default=0, ge=0, le=600)
    duration: float = Field(default=3, ge=0.1, le=600)
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.8, ge=0, le=1)
    width: float = Field(default=0.6, ge=0.03, le=1)
    size: float = Field(default=0.06, ge=0.015, le=0.4)  # letter height as a fraction of the frame height
    color: str = Field(default='#ffffff', pattern=r'^#[0-9a-fA-F]{6}$')
    background: str = Colour
    opacity: float = Field(default=1, ge=0.05, le=1)
    animation: Literal['none', 'fade', 'slide_up', 'slide_left'] = 'fade'


class Sound(BaseModel):
    """A sound effect placed inside one scene."""
    id: str = Field(default='', max_length=80)
    asset_id: int | None = None
    start: float = Field(default=0, ge=0, le=600)
    duration: float | None = Field(default=None, ge=0.05, le=600)
    trim_start: float = Field(default=0, ge=0, le=36000)
    volume: float = Field(default=0.6, ge=0, le=2)


class Scene(BaseModel):
    id: str = Field(default='', max_length=80)
    title: str = Field(default='', max_length=240)
    asset_id: int | None = None
    duration: float = Field(default=5, ge=0.5, le=600)
    narration: str = Field(default='', max_length=20000)
    transition: Literal['cut', 'fade', 'fade_white'] = 'cut'
    trim_start: float = Field(default=0, ge=0, le=36000)
    speed: float = Field(default=1, ge=0.25, le=4)
    motion: Literal['auto', 'none', 'zoom_in', 'zoom_out', 'pan_left', 'pan_right', 'pan_up', 'pan_down'] = 'auto'
    brightness: float = Field(default=0, ge=-0.5, le=0.5)
    contrast: float = Field(default=1, ge=0.5, le=2)
    saturation: float = Field(default=1, ge=0, le=3)
    crop_zoom: float = Field(default=1, ge=1, le=4)
    crop_x: float = Field(default=0.5, ge=0, le=1)
    crop_y: float = Field(default=0.5, ge=0, le=1)
    clip_volume: float = Field(default=0, ge=0, le=2)  # the clip's own sound; 0 leaves it out
    overlays: list[Overlay] = Field(default_factory=list, max_length=20)
    sounds: list[Sound] = Field(default_factory=list, max_length=20)
    approved: bool = False
    audio_path: str = Field(default='', max_length=1000)
    visual: str = Field(default='', max_length=2000)


class Timeline(BaseModel):
    scenes: list[Scene] = Field(default_factory=list, max_length=400)
    script_approved: bool = False
    narration_path: str = Field(default='', max_length=1000)
    narration_approved: bool = False
    music_path: str = Field(default='', max_length=1000)
    music_approved: bool = False
    music_volume: float = Field(default=0.15, ge=0, le=1)
    music_duck: bool = False  # lower the music while the narrator speaks
    subtitles_enabled: bool = True
    burn_subtitles: bool = False
    subtitle_style: Literal['documentary', 'clean'] = 'documentary'
    fit: Literal['fit', 'fill', 'blur'] = 'fit'  # how media of another shape fills the frame: bars, crop or blurred edges
    fps: int = Field(default=30, ge=12, le=60)
    crf: int = Field(default=20, ge=14, le=35)
    height: Literal[480, 720, 1080, 1440, 2160] = 1080  # the shorter side of the frame
    codec: Literal['h264', 'h265'] = 'h264'
    video_kbps: int = Field(default=0, ge=0, le=80_000)  # 0 uses the quality setting (CRF)
    audio_kbps: int = Field(default=192, ge=96, le=320)


class TimelineUpdate(Timeline):
    script: str | None = Field(default=None, max_length=400_000)


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    format: Format = 'landscape'
    duration_type: Literal['long_form', 'short_form', 'shorts'] = 'long_form'
    script: str = Field(default='', max_length=400_000)
    script_approved: bool = False


class AssetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=240)
    path: str = Field(min_length=1, max_length=1000)
    media_type: Literal['video', 'image', 'audio'] = 'video'
    rights_status: RightsStatus = 'unverified'
    rights_basis: str = Field(default='', max_length=4000)
    source_url: str = Field(default='', max_length=2000)
    attribution: str = Field(default='', max_length=2000)
    approved: bool = False


class AssetDetails(BaseModel):
    """Everything the rights register records about one file."""
    name: str | None = Field(default=None, min_length=1, max_length=240)
    creator: str | None = Field(default=None, max_length=300)
    license: str | None = Field(default=None, max_length=300)
    license_expires: date | None = None
    commercial_use: Literal['yes', 'no', 'unknown'] | None = None
    proof: str | None = Field(default=None, max_length=2000)
    attribution: str | None = Field(default=None, max_length=2000)
    source_url: str | None = Field(default=None, max_length=2000)
    ai_generated: bool | None = None
    realistic: bool | None = None


class AssetApprove(BaseModel):
    rights_status: RightsStatus
    rights_basis: str = Field(min_length=3, max_length=4000)
    attribution: str | None = Field(default=None, max_length=2000)


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    provider: str = Field(default='edge_tts', max_length=40)
    voice: str = Field(default='', max_length=200)
    rate: int | None = Field(default=None, ge=-50, le=100)
    pitch: int | None = Field(default=None, ge=-50, le=50)
    style: str = Field(default='', max_length=300)


class ThumbnailRequest(BaseModel):
    headline: str = Field(min_length=1, max_length=80)
    asset_id: int | None = None
    render_id: int | None = None
    at_seconds: float = Field(default=1.0, ge=0)
    style: Literal['bold_left', 'bottom_bar', 'split'] = 'bold_left'
