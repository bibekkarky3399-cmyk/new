import sqlite3
import zipfile
import threading
import time
import pytest
from app.content.footage import classify
from app.core import job_queue, net, security
from app.core.job_queue import RetryableError, enqueue_job, register_handler, run_job_by_id
from app.database.session import SessionLocal, engine
from app.models.jobs import DurableJob
from app.models.publishing import UploadRequest, YouTubeChannel
from app.system import automation, backups, monitor


def test_owner_login_uses_a_cookie_and_is_rate_limited(client, monkeypatch):
    assert client.get("/api/auth/status").json() == {"required": False, "authenticated": True}
    monkeypatch.setenv("YTAI_OWNER_API_KEY", "owner-secret-key")
    security._hits.clear()
    assert client.get("/api/system/jobs").status_code == 401
    assert client.post("/api/auth/login", json={"key": "wrong"}).status_code == 401
    ok = client.post("/api/auth/login", json={"key": "owner-secret-key"})
    cookie = ok.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "owner-secret-key" not in cookie
    assert client.get("/api/system/jobs").status_code == 200
    codes = [client.post("/api/auth/login", json={"key": "wrong"}).status_code for _ in range(12)]
    assert codes[-1] == 429
    client.post("/api/auth/logout")
    assert client.get("/api/system/jobs").status_code == 401
    security._hits.clear()


def test_unknown_host_and_audit_trail(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400
    client.post("/api/projects", json={"title": "Audited"})
    rows = client.get("/api/system/audit").json()
    assert any("/api/projects" in r["target"] for r in rows)


@pytest.mark.parametrize("url", ["http://example.org", "https://127.0.0.1/x", "https://localhost", "https://169.254.169.254/latest", "https://[::1]/", "https://user:pw@example.org", "file:///etc/passwd"])
def test_private_addresses_are_refused(url):
    with pytest.raises(ValueError):
        net.require_public_https(url)


@pytest.mark.parametrize("name,url,decision", [
    ("CC BY 4.0", "", "clear"), ("CC BY-SA 4.0", "", "needs_review"), ("CC BY-NC 2.0", "", "blocked"), ("CC BY-ND 4.0", "", "blocked"), ("CC0", "", "clear"), ("Public domain", "", "clear"),
    ("https://creativecommons.org/licenses/by-nc-nd/3.0/", "https://creativecommons.org/licenses/by-nc-nd/3.0/", "blocked"), ("", "https://creativecommons.org/licenses/by/3.0/", "clear"),
    ("GFDL", "", "needs_review"), ("", "", "needs_review"), ("All rights reserved", "", "needs_review")])
def test_licence_rules_never_clear_the_unclear(name, url, decision):
    assert classify(name, url)[0] == decision


def test_backup_restore_round_trip_and_protection(client):
    client.post("/api/projects", json={"title": "Before backup"})
    made = client.post("/api/system/backups").json()
    assert made["valid"] and made["size_bytes"] > 0
    client.post("/api/projects", json={"title": "After backup"})
    url = f"/api/system/backups/{made['name']}"
    assert client.post(f"{url}/restore", json={"confirmation": "yes"}).status_code == 400
    with SessionLocal() as db:
        jid = enqueue_job(db, "noop_backup", {}).id
    assert client.post(f"{url}/restore", json={"confirmation": "RESTORE BACKUP"}).status_code == 409  # a job is waiting
    client.post(f"/api/system/jobs/{jid}/cancel")
    done = client.post(f"{url}/restore", json={"confirmation": "RESTORE BACKUP"}).json()
    assert [p["title"] for p in client.get("/api/projects").json()] == ["Before backup"]
    # The replaced data was saved first, so the restore can be undone.
    client.post(f"/api/system/backups/{done['safety_backup']}/restore", json={"confirmation": "RESTORE BACKUP"})
    assert len(client.get("/api/projects").json()) == 2


def test_backup_rejects_bad_files_and_paths(client):
    from app.config import settings
    settings.backup_path.mkdir(parents=True, exist_ok=True)
    (settings.backup_path / "junk.db").write_text("not a database")
    assert client.post("/api/system/backups/junk.db/restore", json={"confirmation": "RESTORE BACKUP"}).status_code == 409
    for bad in ("..%2Ftest.db", "missing.db", "..%5Ctest.db"):
        assert client.get(f"/api/system/backups/{bad}/verify").status_code == 404
    (settings.backup_path / "junk.db").unlink()


def test_automatic_backups_prune_only_automatic_ones(client):
    manual = backups.create()["name"]
    for _ in range(3):
        backups.create("auto")
    assert backups.automatic_backup(24, 1) is None  # not due yet
    names = [b["name"] for b in backups.list_all()]
    assert manual in names and sum(n.startswith("auto-") for n in names) == 1


def test_settings_are_validated_and_saved(client):
    assert client.get("/api/settings/nope").status_code == 404
    assert client.put("/api/settings/automation", json={"backups_to_keep": 0}).status_code == 422
    assert client.put("/api/settings/automation", json={"backups_to_keep": 3}).json()["backups_to_keep"] == 3
    assert client.get("/api/settings/automation").json()["backups_to_keep"] == 3


def test_resources_are_measured_or_null(client):
    r = client.get("/api/system/resources").json()
    assert r["memory"]["total_gb"] > 0 and r["disk"]["free_gb"] > 0
    assert monitor.gpu() is None or "name" in r["gpu"]


def test_worker_runs_retries_checkpoints_and_cancels(client):
    seen = []

    def flaky(payload):
        ctx = job_queue.current_job()
        seen.append(dict(ctx.checkpoint))
        ctx.save_checkpoint(step=1)
        if len(seen) == 1:
            raise RetryableError("again", 0)
        return {"ok": True}

    def endless(payload):
        while True:
            job_queue.check_cancelled()
            time.sleep(0.02)
    register_handler("t_flaky", flaky)
    register_handler("t_endless", endless, lane="ai")
    with SessionLocal() as db:
        a, b = enqueue_job(db, "t_flaky", {}).id, enqueue_job(db, "t_endless", {}).id
        assert enqueue_job(db, "t_endless", {}, idempotency_key="k").id == enqueue_job(db, "t_endless", {}, idempotency_key="k").id
    job_queue.worker.start()
    try:
        def wait(jid, status):
            for _ in range(400):
                j = client.get(f"/api/system/jobs/{jid}").json()
                if j["status"] == status:
                    return j
                time.sleep(0.05)
            raise AssertionError(j)
        done = wait(a, "completed")
        assert done["attempts"] == 2 and seen == [{}, {"step": 1}] and done["logs"]
        wait(b, "running")
        client.post(f"/api/system/jobs/{b}/cancel")
        wait(b, "cancelled")
    finally:
        with SessionLocal() as db:
            for j in db.query(DurableJob).filter(DurableJob.status.in_(job_queue.ACTIVE)):
                job_queue.request_cancel(db, j)
        job_queue.worker.stop()


def _upload(db, tmp, status, privacy="private"):
    db.add(YouTubeChannel(channel_id="UCX", title="X", token_ciphertext="x", connected=True))
    row = UploadRequest(idempotency_key="k1", channel_id="UCX", video_path=str(tmp), file_sha256="0" * 64, title="T", privacy_status=privacy, upload_status=status)
    db.add(row)
    db.commit()
    return row.id


def test_interrupted_upload_is_never_sent_twice(client, tmp_path):
    with SessionLocal() as db:
        uid = _upload(db, tmp_path / "v.mp4", "uploading")
        job = enqueue_job(db, "youtube_upload", {"upload_id": uid}, ref_id=uid, max_attempts=1)
        job.status, job.attempts = "running", 1
        db.commit()
        jid = job.id
    job_queue.recover_stale_jobs()
    row = next(u for u in client.get("/api/publishing/uploads").json() if u["id"] == uid)
    assert row["upload_status"] == "unknown"
    assert client.post(f"/api/publishing/uploads/{uid}/upload").status_code == 409
    assert client.post(f"/api/system/jobs/{jid}/retry").status_code == 409
    assert client.delete(f"/api/publishing/uploads/{uid}").status_code == 409
    freed = client.post(f"/api/publishing/uploads/{uid}/reconcile", json={"not_uploaded": True}).json()
    assert freed["upload_status"] == "awaiting_approval" and freed["approval_status"] == "pending"


def test_missing_metrics_are_unknown_not_zero(client):
    client.post("/api/analytics/import", json={"video_id": "V1", "period_start": "2026-01-01", "period_end": "2026-01-31", "views": 10, "likes": 0})
    v = client.get("/api/analytics/videos").json()[0]
    assert v["views"] == 10 and v["likes"] == 0 and v["ctr"] is None and v["watch_minutes"] is None
    assert client.get("/api/analytics/overview").json()["metrics"]["watch_minutes"] is None


def test_upgrade_from_the_original_database_keeps_data(tmp_path):
    """Uses the schema that V2.0 really created (exported from the original import), with rows in it."""
    from pathlib import Path
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database.migrations import MIGRATIONS, run_migrations
    from app.database.session import Base
    from app.models.orchestration import WorkflowProject
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript((Path(__file__).parent / "data" / "v2_0_schema.sql").read_text())
    con.execute("INSERT INTO projects VALUES (1,'Keep me','','draft','2026-01-01 00:00:00','2026-01-01 00:00:00')")
    con.execute("INSERT INTO workflow_projects VALUES (1,'Old workflow','History','','active','[]','2026-01-01 00:00:00','2026-01-01 00:00:00')")
    con.execute("INSERT INTO youtube_upload_requests VALUES (1,'k','UC','v.mp4','0','Old upload','','[]','27','private','','','','approved','','Owner','2026-01-01 00:00:00','uploaded',100,'VID','','2026-01-01 00:00:00','2026-01-01 00:00:00')")
    con.commit(); con.close()
    old = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(old)
    assert run_migrations(old) == [m[0] for m in MIGRATIONS[3:]]
    assert run_migrations(old) == []
    with Session(old) as db:
        assert db.get(WorkflowProject, 1).title == "Old workflow" and db.get(WorkflowProject, 1).run_state == "idle"
        up = db.get(UploadRequest, 1)
        assert up.youtube_video_id == "VID" and up.allow_duplicate is False
    con = sqlite3.connect(path)
    assert con.execute("SELECT title FROM projects").fetchone()[0] == "Keep me"
    for table in Base.metadata.sorted_tables:
        assert {c.name for c in table.columns} <= {r[1] for r in con.execute(f"PRAGMA table_info({table.name})")}, table.name
    con.close(); old.dispose()


def test_automation_tick_is_safe_to_run(client):
    automation._last_check = automation.datetime.min.replace(tzinfo=automation.timezone.utc)
    automation.tick()
    assert any(b["automatic"] for b in client.get("/api/system/backups").json())


def test_full_backup_and_restore_follow_moved_folders(client, tmp_path):
    from app.config import settings
    from app.database.session import engine as live
    from app.system import full_backup
    client.post("/api/projects", json={"title": "Before"})
    (settings.storage_path / "cache").mkdir(exist_ok=True)
    (settings.storage_path / "cache" / "seg.mp4").write_bytes(b"x")
    (settings.storage_path / "exports" / "half.part.mp4").write_bytes(b"x")
    keep = settings.storage_path / "media" / "keep.txt"
    keep.write_text("mine")
    settings.config_path.mkdir(exist_ok=True)
    env = tmp_path / ".env"
    env.write_text("BRAVE_SEARCH_API_KEY=old\nSTORAGE_DIR=D:/old\n")
    archive, _ = full_backup.create(env)
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
    assert {"youtube_ai_studio.db", "storage/media/keep.txt", ".env"} <= names and not any("cache/" in n or ".part." in n for n in names)
    assert not list(settings.backup_path.glob("*.partial"))
    client.post("/api/projects", json={"title": "After"})
    keep.write_text("changed")
    env.write_text("BRAVE_SEARCH_API_KEY=new\nSTORAGE_DIR=E:/moved\n")
    out = tmp_path / "unpacked"
    full_backup.unpack(archive, out)
    live.dispose()
    safety = full_backup.apply(out, env)
    assert [p["title"] for p in client.get("/api/projects").json()] == ["Before"]
    assert keep.read_text() == "mine" and (safety / "storage" / "media" / "keep.txt").read_text() == "changed"
    assert env.read_text() == "BRAVE_SEARCH_API_KEY=old\nSTORAGE_DIR=E:/moved\n"
    # A failure half-way puts everything back.
    live.dispose()
    client.post("/api/projects", json={"title": "Newest"})
    live.dispose()
    (out / ".env").unlink()
    (out / ".env").mkdir()
    keep.write_text("latest")
    time.sleep(1.1)  # the safety folder is named by the second
    with pytest.raises(OSError):
        full_backup.apply(out, env)
    assert {p["title"] for p in client.get("/api/projects").json()} == {"Before", "Newest"} and keep.read_text() == "latest" and "old" in env.read_text()
    keep.unlink()
