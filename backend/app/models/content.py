from datetime import datetime, timezone
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class ScriptVersion(Base):
    """Immutable snapshot of a script. Editing always creates the next version."""
    __tablename__ = "script_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("production_projects.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(30), default="manual")
    note: Mapped[str] = mapped_column(String(400), default="")
    scenes_json: Mapped[list] = mapped_column(JSON, default=list)
    analysis_json: Mapped[dict] = mapped_column(JSON, default=dict)
    report_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScriptClaim(Base):
    __tablename__ = "script_claims"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    script_version_id: Mapped[int] = mapped_column(ForeignKey("script_versions.id", ondelete="CASCADE"), index=True)
    scene_index: Mapped[int] = mapped_column(Integer, default=0)
    claim: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="unsupported")  # supported | partial | conflicting | unsupported
    confidence: Mapped[float] = mapped_column(Float, default=0)
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    resolution: Mapped[str] = mapped_column(String(30), default="")  # owner decision: accepted | removed
    resolution_note: Mapped[str] = mapped_column(Text, default="")


class FootageCandidate(Base):
    __tablename__ = "footage_candidates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("production_projects.id", ondelete="CASCADE"), nullable=True, index=True)
    scene_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    query: Mapped[str] = mapped_column(String(300), default="")
    provider: Mapped[str] = mapped_column(String(60))
    external_id: Mapped[str] = mapped_column(String(300), default="")
    title: Mapped[str] = mapped_column(String(500))
    page_url: Mapped[str] = mapped_column(Text, default="")
    download_url: Mapped[str] = mapped_column(Text, default="")
    thumbnail_url: Mapped[str] = mapped_column(Text, default="")
    media_type: Mapped[str] = mapped_column(String(20), default="image")
    creator: Mapped[str] = mapped_column(String(400), default="")
    license: Mapped[str] = mapped_column(String(300), default="")
    license_url: Mapped[str] = mapped_column(Text, default="")
    rights_decision: Mapped[str] = mapped_column(String(30), default="needs_review")  # clear | needs_review | blocked
    rights_status: Mapped[str] = mapped_column(String(40), default="unverified")
    rights_note: Mapped[str] = mapped_column(Text, default="")
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SeoPackage(Base):
    __tablename__ = "seo_packages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("production_projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    title_options: Mapped[list] = mapped_column(JSON, default=list)
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    source: Mapped[str] = mapped_column(String(20), default="ai")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
