"""Platform versions, export kits, results and the content plan."""
import io
import json
import zipfile
from datetime import date, timedelta
import pytest
from app.core import app_settings
from app.core.job_queue import run_job_by_id
from app.database.session import SessionLocal
from app.models.jobs import DurableJob
from app.models.production import ProductionProject
from app.models.publishing import UploadRequest, YouTubeChannel
from app.production import engine
from app.studio import plan
from fakes import FakeProvider
from test_pipeline import create, gate, post, world  # noqa: F401

PHRASE = "APPROVE THIS VERSION"


def sample(client, index=0):
    """A shipped demo project, shortened so that rendering is quick."""
    pid = client.post("/api/production/samples/install").json()["projects"][index]["id"]
    with SessionLocal.begin() as db:
        p = db.get(ProductionProject, pid)
        t = json.loads(json.dumps(p.timeline_json))
        for s in t["scenes"]:
            s["duration"] = 1.5
        p.timeline_json = {**t, "fps": 12, "crf": 35}
    return pid


def make(client, pid, platform):
    return client.post("/api/studio/versions", json={"project_id": pid, "platforms": [platform]}).json()[0]


def show(client, vid):
    return next(v for v in client.get("/api/studio/versions").json() if v["id"] == vid)


def approve(client, vid):
    return client.post(f"/api/studio/versions/{vid}/approve", json={"phrase": PHRASE, "approved_by": "Owner"})


def test_a_landscape_project_becomes_a_reviewed_tiktok_kit(client):
    pid = sample(client)
    v = make(client, pid, "tiktok")
    vid, url = v["id"], f"/api/studio/versions/{v['id']}"
    assert v["state"] == "draft" and v["format"] == "vertical" and len(v["scene_ids"]) == 4
    # Scenes 1 and 3 only: the narration has to be cut to match.
    v = client.patch(url, json={"scene_ids": [v["scene_ids"][2], v["scene_ids"][0]], "caption": "A short look.", "hashtags": ["#history", "history", "maps!"]}).json()
    assert v["scene_ids"] == ["scene-1", "scene-3"] and v["hashtags"] == ["history", "maps"] and v["seconds"] == 3
    assert client.get(f"{url}/kit").status_code == 409 and approve(client, vid).status_code == 409
    assert client.post(f"{url}/render").status_code == 200
    v = show(client, vid)
    assert v["state"] == "needs_review", v["render_error"]
    render = client.get(f"/api/production/renders/{v['render_id']}").json()
    assert (render["validation"]["width"], render["validation"]["height"], render["validation"]["has_audio"]) == (1080, 1920, True)
    assert render["validation"]["duration_seconds"] == pytest.approx(3, abs=0.2) and "_tiktok_" in render["output_path"]
    assert client.get(f"{url}/kit").status_code == 409  # rendered, but nobody has looked at it
    assert client.post(f"{url}/approve", json={"phrase": "yes", "approved_by": "Owner"}).status_code == 422
    assert approve(client, vid).json()["state"] == "approved"
    kit = client.get(f"{url}/kit")
    with zipfile.ZipFile(io.BytesIO(kit.content)) as z:
        assert set(z.namelist()) == {"video.mp4", "cover.jpg", "rights.json", "title.txt", "caption.txt", "checklist.txt"}
        assert z.read("caption.txt").decode() == v["full_caption"] == "A short look.\n\n#history #maps"
    assert not list(engine.CACHE.glob("kit_*")) and not list(engine.CACHE.glob("cover_*"))
    # Posting is done by the owner; the app only records a real link.
    assert client.post(f"{url}/youtube-upload", json={}).status_code == 409
    for bad in ("http://tiktok.com/@a/1", "https://tiktok.com.evil.example/@a/1", "https://tiktok.com/"):
        assert client.post(f"{url}/posted", json={"url": bad}).status_code == 422
    assert client.put(f"{url}/views", json={"views": 5}).status_code == 409
    assert client.post(f"{url}/posted", json={"url": "https://www.tiktok.com/@me/video/1"}).json()["state"] == "posted"
    client.put(f"{url}/views", json={"views": 1200})
    client.post("/api/publishing/revenue", json={"platform": "tiktok", "source": "youtube_ads", "amount": 3.5, "currency": "USD"})
    client.post("/api/publishing/revenue", json={"source": "sponsorship", "amount": 10, "currency": "EUR"})
    got = {r["platform"]: r for r in client.get("/api/studio/results").json()}
    assert got["tiktok"]["posted"] == 1 and got["tiktok"]["views"] == 1200 and got["tiktok"]["revenue"] == {"USD": 3.5} and got[""]["revenue"] == {"EUR": 10}
    assert client.patch(url, json={"title": "New"}).status_code == 409 and client.delete(url).status_code == 409
    assert make(client, pid, "tiktok")["id"] != vid  # a posted version is never rewritten


def test_changes_withdraw_the_approval_and_need_a_new_render(client):
    pid = sample(client, 1)
    v = make(client, pid, "instagram")
    url = f"/api/studio/versions/{v['id']}"
    client.post(f"{url}/render")
    approve(client, v["id"])
    assert client.patch(url, json={"caption": "Other words"}).json()["state"] == "needs_review"
    approve(client, v["id"])
    assert client.patch(url, json={"fit": "fill"}).json()["state"] == "outdated"
    assert approve(client, v["id"]).status_code == 409
    client.post(f"{url}/render")
    assert approve(client, v["id"]).json()["state"] == "approved"
    asset = client.get(f"/api/production/projects/{pid}").json()["timeline"]["scenes"][0]["asset_id"] if client.get(f"/api/production/projects/{pid}").status_code == 200 else None
    if not asset:
        with SessionLocal() as db:
            asset = db.get(ProductionProject, pid).timeline_json["scenes"][0]["asset_id"]
    client.post(f"/api/production/assets/{asset}/revoke")
    assert client.get(f"{url}/kit").status_code == 409  # rights were withdrawn after the approval
    assert client.post(f"{url}/render").status_code in (409, 422)


def test_platform_limits_are_enforced_and_can_be_corrected(client):
    pid = sample(client)
    assert client.put("/api/studio/platforms/x/limits", json={"max_seconds": 5, "caption_chars": 60, "hashtags": 1}).json()["edited"]
    v = make(client, pid, "x")
    url = f"/api/studio/versions/{v['id']}"
    assert v["seconds"] == 4.5  # only the opening scenes that fit
    v = client.patch(url, json={"scene_ids": ["scene-1", "scene-2", "scene-3", "scene-4"], "caption": "y" * 80, "hashtags": ["a", "b"]}).json()
    assert len(v["problems"]) == 3
    assert "Choose fewer scenes" in client.post(f"{url}/render").json()["detail"]
    client.delete("/api/studio/platforms/x/limits")
    assert next(p for p in client.get("/api/studio/platforms").json() if p["id"] == "x")["max_seconds"] == 140
    assert client.patch(url, json={"scene_ids": ["nope"]}).status_code == 422


def test_shorts_go_through_the_normal_upload_approval(client):
    with SessionLocal.begin() as db:
        db.add(YouTubeChannel(channel_id="UC1", title="Mine", token_ciphertext="x", connected=True))
    v = make(client, sample(client, 1), "youtube_shorts")
    url = f"/api/studio/versions/{v['id']}"
    client.post(f"{url}/render")
    assert client.post(f"{url}/youtube-upload", json={}).status_code == 409
    approve(client, v["id"])
    v = client.post(f"{url}/youtube-upload", json={"privacy_status": "unlisted"}).json()
    up = client.get("/api/publishing/uploads").json()[0]
    assert up["id"] == v["upload_id"] and up["approval_status"] == "pending" and up["privacy_status"] == "unlisted"
    assert client.post(f"{url}/posted", json={"url": "https://youtu.be/abc"}).status_code == 409
    client.patch(url, json={"title": "Better title"})
    assert client.get("/api/publishing/uploads").json() == []  # the request with the old title is gone
    approve(client, v["id"])
    v = client.post(f"{url}/youtube-upload", json={}).json()
    with SessionLocal.begin() as db:
        row = db.get(UploadRequest, v["upload_id"])
        row.upload_status, row.youtube_video_id = "uploaded", "VID"
    v = show(client, v["id"])
    assert v["state"] == "posted" and v["post_url"] == "https://youtu.be/VID" and client.delete(url).status_code == 409


def test_ai_writes_the_version_within_the_limits(client):
    fake = FakeProvider()
    fake.install(client)
    pid = sample(client)
    client.post(f"/api/content/projects/{pid}/scripts", json={"scenes": [{"title": "A", "narration": "Ships were welded from sections."}]})
    run = lambda: client.get(f"/api/orchestrator/agents/runs/{client.post('/api/orchestrator/agents/scriptwriter/run', json={'input': {'task': 'platform', 'platform': 'tiktok', 'project_id': pid}}).json()['run_id']}").json()
    out = run()
    assert out["status"] == "completed", out["error"]
    assert out["output"]["title"] == "How yards welded a fleet" and out["output"]["scene_ids"] == ["scene-1", "scene-2"]
    bad = {"title": "Ninety ships", "caption": "They launched 987 ships in one year.", "hashtags": [], "scene_indexes": [0, 9]}
    fake.replies = [json.dumps(bad), json.dumps({**bad, "scene_indexes": [0]})] * 3
    assert run()["status"] in ("queued", "failed")  # an invented number is never saved
    assert "987" not in show(client, out["output"]["id"])["caption"]
    fake.close()


def test_workflow_prepares_the_chosen_platform_versions(world):
    client = world
    wid = create(client, review_mode="autopilot", platforms=["tiktok", "x"])
    post(client, wid, "start")
    gate(client, wid, "rights_verification", "APPROVE RIGHTS CLEARANCE")
    with SessionLocal() as db:
        jobs = [j for (j,) in db.query(DurableJob.id).filter_by(job_type="production_render", status="queued")]
    for job in jobs:
        run_job_by_id(job)
    w = client.get(f"/api/orchestrator/workflows/{wid}").json()
    assert any("Preparing versions for TikTok, X" in s["notes"] for s in w["stages"])
    made = client.get("/api/studio/versions").json()
    assert {v["platform"]: (v["state"], v["format"]) for v in made} == {"tiktok": ("needs_review", "vertical"), "x": ("needs_review", "landscape")}, made


def test_plan_adds_topics_once_and_automation_respects_its_limits(client):
    first = date.today().isoformat()
    body = {"topics": ["Liberty ships", "ships  LIBERTY", "Canal locks", "Steam cranes", "x"], "first_date": first, "every_days": 1, "config": {"review_mode": "autopilot"}}
    assert client.post("/api/studio/plan", json=body).status_code == 422  # no subject area yet
    res = client.post("/api/studio/plan", json={**body, "niche": "History"}).json()
    assert res == {"added": 3, "skipped": ["ships LIBERTY"]}
    state = lambda: client.get("/api/studio/plan").json()
    assert [e["publish_on"] for e in state()["entries"]] == [(date.today() + timedelta(days=n)).isoformat() for n in range(3)]
    assert plan.auto_start() is None and "is off" in state()["automation"]["waiting_because"]
    settings = app_settings.read("automation").model_dump()
    app_settings.write("automation", {**settings, "auto_start_plan": True, "max_open_workflows": 2, "max_starts_per_week": 2})
    assert plan.auto_start() is None and "AI model" in state()["automation"]["waiting_because"]
    fake = FakeProvider()
    fake.install(client)
    wid = plan.auto_start()
    w = client.get(f"/api/orchestrator/workflows/{wid}").json()
    assert w["title"] == "Liberty ships" and w["run_state"] == "queued" and w["config"]["review_mode"] == "autopilot" and w["config"]["topic"] == "Liberty ships"
    assert plan.auto_start() and plan.auto_start() is None
    assert "still open" in state()["automation"]["waiting_because"]
    app_settings.write("automation", {**settings, "auto_start_plan": True, "max_open_workflows": 9, "max_starts_per_week": 2})
    assert plan.auto_start() is None and "last seven days" in state()["automation"]["waiting_because"]
    entry = state()["entries"][0]
    assert client.post(f"/api/studio/plan/{entry['id']}/start").status_code == 409
    assert client.patch(f"/api/studio/plan/{entry['id']}", json={"topic": "Other"}).status_code == 409
    last = state()["entries"][2]
    assert client.patch(f"/api/studio/plan/{last['id']}", json={"publish_on": "2030-01-01"}).json()["publish_on"] == "2030-01-01"
    assert client.delete(f"/api/studio/plan/{last['id']}").status_code == 200
    fake.close()
