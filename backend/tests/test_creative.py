"""The voice, image, thumbnail and animation studios. FFmpeg and Pillow are real; outside services are local HTTP stand-ins."""
import base64
import io
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pytest
from PIL import Image
from app.database.session import SessionLocal
from app.models.control import ServiceUsage
from app.models.production import MediaAsset
from app.production import animation, engine, services, tts, voice
from app.production.subtitles import build_proportional_srt


@pytest.fixture()
def outside():
    """Speaks the real wire formats of the image and speech services."""
    seen = []
    buf = io.BytesIO()
    Image.effect_noise((256, 144), 60).convert("RGB").save(buf, "PNG")
    png, tone = buf.getvalue(), subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=300:duration=1", "-f", "mp3", "-"], capture_output=True, check=True).stdout

    class Handler(BaseHTTPRequestHandler):
        fail = 0

        def log_message(self, *a): pass

        def reply(self, body, kind="application/json", status=200):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            seen.append(("GET", self.path, dict(self.headers), b""))
            if self.path.startswith("/history/"):
                return self.reply({"job1": {"status": {"status_str": "success"}, "outputs": {"7": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}}})
            if self.path.startswith("/view"):
                return self.reply(png, "image/png")
            if self.path.endswith("/sd-models"):
                return self.reply([{"title": "model-a"}])
            if self.path.endswith("/v1/voices"):
                return self.reply({"voices": [{"voice_id": "v1", "name": "Ada", "labels": {"language": "en"}}]})
            self.reply({"data": [{"id": "pic-1"}, {"id": "say-1"}]})

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(("POST", self.path, dict(self.headers), body))
            if Handler.fail:
                Handler.fail -= 1
                return self.reply({"error": "busy"}, status=503)
            if "speech" in self.path:
                return self.reply(tone, "audio/mpeg")
            if self.path == "/prompt":
                return self.reply({"prompt_id": "job1"})
            if "sdapi" in self.path:
                return self.reply({"images": [base64.b64encode(png).decode()]})
            self.reply({"data": [{"b64_json": base64.b64encode(png).decode()}]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen, Handler
    server.shutdown()


@pytest.fixture()
def spoken(monkeypatch):
    calls = []

    def speak(text, provider, voice="", rate=0, pitch=0, style="", project_id=None):
        calls.append((text, voice, rate, pitch))
        path = engine.AUDIO / f"narration_test_{len(calls)}_{abs(hash(text)) % 10**6}.mp3"
        engine.run_ffmpeg(["-f", "lavfi", "-t", "0.4", "-i", "anullsrc=r=48000:cl=mono", "-f", "lavfi", "-t", "1", "-i", "sine=300", "-filter_complex", "[0][1][0]concat=n=3:v=0:a=1", str(path)])
        return path

    monkeypatch.setattr(tts, "_speak", speak)
    monkeypatch.setattr(tts, "providers", lambda: [{"id": "espeak", "name": "Test voice", "available": True, "local": True, "note": ""}])
    return calls


def service(client, url, kind="image", driver="openai_images", **extra):
    res = client.post("/api/create/services", json={"kind": kind, "driver": driver, "name": f"Test {driver}", "base_url": url, "api_key": "secret-key-123456", "model": "pic-1" if kind == "image" else "say-1", **extra})
    assert res.status_code == 201, res.text
    return res.json()


def picture(client, size=(640, 360), colour="#3366cc", name="p"):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    res = client.post("/api/production/assets/upload", files={"file": (f"{name}.png", buf.getvalue(), "image/png")}, data={"rights_status": "permission_granted", "rights_basis": "My own picture", "approved": "true"})
    assert res.status_code in (200, 201), res.text
    client.post(f"/api/production/assets/{res.json()['id']}/approve", json={"rights_status": "permission_granted", "rights_basis": "My own picture"}).raise_for_status()
    return res.json()


# ---------- services and money ----------
def test_services_keep_keys_secret_and_protect_them(client, outside):
    url, seen, _ = outside
    s = service(client, url)
    assert "secret-key" not in client.get("/api/create/services").text and s["api_key_set"] and s["local"]
    assert client.post(f"/api/create/services/{s['id']}/test").json()["last_test_ok"] is True
    body = {"kind": "image", "driver": "openai_images", "name": "x", "base_url": "https://other.example", "model": "pic-1"}
    assert client.put(f"/api/create/services/{s['id']}", json=body).status_code == 422  # a saved key never goes to a new address
    assert client.post("/api/create/services", json={**body, "base_url": "http://other.example"}).status_code == 422
    assert client.post("/api/create/services", json={**body, "driver": "elevenlabs"}).status_code == 422


def test_pictures_and_voices_share_the_spending_limit(client, outside):
    url, _, handler = outside
    s = service(client, url, unit_price=1.5)
    ask = {"provider_id": s["id"], "prompt": "A drawn cargo ship", "project_id": None}
    made = client.post("/api/create/images/generate", json=ask).json()
    assert made["estimated_cost_usd"] == 1.5
    assert client.get("/api/control/costs").json()["month"]["cost_usd"] == 1.5
    res = client.post("/api/create/images/generate", json=ask)  # the default daily limit is 2 dollars
    assert res.status_code == 409 and "daily limit" in res.json()["detail"]
    outsider = client.post("/api/create/services", json={"kind": "image", "driver": "openai_images", "name": "Paid", "base_url": "https://images.example", "model": "m"}).json()
    assert "No price" in outsider["blocked_because"]
    assert client.post("/api/create/images/generate", json={**ask, "provider_id": outsider["id"]}).status_code == 409


@pytest.mark.parametrize("driver", ["openai_images", "automatic1111", "comfyui"])
def test_each_image_driver_makes_a_registered_unapproved_picture(client, outside, driver):
    url, seen, handler = outside
    s = service(client, url, driver=driver)
    job = client.post("/api/create/images/generate", json={"provider_id": s["id"], "prompt": 'A "quoted" ship', "negative": "text", "count": 2, "seed": 7, "aspect": "9:16"}).json()
    done = client.get(f"/api/system/jobs/{job['job_id']}").json()
    assert done["status"] == "completed", done["error"]
    assets = [a for a in client.get("/api/production/assets").json() if a["ai_generated"]]
    assert len(assets) == 2 and not any(a["approved"] for a in assets) and assets[0]["meta"]["prompt"].startswith("A ")
    assert {a["meta"]["seed"] for a in assets} == {7, 8} and all(a["realistic"] for a in assets)
    if driver == "comfyui":
        graph = json.loads(next(b for m, p, h, b in seen if p == "/prompt"))["prompt"]
        assert graph["2"]["inputs"]["text"] == 'A "quoted" ship' and graph["4"]["inputs"]["height"] == 1344


def test_comfy_workflow_placeholders_are_filled_safely(client):
    from app.models.control import ServiceProvider
    p = ServiceProvider(driver="comfyui", options_json={"workflow": '{"1": {"text": "{{prompt}}", "w": "{{width}}", "seed": "{{seed}}"}}'})
    assert services.comfy_graph(p, 'Say "hi"\n', "", 640, 360, 5) == {"1": {"text": 'Say "hi"\n', "w": 640, "seed": 5}}


# ---------- voice ----------
def test_voice_track_records_only_what_changed_and_times_the_project(client, spoken):
    p = client.post("/api/production/projects", json={"title": "Ships"}).json()
    a = picture(client)
    scenes = [{"title": str(n), "asset_id": a["id"], "duration": 5, "narration": text, "approved": True} for n, text in enumerate(("One ship. It cracked.", "Dr. Smith knew why."))]
    client.put(f"/api/production/projects/{p['id']}/timeline", json={"scenes": scenes, "script_approved": True}).raise_for_status()
    t = client.post("/api/create/voice/tracks", json={"project_id": p["id"], "provider": "espeak"}).json()
    assert [x["text"] for x in t["lines"]] == ["One ship.", "It cracked.", "Dr. Smith knew why."]
    url = f"/api/create/voice/tracks/{t['id']}"
    client.post(f"{url}/record", json={}).raise_for_status()
    t = client.get(url).json()
    assert t["lines_ready"] == 3 and len(spoken) == 3 and t["asset_id"]
    lines = t["lines"]
    lines[1]["text"] = "It split."
    client.put(f"{url}/lines", json=[{k: x[k] for k in ("id", "text", "gap")} for x in lines]).raise_for_status()
    client.post(f"{url}/record", json={}).raise_for_status()
    assert len(spoken) == 4 and spoken[-1][0] == "It split."
    assert client.post(f"{url}/apply").status_code == 409  # the text differs from the project now
    lines[1]["text"] = "It cracked."
    client.put(f"{url}/lines", json=[{k: x[k] for k in ("id", "text", "gap")} for x in lines])
    client.post(f"{url}/record", json={"line_id": lines[1]["id"], "again": True}).raise_for_status()
    done = client.post(f"{url}/apply").json()
    timeline = client.get(f"/api/production/projects/{p['id']}").json()["timeline"]
    audio = engine.duration_of(timeline["narration_path"])
    assert abs(done["seconds"] - audio) < 0.15 and not timeline["narration_approved"]
    assert audio < 3 * 1.8  # each recording had 0.8 seconds of silence around it, which is removed
    asset = next(x for x in client.get("/api/production/assets").json() if x["path"] == timeline["narration_path"])
    report = client.get(f"/api/create/audio/{asset['id']}/inspect").json()
    assert -20 < report["loudness_lufs"] < -12
    assert client.post(f"/api/create/audio/{asset['id']}/clean", json={"shorten_silence": True}).json()["parent_id"] == asset["id"]


def test_pauses_and_pronunciation(client, spoken):
    client.put("/api/settings/voice", json={"dictionary": [{"written": "SQL", "spoken": "sequel"}]}).raise_for_status()
    path = tts.synthesize("Use SQL now. [pause 2] Then MySQL.", "espeak")
    assert [c[0].strip() for c in spoken] == ["Use sequel now.", "Then MySQL."]
    assert abs(engine.duration_of(path) - (1.8 * 2 + 2)) < 0.4
    assert "pause" not in build_proportional_srt([{"narration": "One. [pause 1] Two.", "duration": 3}])


def test_voice_services_speak(client, outside):
    url, seen, _ = outside
    a, b = service(client, url, "voice", "openai_speech"), service(client, url, "voice", "elevenlabs")
    assert f"service:{a['id']}" in [p["id"] for p in tts.providers()]
    assert client.post("/api/create/voice/preview", json={"text": "Hello there", "provider": f"service:{a['id']}", "voice": "nova", "rate": 20, "style": "calm"}).status_code == 200
    sent = json.loads(seen[-1][3])
    assert sent["speed"] == 1.2 and sent["instructions"] == "calm" and sent["voice"] == "nova"
    assert client.get("/api/create/voice/voices", params={"provider": f"service:{b['id']}"}).json()[0]["id"] == "v1"
    client.post("/api/create/voice/preview", json={"text": "Hello", "provider": f"service:{b['id']}", "voice": "v1"}).raise_for_status()
    assert seen[-1][2]["xi-api-key"] == "secret-key-123456"
    with SessionLocal() as db:
        assert db.query(ServiceUsage).filter_by(kind="voice").count() == 2


# ---------- pictures ----------
def test_picture_edits_make_children_and_keep_the_original(client):
    buf = io.BytesIO()
    im = Image.new("RGB", (400, 300), "#ffffff")
    im.paste("#cc0000", (100, 80, 300, 220))
    im.paste("#ffffff", (180, 130, 220, 170))  # white inside the subject
    im.save(buf, "PNG")
    a = client.post("/api/production/assets/upload", files={"file": ("s.png", buf.getvalue(), "image/png")}, data={"rights_status": "permission_granted", "rights_basis": "Mine", "approved": "true"}).json()
    cut = client.post(f"/api/create/images/{a['id']}/edit", json={"remove_background": "plain"})
    assert cut.status_code == 201, cut.text
    with Image.open(cut.json()["path"]) as out:
        assert out.getpixel((5, 5))[3] == 0 and out.getpixel((120, 100))[3] == 255 and out.getpixel((200, 150))[3] == 255
    square = client.post(f"/api/create/images/{cut.json()['id']}/edit", json={"aspect": "1:1", "width": 200, "brightness": 1.2}).json()
    with Image.open(square["path"]) as out:
        assert out.size == (200, 200)
    assert [x["id"] for x in client.get(f"/api/create/images/{square['id']}/history").json()] == [a["id"], cut.json()["id"], square["id"]]
    assert client.post(f"/api/create/images/{a['id']}/edit", json={"crop": [0.5, 0, 0.2, 1]}).status_code == 409


def test_thumbnail_design_is_measured_and_rendered(client):
    a = picture(client, (1280, 720), "#eeeeee")
    d = client.post("/api/create/thumbnails/starter", json={"headline": "Cold cracks", "background_asset_id": a["id"]}).json()
    assert client.post("/api/create/thumbnails/preview", json=d).content[:2] == b"\xff\xd8"
    good = client.post("/api/create/thumbnails/analyse", json=d).json()
    assert good["texts"][0]["contrast"] > 3 and "cannot predict" in good["note"]
    bad = client.post("/api/create/thumbnails/analyse", json={**d, "darken": 0, "layers": [{"text": "far too many small pale words in here", "size": 0.05, "color": "#dddddd"}]}).json()
    assert len(bad["issues"]) >= 3
    row = client.post("/api/create/thumbnails", json={"title": "A", "design": d}).json()
    made = client.post(f"/api/create/thumbnails/{row['id']}/render").json()["asset"]
    assert made["approved"] and Path(made["path"]).stat().st_size < 2_000_000
    with Image.open(made["path"]) as im:
        assert im.size == (1280, 720)
    client.post(f"/api/production/assets/{a['id']}/revoke")
    assert not client.post(f"/api/create/thumbnails/{row['id']}/render").json()["asset"]["approved"]  # unclear rights spread to what is made from it


# ---------- animation ----------
@pytest.mark.parametrize("key", ["title", "chart", "counter", "timeline", "explainer"])
def test_every_2d_template_draws_at_every_shape(client, key):
    for fmt in ("landscape", "vertical", "square"):
        spec = animation.templates(fmt)[key]["spec"]
        for t in (0, spec["duration"] * 0.6, spec["duration"]):
            assert client.post(f"/api/create/animations/preview?t={t}", json={"title": "x", "spec": spec}).status_code == 200


def test_animation_renders_to_a_checked_clip(client):
    spec = {**animation.templates("square")["chart"]["spec"], "duration": 1, "fps": 12}
    a = client.post("/api/create/animations", json={"title": "Chart", "spec": spec}).json()
    client.post(f"/api/create/animations/{a['id']}/render").raise_for_status()
    a = client.get("/api/create/animations").json()[0]
    assert a["status"] == "completed", a["error"]
    asset = next(x for x in client.get("/api/production/assets").json() if x["id"] == a["asset_id"])
    info = engine.validate_output(Path(asset["path"]), (1080, 1080), 1, False, False)
    assert info["passed"] and asset["approved"]


def test_animation_values_move_between_keys():
    keys = [animation.Key(t=0, x=0), animation.Key(t=2, x=1, ease="linear"), animation.Key(t=1, opacity=0.5)]
    assert animation.at(keys, "x", 1, 9) == 0.5 and animation.at(keys, "y", 1, 9) == 9 and animation.at(keys, "x", 5, 0) == 1


def test_3d_says_plainly_when_blender_is_missing(client, monkeypatch):
    monkeypatch.setattr(animation, "blender_path", lambda: "")
    a = client.post("/api/create/animations", json={"title": "3D", "engine": "3d", "spec": animation.templates()["3d_title"]["spec"]}).json()
    res = client.post(f"/api/create/animations/{a['id']}/render")
    assert res.status_code == 409 and "Blender" in res.json()["detail"]


def test_sentences_keep_names_and_nepali():
    assert voice.sentences("Dr. Rai won. J. Smith lost 2.5 points! Why? “Because.” End.") == ["Dr. Rai won.", "J. Smith lost 2.5 points!", "Why?", "“Because.”", "End."]
    assert voice.sentences("नेपाल सुन्दर छ। हामी जान्छौं।") == ["नेपाल सुन्दर छ।", "हामी जान्छौं।"]


def test_assets_carry_a_full_rights_record(client):
    a = picture(client)
    body = client.patch(f"/api/production/assets/{a['id']}", json={"creator": "Me", "license": "Own work", "license_expires": "2020-01-01"}).json()
    assert body["creator"] == "Me" and "expired" in body["problem"].lower()
    assert client.patch(f"/api/production/assets/{a['id']}", json={"license_expires": None}).json()["problem"] == ""
    with SessionLocal() as db:
        assert db.get(MediaAsset, a["id"]).license == "Own work"


@pytest.mark.parametrize("version,option", [("6.1.1-3ubuntu5", "-filter_complex_script"), ("n7.1", "-/filter_complex"), ("8.0.1-full_build-www.gyan.dev", "-/filter_complex"), ("2026-12-01-git-abc", "-/filter_complex"), ("N-118000-gabc", "-/filter_complex")])
def test_filter_graph_option_follows_the_ffmpeg_version(monkeypatch, version, option):
    from types import SimpleNamespace
    from app.production import engine
    monkeypatch.setattr(engine.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=f"ffmpeg version {version} Copyright (c)"))
    assert engine.graph_option.__wrapped__("ffmpeg") == option
