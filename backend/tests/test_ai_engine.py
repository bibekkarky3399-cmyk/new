import json
import pytest
from pydantic import BaseModel
from app.ai import gateway
from app.core import app_settings, job_queue
from app.core.job_queue import PermanentError, RetryableError
from app.orchestrator import agents
from fakes import FakeProvider


class Topics(BaseModel):
    queries: list[str]


@pytest.fixture()
def fake():
    server = FakeProvider()
    gateway._recent.clear()
    yield server
    server.close()


def ask(**kw):
    return gateway.generate("unit", "sys", "hello", Topics, **kw)


@pytest.mark.parametrize("kind", ["ollama", "openai_compatible", "anthropic"])
def test_each_protocol_returns_validated_output_and_records_usage(client, fake, kind):
    p = fake.install(client, kind)
    test = client.post(f"/api/ai/providers/{p['id']}/test").json()
    assert test["ok"], test
    assert ask().data.queries
    usage = client.get("/api/ai/usage").json()
    assert usage["today"] == {"calls": 1, "tokens": 150, "cost_usd": 0.0}
    assert usage["recent"][0]["model"] == "fake"


def test_key_is_never_returned_or_stored_in_clear(client, fake):
    p = fake.install(client)
    assert "sk-fake-key-123456" not in client.get("/api/ai/providers").text
    assert p["api_key_set"] and p["api_key_hint"]
    from app.config import settings
    from app.database.session import engine
    from pathlib import Path
    engine.dispose()
    for f in Path(engine.url.database).parent.glob("test.db*"):
        assert b"sk-fake-key-123456" not in f.read_bytes()
    moved = client.put(f"/api/ai/providers/{p['id']}", json={"name": "x", "kind": "openai_compatible", "base_url": "https://evil.example"})
    assert moved.status_code == 422  # a saved key must not follow a changed address
    assert client.post("/api/ai/providers", json={"name": "x", "kind": "ollama", "base_url": "http://10.0.0.5:11434"}).status_code == 422


def test_cache_retry_repair_and_failure(client, fake):
    fake.install(client)
    assert not ask().cached and ask().cached and len(fake.requests) == 1
    fake.failures = [(429, [("Retry-After", "0")])]
    assert ask(use_cache=False).data and len(fake.requests) == 3
    fake.replies = ["not json", '{"queries": ["repaired"]}']
    assert ask(use_cache=False).data.queries == ["repaired"]
    assert "rejected" in fake.requests[-1][2]["messages"][-1]["content"]
    fake.replies = ["bad", "still bad"]
    with pytest.raises(PermanentError, match="did not return valid output"):
        ask(use_cache=False)
    fake.failures = [(503, [("Retry-After", "0")])] * 2
    with pytest.raises(RetryableError):
        ask(use_cache=False)
    fake.failures = [(401, [])]
    with pytest.raises(PermanentError, match="API key was rejected"):
        ask(use_cache=False)


def test_limits_stop_calls_before_they_are_sent(client, fake):
    fake.install(client, input_price=1000, output_price=1000)
    ai = app_settings.read("ai").model_dump()
    app_settings.write("ai", {**ai, "max_calls_per_day": 0})
    with pytest.raises(gateway.BudgetExceeded, match="daily limit"):
        ask()
    app_settings.write("ai", {**ai, "max_cost_usd_per_day": 0.5})
    with pytest.raises(gateway.BudgetExceeded, match="spending limit"):
        ask()
    assert not fake.requests


def test_model_choice_by_task_size_and_agent(client, fake):
    p = fake.install(client)
    ai = app_settings.read("ai").model_dump()
    app_settings.write("ai", {**ai, "light": {"provider_id": p["id"], "model": "small"}})
    assert gateway.resolve(None, "light").model == "small" and gateway.resolve(None, "heavy").model == "fake"
    assert client.put("/api/orchestrator/agents/fact_checker/config", json={"provider_id": p["id"], "model": "special"}).status_code == 200
    assert gateway.resolve("fact_checker", "light").model == "special"
    client.delete(f"/api/ai/providers/{p['id']}")
    assert not gateway.status()["configured"]


def test_agent_run_endpoint_validates_queues_executes_and_records(client, fake):
    fake.install(client)
    url = "/api/orchestrator/agents/audience_researcher/run"
    assert client.post(url, json={"input": {"claim": "x"}}).status_code == 422
    res = client.post(url, json={"input": {"niche": "Industrial history", "apply": True}}).json()
    run = client.get(f"/api/orchestrator/agents/runs/{res['run_id']}").json()
    assert run["status"] == "completed", run["error"]
    assert run["model"] == "fake" and run["input_tokens"] == 100 and run["tool_calls"][0]["tool"] == "niche_profile_read"
    client.put("/api/orchestrator/agents/audience_researcher/config", json={"enabled": False})
    assert client.post(url, json={"input": {"niche": "Industrial history"}}).status_code == 409


def test_failed_agent_reports_failure_not_success(client, fake):
    fake.install(client)
    res = client.post("/api/orchestrator/agents/analytics_analyst/run", json={"input": {}}).json()
    run = client.get(f"/api/orchestrator/agents/runs/{res['run_id']}").json()
    assert run["status"] == "failed" and "no measured results" in run["error"]
    assert not fake.requests  # no data, so no model call
    assert client.get(f"/api/system/jobs/{res['job_id']}").json()["status"] == "failed"


def test_agents_cannot_use_tools_outside_their_allowlist():
    box = agents.ToolBox(agents.AGENT_BY_ID["rights_specialist"])
    with pytest.raises(PermanentError, match="not allowed"):
        box.use("web_search", lambda: None)


def test_grounding_helpers():
    assert agents.quote_found("Built 2,710  cargo ships", "They built 2,710 cargo ships.")
    assert not agents.quote_found("short", "short text")
    assert agents.ungrounded_numbers("It had 4500 views and 12.5%", '{"views": 4500, "ctr": 3}') == ["12.5"]
    assert set(agents.IMPLEMENTATIONS) == {a["id"] for a in __import__("app.orchestrator.registry", fromlist=["AGENTS"]).AGENTS}
