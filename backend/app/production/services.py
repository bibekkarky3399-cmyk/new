"""Outside and local services that make pictures and voices, with prices, spending checks and usage records."""
from __future__ import annotations
import base64
import json
import random
import threading
import time
from urllib.parse import urlsplit
import httpx
from app.ai import gateway
from app.core import app_settings
from app.core.job_queue import PermanentError, RetryableError, check_cancelled
from app.core.net import fetch
from app.core.secrets import decrypt, redact
from app.database.session import SessionLocal
from app.models.control import ServiceProvider, ServiceUsage

DRIVERS = {
    "openai_images": {"kind": "image", "name": "OpenAI-compatible images", "url": "https://api.openai.com/v1", "unit": "picture", "note": "Paid. Prompts and reference pictures are sent to the service."},
    "automatic1111": {"kind": "image", "name": "Stable Diffusion WebUI (AUTOMATIC1111, Forge)", "url": "http://127.0.0.1:7860", "unit": "picture", "note": "Free and local. Start the WebUI with --api."},
    "comfyui": {"kind": "image", "name": "ComfyUI", "url": "http://127.0.0.1:8188", "unit": "picture", "note": "Free and local. Enter a checkpoint file name as the model, or paste a workflow saved with “Export (API)”."},
    "openai_speech": {"kind": "voice", "name": "OpenAI-compatible speech", "url": "https://api.openai.com/v1", "unit": "1,000 characters", "note": "Also works with local servers that copy this API, such as Kokoro-FastAPI."},
    "elevenlabs": {"kind": "voice", "name": "ElevenLabs", "url": "https://api.elevenlabs.io", "unit": "1,000 characters", "note": "Paid beyond its free tier. Narration text is sent to the service."},
}
OPENAI_VOICES = ("alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse")
_spend = threading.Lock()


def is_local(p: ServiceProvider) -> bool:
    return urlsplit(p.base_url).hostname in ("localhost", "127.0.0.1", "::1")


def price_of(p: ServiceProvider, units: float) -> float | None:
    if p.unit_price is not None:
        return p.unit_price * units
    return 0.0 if is_local(p) else None


def spend_problem(cost: float | None, name: str) -> str:
    """Why this purchase is not allowed now, or an empty string. Uses the same limits as the language models."""
    ai = app_settings.read("ai")
    if cost is None:
        return "" if ai.allow_unpriced_models else f"No price is saved for {name}, so your spending limits cannot protect you. Enter its price under AI providers."
    if not cost:
        return ""
    used = gateway.usage_summary()
    if used["today"]["cost_usd"] + cost > ai.max_cost_usd_per_day:
        return f"This would cost about ${cost:.3f} and pass your daily limit of ${ai.max_cost_usd_per_day:.2f}."
    if used["month"]["cost_usd"] + cost > ai.max_cost_usd_per_month:
        return f"This would cost about ${cost:.3f} and pass your monthly limit of ${ai.max_cost_usd_per_month:.2f}."
    return ""


def record(kind: str, provider: str, units: float, unit: str, cost: float | None, seconds: float, project_id: int | None = None, model: str = "", status: str = "ok", error: str = "") -> None:
    with SessionLocal.begin() as db:
        db.add(ServiceUsage(kind=kind, provider=provider, model=model, units=units, unit=unit, cost_usd=cost, seconds=round(seconds, 2), project_id=project_id, status=status, error=redact(error)[:1000]))


def _http(p: ServiceProvider, method: str, path: str, timeout: float = 300, **kwargs) -> httpx.Response:
    key = decrypt(p.api_key_ciphertext)
    headers = {**kwargs.pop("headers", {})}
    if key:
        headers |= {"xi-api-key": key} if p.driver == "elevenlabs" else {"Authorization": f"Bearer {key}"}
    try:
        res = httpx.request(method, p.base_url.rstrip("/") + path, headers=headers, timeout=httpx.Timeout(timeout, connect=8), **kwargs)
    except httpx.ConnectError as exc:
        raise RetryableError(f"{p.name} is not reachable at {p.base_url}. Is it running?") from exc
    except httpx.HTTPError as exc:
        error = RetryableError(f"{p.name} did not answer: {type(exc).__name__}")
        error.maybe_billed = True
        raise error from exc
    if res.status_code in (408, 429) or res.status_code >= 500:
        after = res.headers.get("retry-after", "")
        raise RetryableError(f"{p.name} returned HTTP {res.status_code}: {redact(res.text)[:200]}", float(after) if after.isdigit() else None)
    if res.status_code >= 400:
        raise PermanentError(f"{p.name} refused the request (HTTP {res.status_code}): {redact(res.text)[:300]}")
    return res


def _paid(p: ServiceProvider, units: float, project_id: int | None, work):
    """Check the limit, do the work, and record the cost even when the answer was lost."""
    unit, cost, started = DRIVERS[p.driver]["unit"], price_of(p, units), time.monotonic()
    args = (p.kind, p.name, units, unit)
    with _spend:  # one purchase at a time, so two cannot both fit under the same remaining budget
        if problem := spend_problem(cost, p.name):
            raise gateway.BudgetExceeded(problem)
        try:
            result = work()
        except Exception as exc:
            billed = cost if getattr(exc, "maybe_billed", False) else 0.0
            record(*args, billed, time.monotonic() - started, project_id, p.model, "error", str(exc))
            raise
        record(*args, cost, time.monotonic() - started, project_id, p.model)
        return result


def get(db, provider_id: int, kind: str) -> ServiceProvider:
    p = db.get(ServiceProvider, provider_id)
    if not p or p.kind != kind:
        raise PermanentError(f"Choose a saved {kind} service first.")
    if not p.enabled:
        raise PermanentError(f"{p.name} is switched off.")
    db.expunge(p)
    return p


# ---------- pictures ----------
def _free_gpu() -> None:
    """Ask Ollama to leave the graphics card before a local picture model loads; 8 GB cannot hold both."""
    from app.ai import providers
    try:
        target = gateway.resolve()
        if target.kind == "ollama":
            providers.unload(target)
    except (PermanentError, RetryableError, RuntimeError):
        return  # nothing is loaded or Ollama is not running


def _openai_image(p, prompt, negative, width, height, seed, reference, strength) -> bytes:
    size = "1536x1024" if width > height else "1024x1536" if height > width else "1024x1024"
    text = f"{prompt}\nAvoid: {negative}" if negative else prompt
    if reference:
        res = _http(p, "POST", "/images/edits", data={"model": p.model, "prompt": text, "size": size}, files={"image": ("reference.png", reference, "image/png")})
    else:
        res = _http(p, "POST", "/images/generations", json={"model": p.model, "prompt": text, "size": size, "n": 1})
    item = res.json()["data"][0]
    return base64.b64decode(item["b64_json"]) if item.get("b64_json") else fetch(item["url"], 40_000_000)[0]


def _a1111(p, prompt, negative, width, height, seed, reference, strength) -> bytes:
    options = p.options_json or {}
    body = {"prompt": prompt, "negative_prompt": negative, "width": width, "height": height, "seed": seed, "steps": int(options.get("steps", 25)), "cfg_scale": float(options.get("cfg", 6))}
    if p.model:
        body["override_settings"] = {"sd_model_checkpoint": p.model}
    if reference:
        body |= {"init_images": [base64.b64encode(reference).decode()], "denoising_strength": strength}
    return base64.b64decode(_http(p, "POST", "/sdapi/v1/img2img" if reference else "/sdapi/v1/txt2img", json=body, timeout=900).json()["images"][0].split(",")[-1])


def comfy_graph(p: ServiceProvider, prompt: str, negative: str, width: int, height: int, seed: int) -> dict:
    options = p.options_json or {}
    if own := options.get("workflow"):
        text = own if isinstance(own, str) else json.dumps(own)
        for name, value in (("prompt", prompt), ("negative", negative)):
            text = text.replace("{{%s}}" % name, json.dumps(value)[1:-1])
        for name, value in (("width", width), ("height", height), ("seed", seed)):
            text = text.replace('"{{%s}}"' % name, str(value)).replace("{{%s}}" % name, str(value))
        try:
            return json.loads(text)
        except ValueError as exc:
            raise PermanentError("The saved ComfyUI workflow is not valid JSON.") from exc
    if not p.model:
        raise PermanentError("Enter the checkpoint file name as the model, or paste a ComfyUI workflow.")
    return {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": p.model}}, "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["1", 1]}}, "4": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
            "5": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": int(options.get("steps", 25)), "cfg": float(options.get("cfg", 6)), "sampler_name": "euler", "scheduler": "normal", "denoise": 1, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
            "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}}, "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "studio"}}}


def _comfy(p, prompt, negative, width, height, seed, reference, strength) -> bytes:
    if reference:
        raise PermanentError("Reference pictures work with the WebUI and OpenAI-compatible services, not with this ComfyUI connection.")
    job = _http(p, "POST", "/prompt", json={"prompt": comfy_graph(p, prompt, negative, width, height, seed)}).json()["prompt_id"]
    until = time.monotonic() + 900
    while time.monotonic() < until:
        check_cancelled()
        done = _http(p, "GET", f"/history/{job}", timeout=30).json().get(job)
        if done and done.get("status", {}).get("status_str") == "error":
            raise PermanentError("ComfyUI reported an error in the workflow. Open ComfyUI to see it.")
        for node in (done or {}).get("outputs", {}).values():
            for image in node.get("images", []):
                return _http(p, "GET", "/view", params={k: image.get(k, "") for k in ("filename", "subfolder", "type")}).content
        time.sleep(1)
    raise RetryableError("ComfyUI did not finish within 15 minutes.")


def make_image(p: ServiceProvider, prompt: str, negative: str = "", width: int = 1024, height: int = 1024, seed: int | None = None, reference: bytes = b"", strength: float = 0.55, project_id: int | None = None) -> tuple[bytes, int]:
    seed = seed if seed is not None else random.randrange(2**31)
    if p.driver in ("automatic1111", "comfyui"):
        _free_gpu()
    run = {"openai_images": _openai_image, "automatic1111": _a1111, "comfyui": _comfy}[p.driver]
    return _paid(p, 1, project_id, lambda: run(p, prompt, negative, width // 8 * 8, height // 8 * 8, seed, reference, strength)), seed


# ---------- voices ----------
def speak(p: ServiceProvider, text: str, voice: str, rate: int, style: str, project_id: int | None = None) -> bytes:
    speed, options = 1 + rate / 100, p.options_json or {}

    def openai():
        body = {"model": p.model, "input": text, "voice": voice or options.get("voice") or "alloy", "response_format": "mp3", "speed": round(min(4, max(0.25, speed)), 2)}
        return _http(p, "POST", "/audio/speech", json={**body, **({"instructions": style} if style else {})}).content

    def eleven():
        if not voice:
            raise PermanentError("Choose an ElevenLabs voice first.")
        settings = {"stability": float(options.get("stability", 0.5)), "similarity_boost": float(options.get("similarity", 0.75)), "speed": round(min(1.2, max(0.7, speed)), 2)}
        return _http(p, "POST", f"/v1/text-to-speech/{voice}", params={"output_format": "mp3_44100_128"}, json={"text": text, "model_id": p.model or "eleven_multilingual_v2", "voice_settings": settings}).content

    return _paid(p, len(text) / 1000, project_id, {"openai_speech": openai, "elevenlabs": eleven}[p.driver])


def voices(p: ServiceProvider) -> list[dict]:
    if p.driver == "elevenlabs":
        return [{"id": v["voice_id"], "name": v["name"], "language": (v.get("labels") or {}).get("language", "")} for v in _http(p, "GET", "/v1/voices", timeout=30).json().get("voices", [])]
    if is_local(p):
        try:
            found = _http(p, "GET", "/audio/voices", timeout=15).json().get("voices", [])
            return [{"id": v if isinstance(v, str) else v.get("id") or v.get("name"), "name": v if isinstance(v, str) else v.get("name") or v.get("id"), "language": ""} for v in found]
        except (PermanentError, RetryableError, ValueError):
            pass
    return [{"id": v, "name": v.capitalize(), "language": ""} for v in OPENAI_VOICES]


def test(p: ServiceProvider) -> str:
    """Contact the service without making anything, so a test costs nothing."""
    if p.driver == "automatic1111":
        names = [m.get("title") or m.get("model_name", "") for m in _http(p, "GET", "/sdapi/v1/sd-models", timeout=20).json()]
        return f"Connected. {len(names)} models: {', '.join(names[:5])}"
    if p.driver == "comfyui":
        info = _http(p, "GET", "/object_info/CheckpointLoaderSimple", timeout=20).json()
        names = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        return f"Connected. {len(names)} checkpoints: {', '.join(names[:5])}"
    if p.driver == "elevenlabs":
        return f"Connected. {len(voices(p))} voices."
    names = [m["id"] for m in _http(p, "GET", "/models", timeout=20).json().get("data", [])]
    if p.model and names and p.model not in names:
        raise PermanentError(f"Connected, but the model “{p.model}” is not in the list.")
    return f"Connected. {len(names)} models."
