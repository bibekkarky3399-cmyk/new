"""Consistent database backups with integrity checks, and restore with an automatic safety copy."""
from __future__ import annotations
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from app.config import settings
from app.core.job_queue import ACTIVE, PermanentError
from app.database.session import SessionLocal, engine
from app.models.jobs import DurableJob

NAME = re.compile(r"^[\w.-]+\.db$")


def _db_path() -> Path:
    if engine.url.get_backend_name() != "sqlite" or not engine.url.database:
        raise PermanentError("Built-in backups support the SQLite database only.")
    return Path(engine.url.database).resolve()


def path_for(name: str) -> Path:
    if not NAME.match(name):  # before touching the disk: resolving a network path would contact that server
        raise FileNotFoundError("Backup not found.")
    path = (settings.backup_path / name).resolve()
    if path.parent != settings.backup_path or not path.is_file():
        raise FileNotFoundError("Backup not found.")
    return path


def verify(path: Path) -> dict:
    """Open a copy read-only and prove it is a healthy database of this application."""
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            ok = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            version = db.execute("SELECT max(version) FROM schema_migrations").fetchone()[0] if "schema_migrations" in tables else None
    except sqlite3.DatabaseError as exc:
        return {"valid": False, "schema_version": None, "problem": f"Not a readable database: {exc}"}
    if not ok or "projects" not in tables:
        return {"valid": False, "schema_version": version, "problem": "The integrity check failed." if not ok else "This is not a YouTube AI Studio database."}
    return {"valid": True, "schema_version": version, "problem": ""}


def info(path: Path) -> dict:
    stat = path.stat()
    return {"name": path.name, "size_bytes": stat.st_size, "created_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), "automatic": path.name.startswith("auto-")}


def list_all() -> list[dict]:
    folder = settings.backup_path
    return sorted((info(p) for p in folder.glob("*.db")), key=lambda x: x["created_at"], reverse=True) if folder.is_dir() else []


def _copy(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source)) as a, closing(sqlite3.connect(target)) as b:
        a.backup(b)


def create(prefix: str = "manual") -> dict:
    settings.backup_path.mkdir(parents=True, exist_ok=True)
    source = _db_path()
    if shutil.disk_usage(settings.backup_path).free < source.stat().st_size * 2 + 50_000_000:
        raise PermanentError("Not enough free disk space for a backup.")
    target = settings.backup_path / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    partial = target.with_suffix(".part")
    try:
        _copy(source, partial)
        check = verify(partial)
        if not check["valid"]:
            raise PermanentError(f"The new backup failed verification: {check['problem']}")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return {**info(target), **check}


def restore(name: str) -> dict:
    """Replace the live database. The current one is saved first, so a restore can itself be undone."""
    path = path_for(name)
    check = verify(path)
    if not check["valid"]:
        raise PermanentError(check["problem"])
    from app.database.migrations import MIGRATIONS, run_migrations
    if check["schema_version"] and check["schema_version"] > MIGRATIONS[-1][0]:
        raise PermanentError("This backup was made by a newer version of the application. Update first.")
    with SessionLocal() as db:
        if db.query(DurableJob).filter(DurableJob.status.in_(ACTIVE)).count():
            raise PermanentError("Wait for running jobs to finish, or cancel them, before restoring.")
    safety = create("before-restore")
    engine.dispose()
    _copy(path, _db_path())  # SQLite's own copy is atomic and safe while the app is open
    engine.dispose()
    from app.database.session import Base
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    from app.core.job_queue import recover_stale_jobs
    recover_stale_jobs()
    return {"restored": name, "safety_backup": safety["name"], "schema_version": check["schema_version"], "note": "Media files are not part of database backups."}


def automatic_backup(every_hours: int, keep: int) -> dict | None:
    autos = [b for b in list_all() if b["automatic"]]
    due = not autos or datetime.fromisoformat(autos[0]["created_at"]) < datetime.now(timezone.utc) - timedelta(hours=every_hours)
    made = create("auto") if due else None
    # Only automatic backups are ever pruned; manual and safety copies are the owner's.
    for old in [b for b in list_all() if b["automatic"]][keep:]:
        path_for(old["name"]).unlink()
    return made
