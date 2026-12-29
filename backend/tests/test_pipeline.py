import hashlib
import subprocess
import uuid
import pytest
from PIL import Image
from app.content import footage
from app.core.job_queue import PermanentError, RetryableError
from app.database.session import SessionLocal
from app.intelligence import engine as intel
from app.models.content import FootageCandidate, ScriptClaim
from app.models.jobs import DurableJob
from app.models.orchestration import WorkflowProject
from app.models.production import MediaAsset
from app.models.publishing import YouTubeChannel
from app.orchestrator import pipeline
from app.production import engine, tts
from app.publishing import routes as pub
from fakes import FakeProvider, SOURCE_TEXT


@pytest.fixture()
def world(client, monkeypatch):
    """Everything outside the computer is replaced; every stage, FFmpeg render and check is real."""
    fake = FakeProvider()
    fake.install(client)
    monkeypatch.setattr(intel, "search_web_sources", lambda q, n=8: {"status": "live_results", "provider": "test", "message": "", "items": [{"title": "Liberty ship", "url": "https://example.org/liberty"}]})
    monkeypatch.setattr(intel, "fetch_source", lambda url: (SOURCE_TEXT, "retrieved"))
    monkeypatch.setattr(intel, "pageviews", lambda title, months=13: {"source": "Wikipedia", "months": [{"month": f"2026-0{m}", "views": 1000 + m} for m in range(1, 7)]})
    monkeypatch.setitem(footage.SEARCH, "wikimedia", lambda q, n: [footage._item("wikimedia", f"File:{q}", "Liberty ship under construction in shipyard", "https://commons.wikimedia.org/x", "https://upload.wikimedia.org/x.jpg", "", "image", "US Navy", "Public domain"),
                                                                    footage._item("wikimedia", "File:nc", "Liberty ship shipyard", "https://commons.wikimedia.org/nc", "https://upload.wikimedia.org/nc.jpg", "", "image", "A", "CC BY-NC 4.0")])

    def fetch(url, limit, *, to=None, **kw):
        Image.effect_noise((1600, 900), 80).convert("RGB").save(to, "JPEG")
        return b"", "image/jpeg"

    def synthesize(text, provider="", voice="", *args, **kwargs):
        path = engine.AUDIO / f"narration_{hashlib.sha256(text.encode()).hexdigest()[:8]}_{uuid.uuid4().hex[:6]}.mp3"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", "-af", "volume=0dB", str(path)], check=True)
        return path

    monkeypatch.setattr(footage, "fetch", fetch)
    monkeypatch.setattr(tts, "synthesize", synthesize)
    yield client
    fake.close()


def stage(w, sid):
    return next(s for s in w["stages"] if s["id"] == sid)


def create(client, **config):
    body = {"title": "Liberty ships", "niche": "Industrial history", "config": {"target_minutes": 0.3, "footage_providers": ["wikimedia"], **config}}
    return client.post("/api/orchestrator/workflows", json=body).json()["id"]


def post(client, wid, action, /, **body):
    res = client.post(f"/api/orchestrator/workflows/{wid}/{action}", json=body or None)
    assert res.status_code == 200, res.text
    return client.get(f"/api/orchestrator/workflows/{wid}").json()  # without a worker the job runs right after the reply


def gate(client, wid, sid, phrase):
    res = client.patch(f"/api/orchestrator/workflows/{wid}/stages/{sid}", json={"status": "approved", "approved_by": "Owner", "approval_phrase": phrase})
    assert res.status_code == 200, res.text
    return client.get(f"/api/orchestrator/workflows/{wid}").json()


def at(w, sid, status="awaiting_approval"):
    s = stage(w, sid)
    assert s["status"] == status, [(x["id"], x["status"], x["notes"]) for x in w["stages"] if x["status"] != "not_started"][-3:]
    return s


def test_complete_guided_workflow_from_topic_to_learning(world, monkeypatch):
    client = world
    wid = create(client)
    w = post(client, wid, "start")
    at(w, "idea_selection")
    assert client.post(f"/api/orchestrator/workflows/{wid}/start").status_code == 409
    w = post(client, wid, "decide", stage_id="idea_selection", action="approve", idea_rank=1)
    assert w["context"]["idea"]["title"] == "Liberty ships, part 8"  # ranked by code, not reply order
    at(w, "script_generation")
    w = post(client, wid, "decide", stage_id="script_generation", action="approve")
    at(w, "rights_verification")
    with SessionLocal() as db:
        chosen = db.query(FootageCandidate).filter_by(selected=True).all()
        assert chosen and all(c.rights_decision == "clear" for c in chosen)
        assert not db.get(MediaAsset, chosen[0].asset_id).approved  # downloading never approves
    assert client.post(f"/api/orchestrator/workflows/{wid}/decide", json={"stage_id": "rights_verification", "action": "approve"}).status_code == 403
    w = gate(client, wid, "rights_verification", "APPROVE RIGHTS CLEARANCE")
    at(w, "voice_generation")
    w = post(client, wid, "decide", stage_id="voice_generation", action="approve")
    at(w, "quality_control")
    assert all(c["passed"] for c in w["context"]["quality"] if c["blocking"]), w["context"]["quality"]
    assert len(w["context"]["thumbnail_ids"]) == 3
    post(client, wid, f"thumbnail/{w['context']['thumbnail_ids'][1]}")
    w = gate(client, wid, "quality_control", "APPROVE QUALITY CONTROL")
    at(w, "human_approval")
    w = gate(client, wid, "human_approval", "APPROVE WORKFLOW RELEASE")
    at(w, "youtube_publishing", "blocked")  # no channel connected

    with SessionLocal.begin() as db:
        db.add(YouTubeChannel(channel_id="UC1", title="Mine", token_ciphertext="x", connected=True))

    class YT:
        def __getattr__(self, name): return lambda *a, **k: self
        def next_chunk(self, num_retries=0): return None, {"id": "VIDEO000001"}
    monkeypatch.setattr(pub, "_credentials", lambda ch, db: object())
    monkeypatch.setattr(pub, "_load_google", lambda: (None, None, lambda *a, **k: YT(), lambda *a, **k: None))
    w = post(client, wid, "start")
    uid = int(at(w, "youtube_publishing")["artifact_ref"])
    upload = next(u for u in client.get("/api/publishing/uploads").json() if u["id"] == uid)
    assert upload["privacy_status"] == "private" and "Public domain" in upload["description"]
    assert client.post(f"/api/publishing/uploads/{uid}/approve", json={"confirmation": "APPROVE VIDEO UPLOAD", "approved_by": "Owner", "acknowledged": ["originality","reused","copyright","advertiser","metadata","disclosure","technical"], "synthetic_media": False}).status_code == 200

    monkeypatch.setattr("app.analytics.routes.sync_period", lambda *a: {})
    w = post(client, wid, "start")
    at(w, "youtube_publishing", "completed")
    at(w, "analytics", "blocked")  # no measured data yet, and none is invented
    assert w["status"] != "completed"
    client.post("/api/analytics/import", json={"video_id": "VIDEO000001", "title": "Liberty", "period_start": "2026-12-01", "period_end": "2026-12-20", "views": 432})
    w = post(client, wid, "start")
    assert w["status"] == "completed" and w["progress_percent"] == 100 and len(w["stages"]) == 20
    assert all(s["status"] in ("completed", "approved") for s in w["stages"])
    runs = client.get(f"/api/orchestrator/agents/runs?workflow_id={wid}").json()
    # The 20 built-in stages use the 12 core agents. The other ten are started from the studios or the owner's own workflows.
    from app.orchestrator.specialists import SPECIALIST_WORK
    assert {r["agent_id"] for r in runs} == {a["id"] for a in client.get("/api/orchestrator/agents").json()["agents"]} - set(SPECIALIST_WORK)
    assert all(r["status"] == "completed" for r in runs)


def test_autopilot_still_stops_for_rights_and_unsupported_claims(world, monkeypatch):
    client = world
    wid = create(client, review_mode="autopilot")
    from app.orchestrator import agents
    checking, real_quote = [], agents.quote_found
    monkeypatch.setattr(agents, "quote_found", lambda q, t: not checking and real_quote(q, t))
    original = agents.facts
    monkeypatch.setitem(agents.IMPLEMENTATIONS, "fact_checker", (agents.FactIn, lambda run, i: (checking.append("claims"), original(run, i))[1]))
    w = post(client, wid, "start")
    assert "not fully supported" in at(w, "fact_checking", "blocked")["notes"]
    with SessionLocal() as db:
        ids = [c.id for c in db.query(ScriptClaim)]
        assert {c.status for c in db.query(ScriptClaim)} == {"unsupported"}
    assert client.patch(f"/api/content/claims/{ids[0]}", json={"resolution": "accepted", "note": "ok"}).status_code == 422
    for i in ids:
        assert client.patch(f"/api/content/claims/{i}", json={"resolution": "accepted", "note": "Checked against the official fleet register."}).status_code == 200
    at(post(client, wid, "start"), "rights_verification")


def test_failures_retry_resume_and_keep_finished_work(world, monkeypatch):
    client = world
    wid = create(client)
    real = pipeline.RUNNERS["research"]
    calls = []

    def flaky(c):
        calls.append(1)
        if len(calls) == 1:
            raise RetryableError("temporary outage")
        if len(calls) == 2:
            raise PermanentError("cannot continue")
        return real(c)
    monkeypatch.setitem(pipeline.RUNNERS, "research", flaky)
    w = post(client, wid, "start")
    assert at(w, "research", "failed")["notes"] == "temporary outage"
    assert w["run_state"] == "queued" and w["progress_percent"] < 100
    from app.core.job_queue import run_job_by_id
    with SessionLocal() as db:
        job = db.query(DurableJob).filter_by(job_type="workflow_run").one()
        assert job.status == "queued" and job.run_after
    run_job_by_id(job.id)
    w = client.get(f"/api/orchestrator/workflows/{wid}").json()
    assert at(w, "research", "failed")["notes"] == "cannot continue" and w["run_state"] == "failed"
    before = stage(w, "topic_discovery")["completed_at"]
    w = post(client, wid, "start")
    at(w, "idea_selection")
    assert stage(w, "topic_discovery")["completed_at"] == before  # finished stages are not repeated


def test_restart_recovery_pause_cancel_and_redo(world):
    client = world
    wid = create(client)
    assert client.post(f"/api/orchestrator/workflows/{wid}/pause").status_code == 409
    with SessionLocal() as db:
        row = db.get(WorkflowProject, wid)
        job = pipeline.start(db, row)
        assert pipeline.start(db, row).id == job.id  # a second start never creates a second job
        pipeline.set_stage(db, row, "channel_setup", "in_progress")
        job.status, job.attempts = "running", 1
        db.commit()
        jid = job.id
    assert client.put(f"/api/orchestrator/workflows/{wid}/config", json={}).status_code == 409
    from app.core.job_queue import recover_stale_jobs, run_job_by_id
    recover_stale_jobs()
    w = client.get(f"/api/orchestrator/workflows/{wid}").json()
    assert stage(w, "channel_setup")["status"] == "not_started" and w["run_state"] == "queued"
    client.post(f"/api/orchestrator/workflows/{wid}/pause")
    # A pause requested before the job starts is honoured at the first stage boundary or immediately.
    assert post(client, wid, "cancel")["run_state"] == "cancelled"
    run_job_by_id(jid)
    w = post(client, wid, "start")
    at(w, "idea_selection")
    w = post(client, wid, "decide", stage_id="idea_generation", action="redo")
    at(w, "idea_selection")
    assert stage(w, "research")["status"] == "completed"


def test_missing_provider_blocks_instead_of_pretending(client):
    wid = create(client)
    w = post(client, wid, "start")
    assert "No AI provider" in at(w, "channel_setup", "blocked")["notes"]
    assert w["progress_percent"] == 0
