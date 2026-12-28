from datetime import date, datetime, timezone
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PlatformVersion(Base):
    """One project prepared for one platform. Its state is derived from the render, the approval and the post."""
    __tablename__ = "platform_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    platform: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(240), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSON, default=list)
    scene_ids: Mapped[list] = mapped_column(JSON, default=list)
    format: Mapped[str] = mapped_column(String(20), default="vertical")
    fit: Mapped[str] = mapped_column(String(10), default="blur")
    burn_subtitles: Mapped[bool] = mapped_column(Boolean, default=True)
    cover_at: Mapped[float] = mapped_column(Float, default=1.0)
    render_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    render_key: Mapped[str] = mapped_column(String(64), default="")
    approved_by: Mapped[str] = mapped_column(String(160), default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    upload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    post_url: Mapped[str] = mapped_column(String(500), default="")
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)
    views_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PlanEntry(Base):
    """A topic on the content plan. Starting it creates a workflow."""
    __tablename__ = "content_plan"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic: Mapped[str] = mapped_column(String(240))
    niche: Mapped[str] = mapped_column(String(200), default="")
    publish_on: Mapped[date] = mapped_column(Date, index=True)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    workflow_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_by: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
