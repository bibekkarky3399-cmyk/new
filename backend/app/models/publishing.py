from datetime import datetime, timezone
from sqlalchemy import JSON, DateTime, Integer, String, Text, Float, Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base

def utcnow(): return datetime.now(timezone.utc)

class OAuthState(Base):
    __tablename__='youtube_oauth_states'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    state: Mapped[str]=mapped_column(String(128),unique=True,index=True)
    expires_at: Mapped[datetime]=mapped_column(DateTime(timezone=True))
    code_verifier: Mapped[str]=mapped_column(String(160),default='')  # added by migration 0005

class YouTubeChannel(Base):
    __tablename__='youtube_channels'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    channel_id: Mapped[str]=mapped_column(String(128),unique=True,index=True)
    title: Mapped[str]=mapped_column(String(240),default='')
    custom_url: Mapped[str]=mapped_column(String(240),default='')
    thumbnail_url: Mapped[str]=mapped_column(Text,default='')
    token_ciphertext: Mapped[str]=mapped_column(Text,default='')
    token_updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    connected: Mapped[bool]=mapped_column(Boolean,default=True)

class UploadRequest(Base):
    __tablename__='youtube_upload_requests'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    idempotency_key: Mapped[str]=mapped_column(String(160),unique=True,index=True)
    channel_id: Mapped[str]=mapped_column(String(128),index=True)
    video_path: Mapped[str]=mapped_column(Text)
    file_sha256: Mapped[str]=mapped_column(String(64))
    title: Mapped[str]=mapped_column(String(100),default='')
    description: Mapped[str]=mapped_column(Text,default='')
    tags_json: Mapped[str]=mapped_column(Text,default='[]')
    category_id: Mapped[str]=mapped_column(String(8),default='27')
    privacy_status: Mapped[str]=mapped_column(String(16),default='private')
    publish_at: Mapped[str]=mapped_column(String(64),default='')
    thumbnail_path: Mapped[str]=mapped_column(Text,default='')
    playlist_id: Mapped[str]=mapped_column(String(128),default='')
    allow_duplicate: Mapped[bool]=mapped_column(Boolean,default=False)
    # Added by migration 0007. None means the owner has not answered the AI-disclosure question yet.
    synthetic_media: Mapped[bool|None]=mapped_column(Boolean,nullable=True)
    made_for_kids: Mapped[bool]=mapped_column(Boolean,default=False)
    captions_path: Mapped[str]=mapped_column(Text,default='')
    captions_language: Mapped[str]=mapped_column(String(12),default='en')
    resume_uri: Mapped[str]=mapped_column(Text,default='')  # encrypted; lets an interrupted upload continue without a second copy
    approval_status: Mapped[str]=mapped_column(String(24),default='pending')
    approval_phrase: Mapped[str]=mapped_column(String(64),default='')
    approved_by: Mapped[str]=mapped_column(String(160),default='')
    approved_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    upload_status: Mapped[str]=mapped_column(String(24),default='awaiting_approval')
    progress: Mapped[int]=mapped_column(Integer,default=0)
    youtube_video_id: Mapped[str]=mapped_column(String(128),default='')
    error: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow,onupdate=utcnow)

class MonetizationSnapshot(Base):
    __tablename__='monetization_snapshots'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    channel_id: Mapped[str]=mapped_column(String(128),index=True)
    channel_country: Mapped[str]=mapped_column(String(2),default='')
    subscribers: Mapped[int]=mapped_column(Integer,default=0)
    public_watch_hours_365d: Mapped[float]=mapped_column(Float,default=0)
    public_shorts_views_90d: Mapped[int]=mapped_column(Integer,default=0)
    public_uploads_90d: Mapped[int]=mapped_column(Integer,default=0)
    ypp_status: Mapped[str]=mapped_column(String(32),default='unknown')
    verified_in_studio: Mapped[bool]=mapped_column(Boolean,default=False)
    details_json: Mapped[dict]=mapped_column(JSON,default=dict)  # strikes, 2-step verification, AdSense and where each figure came from
    notes: Mapped[str]=mapped_column(Text,default='')
    captured_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)

class BusinessOpportunity(Base):
    __tablename__='business_opportunities'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    channel_id: Mapped[str]=mapped_column(String(128),default='')
    type: Mapped[str]=mapped_column(String(32),default='sponsorship')
    name: Mapped[str]=mapped_column(String(240))
    partner: Mapped[str]=mapped_column(String(240),default='')
    status: Mapped[str]=mapped_column(String(32),default='prospecting')
    estimated_value: Mapped[float]=mapped_column(Float,default=0)
    clicks: Mapped[int]=mapped_column(Integer,default=0)
    conversions: Mapped[int]=mapped_column(Integer,default=0)
    currency: Mapped[str]=mapped_column(String(8),default='USD')
    url: Mapped[str]=mapped_column(Text,default='')
    notes: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)

class RevenueRecord(Base):
    __tablename__='revenue_records'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    channel_id: Mapped[str]=mapped_column(String(128),default='')
    source: Mapped[str]=mapped_column(String(32),default='youtube_ads')
    platform: Mapped[str]=mapped_column(String(32),default='')
    amount: Mapped[float]=mapped_column(Float)
    currency: Mapped[str]=mapped_column(String(8),default='USD')
    period: Mapped[str]=mapped_column(String(32),default='')
    video_id: Mapped[str]=mapped_column(String(128),default='')
    campaign: Mapped[str]=mapped_column(String(240),default='')
    evidence: Mapped[str]=mapped_column(String(32),default='manual')
    notes: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)

class CostRecord(Base):
    __tablename__='business_cost_records'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    category: Mapped[str]=mapped_column(String(32),default='production')
    amount: Mapped[float]=mapped_column(Float)
    currency: Mapped[str]=mapped_column(String(8),default='USD')
    period: Mapped[str]=mapped_column(String(32),default='')
    video_id: Mapped[str]=mapped_column(String(128),default='')
    description: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
