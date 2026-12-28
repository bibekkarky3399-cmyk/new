"""Full disaster backup and restore: database, media, encryption key and .env in one zip.

Used by scripts/backup.ps1 and scripts/restore.ps1. Every location comes from the app's own settings,
so moved folders are included.
    python -m app.system.full_backup backup
    python -m app.system.full_backup restore <zip> [--target <folder>] [--force] [--apply]
"""
from __future__ import annotations
import argparse
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from app.config import PROJECT_ROOT, settings
from app.system.backups import _copy, _db_path, verify

DB = "youtube_ai_studio.db"
LOCATIONS = re.compile(r"^\s*(DATABASE_URL|STORAGE_DIR|BACKUP_DIR|CONFIG_DIR|LOG_DIR)\s*=")


def create(env: Path = PROJECT_ROOT / ".env") -> tuple[Path, list[str]]:
    """Write the zip and return it with the names of files that vanished meanwhile, such as finished temporary ones."""
    source = _db_path()
    if not source.is_file():
        raise SystemExit(f"No database was found at {source}. Start the app once before backing up.")
    settings.backup_path.mkdir(parents=True, exist_ok=True)
    final = settings.backup_path / f"YouTubeAIStudio-Backup-{datetime.now():%Y%m%d-%H%M%S}.zip"
    partial, vanished = final.with_suffix(".partial"), []
    try:
        with tempfile.TemporaryDirectory(dir=settings.backup_path) as work, zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            copy = Path(work) / DB
            _copy(source, copy)
            if not (check := verify(copy))["valid"]:
                raise SystemExit(f"The database copy is not healthy: {check['problem']}")
            z.write(copy, DB)
            for name, folder in (("storage", settings.storage_path), ("config", settings.config_path)):
                for path in sorted(folder.rglob("*")) if folder.is_dir() else []:
                    part = path.relative_to(folder)
                    if part.parts[0] == "cache" and name == "storage" or ".part." in path.name or path.is_relative_to(settings.backup_path) or not path.is_file():
                        continue
                    try:
                        # Video and audio are already compressed; compressing them again only costs time.
                        z.write(path, f"{name}/{part.as_posix()}", zipfile.ZIP_DEFLATED if path.stat().st_size < 1_000_000 else zipfile.ZIP_STORED)
                    except FileNotFoundError:
                        vanished.append(path.name)
            if env.is_file():
                z.write(env, ".env")
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
    return final, vanished


def unpack(archive: Path, target: Path) -> dict:
    """Unpack into a folder and prove that the database inside is healthy."""
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        if bad := z.testzip():
            raise SystemExit(f"The archive is damaged at {bad}.")
        z.extractall(target)
    if not (target / DB).is_file():
        raise SystemExit("The archive has no database. Nothing was replaced.")
    if not (check := verify(target / DB))["valid"]:
        raise SystemExit(f"The database in the archive is not healthy: {check['problem']}")
    return check


def merged_env(archived: str, live: str) -> str:
    """Archived settings, but this computer's own folder locations."""
    return "\n".join([*(x for x in archived.splitlines() if not LOCATIONS.match(x)), *(x for x in live.splitlines() if LOCATIONS.match(x))]) + "\n"


def apply(source: Path, env: Path = PROJECT_ROOT / ".env") -> Path:
    """Replace the live data. The old data is kept, and put back if anything fails half-way."""
    db, stamp = _db_path(), f"{datetime.now():%Y%m%d-%H%M%S}"
    safety = settings.backup_path / f"before-restore-{stamp}"
    safety.mkdir(parents=True)
    live_env = env.read_text(encoding="utf-8-sig") if env.is_file() else ""
    items = [(source / DB, db, DB), (None, db.with_name(db.name + "-wal"), f"{DB}-wal"), (None, db.with_name(db.name + "-shm"), f"{DB}-shm"),
             (source / "storage", settings.storage_path, "storage"), (source / "config", settings.config_path, "config"), (source / ".env", env, ".env")]
    done = []
    try:
        for new, live, name in items:
            if new and not new.exists():
                continue
            kept = live.exists()
            if kept:
                shutil.move(live, safety / name)
            done.append((live, safety / name, kept))
            if name == ".env":
                live.write_text(merged_env(new.read_text(encoding="utf-8-sig"), live_env), encoding="utf-8")
            elif new:
                live.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(new, live) if new.is_dir() else shutil.copy2(new, live)
    except BaseException:
        for live, old, kept in reversed(done):
            shutil.rmtree(live, ignore_errors=True) if live.is_dir() else live.unlink(missing_ok=True)
            if kept:
                shutil.move(old, live)
        raise
    return safety


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("backup")
    r = sub.add_parser("restore")
    r.add_argument("zip", type=Path)
    r.add_argument("--target", type=Path)
    r.add_argument("--force", action="store_true")
    r.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    if a.action == "backup":
        path, vanished = create()
        print(f"Backup created: {path}")
        if vanished:
            print(f"{len(vanished)} files disappeared while the backup ran and are not in it: {', '.join(vanished[:5])}")
        return
    if not a.zip.is_file():
        raise SystemExit(f"Backup archive not found: {a.zip}")
    target = (a.target or settings.backup_path / f"restored-{datetime.now():%Y%m%d-%H%M%S}").resolve()
    if target.exists() and not a.force:
        raise SystemExit(f"The folder already exists: {target}. Use -Force to overwrite it.")
    check = unpack(a.zip, target)
    print(f"Unpacked and verified (schema {check['schema_version']}): {target}")
    if not a.apply:
        print("This was a test copy. Your live data is unchanged. To replace it, run this again with -Apply.")
        return
    print(f"Restored. The previous data is in {apply(target)}")


if __name__ == "__main__":
    sys.exit(main())
