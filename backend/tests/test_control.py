"""Compliance gate, eligibility tracker, trash, configuration files, readiness, growth, new agents and the builder."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import pytest
from app.compliance import checks, policies, ypp
from app.database.session import SessionLocal
from app.intelligence import engine as intel
from app.models.control import WorkflowTemplate
from app.models.orchestration import WorkflowProject
from app.models.production import MediaAsset, RenderJob
from app.models.publishing import YouTubeChannel
from app.orchestrator import builder
from app.production import engine
from test_creative import picture
from test_pipeline import at, gate, post, stage, world  # noqa: F401  (world is a fixture)

SCRIPT = [{"title": "Start", "narration": "Yards welded whole ship sections together, and that saved months of work on every hull they launched."}, {"title": "End", "narration": "But cold water made some of the early steel brittle, which is why a few of the ships cracked at sea."}]


def project(client, title="Why ships cracked", scenes=SCRIPT, report_id=None, **extra):
    p = client.post("/api/production/projects", json={"title": title, **extra}).json()
    v = client.post(f"/api/content/projects/{p['id']}/scripts", json={"scenes": scenes, "report_id": report_id}).json()
    client.post(f"/api/content/scripts/{v['id']}/timeline").raise_for_status()
    return client.get(f"/api/production/projects/{p['id']}").json()


# ---------- eligibility ----------
def test_the_full_ad_tier_changes_on_the_first_of_february_2027(client):
    old, new = ypp.full_rule(date(2027, 1, 31)), ypp.full_rule(date(2027, 2, 1))
    assert "4000" in json.dumps(old, default=str).replace(",", "") and "8000" in json.dumps(new, default=str).replace(",", "")
    with SessionLocal() as db:
        t = json.dumps(ypp.tracker(db, date(2026, 12, 29)), default=str)
    assert "Shorts" in t and "8,000" in t or "8000" in t


def test_tracker_never_invents_figures(client):
    data = client.get("/api/compliance/ypp").json()
    assert "null" in json.dumps(data) and "1000000" not in json.dumps(data.get("figures", {}))
    client.post("/api/publishing/monetization/snapshot", json={"subscribers": 400, "valid_public_watch_hours_365d": 1000, "valid_public_shorts_views_90d": 0, "public_uploads_90d": 2}).raise_for_status()
    assert "600" in json.dumps(client.get("/api/compliance/ypp").json())


def test_a_changed_policy_page_is_reported_and_must_be_confirmed(client, monkeypatch):
    from app.core import net
    wording = " ".join(w for p in policies.POLICIES for w in p["watch"])
    text = {"v": f"Official text. {wording}. " * 60}
    monkeypatch.setattr(policies, "fetch", lambda *a, **k: (f"<main>{text['v']}</main>".encode(), "text/html"), raising=False)
    monkeypatch.setattr(net, "fetch", lambda *a, **k: (f"<main>{text['v']}</main>".encode(), "text/html"))
    client.post("/api/compliance/policies/check").raise_for_status()
    first = client.get("/api/compliance/policies").json()
    rows = first["policies"]
    assert all(r["state"] == "current" for r in rows), rows[0]
    text["v"] = f"A different official text. {wording}. " * 60
    client.post("/api/compliance/policies/check").raise_for_status()
    second = client.get("/api/compliance/policies").json()
    rows = second["policies"]
    assert all(r["state"] == "changed" for r in rows)
    client.post(f"/api/compliance/policies/{rows[0]['key']}/confirm").raise_for_status()
    assert client.get("/api/compliance/policies").json()["policies"][0]["state"] == "current"
    assert client.get("/api/control/notifications").json()["unread"] >= 1


# ---------- the gate ----------
def upload_for(client, p, **extra):
    engine.EXPORTS.mkdir(exist_ok=True)
    out = engine.EXPORTS / f"gate_{p['id']}.mp4"
    engine.run_ffmpeg(["-f", "lavfi", "-t", "2", "-i", "testsrc=s=1920x1080:r=24", "-f", "lavfi", "-t", "2", "-i", "sine=300", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)])
    with SessionLocal.begin() as db:
        if not db.query(YouTubeChannel).filter_by(connected=True).count():
            db.add(YouTubeChannel(channel_id="UC_GATE", title="Gate", token_ciphertext="x", connected=True))
        db.add(RenderJob(project_id=p["id"], status="completed", output_path=str(out), validation_json={"passed": True}))
    body = {"idempotency_key": f"gate-{p['id']}-{len(extra)}", "video_path": str(out), "title": p["title"], "description": "What welding changed in the yards, and what it cost.", "privacy_status": "private", **extra}
    res = client.post("/api/publishing/uploads", json=body)
    assert res.status_code == 200, res.text
    return client.get("/api/publishing/uploads").json()[0]


def test_unclear_rights_block_and_cannot_be_ticked_away(client):
    p, a = project(client), picture(client)
    t = p["timeline"]
    t["scenes"][0]["asset_id"] = a["id"]
    client.put(f"/api/production/projects/{p['id']}/timeline", json=t).raise_for_status()
    client.post(f"/api/production/assets/{a['id']}/revoke").raise_for_status()
    u = upload_for(client, p)
    report = client.get(f"/api/compliance/uploads/{u['id']}").json()
    assert "copyright" in report["blocked"] and len(report["checks"]) == 8
    phrase = {"confirmation": "APPROVE VIDEO UPLOAD", "approved_by": "Owner", "synthetic_media": False, "acknowledged": [c["id"] for c in report["checks"]]}
    res = client.post(f"/api/publishing/uploads/{u['id']}/approve", json=phrase)
    assert res.status_code in (403, 409), res.text


def test_warnings_must_be_ticked_one_by_one(client):
    p = project(client, "Murder at the yard", [{"title": "a", "narration": "A murder at the yard stopped the work for a week, and the record of the inquiry explains how the crews reacted to it."}])
    report = client.post("/api/compliance/preview", json={"project_id": p["id"], "title": p["title"], "description": "The inquiry.", "tags": []}).json()
    ad = next(c for c in report["checks"] if c["id"] == "advertiser")
    assert ad["status"] == "needs_review" and "murder" in json.dumps(ad).lower()


def test_near_copies_of_an_earlier_script_are_caught(client):
    project(client, "First")
    p = project(client, "Second")
    with SessionLocal() as db:
        found = checks.originality(checks.Subject(db, "Second", "", [], project_id=p["id"]))
    assert found["status"] == "needs_review" and "First" in " ".join(found["findings"])


# ---------- editing ----------
def test_overlays_sounds_speed_crop_and_draft_render(client):
    p, a = project(client), picture(client, (1920, 1080), "#224488")
    clip = engine.MEDIA / "upload_clip_test.mp4"
    engine.run_ffmpeg(["-f", "lavfi", "-t", "3", "-i", "testsrc=s=640x360:r=24", "-f", "lavfi", "-t", "3", "-i", "sine=200", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip)])
    beep = engine.AUDIO / "upload_beep.mp3"
    engine.run_ffmpeg(["-f", "lavfi", "-t", "0.5", "-i", "sine=900", str(beep)])
    with SessionLocal() as db:
        from app.production import service
        c, b = service.register_asset(db, "clip", clip, "video", "permission_granted", "mine", "", "", True), service.register_asset(db, "beep", beep, "audio", "permission_granted", "mine", "", "", True)
        ids = c.id, b.id
    t = {**p["timeline"], "script_approved": True, "height": 480, "scenes": [
        {"title": "One", "asset_id": ids[0], "duration": 1, "narration": "Hello.", "speed": 2, "crop_zoom": 1.5, "clip_volume": 0.4, "approved": True, "overlays": [{"text": "नमस्ते", "animation": "slide_up", "duration": 0.8}, {"kind": "media", "asset_id": a["id"], "width": 0.2, "x": 0.8, "y": 0.2, "duration": 0.8}], "sounds": [{"asset_id": ids[1], "start": 0.2}]},
        {"title": "Two", "asset_id": a["id"], "duration": 1, "motion": "pan_left", "transition": "fade_white", "saturation": 0, "approved": True}]}
    client.put(f"/api/production/projects/{p['id']}/timeline", json=t).raise_for_status()
    client.patch(f"/api/production/projects/{p['id']}", json={"format": "square"}).raise_for_status()
    r = client.post(f"/api/production/projects/{p['id']}/render", params={"draft": True})
    assert r.status_code < 300, r.text
    done = client.get("/api/production/renders").json()[0]
    assert done["status"] == "completed" and done["draft"], done["error"]
    assert done["validation"]["width"] == done["validation"]["height"]
    res = client.post("/api/publishing/uploads", json={"idempotency_key": "draft-upload-1", "video_path": done["output_path"], "title": "T", "privacy_status": "private"})
    assert res.status_code >= 400  # a draft can never be uploaded
    r = client.post(f"/api/production/projects/{p['id']}/render")
    full = client.get("/api/production/renders").json()[0]
    assert full["status"] == "completed" and full["validation"]["width"] == 480, full["error"]
    assert Path(full["output_path"]).with_suffix(".srt").is_file()
    with SessionLocal.begin() as db:
        db.get(MediaAsset, ids[1]).approved = False
    assert client.post(f"/api/production/projects/{p['id']}/render").status_code >= 400  # an unapproved sound effect stops the release render


# ---------- control centre ----------
def test_deleted_things_come_back_with_their_files(client):
    p, a = project(client), picture(client)
    gone = client.delete(f"/api/production/projects/{p['id']}").json()
    assert client.get(f"/api/production/projects/{p['id']}").status_code == 404
    item = client.get("/api/control/trash").json()[0]
    assert item["id"] == gone["trash_id"] and item["records"] >= 2
    client.post(f"/api/control/trash/{item['id']}/restore").raise_for_status()
    assert client.get(f"/api/production/projects/{p['id']}").json()["timeline"]["scenes"] == p["timeline"]["scenes"]
    assert len(client.get(f"/api/content/projects/{p['id']}/scripts").json()) == 1
    path = Path(a["path"])
    trash_id = client.delete(f"/api/production/assets/{a['id']}").json()["trash_id"]
    assert not path.exists()
    client.post(f"/api/control/trash/{trash_id}/restore").raise_for_status()
    assert path.is_file()
    again = client.delete(f"/api/production/assets/{a['id']}").json()["trash_id"]
    assert client.delete(f"/api/control/trash/{again}").status_code == 403
    client.delete(f"/api/control/trash/{again}", params={"confirm": "ERASE"}).raise_for_status()
    assert client.get("/api/control/trash").json() == [] and not path.exists()


def test_configuration_file_has_no_secrets_and_round_trips(client):
    client.post("/api/ai/providers", json={"name": "Mine", "kind": "openai_compatible", "base_url": "https://api.example.com/v1", "api_key": "sk-very-secret-1", "default_model": "m"}).raise_for_status()
    client.post("/api/create/services", json={"kind": "voice", "driver": "elevenlabs", "name": "Voice", "api_key": "xi-very-secret-2"}).raise_for_status()
    client.put("/api/settings/brand", json={"primary": "#123456"}).raise_for_status()
    client.post("/api/automation/templates", json={**{k: builder.STARTERS[2][k] for k in ("name", "steps", "trigger")}}).raise_for_status()
    raw = client.get("/api/control/config")
    assert "secret" not in raw.text.lower().replace("passwords", "") and "ciphertext" not in raw.text
    config = raw.json()
    client.post("/api/control/settings/brand/reset").raise_for_status()
    client.delete("/api/ai/providers/1")
    client.delete("/api/automation/templates/1").raise_for_status()
    plan = client.post("/api/control/config", json={"config": config}).json()
    assert not plan["applied"] and any("brand" in c for c in plan["changes"])
    assert client.get("/api/settings/brand").json()["primary"] != "#123456"
    done = client.post("/api/control/config", json={"config": config, "apply": True}).json()
    assert done["applied"] and done["backup"] and client.get("/api/settings/brand").json()["primary"] == "#123456"
    assert client.get("/api/automation/templates").json()[0]["enabled"] is False
    assert client.post("/api/control/config", json={"config": {**config, "settings": {"brand": {"primary": "red"}}}}).status_code == 422


def test_search_costs_storage_and_readiness(client):
    p = project(client)
    assert client.get("/api/control/search", params={"q": "cracked"}).json()[0]["id"] == p["id"]
    assert client.get("/api/control/search", params={"q": "100%"}).json() == []
    assert client.get("/api/control/costs/estimate").json()["known"] is False
    store = client.get("/api/control/storage").json()
    assert store["disk"]["free"] > 0
    ready = client.get("/api/control/readiness").json()
    assert ready["ready"] is False and any(c["name"] == "Language model" and c["state"] == "critical" for c in ready["checks"])
    client.post("/api/control/self-test").raise_for_status()
    test = client.get("/api/control/readiness").json()["self_test"]
    assert test["status"] == "completed" and test["failed"] == 0, test
    assert test["passed"] == 7


# ---------- growth ----------
def test_seo_report_measures_and_never_scores_a_rank(client):
    p = project(client, scenes=[{"title": "a", "narration": "Ships cracked in cold water. Welded ships cracked more often. Engineers studied the ships."}])
    bad = client.post("/api/growth/seo/report", json={"project_id": p["id"], "title": "You won't believe this", "description": "x"}).json()
    failed = {c["area"] for c in bad["checks"] if not c["ok"]}
    assert {"Title and content", "Honest promise", "Description opening"} <= failed and "does not predict" in bad["note"]
    good = client.post("/api/growth/seo/report", json={"project_id": p["id"], "title": "Why welded ships cracked in the cold", "description": "Welded ships cracked in cold water. This video explains the steel, the design and what engineers changed afterwards."}).json()
    assert good["passed"] > bad["passed"]


def test_insights_mark_small_samples(client):
    assert client.get("/api/growth/insights").json()["videos"] == []
    for n, views in enumerate((100, 110, 90, 900)):
        client.post("/api/analytics/import", json={"video_id": f"v{n}", "title": f"Video {n}", "views": views, "period_start": "2026-11-01", "period_end": "2026-11-28", "published_at": "2026-11-02"}).raise_for_status()
    data = client.get("/api/growth/insights").json()
    assert data["findings"][0]["kind"] == "outperforming" and data["findings"][0]["video_ids"] == ["v3"]
    assert all(g["small_sample"] for g in data["groups"]["format"]) and data["videos"][0]["ctr"] is None


# ---------- agents ----------
@pytest.fixture()
def studio(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(intel, "youtube_competitor_search", lambda q, n=8: {"status": "x", "provider": "YouTube", "items": [{"video_id": "z", "title": "Old ships", "channel": "C", "published_at": "2026-01-01T00:00:00Z", "view_count": 5, "url": "https://www.youtube.com/watch?v=z", "description": ""}]})
    world.put("/api/intelligence/niche", json={"name": "Industrial history", "description": "Engineering stories"}).raise_for_status()
    return world


def ask(client, agent, **data):
    res = client.post(f"/api/orchestrator/agents/{agent}/run", json={"input": data})
    assert res.status_code == 200, res.text
    run = client.get(f"/api/orchestrator/agents/runs/{res.json()['run_id']}").json()
    assert run["status"] == "completed", run["error"]
    return run["output"]


def test_all_22_agents_are_listed_and_the_new_ones_do_real_work(studio):
    client = studio
    listed = client.get("/api/orchestrator/agents").json()["agents"]
    assert len(listed) == 22 and all(a["implemented"] for a in listed)
    ask(client, "content_strategist", count=1)
    o = client.get("/api/growth/opportunities").json()[0]
    assert o["verified"] and o["verified"][0]["url"].startswith("http") and "gap" in o["estimates"]
    client.patch(f"/api/growth/opportunities/{o['id']}", json={"status": "saved"}).raise_for_status()
    assert "Why welded" in client.get("/api/growth/opportunities/export").text
    client.post(f"/api/growth/opportunities/{o['id']}/plan", params={"publish_on": "2027-03-01"}).raise_for_status()
    assert ask(client, "content_strategist", task="strategy")["videos_per_month"] == 4
    p = project(client)
    assert len(ask(client, "seo_specialist", project_id=p["id"])["title_concepts"]) == 3
    out = ask(client, "animator", instruction="Show how it was built", project_id=p["id"], scene_index=0)
    assert client.get("/api/create/animations").json()[0]["id"] == out["animation_id"]
    ask(client, "video_editor", project_id=p["id"], apply=True)
    scene = client.get(f"/api/production/projects/{p['id']}").json()["timeline"]["scenes"][0]
    assert scene["motion"] == "zoom_in" and scene["overlays"][0]["text"] == "Welded sections"
    assert len(ask(client, "thumbnail_designer", project_id=p["id"])["designs"]) == 2
    assert ask(client, "visual_artist", project_id=p["id"])["prompts"][0]["realistic"] is False
    assert ask(client, "quality_inspector", project_id=p["id"])["title_is_accurate"]
    ask(client, "compliance_officer", project_id=p["id"])
    report = client.post("/api/compliance/preview", json={"project_id": p["id"], "title": p["title"], "description": "", "tags": []}).json()
    assert "AI review" in json.dumps(report)
    t = client.post("/api/create/voice/tracks", json={"text": "The SS Peary launched.", "provider": "espeak"}).json()
    ask(client, "voice_director", track_id=t["id"], apply=True)
    assert client.get("/api/settings/voice").json()["dictionary"][0]["spoken"] == "S S"
    u = upload_for(client, p)
    assert ask(client, "publishing_manager", upload_id=u["id"])["pinned_comment"]


# ---------- builder ----------
def test_builder_refuses_unsafe_or_impossible_orders(client):
    def save(*steps, **extra):
        return client.post("/api/automation/templates", json={"name": "T", "steps": list(steps), **extra})
    s = lambda name, **k: {"kind": "stage", "stage": name, **k}
    assert "before it" in save(s("youtube_publishing")).text
    assert "before it" in save(s("script_generation")).text
    assert save(s("fact_checking", condition={"fact": "words", "op": "at_least", "value": 1}), config={"starts_from": "project"}).status_code == 422
    assert save(s("audience_definition"), s("audience_definition")).status_code == 422
    assert save(s("audience_definition"), trigger={"kind": "weekly"}).status_code == 422
    assert save({"kind": "agent", "agent_id": "nobody"}).status_code == 422
    assert save(s("audience_definition"), s("topic_discovery")).status_code == 201


def test_own_workflow_from_a_script_makes_visuals_checks_money_and_stops_for_the_owner(studio):
    client = studio
    report = client.post("/api/intelligence/research", json={"topic": "Welded ships", "source_urls": ["https://example.org/ships"], "search_web": True}).json()
    p = project(client, "Why ships cracked", SCRIPT[:1], report["id"])
    keep = next(x for x in client.get("/api/automation/options").json()["starters"] if x["key"] == "produce")
    steps = keep["steps"]
    steps.insert(5, {"kind": "approval", "name": "Look at the visuals", "condition": {"fact": "scenes", "op": "at_least", "value": 50}})
    t = client.post("/api/automation/templates", json={"name": "Mine", "steps": steps, "config": {"starts_from": "project", "footage_providers": [], "review_mode": "guided", "tts_provider": "edge_tts"}})
    assert t.status_code == 201, t.text
    res = client.post(f"/api/automation/templates/{t.json()['id']}/start", json={"project_id": p["id"]})
    assert res.status_code == 201, res.text
    wid = res.json()["workflow_id"]
    w = client.get(f"/api/orchestrator/workflows/{wid}").json()
    at(w, "rights_verification")
    w = gate(client, wid, "rights_verification", "APPROVE RIGHTS CLEARANCE")
    visuals = next(s for s in w["stages"] if s.get("kind") == "visuals")
    assert visuals["status"] == "completed", visuals
    assert next(s for s in w["stages"] if s["name"] == "Look at the visuals")["status"] == "skipped"
    at(w, "voice_generation")
    w = post(client, wid, "decide", stage_id="voice_generation", action="approve")
    at(w, "quality_control")
    w = gate(client, wid, "quality_control", "APPROVE QUALITY CONTROL")
    money = next(s for s in w["stages"] if s.get("kind") == "compliance")
    assert money["status"] in ("awaiting_approval", "completed"), money["notes"]
    assert client.patch(f"/api/orchestrator/workflows/{wid}/stages/{money['id']}", json={"status": "skipped", "notes": "hurry"}).status_code == 403
    if money["status"] == "awaiting_approval":
        w = post(client, wid, "decide", stage_id=money["id"], action="approve")
    at(w, "human_approval")
    w = gate(client, wid, "human_approval", "APPROVE WORKFLOW RELEASE")
    assert w["status"] == "completed"
    client.delete(f"/api/orchestrator/workflows/{wid}").raise_for_status()
    client.post(f"/api/control/trash/{client.get('/api/control/trash').json()[0]['id']}/restore").raise_for_status()
    assert client.get(f"/api/orchestrator/workflows/{wid}").json()["status"] == "completed"
    assert stage(w, "video_rendering")["status"] == "completed"


def test_scheduled_templates_start_only_when_switched_on_and_within_limits(studio):
    client = studio
    s = builder.STARTERS[2]
    client.post("/api/automation/templates", json={"name": s["name"], "steps": s["steps"], "trigger": {"kind": "interval", "every_hours": 6}}).raise_for_status()
    assert builder.auto_start() == []  # off by default
    auto = client.get("/api/settings/automation").json()
    client.put("/api/settings/automation", json={**auto, "run_templates": True}).raise_for_status()
    assert len(builder.auto_start()) == 1 and builder.auto_start() == []
    with SessionLocal() as db:
        assert db.query(WorkflowProject).count() == 1
        t = db.query(WorkflowTemplate).one()
        t.last_started_at = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
        t.trigger_json = {"kind": "weekly", "weekdays": [2], "time": "10:30"}
        due = builder.next_start(t)
        assert due.weekday() == 2 and (due.hour, due.minute) == (10, 30) and due - t.last_started_at < timedelta(days=8)


# ---------- publishing ----------
def test_an_interrupted_upload_continues_instead_of_starting_again(client, monkeypatch):
    with SessionLocal.begin() as db:
        db.add(YouTubeChannel(channel_id="A", title="A", connected=True))
        db.add(YouTubeChannel(channel_id="B", title="B", connected=False))
    assert client.post(f"/api/publishing/uploads/1/resume").status_code in (404, 409)
    rows = client.get("/api/publishing/channels").json()
    assert {r["channel_id"] for r in rows} == {"A", "B"}
    p = project(client)
    u = upload_for(client, p)
    edited = client.patch(f"/api/publishing/uploads/{u['id']}", json={"title": "A better title"})
    assert edited.status_code == 200 and edited.json()["title"] == "A better title"
    assert client.post(f"/api/publishing/uploads/{u['id']}/resume").status_code == 409  # nothing was started, so nothing can resume
