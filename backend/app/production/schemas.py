from typing import Literal
from pydantic import BaseModel, Field

RightsStatus = Literal['permission_granted', 'public_domain', 'licensed', 'fair_use_review', 'unverified']
# Statuses that may be approved for release. The other two always need more work first.
CLEARED: set[str] = {'permission_granted', 'public_domain', 'licensed'}


class Scene(BaseModel):
    id: str = Field(default='', max_length=80)
    title: str = Field(default='', max_length=240)
    asset_id: int | None = None
    duration: float = Field(default=5, ge=0.5, le=600)
    narration: str = Field(default='', max_length=20000)
    transition: Literal['cut', 'fade'] = 'cut'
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
    subtitles_enabled: bool = True
    burn_subtitles: bool = False
    subtitle_style: Literal['documentary', 'clean'] = 'documentary'
    fit: Literal['fit', 'fill', 'blur'] = 'fit'  # how media of another shape fills the frame: bars, crop or blurred edges
    fps: int = Field(default=30, ge=12, le=60)
    crf: int = Field(default=20, ge=14, le=35)


class TimelineUpdate(Timeline):
    script: str | None = Field(default=None, max_length=400_000)


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    format: Literal['landscape', 'vertical'] = 'landscape'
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


class AssetApprove(BaseModel):
    rights_status: RightsStatus
    rights_basis: str = Field(min_length=3, max_length=4000)
    attribution: str | None = Field(default=None, max_length=2000)


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    provider: Literal['edge_tts', 'windows_sapi', 'piper', 'espeak'] = 'edge_tts'
    voice: str = Field(default='', max_length=200)


class ThumbnailRequest(BaseModel):
    headline: str = Field(min_length=1, max_length=80)
    asset_id: int | None = None
    render_id: int | None = None
    at_seconds: float = Field(default=1.0, ge=0)
    style: Literal['bold_left', 'bottom_bar', 'split'] = 'bold_left'
