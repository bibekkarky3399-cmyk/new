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


class UploadApproveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    confirmation: str = ""
    approved_by: str = ""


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

