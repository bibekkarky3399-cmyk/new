from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class DateRangeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    start_date: str = ""
    end_date: str = ""


class RetentionSyncRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    video_id: str = ""
    start_date: str = ""
    end_date: str = ""


class PerformanceImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    video_id: str = ""
    channel_id: str = "manual"
    title: str | None = None
    published_at: str = ""
    period_start: str = ""
    period_end: str = ""
    views: float | None = None
    impressions: float | None = None
    ctr: float | None = None
    watch_minutes: float | None = None
    average_view_duration: float | None = None
    subscribers_gained: float | None = None
    subscribers_lost: float | None = None
    likes: float | None = None
    comments: float | None = None
    shares: float | None = None
    estimated_revenue: float | None = None
    production_minutes: float | None = None
    traffic_sources: dict[str, Any] = Field(default_factory=dict)
    retention: dict[str, Any] = Field(default_factory=dict)
    packaging: dict[str, Any] = Field(default_factory=dict)


class StrategyAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    minimum_video_sample: int = 5


class WeeklyReportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    end_date: str | None = None


class CsvImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    csv_text: str = Field(min_length=1, max_length=500_000)
    channel_id: str = "manual"
    default_period_start: str = ""
    default_period_end: str = ""

