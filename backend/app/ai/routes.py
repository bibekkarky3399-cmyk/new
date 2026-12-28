from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from app.ai import gateway, providers
from app.core import app_settings
from app.core.job_queue import PermanentError, RetryableError
from app.core.secrets import SecretError, decrypt, encrypt, mask, remember
from app.database.session import get_db
from app.models.ai import AgentConfig, AICache, AIProvider, AIUsage

router = APIRouter(prefix="/api/ai", tags=["ai"])


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["ollama", "openai_compatible", "anthropic"]
    base_url: str = Field(default="", max_length=400)
    api_key: str | None = Field(default=None, max_length=1000)  # omit to keep, "" to delete
    default_model: str = Field(default="", max_length=160)
    enabled: bool = True
    timeout_seconds: int = Field(default=180, ge=5, le=1800)
    max_retries: int = Field(default=2, ge=0, le=6)
    requests_per_minute: int = Field(default=30, ge=1, le=1000)
    context_tokens: int = Field(default=8192, ge=2048, le=2_000_000)
    input_price: float | None = Field(default=None, ge=0)
    output_price: float | None = Field(default=None, ge=0)

    @field_validator("base_url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value:
            return value
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
            raise ValueError("Enter a full http(s) address without credentials.")
        if parts.scheme == "http" and parts.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Use https for servers that are not on this computer.")
        return value


def provider_dict(p: AIProvider) -> dict:
    try:
        hint, problem = mask(decrypt(p.api_key_ciphertext)), ""
    except SecretError as exc:
        hint, problem = "", str(exc)
    return {"id": p.id, "name": p.name, "kind": p.kind, "base_url": p.base_url or providers.KINDS[p.kind], "api_key_set": bool(p.api_key_ciphertext), "api_key_hint": hint, "key_problem": problem,
            "default_model": p.default_model, "enabled": p.enabled, "timeout_seconds": p.timeout_seconds, "max_retries": p.max_retries, "requests_per_minute": p.requests_per_minute,
            "context_tokens": p.context_tokens, "input_price": p.input_price, "output_price": p.output_price, "last_test_ok": p.last_test_ok, "last_test_message": p.last_test_message,
            "last_test_at": p.last_test_at.isoformat() if p.last_test_at else None}


def _provider(db: Session, provider_id: int) -> AIProvider:
    p = db.get(AIProvider, provider_id)
    if not p:
        raise HTTPException(404, "Provider not found.")
    return p


def _apply(p: AIProvider, body: ProviderIn) -> None:
    if p.base_url and body.base_url != p.base_url and body.api_key is None and p.api_key_ciphertext:
        raise HTTPException(422, "Enter the API key again when changing the address, so a saved key is never sent to a new server.")
    for key, value in body.model_dump(exclude={"api_key"}).items():
        setattr(p, key, value)
    p.base_url = body.base_url or providers.KINDS[body.kind]
    if body.api_key is not None:
        remember(body.api_key.strip())
        p.api_key_ciphertext = encrypt(body.api_key.strip())
    p.last_test_ok, p.last_test_message, p.last_test_at = None, "", None


@router.get("/status")
def ai_status():
    return gateway.status()


@router.get("/providers")
def list_providers(db: Session = Depends(get_db)):
    return [provider_dict(p) for p in db.query(AIProvider).order_by(AIProvider.id)]


@router.post("/providers", status_code=201)
def create_provider(body: ProviderIn, db: Session = Depends(get_db)):
    p = AIProvider(name=body.name, kind=body.kind)
    _apply(p, body)
    db.add(p)
    db.commit()
    return provider_dict(p)


@router.put("/providers/{provider_id}")
def update_provider(provider_id: int, body: ProviderIn, db: Session = Depends(get_db)):
    p = _provider(db, provider_id)
    _apply(p, body)
    db.commit()
    return provider_dict(p)


@router.delete("/providers/{provider_id}")
def delete_provider(provider_id: int, db: Session = Depends(get_db)):
    db.delete(_provider(db, provider_id))
    for c in db.query(AgentConfig).filter_by(provider_id=provider_id):
        c.provider_id, c.model = None, ""
    db.commit()
    ai = app_settings.read("ai")
    data = ai.model_dump()
    for tier in ("light", "standard", "heavy"):
        if data[tier]["provider_id"] == provider_id:
            data[tier] = {}
    app_settings.write("ai", data)
    return {"deleted": True, "id": provider_id}


@router.post("/providers/{provider_id}/test")
def test_provider(provider_id: int, db: Session = Depends(get_db)):
    """List the provider's models. Uses no tokens, and reports whether the chosen model exists."""
    p = _provider(db, provider_id)
    models: list[str] = []
    try:
        t = providers.Target(name=p.name, kind=p.kind, base_url=p.base_url, model=p.default_model, api_key=decrypt(p.api_key_ciphertext))
        models = providers.list_models(t)
        wanted = p.default_model or (providers.ANTHROPIC_DEFAULT if p.kind == "anthropic" else "")
        ok = bool(wanted) and (wanted in models or f"{wanted}:latest" in models)
        message = f"Connected. {len(models)} models available." if ok else (f"Connected, but the model “{wanted}” is not available here." if wanted else "Connected. Now choose a default model.")
    except (PermanentError, RetryableError, SecretError) as exc:
        ok, message = False, str(exc)
    p.last_test_ok, p.last_test_message, p.last_test_at = ok, message, datetime.now(timezone.utc)
    db.commit()
    return {"ok": ok, "message": message, "models": models, "provider": provider_dict(p)}


@router.post("/providers/{provider_id}/unload")
def unload_model(provider_id: int, db: Session = Depends(get_db)):
    p = _provider(db, provider_id)
    if p.kind != "ollama" or not p.default_model:
        raise HTTPException(409, "Only a local Ollama model can be unloaded.")
    try:
        providers.unload(gateway.target_for(p))
    except (PermanentError, RetryableError) as exc:
        raise HTTPException(502, str(exc))
    return {"unloaded": p.default_model}


@router.get("/usage")
def usage(db: Session = Depends(get_db)):
    recent = [{"id": u.id, "at": u.at.isoformat(), "provider": u.provider, "model": u.model, "task": u.task, "workflow_id": u.workflow_id, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens, "cost_usd": u.cost_usd, "latency_ms": u.latency_ms, "status": u.status, "error": u.error}
              for u in db.query(AIUsage).order_by(AIUsage.id.desc()).limit(100)]
    return {**gateway.usage_summary(), "limits": app_settings.read("ai").model_dump(), "recent": recent}


@router.delete("/cache")
def clear_cache(db: Session = Depends(get_db)):
    count = db.query(AICache).delete()
    db.commit()
    return {"deleted": count}
