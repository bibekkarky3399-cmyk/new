"""The only path from the application to a model: routing, limits, retries, cache, validation and accounting."""
from __future__ import annotations
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, TypeVar
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from app.ai import providers
from app.ai.providers import ANTHROPIC_DEFAULT, KINDS, Target
from app.core import app_settings
from app.core.job_queue import JobCancelled, PermanentError, RetryableError, backoff_seconds, check_cancelled, job_log
from app.core.secrets import decrypt, remember
from app.database.session import SessionLocal
from app.models.control import ServiceUsage
from app.models.ai import AgentConfig, AICache, AIProvider, AIUsage

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
_call_lock = threading.Lock()  # one model call at a time: never two local models in GPU memory
_recent: dict[str, deque] = {}


class NotConfigured(PermanentError):
    pass


class BudgetExceeded(PermanentError):
    pass


@dataclass
class RunScope:
    """Accounting identity for calls made on behalf of one agent run."""
    agent_run_id: int | None = None
    workflow_id: int | None = None
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = 0.0
    calls: int = 0
    cached: int = 0
    salt: str = ""  # changes the cache key when the owner asked for a new answer


scope: ContextVar[RunScope | None] = ContextVar("ai_scope", default=None)


@dataclass
class Result:
    data: BaseModel
    model: str = ""
    cached: bool = False
    problems: list[str] = field(default_factory=list)


def target_for(p: AIProvider, model: str = "") -> Target:
    name = model or p.default_model or (ANTHROPIC_DEFAULT if p.kind == "anthropic" else "")
    if not name:
        raise NotConfigured(f"Choose a default model for {p.name}.")
    own_price = name == p.default_model
    return Target(name=p.name, kind=p.kind, base_url=p.base_url or KINDS[p.kind], model=name, api_key=decrypt(p.api_key_ciphertext), provider_id=p.id,
                  timeout=p.timeout_seconds, max_retries=p.max_retries, rpm=p.requests_per_minute, context_tokens=p.context_tokens,
                  input_price=p.input_price if own_price else None, output_price=p.output_price if own_price else None)


def _env_target() -> Target | None:
    """Keys in .env keep working without any setup in the interface."""
    keys = {"openai": os.getenv("OPENAI_API_KEY", "").strip(), "anthropic": os.getenv("ANTHROPIC_API_KEY", "").strip()}
    preferred = os.getenv("AGENT_PROVIDER", "").strip().lower()
    kind = preferred if keys.get(preferred) else next((k for k, v in keys.items() if v), "")
    if not kind:
        return None
    remember(keys[kind])
    model = os.getenv("AGENT_MODEL", "").strip()
    if kind == "anthropic":
        return Target(name="Anthropic (.env)", kind="anthropic", base_url=KINDS["anthropic"], model=model or ANTHROPIC_DEFAULT, api_key=keys[kind])
    if not model:
        return None  # model names change too often to guess one
    return Target(name="OpenAI-compatible (.env)", kind="openai_compatible", base_url=os.getenv("OPENAI_BASE_URL", "").strip() or KINDS["openai_compatible"], model=model, api_key=keys[kind])


def resolve(agent_id: str | None = None, tier: str = "standard") -> Target:
    """Agent override, then the model chosen for this task's complexity, then the first enabled provider."""
    ai = app_settings.read("ai")
    with SessionLocal() as db:
        enabled = {p.id: p for p in db.scalars(select(AIProvider).where(AIProvider.enabled).order_by(AIProvider.id))}
        config = db.get(AgentConfig, agent_id) if agent_id else None
        choices = ([(config.provider_id, config.model)] if config else []) + [(getattr(ai, tier).provider_id, getattr(ai, tier).model)]
        for provider_id, model in choices:
            if provider_id in enabled:
                return target_for(enabled[provider_id], model)
        for p in enabled.values():
            if p.default_model or p.kind == "anthropic":
                return target_for(p)
    target = _env_target()
    if not target:
        raise NotConfigured("No AI provider is configured. Add one under AI providers. Ollama is free and runs locally.")
    return target


def status() -> dict:
    try:
        t = resolve()
        return {"configured": True, "active_provider": t.kind, "provider_name": t.name, "model": t.model, "local": t.local, "message": ""}
    except PermanentError as exc:
        return {"configured": False, "active_provider": "none", "provider_name": "", "model": "", "local": False, "message": str(exc)}
    except RuntimeError as exc:  # undecryptable key
        return {"configured": False, "active_provider": "none", "provider_name": "", "model": "", "local": False, "message": str(exc)}


def _since(db, start: datetime) -> tuple[int, int, float]:
    row = db.execute(select(func.count(), func.coalesce(func.sum(AIUsage.input_tokens + AIUsage.output_tokens), 0), func.coalesce(func.sum(AIUsage.cost_usd), 0.0))
                     .where(AIUsage.at >= start, AIUsage.status != "cached")).one()
    # Pictures and voices share the same spending limits.
    other = db.scalar(select(func.coalesce(func.sum(ServiceUsage.cost_usd), 0.0)).where(ServiceUsage.at >= start))
    return int(row[0]), int(row[1]), float(row[2]) + float(other)


def usage_summary() -> dict:
    now = datetime.now(timezone.utc)
    day, month = now.replace(hour=0, minute=0, second=0, microsecond=0), now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with SessionLocal() as db:
        today, this_month = _since(db, day), _since(db, month)
        by_task = db.execute(select(AIUsage.task, AIUsage.model, func.count(), func.sum(AIUsage.input_tokens), func.sum(AIUsage.output_tokens), func.sum(AIUsage.cost_usd))
                             .where(AIUsage.at >= month).group_by(AIUsage.task, AIUsage.model).order_by(func.count().desc()).limit(50)).all()
        cached = db.scalar(select(func.count()).where(AIUsage.status == "cached", AIUsage.at >= month))
        unpriced = db.scalar(select(func.count()).where(AIUsage.cost_usd.is_(None), AIUsage.at >= month, AIUsage.input_tokens > 0))
    return {"today": dict(zip(("calls", "tokens", "cost_usd"), today)), "month": dict(zip(("calls", "tokens", "cost_usd"), this_month)), "cache_hits_month": cached, "calls_with_unknown_price_month": unpriced,
            "by_task": [{"task": r[0], "model": r[1], "calls": r[2], "input_tokens": r[3] or 0, "output_tokens": r[4] or 0, "cost_usd": r[5]} for r in by_task]}


def _check_budget(t: Target, est_input: int, max_tokens: int, run: RunScope | None) -> None:
    ai = app_settings.read("ai")
    summary = usage_summary()
    today, month = summary["today"], summary["month"]
    if t.prices() is None and not ai.allow_unpriced_models:
        raise BudgetExceeded(f"No price is known for {t.model} on {t.name}, so your spending limits cannot protect you. Enter its price under AI providers (for a second model, add the provider again with that model as its default), or allow unpriced models under Limits.")
    worst = t.cost(est_input, max_tokens) or 0.0
    problem = ""
    if today["calls"] >= ai.max_calls_per_day:
        problem = f"daily limit of {ai.max_calls_per_day} model calls"
    elif today["tokens"] + est_input + max_tokens > ai.max_tokens_per_day:
        problem = f"daily limit of {ai.max_tokens_per_day:,} tokens"
    elif worst and today["cost_usd"] + worst > ai.max_cost_usd_per_day:
        problem = f"daily spending limit of ${ai.max_cost_usd_per_day:.2f}"
    elif worst and month["cost_usd"] + worst > ai.max_cost_usd_per_month:
        problem = f"monthly spending limit of ${ai.max_cost_usd_per_month:.2f}"
    elif run and run.workflow_id:
        with SessionLocal() as db:
            used = db.scalar(select(func.count()).where(AIUsage.workflow_id == run.workflow_id, AIUsage.status != "cached"))
        if used >= ai.max_calls_per_workflow:
            problem = f"limit of {ai.max_calls_per_workflow} model calls for one workflow"
    if problem:
        raise BudgetExceeded(f"This call could exceed the {problem}. Raise it in Settings, AI limits, to continue.")


def _throttle(t: Target) -> None:
    hits = _recent.setdefault(f"{t.kind}:{t.base_url}", deque())
    while True:
        now = time.monotonic()
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) < max(1, t.rpm):
            hits.append(now)
            return
        check_cancelled()
        time.sleep(min(1.0, 60 - (now - hits[0])))


def _record(t: Target, task: str, run: RunScope | None, started: float, tokens=(0, 0), state="ok", error="") -> None:
    cost = 0.0 if state == "cached" else t.cost(*tokens)
    with SessionLocal.begin() as db:
        db.add(AIUsage(provider=t.name, model=t.model, task=task, agent_run_id=run.agent_run_id if run else None, workflow_id=run.workflow_id if run else None,
                       input_tokens=tokens[0], output_tokens=tokens[1], cost_usd=cost, latency_ms=int((time.monotonic() - started) * 1000), status=state, error=error[:1000]))
    if run:
        run.provider, run.model = t.name, t.model
        run.input_tokens += tokens[0]
        run.output_tokens += tokens[1]
        run.calls += state != "cached"
        run.cached += state == "cached"
        run.cost = None if cost is None or run.cost is None else run.cost + cost


def extract_json(text: str) -> dict:
    """Accept a JSON object even when a small model wraps it in reasoning tags or a code fence."""
    text = re.sub(r"(?s)<think>.*?</think>", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The reply contains no JSON object.")
    return json.loads(text[start:end + 1])


def _parse(text: str, schema: type[T], check: Callable[[T], list[str]] | None) -> tuple[T | None, list[str]]:
    try:
        data = schema.model_validate(extract_json(text))
    except ValidationError as exc:
        return None, [f"{'.'.join(map(str, e['loc'])) or 'root'}: {e['msg']}" for e in exc.errors()[:12]]
    except ValueError as exc:
        return None, [str(exc)[:300]]
    return data, check(data) if check else []


def _billed(exc: Exception, worst: tuple[int, int]) -> tuple[int, int]:
    """Tokens to charge for a failed call: what the provider reported, or an upper estimate when it went silent."""
    return getattr(exc, "usage", None) or (worst if getattr(exc, "maybe_billed", False) else (0, 0))


def _call(t: Target, task: str, system: str, user: str, schema, max_tokens: int, tier: str, run: RunScope | None) -> providers.Completion:
    keep_alive = app_settings.read("ai").ollama_keep_alive
    for attempt in range(1, t.max_retries + 2):
        check_cancelled()
        started = time.monotonic()
        with _call_lock:
            worst = (0, 0) if t.local else ((len(system) + len(user)) // 3, max_tokens)
            _check_budget(t, (len(system) + len(user)) // 3, max_tokens, run)
            _throttle(t)
            try:
                done = providers.complete(t, system, user, schema, max_tokens, tier, keep_alive)
                _record(t, task, run, started, (done.input_tokens, done.output_tokens))
                return done
            except JobCancelled:
                _record(t, task, run, started, worst, state="cancelled", error="Cancelled; tokens are an upper estimate.")
                raise
            except RetryableError as exc:
                _record(t, task, run, started, _billed(exc, worst), state="error", error=str(exc))
                if attempt > t.max_retries:
                    raise
                delay = exc.retry_after if exc.retry_after is not None else backoff_seconds(attempt)
                message = str(exc)
            except PermanentError as exc:
                _record(t, task, run, started, _billed(exc, worst), state="error", error=str(exc))
                raise
        if delay > 120:
            raise RetryableError(message, delay)  # long waits belong to the job queue, not a sleeping thread
        job_log(f"{message} Retrying in {delay:.0f}s.", "warning")
        until = time.monotonic() + delay
        while time.monotonic() < until:
            check_cancelled()
            time.sleep(min(0.5, delay))
    raise AssertionError("unreachable")


def generate(task: str, system: str, user: str, schema: type[T], *, agent_id: str | None = None, tier: str = "standard",
             max_tokens: int = 4000, check: Callable[[T], list[str]] | None = None, use_cache: bool = True) -> Result:
    """Return validated output of ``schema``. An invalid reply gets one repair attempt, then fails."""
    ai, run = app_settings.read("ai"), scope.get()
    t = resolve(agent_id, tier)
    max_tokens = min(max_tokens, ai.max_output_tokens)
    # Rough guard (3 characters per token): an overflowing prompt would be cut silently by local servers.
    budget = t.context_tokens - max_tokens
    if t.local and (len(system) + len(user)) // 3 > budget:
        if budget < 500:
            raise PermanentError(f"{t.name}: context size {t.context_tokens} is too small for {max_tokens} output tokens. Increase the context size.")
        raise PermanentError(f"The {task} input does not fit in the {t.context_tokens}-token context of {t.model}. Increase the provider's context size or shorten the material.")
    key = hashlib.sha256(json.dumps([t.kind, t.base_url, t.model, tier, system, user, schema.model_json_schema(), max_tokens, *([run.salt] if run and run.salt else [])], sort_keys=True).encode()).hexdigest()
    if use_cache and ai.cache_days:
        with SessionLocal() as db:
            hit = db.get(AICache, key)
            fresh = hit and hit.created_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc) - timedelta(days=ai.cache_days)
            if fresh:
                data, problems = _parse(json.dumps(hit.response_json), schema, check)
                if data is not None and not problems:
                    _record(t, task, run, time.monotonic(), state="cached")
                    return Result(data, hit.model, True)
    prompt, problems = user, []
    for repair in (False, True):
        done = _call(t, task, system, prompt, schema, max_tokens, tier, run)
        data, problems = _parse(done.text, schema, check)
        if done.truncated and data is None:
            problems = [f"The reply was cut off at {max_tokens} tokens. Be more concise.", *problems]
        if data is not None and not problems:
            with SessionLocal.begin() as db:
                db.merge(AICache(key=key, response_json=data.model_dump(mode="json"), model=done.model, created_at=datetime.now(timezone.utc)))
            return Result(data, done.model)
        job_log(f"{task}: reply failed validation ({'; '.join(problems)[:300]}).", "warning")
        excerpt = done.text[: max(0, (budget * 3 - len(system) - len(user) - 1500)) if t.local else 20000]
        prompt = f"{user}\n\nYour previous reply was rejected.\nProblems:\n- " + "\n- ".join(problems) + (f"\n\nPrevious reply:\n{excerpt}" if excerpt else "") + "\n\nReturn a corrected, complete reply."
    raise PermanentError(f"{t.model} did not return valid output for {task}: {'; '.join(problems)[:600]}")


def prune_cache() -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=app_settings.read("ai").cache_days)
    with SessionLocal.begin() as db:
        return db.query(AICache).filter(AICache.created_at < cutoff).delete()
