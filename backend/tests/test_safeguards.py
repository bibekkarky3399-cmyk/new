"""Regression tests for the problems found by the review council."""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from pydantic import BaseModel
from app.ai import gateway
from app.core import app_settings, security
from app.core.job_queue import JobCancelled, PermanentError, RetryableError, run_job_by_id
from app.database.session import SessionLocal
from app.models.ai import AIUsage
from app.models.jobs import DurableJob
from app.models.orchestration import MemoryEntry, WorkflowProject
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.models.publishing import UploadRequest, YouTubeChannel
from app.orchestrator import agents, pipeline
from app.production import engine
from app.production.schemas import Timeline
from app.publishing import routes as pub
from app.system import backups
from fakes import FakeProvider
from test_pipeline import at, create, gate, post, stage, world  # noqa: F401 (world is a fixture)

VIDEO = engine.EXPORTS / "Documentary_Production_Engine_Shorts_Sample_vertical_2.mp4"
UTC = timezone.utc


def connect():
    with SessionLocal.begin() as db:
        db.add(YouTubeChannel(channel_id="UC1", title="Mine", token_ciphertext="x", connected=True))


def prepare(client, key="a", **extra):
    return client.post("/api/publishing/uploads", json={"idempotency_key": key, "video_path": str(VIDEO), "title": "T", **extra})


def approve(client, up):
    return client.post(f"/api/publishing/uploads/{up['id']}/approve", json={"confirmation": up["required_phrase"], "approved_by": "Owner", "acknowledged": ["originality","reused","copyright","advertiser","metadata","disclosure","technical"], "synthetic_media": False})


def change(uid, **values):
    with SessionLocal.begin() as db:
        row = db.get(UploadRequest, uid)
        for k, v in values.items():
            setattr(row, k, v)


# ---------- uploads ----------
def test_scheduled_upload_approval_expires_and_can_be_given_again(client):
    connect()
    up = prepare(client, publish_at=(datetime.now(UTC) + timedelta(days=2)).isoformat()).json()
    assert up["required_phrase"] == "APPROVE PUBLIC UPLOAD" and approve(client, up).status_code == 200
    change(up["id"], approved_at=datetime.now(UTC) - timedelta(minutes=11))
    assert client.post(f"/api/publishing/uploads/{up['id']}/upload").status_code == 403
    row = client.get("/api/publishing/uploads").json()[0]
    assert row["approval_status"] == "pending" and "expired" in row["error"]
    assert approve(client, up).status_code == 200
    change(up["id"], publish_at="2020-01-01T00:00:00+00:00")
    assert client.post(f"/api/publishing/uploads/{up['id']}/upload").status_code == 409


def test_the_same_file_is_not_uploaded_twice_by_accident(client):
    connect()
    first, second = prepare(client, "a").json(), prepare(client, "b").json()
    approve(client, second)
    change(first["id"], upload_status="unknown")
    assert "already unknown" in client.post(f"/api/publishing/uploads/{second['id']}/upload").json()["detail"]
    assert prepare(client, "c").status_code == 409
    assert prepare(client, "d", allow_duplicate=True).status_code == 200


def test_rejected_upload_needs_a_new_approval(client, monkeypatch):
    connect()
    up = prepare(client).json()
    approve(client, up)
    monkeypatch.setattr(pub, "_credentials", lambda *a: (_ for _ in ()).throw(RuntimeError("bad token")))
    assert client.post(f"/api/publishing/uploads/{up['id']}/upload").status_code == 502
    row = client.get("/api/publishing/uploads").json()[0]
    assert (row["upload_status"], row["approval_status"]) == ("failed", "pending")
    assert approve(client, up).status_code == 200


def test_orphaned_uploading_rows_become_unknown_at_startup(client):
    connect()
    up = prepare(client).json()
    change(up["id"], upload_status="uploading")
    pub.sweep_interrupted()
    assert client.get("/api/publishing/uploads").json()[0]["upload_status"] == "unknown"


def test_network_paths_are_refused_before_they_are_opened(client):
    connect()
    for raw in (r"\\evil.example\share\v.mp4", "//evil.example/share/v.mp4"):
        assert client.post("/api/publishing/uploads", json={"idempotency_key": "x", "video_path": raw, "title": "T"}).status_code == 400
        with pytest.raises(FileNotFoundError):
            backups.path_for(raw)


# ---------- workflow ----------
def finish(client, wid):
    post(client, wid, "start")
    post(client, wid, "decide", stage_id="idea_selection", action="approve", idea_rank=1)
    post(client, wid, "decide", stage_id="script_generation", action="approve")
    gate(client, wid, "rights_verification", "APPROVE RIGHTS CLEARANCE")
    post(client, wid, "decide", stage_id="voice_generation", action="approve")
    gate(client, wid, "quality_control", "APPROVE QUALITY CONTROL")
    return gate(client, wid, "human_approval", "APPROVE WORKFLOW RELEASE")


def test_release_uses_current_choices_and_stops_when_rights_are_withdrawn(world, monkeypatch):
    client = world
    connect()
    wid = create(client)
    w = finish(client, wid)
    first = int(at(w, "youtube_publishing")["artifact_ref"])
    client.put(f"/api/orchestrator/workflows/{wid}/config", json={**w["config"], "privacy_status": "unlisted"})
    w = post(client, wid, "start")
    second = int(at(w, "youtube_publishing")["artifact_ref"])
    uploads = client.get("/api/publishing/uploads").json()
    assert [u["id"] for u in uploads] == [second] and uploads[0]["privacy_status"] == "unlisted", (first, uploads)
    # The owner withdraws one asset after quality control: nothing may be sent.
    approve(client, uploads[0])
    asset = next(r["asset_id"] for r in client.get("/api/content/footage", params={"project_id": w["context"]["project_id"]}).json() if r["selected"])
    client.post(f"/api/production/assets/{asset}/revoke")
    monkeypatch.setattr(pub, "perform_upload", lambda uid: pytest.fail("sent without rights"))
    w = post(client, wid, "start")
    assert "no longer approved" in at(w, "youtube_publishing", "blocked")["notes"]


def test_redo_asks_the_model_again_but_a_resume_does_not(world):
    client = world
    wid = create(client)
    post(client, wid, "start")
    usage = lambda: client.get("/api/ai/usage").json()["today"]["calls"]
    before = usage()
    w = post(client, wid, "decide", stage_id="idea_generation", action="redo")
    at(w, "idea_selection")
    assert usage() == before + 1


def test_cancel_between_stages_does_not_leave_the_workflow_running(client, monkeypatch):
    FakeProvider().install(client)
    wid = create(client)
    from app.core import job_queue
    monkeypatch.setattr(job_queue.JobContext, "progress", lambda self, *a: (_ for _ in ()).throw(JobCancelled("x")))
    w = post(client, wid, "start")
    assert w["run_state"] == "cancelled" and stage(w, "channel_setup")["status"] == "not_started"


def test_pause_is_kept_while_queued_and_while_waiting_to_retry(world, monkeypatch):
    client = world
    wid = create(client)
    with SessionLocal() as db:
        jid = pipeline.start(db, db.get(WorkflowProject, wid)).id
    client.post(f"/api/orchestrator/workflows/{wid}/pause")
    run_job_by_id(jid)
    w = client.get(f"/api/orchestrator/workflows/{wid}").json()
    assert w["run_state"] == "paused" and w["completed_stages"] == 0

    def outage(c):
        client.post(f"/api/orchestrator/workflows/{wid}/pause")
        raise RetryableError("outage")
    monkeypatch.setitem(pipeline.RUNNERS, "channel_setup", outage)
    w = post(client, wid, "start")
    assert w["run_state"] == "paused"
    with SessionLocal() as db:
        assert not pipeline.active_job(db, wid)


def test_script_approval_covers_one_version_and_rebuild_keeps_settings(world):
    client = world
    wid = create(client)
    post(client, wid, "start")
    w = post(client, wid, "decide", stage_id="idea_selection", action="approve", idea_rank=1)
    pid = w["context"]["project_id"]
    w = post(client, wid, "decide", stage_id="script_generation", action="approve")
    from app.content import scripts
    with SessionLocal() as db:
        row, v = db.get(WorkflowProject, wid), scripts.latest(db, pid)
        assert row.context_json["approved_version_id"] == v.id and pipeline.script_approved(row, v)
        ai = scripts.save(db, pid, v.scenes_json, "ai_scene")
        assert not pipeline.script_approved(row, ai)
        assert pipeline.script_approved(row, scripts.save(db, pid, v.scenes_json, "manual"))
        p = db.get(ProductionProject, pid)
        p.timeline_json = Timeline(burn_subtitles=True, crf=24, music_volume=0.4, narration_path="old.mp3", narration_approved=True).model_dump()
        db.commit()
        t = scripts.build_timeline(db, scripts.latest(db, pid), False).timeline_json
        assert (t["burn_subtitles"], t["crf"], t["music_volume"], t["narration_path"], t["narration_approved"]) == (True, 24, 0.4, "", False)
        pipeline.start(db, row)
    busy = client.put(f"/api/production/projects/{pid}/timeline", json=t)
    assert busy.status_code == 409 and "Pause it" in busy.json()["detail"]


# ---------- AI spending ----------
class Out(BaseModel):
    queries: list[str]


def remote(monkeypatch):
    monkeypatch.setattr(gateway.Target, "local", property(lambda self: False))


def test_unknown_price_blocks_remote_calls_until_the_owner_allows_it(client, monkeypatch):
    fake = FakeProvider()
    fake.install(client)
    remote(monkeypatch)
    with pytest.raises(gateway.BudgetExceeded, match="No price is known"):
        gateway.generate("t", "s", "u", Out)
    assert not fake.requests
    app_settings.write("ai", {**app_settings.read("ai").model_dump(), "allow_unpriced_models": True})
    assert gateway.generate("t", "s", "u", Out).data
    fake.close()


def test_failed_and_cancelled_calls_count_toward_the_limits(client, monkeypatch):
    fake = FakeProvider()
    fake.install(client, input_price=10, output_price=10)
    remote(monkeypatch)
    from app.ai import providers
    silent = RetryableError("no answer")
    silent.maybe_billed = True
    refused = providers._with_usage(1000, 500, PermanentError("declined"))
    for exc, kind in ((refused, PermanentError), (silent, RetryableError), (JobCancelled("stop"), JobCancelled)):
        monkeypatch.setattr(providers, "complete", lambda *a, _e=exc, **k: (_ for _ in ()).throw(_e))
        monkeypatch.setattr(gateway, "backoff_seconds", lambda n: 0)
        with pytest.raises(kind):
            gateway.generate("t", "s", "u", Out, max_tokens=1000)
    with SessionLocal() as db:
        rows = db.query(AIUsage).order_by(AIUsage.id).all()
        assert rows[0].cost_usd == pytest.approx(0.015) and all(r.cost_usd >= 0.01 for r in rows)
        assert rows[-1].status == "cancelled"
    fake.close()


def test_run_that_will_retry_is_shown_as_queued(client, monkeypatch):
    fake = FakeProvider()
    fake.install(client)
    monkeypatch.setitem(agents.IMPLEMENTATIONS, "audience_researcher", (agents.AudienceIn, lambda run, i: (_ for _ in ()).throw(RetryableError("outage"))))
    res = client.post("/api/orchestrator/agents/audience_researcher/run", json={"input": {"niche": "Ships"}}).json()
    get = lambda: client.get(f"/api/orchestrator/agents/runs/{res['run_id']}").json()
    assert get()["status"] == "queued" and get()["error"] == "outage" and not get()["completed_at"]
    run_job_by_id(res["job_id"])
    assert get()["status"] == "failed"
    fake.close()


def test_saved_profile_and_notes_reach_the_writer(client):
    fake = FakeProvider()
    fake.install(client)
    client.put("/api/intelligence/niche", json={"name": "Industrial history", "description": "How things were built", "target_audience": ["Engineers"], "viewer_interests": [], "viewer_questions": [], "recurring_problems": [], "content_gaps": [], "competitor_channels": []})
    client.post("/api/orchestrator/memory", json={"category": "channel_preference", "key": "Style", "value": "Never open with a question"})
    pid = client.post("/api/production/projects", json={"title": "P"}).json()["id"]
    client.post(f"/api/content/projects/{pid}/script", json={"scenes": [{"title": "A", "narration": "One two three."}]})
    client.post("/api/orchestrator/agents/audience_researcher/run", json={"input": {"niche": "industrial  History"}})
    system, user = (m["content"] for m in fake.requests[-1][2]["messages"])
    assert "Never open with a question" in system and "How things were built" in user
    with SessionLocal() as db:
        assert agents._viewers(db, "Cooking") == {"name": "Cooking"}
    fake.close()


# ---------- web security ----------
def test_cross_site_reads_and_unprotected_names_are_refused(client, monkeypatch):
    assert client.get("/api/settings/ai", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/publishing/oauth/callback", headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False).status_code == 307
    monkeypatch.setattr(type(security.settings), "allowed_host_list", property(lambda self: ["studio.example"]))
    assert client.get("/api/health", headers={"Host": "studio.example"}).status_code == 403


def test_guessing_the_owner_key_through_headers_is_limited(client, monkeypatch):
    monkeypatch.setenv("YTAI_OWNER_API_KEY", "a-long-owner-key-123")
    security._hits.clear()
    codes = [client.get("/api/auth/status", headers={"X-API-Key": f"guess-{n}"}).status_code for n in range(12)]
    assert codes[0] == 401 and codes[-1] == 429
    assert client.post("/api/auth/login", json={"key": "a-long-owner-key-123"}).status_code == 429
    security._hits.clear()
    assert client.get("/api/auth/status", headers={"X-API-Key": "a-long-owner-key-123"}).json()["authenticated"]


def test_oauth_code_is_removed_from_the_access_log():
    record = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', ("127.0.0.1", "GET", "/api/publishing/oauth/callback?state=abcdefghijkl&code=4%2F0AbCdEfGhIjKl", "1.1", 307), None)
    for f in logging.getLogger("uvicorn.access").filters:
        f.filter(record)
    assert "0AbCdEf" not in record.getMessage() and "abcdefghijkl" not in record.getMessage() and "307" in record.getMessage()


# ---------- files and numbers ----------
def test_running_render_keeps_its_cache_and_leftovers_are_cleaned(client):
    seg = engine.CACHE / "x.mp4"
    seg.write_bytes(b"0" * 10)
    part = engine.EXPORTS / "x.part.mp4"
    part.write_bytes(b"0")
    with engine.render_lock:
        assert engine.prune_cache(0) == 0 and seg.exists()
    assert engine.prune_cache(0) >= 10 and not seg.exists()
    assert engine.clean_partials() >= 1 and not part.exists()


def test_skipped_csv_rows_store_nothing_and_periods_are_not_added_up(client):
    csv = "video_id,title,period_start,period_end,views,likes\nA,Good,2026-12-01,2026-12-28,100,5\nA,Good,2026-12-22,2026-12-28,30,\nB,Bad,2026-12-22,2026-12-28,abc,1\n"
    res = client.post("/api/analytics/import/csv", json={"csv_text": csv}).json()
    assert (res["imported"], res["skipped"]) == (2, 1)
    assert {v["video_id"] for v in client.get("/api/analytics/videos").json()} == {"A"}
    assert client.get("/api/analytics/overview").json()["metrics"]["views"] in (30, 100)
    week = client.post("/api/analytics/reports/weekly", json={"end_date": "2026-12-28"}).json()
    assert week["metrics"]["views"] == 30 and week["metrics"]["estimated_revenue"] is None and "1 stored" in week["limitations"][0]


def test_stricter_rights_review_withdraws_approval(client, monkeypatch):
    fake = FakeProvider()
    fake.install(client)
    from app.models.content import FootageCandidate
    with SessionLocal.begin() as db:
        p = ProductionProject(title="P")
        a = MediaAsset(name="Clip", path="x.jpg", media_type="image", rights_status="licensed", approved=True)
        db.add_all([p, a]); db.flush()
        db.add(FootageCandidate(provider="wikimedia", external_id="1", title="Clip", license="CC BY-SA 4.0", project_id=p.id, scene_index=0, selected=True, asset_id=a.id, rights_decision="clear", media_type="image"))
        pid, aid = p.id, a.id
    agents.run_now("rights_specialist", {"project_id": pid})
    with SessionLocal() as db:
        assert not db.get(MediaAsset, aid).approved
    fake.close()
