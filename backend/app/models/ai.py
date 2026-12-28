from datetime import datetime, timezone
from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class AIProvider(Base):
    __tablename__ = "ai_providers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))  # ollama | openai_compatible | anthropic
    base_url: Mapped[str] = mapped_column(String(400), default="")
    api_key_ciphertext: Mapped[str] = mapped_column(Text, default="")
    default_model: Mapped[str] = mapped_column(String(160), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=180)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    requests_per_minute: Mapped[int] = mapped_column(Integer, default=30)
    context_tokens: Mapped[int] = mapped_column(Integer, default=8192)
    input_price: Mapped[float | None] = mapped_column(Float, nullable=True)  # USD per million tokens
    output_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_message: Mapped[str] = mapped_column(Text, default="")
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AIUsage(Base):
    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    provider: Mapped[str] = mapped_column(String(120), default="")
    model: Mapped[str] = mapped_column(String(160), default="")
    task: Mapped[str] = mapped_column(String(80), default="", index=True)
    agent_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    workflow_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)  # None means the price is unknown
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | invalid | error | cached
    error: Mapped[str] = mapped_column(Text, default="")


class AICache(Base):
    __tablename__ = "ai_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    response_json: Mapped[dict] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AgentConfig(Base):
    __tablename__ = "agent_configs"
    agent_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    provider_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model: Mapped[str] = mapped_column(String(160), default="")
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    instructions: Mapped[str] = mapped_column(Text, default="")
