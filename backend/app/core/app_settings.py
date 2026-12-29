"""Owner settings stored in the database and validated on every read and write."""
from typing import Literal
from pydantic import BaseModel, Field, ValidationError
import logging
from app.config import settings
from app.database.session import SessionLocal
from app.models.system import AppSetting

logger = logging.getLogger(__name__)


class ModelChoice(BaseModel):
    provider_id: int | None = None
    model: str = Field(default="", max_length=160)


class AISettings(BaseModel):
    """Hard limits are checked before every model call, so a loop or bug cannot spend without bound."""
    max_calls_per_day: int = Field(default=300, ge=0, le=100_000)
    max_tokens_per_day: int = Field(default=2_000_000, ge=0)
    max_cost_usd_per_day: float = Field(default=2.0, ge=0)
    max_cost_usd_per_month: float = Field(default=20.0, ge=0)
    allow_unpriced_models: bool = False  # without a price the dollar limits cannot work
    max_output_tokens: int = Field(default=8000, ge=256, le=64_000)
    max_calls_per_workflow: int = Field(default=150, ge=1, le=5000)
    cache_days: int = Field(default=7, ge=0, le=365)
    ollama_keep_alive: str = Field(default="2m", pattern=r"^\d+[smh]?$")
    light: ModelChoice = ModelChoice()
    standard: ModelChoice = ModelChoice()
    heavy: ModelChoice = ModelChoice()


class AutomationSettings(BaseModel):
    auto_backup: bool = True
    backup_every_hours: int = Field(default=24, ge=1, le=720)
    backups_to_keep: int = Field(default=14, ge=1, le=365)
    analytics_sync: bool = False
    analytics_every_hours: int = Field(default=24, ge=6, le=720)
    render_cache_gb: int = Field(default=5, ge=0, le=200)
    # Starting planned videos uses AI credits, so it is off until the owner turns it on.
    auto_start_plan: bool = False
    start_days_before: int = Field(default=3, ge=0, le=60)
    max_open_workflows: int = Field(default=2, ge=1, le=20)
    max_starts_per_week: int = Field(default=3, ge=1, le=50)
    run_templates: bool = False  # start workflow templates on their schedule


class ComplianceSettings(BaseModel):
    country: str = Field(default="NP", pattern=r"^([A-Z]{2})?$")
    expanded_tier_available: bool | None = None  # None uses the stored list
    policy_check_days: int = Field(default=7, ge=0, le=90)  # 0 turns the automatic check off


class Pronunciation(BaseModel):
    written: str = Field(min_length=1, max_length=120)
    spoken: str = Field(min_length=1, max_length=200)


class VoiceSettings(BaseModel):
    dictionary: list[Pronunciation] = Field(default_factory=list, max_length=500)
    sentence_gap: float = Field(default=0.25, ge=0, le=5)
    paragraph_gap: float = Field(default=0.6, ge=0, le=10)
    rate: int = Field(default=0, ge=-50, le=100)
    pitch: int = Field(default=0, ge=-50, le=50)
    style: str = Field(default="", max_length=300)  # used only by services that accept delivery instructions
    normalize: bool = True


class BrandSettings(BaseModel):
    channel_name: str = Field(default="", max_length=120)
    primary: str = Field(default="#ffc400", pattern=r"^#[0-9a-fA-F]{6}$")
    background: str = Field(default="#090c14", pattern=r"^#[0-9a-fA-F]{6}$")
    text: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    font: str = Field(default="", max_length=400)  # a .ttf or .otf file; empty uses the built-in choice
    logo_asset_id: int | None = None


class Pillar(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    purpose: str = Field(default="", max_length=600)
    audience_problem: str = Field(default="", max_length=600)
    share: int = Field(default=0, ge=0, le=100)


class Series(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    pillar: str = Field(default="", max_length=160)
    promise: str = Field(default="", max_length=600)
    episodes: list[str] = Field(default_factory=list, max_length=60)


class StrategySettings(BaseModel):
    positioning: str = Field(default="", max_length=1200)
    goals: str = Field(default="", max_length=1200)
    pillars: list[Pillar] = Field(default_factory=list, max_length=12)
    series: list[Series] = Field(default_factory=list, max_length=40)
    long_form: str = Field(default="", max_length=1200)
    shorts: str = Field(default="", max_length=1200)
    evergreen: str = Field(default="", max_length=1200)
    trending: str = Field(default="", max_length=1200)
    retention: str = Field(default="", max_length=1200)
    videos_per_month: int = Field(default=0, ge=0, le=60)
    hours_per_week: int = Field(default=0, ge=0, le=120)


class StorageSettings(BaseModel):
    trash_days: int = Field(default=0, ge=0, le=3650)  # 0 keeps deleted items until the owner empties the trash
    draft_days: int = Field(default=7, ge=0, le=365)  # draft previews older than this are removed; 0 keeps them
    warn_free_gb: int = Field(default=10, ge=1, le=500)


class NotificationSettings(BaseModel):
    levels: list[Literal["info", "action", "error"]] = ["info", "action", "error"]


class InterfaceSettings(BaseModel):
    advanced: bool = False


Platform = Literal["youtube", "youtube_shorts", "tiktok", "instagram", "facebook", "x"]


class PlatformLimit(BaseModel):
    max_seconds: int = Field(ge=5, le=43_200)
    caption_chars: int = Field(ge=50, le=25_000)
    hashtags: int = Field(ge=0, le=30)


class PlatformSettings(BaseModel):
    """The owner's corrections to the built-in limits, because platforms change them without notice."""
    limits: dict[Platform, PlatformLimit] = {}


class WorkflowDefaults(BaseModel):
    review_mode: Literal["guided", "autopilot"] = "guided"
    format: Literal["landscape", "vertical", "square"] = "landscape"
    target_minutes: float = Field(default=8, ge=0.3, le=60)
    language: str = Field(default="English", max_length=60)
    tone: str = Field(default="Restrained, evidence-led documentary narration", max_length=300)
    tts_provider: str = Field(default_factory=lambda: settings.tts_provider or "edge_tts", max_length=40)
    tts_voice: str = Field(default="", max_length=200)
    footage_providers: list[Literal["wikimedia", "internet_archive", "nasa", "pexels"]] = ["wikimedia", "internet_archive", "nasa"]
    allow_title_cards: bool = True
    platforms: list[Platform] = Field(default_factory=list, max_length=6)  # extra versions made besides the main video


SCHEMAS: dict[str, type[BaseModel]] = {"ai": AISettings, "automation": AutomationSettings, "workflow": WorkflowDefaults, "platforms": PlatformSettings,
                                     "compliance": ComplianceSettings, "voice": VoiceSettings, "brand": BrandSettings, "strategy": StrategySettings, "storage": StorageSettings, "notifications": NotificationSettings, "interface": InterfaceSettings}


def read(name: str) -> BaseModel:
    with SessionLocal() as db:
        row = db.get(AppSetting, name)
        value = row.value_json if row else {}
    try:
        return SCHEMAS[name].model_validate(value)
    except ValidationError:
        logger.exception("Stored %s settings are invalid; using defaults", name)
        return SCHEMAS[name]()


def write(name: str, value: dict) -> BaseModel:
    data = SCHEMAS[name].model_validate(value)
    with SessionLocal.begin() as db:
        db.merge(AppSetting(key=name, value_json=data.model_dump()))
    return data
