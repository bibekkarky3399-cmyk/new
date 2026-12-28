from datetime import datetime, timezone
from sqlalchemy import String, Integer, Float, DateTime, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base

class VideoPerformance(Base):
    __tablename__ = 'video_performance'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(128), default='', index=True)
    video_id: Mapped[str] = mapped_column(String(128), index=True)
    title: Mapped[str] = mapped_column(String(500), default='')
    published_at: Mapped[str] = mapped_column(String(40), default='')
    period_start: Mapped[str] = mapped_column(String(10), index=True)
    period_end: Mapped[str] = mapped_column(String(10), index=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    ctr: Mapped[float] = mapped_column(Float, default=0)
    watch_minutes: Mapped[float] = mapped_column(Float, default=0)
    average_view_duration: Mapped[float] = mapped_column(Float, default=0)
    subscribers_gained: Mapped[int] = mapped_column(Integer, default=0)
    subscribers_lost: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    estimated_revenue: Mapped[float] = mapped_column(Float, default=0)
    traffic_sources_json: Mapped[str] = mapped_column(Text, default='{}')
    retention_json: Mapped[str] = mapped_column(Text, default='{}')
    packaging_json: Mapped[str] = mapped_column(Text, default='{}')
    production_minutes: Mapped[float] = mapped_column(Float, default=0)
    data_source: Mapped[str] = mapped_column(String(40), default='manual')
    # JSON list of metrics that were really provided. Empty string: recorded before this was tracked. Added by migration 0005.
    measured_json: Mapped[str] = mapped_column(Text, default='')
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    __table_args__ = (UniqueConstraint('channel_id','video_id','period_start','period_end',name='uq_video_period'),)

class StrategyMemory(Base):
    __tablename__ = 'strategy_memory'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category: Mapped[str] = mapped_column(String(60), index=True)
    statement: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text, default='{}')
    confidence: Mapped[float] = mapped_column(Float, default=0)
    sample_size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default='provisional')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class AnalyticsReport(Base):
    __tablename__ = 'analytics_reports'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_type: Mapped[str] = mapped_column(String(30), index=True)
    period_start: Mapped[str] = mapped_column(String(10))
    period_end: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(250))
    report_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
