from pydantic import BaseModel, Field, HttpUrl
from typing import Any

class NicheUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = ""
    target_audience: list[str] = Field(default_factory=list)
    viewer_interests: list[str] = Field(default_factory=list)
    viewer_questions: list[str] = Field(default_factory=list)
    recurring_problems: list[str] = Field(default_factory=list)
    content_gaps: list[str] = Field(default_factory=list)
    competitor_channels: list[str] = Field(default_factory=list)

class ResearchRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    research_question: str = ""
    source_urls: list[HttpUrl] = Field(default_factory=list, max_length=20)
    include_starter_sources: bool = True
    search_web: bool = True

class IdeaRequest(BaseModel):
    niche: str = "US military history and operations"
    topic_seed: str = ""
    count: int = Field(default=100, ge=1, le=100)
    report_id: int | None = None

class TrendSignal(BaseModel):
    topic: str
    source: str
    signal_type: str
    value: float | None = None
    period: str = ""
    notes: str = ""

class CompetitorImport(BaseModel):
    video_title: str
    channel_title: str = ""
    video_url: str = ""
    published_at: str = ""
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    source: str = "manual"

class IdeaScore(BaseModel):
    audience_interest: float
    search_opportunity: float
    originality: float
    evidence_availability: float
    footage_availability: float
    production_complexity: float
    retention_potential: float
    commercial_suitability: float
