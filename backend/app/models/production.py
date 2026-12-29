from datetime import date, datetime, timezone
from sqlalchemy import Date, DateTime, Integer, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base

class ProductionProject(Base):
    __tablename__ = 'production_projects'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    format: Mapped[str] = mapped_column(String(20), default='landscape')
    duration_type: Mapped[str] = mapped_column(String(20), default='long_form')
    script: Mapped[str] = mapped_column(Text, default='')
    timeline_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default='draft')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class MediaAsset(Base):
    __tablename__ = 'media_assets'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(String(30), default='video')
    duration: Mapped[float | None] = mapped_column(nullable=True)
    rights_status: Mapped[str] = mapped_column(String(40), default='unverified')
    rights_basis: Mapped[str] = mapped_column(Text, default='')
    source_url: Mapped[str] = mapped_column(Text, default='')
    attribution: Mapped[str] = mapped_column(Text, default='')
    approved: Mapped[bool] = mapped_column(default=False)
    # Rights register and history, added by migration 0007.
    creator: Mapped[str] = mapped_column(String(300), default='')
    license: Mapped[str] = mapped_column(String(300), default='')
    license_expires: Mapped[date | None] = mapped_column(Date, nullable=True)
    commercial_use: Mapped[str] = mapped_column(String(10), default='unknown')
    proof: Mapped[str] = mapped_column(Text, default='')
    ai_generated: Mapped[bool] = mapped_column(default=False)
    realistic: Mapped[bool] = mapped_column(default=False)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class RenderJob(Base):
    __tablename__ = 'render_jobs'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default='queued')
    progress: Mapped[int] = mapped_column(Integer, default=0)
    output_path: Mapped[str] = mapped_column(Text, default='')
    error: Mapped[str] = mapped_column(Text, default='')
    validation_json: Mapped[dict] = mapped_column(JSON, default=dict)
    version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # set when this renders a platform version
    options_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
