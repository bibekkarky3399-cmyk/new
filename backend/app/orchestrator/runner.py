"""Provider-backed agent execution runner with cost caps and strict contract envelopes.

No LLM call is made unless an API key is explicitly configured in the environment.
"""
from __future__ import annotations
import json
import os
from urllib.request import Request, urlopen


def provider_status() -> dict:
    openai_key = bool(os.getenv("OPENAI_API_KEY", "").strip())
    anthropic_key = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    preferred = os.getenv("AGENT_PROVIDER", "").strip().lower()
    active = "none"
    if preferred == "anthropic" and anthropic_key:
        active = "anthropic"
    elif preferred == "openai" and openai_key:
        active = "openai_compatible"
    elif openai_key:
        active = "openai_compatible"
    elif anthropic_key:
        active = "anthropic"
    return {
        "configured": active != "none",
        "active_provider": active,
        "openai_key_set": openai_key,
        "anthropic_key_set": anthropic_key,
        "model": os.getenv("AGENT_MODEL", "gpt-4o-mini" if active == "openai_compatible" else "claude-3-5-sonnet-latest" if active == "anthropic" else ""),
        "max_tokens": int(os.getenv("AGENT_MAX_TOKENS", "1200") or 1200),
    }


def _call_openai_compatible(system_prompt: str, user_prompt: str, model: str, max_tokens: int) -> dict:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    body = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }).encode("utf-8")
    req = Request(
        f"{base}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage", {})
    return {"content": content, "usage": usage, "provider": "openai_compatible", "model": model}


def _call_anthropic(system_prompt: str, user_prompt: str, model: str, max_tokens: int) -> dict:
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    body = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }).encode("utf-8")
    req = Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    blocks = data.get("content", [])
    content = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    usage = data.get("usage", {})
    return {"content": content, "usage": usage, "provider": "anthropic", "model": model}


def execute_agent_contract(agent: dict, task_input: dict) -> dict:
    """Execute an agent contract when an LLM provider is configured.

    Returns {'mode': 'prepared_not_executed', ...} cleanly when no key is set.
    """
    status = provider_status()
    if not status["configured"]:
        return {
            "mode": "prepared_not_executed",
            "provider": "none",
            "message": "No LLM provider API key configured (set OPENAI_API_KEY or ANTHROPIC_API_KEY in .env). Task packet persisted only.",
        }
    system_prompt = (
        f"You are the {agent['name']} specialist in YouTube AI Studio ({agent['department']} department). "
        f"Responsibility: {agent['responsibility']} "
        f"Expected outputs: {', '.join(agent['outputs'])}. "
        f"Tool allowlist (advisory — you cannot execute tools directly): {', '.join(agent['tools'])}. "
        "Never fabricate facts, URLs, view counts, or licenses. Respond clearly and concisely in structured Markdown or JSON."
    )
    user_prompt = json.dumps(task_input, indent=2, ensure_ascii=False)[:8000]
    max_tokens = max(128, min(4000, status["max_tokens"]))
    model = status["model"]
    if status["active_provider"] == "anthropic":
        res = _call_anthropic(system_prompt, user_prompt, model, max_tokens)
    else:
        res = _call_openai_compatible(system_prompt, user_prompt, model, max_tokens)
    return {
        "mode": "executed",
        "provider": res["provider"],
        "model": res["model"],
        "usage": res["usage"],
        "response": res["content"],
    }
