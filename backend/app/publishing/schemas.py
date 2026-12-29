from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class UploadCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    idempotency_key: str = Field(min_length=1, max_length=160)
    video_path: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=100)
    category_id: str = "27"
    privacy_status: Literal["private", "unlisted", "public"] = "private"
    publish_at: str | None = None
    thumbnail_path: str | None = None
    playlist_id: str = ""
    allow_duplicate: bool = False  # the owner wants a second copy of a video that was already sent
    synthetic_media: bool | None = None  # YouTube's altered-content question; None means not answered yet
    made_for_kids: bool = False
    captions: bool = False  # also send the project's subtitles as a caption track
    captions_language: str = Field(default="en", pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})?$")


class UploadApproveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    confirmation: str = ""
    approved_by: str = ""
    acknowledged: list[str] = Field(default_factory=list, max_length=20)  # compliance items the owner has read
    synthetic_media: bool | None = None
    made_for_kids: bool | None = None


class UploadEditRequest(BaseModel):
    """Changes to an upload that has not been sent. Every change needs a new approval."""
    title: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    tags: list[str] | None = Field(default=None, max_length=100)
    privacy_status: Literal["private", "unlisted", "public"] | None = None
    publish_at: str | None = None
    playlist_id: str | None = None
    synthetic_media: bool | None = None
    made_for_kids: bool | None = None
    thumbnail_asset_id: int | None = None


class VideoEditRequest(BaseModel):
    """Changes to a video that is already on YouTube."""
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=100)
    privacy_status: Literal["private", "unlisted", "public"]
    confirmation: str = ""


class UploadReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    youtube_video_id: str = ""
    not_uploaded: bool = False  # owner checked YouTube Studio and no video exists


class PlaylistCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = ""
    description: str = ""
    privacy_status: Literal["private", "unlisted", "public"] = "private"


class MonetizationSnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    channel_id: str = "manual"
    channel_country: str = ""
    subscribers: int = 0
    public_watch_hours_365d: float = 0.0
    public_shorts_views_90d: int = 0
    public_uploads_90d: int = 0
    ypp_status: str = "unknown"
    verified_in_studio: bool = False
    notes: str = ""
    strikes: int | None = Field(default=None, ge=0, le=3)
    two_step: bool | None = None
    advanced_features: bool | None = None
    adsense_linked: bool | None = None
    terms_accepted: bool | None = None


class OpportunityCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: str = "sponsorship"
    name: str = ""
    partner: str = ""
    status: str = "prospecting"
    estimated_value: float = 0.0
    clicks: int = 0
    conversions: int = 0
    currency: str = "USD"
    url: str = ""
    notes: str = ""
    channel_id: str = ""


class RevenueCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    platform: Literal["", "youtube", "youtube_shorts", "tiktok", "instagram", "facebook", "x"] = ""
    source: str = "manual"
    amount: float = 0.0
    currency: str = "USD"
    period: str = ""
    video_id: str = ""
    campaign: str = ""
    evidence: str = "manual"
    notes: str = ""
    channel_id: str = ""


class CostCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    category: str = "production"
    amount: float = 0.0
    currency: str = "USD"
    period: str = ""
    video_id: str = ""
    description: str = ""


class PreflightRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = ""
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    privacy_status: Literal["private", "unlisted", "public"] = "private"
    video_path: str = ""
    publish_at: str | None = None

