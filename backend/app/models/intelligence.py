from datetime import datetime, timezone
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class NicheProfile(Base):
    __tablename__ = "niche_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    target_audience: Mapped[list] = mapped_column(JSON, default=list)
    viewer_interests: Mapped[list] = mapped_column(JSON, default=list)
    viewer_questions: Mapped[list] = mapped_column(JSON, default=list)
    recurring_problems: Mapped[list] = mapped_column(JSON, default=list)
    content_gaps: Mapped[list] = mapped_column(JSON, default=list)
    competitor_channels: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ResearchReport(Base):
    __tablename__ = "research_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, default="")
    findings: Mapped[list] = mapped_column(JSON, default=list)
    conflicts: Mapped[list] = mapped_column(JSON, default=list)
    limitations: Mapped[list] = mapped_column(JSON, default=list)
    source_count: Mapped[int] = mapped_column(Integer, default=0)
    retrieved_source_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    synthesis_json: Mapped[dict] = mapped_column(JSON, default=dict)  # added by migration 0005


class ResearchSource(Base):
    __tablename__ = "research_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("research_reports.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), default="")
    source_type: Mapped[str] = mapped_column(String(50), default="web")
    authority_level: Mapped[str] = mapped_column(String(30), default="unassessed")
    retrieval_status: Mapped[str] = mapped_column(String(100), default="not_attempted")
    published_date: Mapped[str] = mapped_column(String(40), default="")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    excerpt: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    content_text: Mapped[str] = mapped_column(Text, default="")  # added by migration 0005
    report = relationship("ResearchReport")


class IdeaBatch(Base):
    __tablename__ = "idea_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    niche: Mapped[str] = mapped_column(String(200), nullable=False)
    topic_seed: Mapped[str] = mapped_column(String(300), default="")
    scoring_version: Mapped[str] = mapped_column(String(30), default="1.0")
    ideas: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class TrendObservation(Base):
    __tablename__ = "trend_observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(300), index=True)
    source: Mapped[str] = mapped_column(String(100))
    signal_type: Mapped[str] = mapped_column(String(60))
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    period: Mapped[str] = mapped_column(String(100), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CompetitorVideo(Base):
    __tablename__ = "competitor_videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_title: Mapped[str] = mapped_column(String(500))
    channel_title: Mapped[str] = mapped_column(String(300), default="")
    video_url: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[str] = mapped_column(String(50), default="")
    view_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    like_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(50), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
