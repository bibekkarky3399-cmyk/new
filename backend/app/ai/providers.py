"""Adapters for each provider protocol. They translate one request and classify failures; policy lives in gateway.py."""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from urllib.parse import urlsplit
import httpx
from app.core.job_queue import PermanentError, RetryableError, check_cancelled
from app.core.secrets import redact

KINDS = {
    "ollama": "http://127.0.0.1:11434",
    "openai_compatible": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
}
# USD per million tokens (input, output), first-party list prices. The owner can override them per provider.
ANTHROPIC_PRICES = {"claude-opus-5-6": (4.0, 20.0), "claude-sonnet-5-6": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0)}
ANTHROPIC_DEFAULT = "claude-opus-5-6"
# Models that accept the server-side refusal fallback.
FALLBACK_MODELS = ("claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5")


@dataclass
class Target:
    """A resolved provider and model, with the key decrypted only for the lifetime of a call."""
    name: str
    kind: str
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    provider_id: int | None = None
    timeout: int = 180
    max_retries: int = 2
    rpm: int = 30
    context_tokens: int = 8192
    input_price: float | None = None
    output_price: float | None = None

    @property
    def local(self) -> bool:
        return self.kind == "ollama" or urlsplit(self.base_url).hostname in ("localhost", "127.0.0.1", "::1")

    def prices(self) -> tuple[float, float] | None:
        if self.input_price is not None and self.output_price is not None:
            return self.input_price, self.output_price
        if self.local:
            return 0.0, 0.0
        return ANTHROPIC_PRICES.get(self.model) if self.kind == "anthropic" else None

    def cost(self, input_tokens: int, output_tokens: int) -> float | None:
        prices = self.prices()
        return None if prices is None else (input_tokens * prices[0] + output_tokens * prices[1]) / 1_000_000


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    truncated: bool = False


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, min(600.0, float(value)))
    except ValueError:
        try:
            return max(0.0, min(600.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()))
        except (ValueError, TypeError):
            return None


def _status_error(name: str, status: int, body: str, retry_after: str | None = None) -> Exception:
    detail = redact(body)[:400]
    if status == 429 and "insufficient_quota" in body:
        return PermanentError(f"{name}: the account has no remaining quota.")
    if status in (408, 409, 425, 429) or status >= 500:
        return RetryableError(f"{name} returned HTTP {status}: {detail}", _retry_after(retry_after))
    reason = {401: "the API key was rejected", 403: "access was denied", 404: "the model or address was not found"}.get(status, "the request was rejected")
    return PermanentError(f"{name}: {reason} (HTTP {status}). {detail}")


def _client(t: Target) -> httpx.Client:
    # trust_env=False for local servers keeps a system proxy from intercepting loopback traffic.
    headers = {"Authorization": f"Bearer {t.api_key}"} if t.api_key else {}
    return httpx.Client(base_url=t.base_url.rstrip("/") + "/", headers=headers, timeout=httpx.Timeout(t.timeout, connect=10), trust_env=not t.local)


def _network(t: Target, exc: Exception) -> Exception:
    hint = " Is Ollama running?" if t.kind == "ollama" else ""
    error = RetryableError(f"{t.name} did not respond ({type(exc).__name__}).{hint}")
    # After the request was sent, a remote provider may have worked and charged even though no reply arrived.
    never_sent = any(isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError)) for e in (exc, exc.__cause__, exc.__context__))
    error.maybe_billed = not t.local and not never_sent
    return error


def _ollama(t: Target, system: str, user: str, schema: dict | None, max_tokens: int, keep_alive: str) -> Completion:
    body = {"model": t.model, "stream": True, "keep_alive": keep_alive, "options": {"num_predict": max_tokens, "num_ctx": t.context_tokens},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **({"format": schema} if schema else {})}
    parts, last = [], {}
    try:
        with _client(t) as http, http.stream("POST", "api/chat", json=body) as res:
            if res.status_code != 200:
                raise _status_error(t.name, res.status_code, res.read().decode("utf-8", "replace"))
            for i, line in enumerate(res.iter_lines()):
                if not line:
                    continue
                last = json.loads(line)
                if last.get("error"):
                    raise RetryableError(f"{t.name}: {str(last['error'])[:300]}")
                parts.append(last.get("message", {}).get("content", ""))
                if i % 40 == 0:
                    check_cancelled()  # closing the stream stops generation and frees the GPU
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise _network(t, exc) from exc
    if not last.get("done"):
        raise RetryableError(f"{t.name} closed the connection before finishing.")
    return Completion("".join(parts), last.get("prompt_eval_count", 0), last.get("eval_count", 0), t.model, last.get("done_reason") == "length")


def _openai(t: Target, system: str, user: str, schema: dict | None, max_tokens: int) -> Completion:
    limit = "max_completion_tokens" if urlsplit(t.base_url).hostname == "api.openai.com" else "max_tokens"
    body = {"model": t.model, limit: max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    formats = [{"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}, {"type": "json_object"}, None] if schema else [None]
    try:
        with _client(t) as http:
            for fmt in formats:  # compatible servers differ in which structured-output mode they accept
                res = http.post("chat/completions", json={**body, **({"response_format": fmt} if fmt else {})})
                if res.status_code not in (400, 422) or fmt is None:
                    break
            if res.status_code != 200:
                raise _status_error(t.name, res.status_code, res.text, res.headers.get("retry-after"))
            data = res.json()
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise _network(t, exc) from exc
    choice = (data.get("choices") or [{}])[0]
    usage = data.get("usage") or {}
    return Completion((choice.get("message") or {}).get("content") or "", usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), data.get("model") or t.model, choice.get("finish_reason") == "length")


def _anthropic_client(t: Target):
    import anthropic
    return anthropic.Anthropic(api_key=t.api_key, base_url=t.base_url, timeout=t.timeout, max_retries=0)


def _anthropic_error(t: Target, exc: Exception) -> Exception:
    import anthropic
    if isinstance(exc, anthropic.APIStatusError):
        return _status_error(t.name, exc.status_code, exc.message, exc.response.headers.get("retry-after"))
    return _network(t, exc)


def _with_usage(tokens_in: int, tokens_out: int, exc: Exception) -> Exception:
    exc.usage = (tokens_in, tokens_out)
    return exc


def _anthropic(t: Target, system: str, user: str, schema: type | None, max_tokens: int, effort: str) -> Completion:
    import anthropic
    extra: dict = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if t.model.startswith(FALLBACK_MODELS) else {}
    output: dict = {"effort": effort} if not t.model.startswith("claude-haiku-4") else {}
    if schema:
        output["format"] = {"type": "json_schema", "schema": anthropic.transform_schema(schema)}
    try:
        with _anthropic_client(t) as client, client.beta.messages.stream(
            model=t.model, max_tokens=max_tokens, system=system, cache_control={"type": "ephemeral"},
            messages=[{"role": "user", "content": user}], **({"output_config": output} if output else {}), **extra,
        ) as stream:
            for i, _ in enumerate(stream):
                if i % 40 == 0:
                    check_cancelled()
            message = stream.get_final_message()
    except anthropic.APIError as exc:
        raise _anthropic_error(t, exc) from exc
    usage = message.usage
    # Cached input is billed differently, so counting it at the full input rate keeps the budget conservative.
    tokens_in = usage.input_tokens + (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
    if message.stop_reason == "refusal":
        raise _with_usage(tokens_in, usage.output_tokens, PermanentError(f"{t.name} declined this request for safety reasons. Reword the topic or use another provider."))
    if message.stop_reason == "schema_enforcement_failed":
        raise _with_usage(tokens_in, usage.output_tokens, RetryableError(f"{t.name} could not produce the required structure."))
    return Completion("".join(b.text for b in message.content if b.type == "text"), tokens_in, usage.output_tokens, message.model, message.stop_reason == "max_tokens")


def complete(t: Target, system: str, user: str, schema: type | None, max_tokens: int, tier: str = "standard", keep_alive: str = "2m") -> Completion:
    if t.kind == "anthropic":
        return _anthropic(t, system, user, schema, max_tokens, {"light": "low", "standard": "medium", "heavy": "high"}[tier])
    raw = schema.model_json_schema() if schema else None
    if raw:
        user = f"{user}\n\nReply with one JSON object only, matching this JSON Schema:\n{json.dumps(raw, separators=(',', ':'))}"
    return _ollama(t, system, user, raw, max_tokens, keep_alive) if t.kind == "ollama" else _openai(t, system, user, raw, max_tokens)


def list_models(t: Target) -> list[str]:
    """Ask the provider which models are usable. This is also the free connection test."""
    if t.kind == "anthropic":
        import anthropic
        try:
            with _anthropic_client(t) as client:
                return [m.id for m in client.models.list(limit=100)]
        except anthropic.APIError as exc:
            raise _anthropic_error(t, exc) from exc
    path, key, name = ("api/tags", "models", "name") if t.kind == "ollama" else ("models", "data", "id")
    try:
        with _client(t) as http:
            res = http.get(path, timeout=20)
            if res.status_code != 200:
                raise _status_error(t.name, res.status_code, res.text)
            return sorted(str(m[name]) for m in res.json().get(key) or [])
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise _network(t, exc) from exc


def unload(t: Target) -> None:
    """Release a local Ollama model from GPU memory now."""
    try:
        with _client(t) as http:
            res = http.post("api/generate", json={"model": t.model, "keep_alive": 0}, timeout=30)
        if res.status_code != 200:
            raise _status_error(t.name, res.status_code, res.text)
    except httpx.HTTPError as exc:
        raise _network(t, exc) from exc
