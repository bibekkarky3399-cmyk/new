"""Deleted items are kept, with their files, until the owner empties the trash."""
from __future__ import annotations
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import Date, DateTime
from sqlalchemy.orm import Session
from app.core import app_settings
from app.core.job_queue import PermanentError
from app.database.session import Base, SessionLocal
from app.models.content import FootageCandidate, ScriptClaim, ScriptVersion, SeoPackage
from app.models.control import Animation, ThumbnailDesign, TrashItem, VoiceTrack
from app.models.production import MediaAsset, ProductionProject, RenderJob
from app.models.studio import PlatformVersion
from app.production.engine import STORAGE, storage_path

FOLDER = STORAGE / "trash"


def _dump(row) -> dict:
    values = {c.name: getattr(row, c.key) for c in row.__table__.columns}
    return {"table": row.__tablename__, "values": {k: v.isoformat() if isinstance(v, (date, datetime)) else v for k, v in values.items()}}


def put(db: Session, kind: str, title: str, rows: list, files: list[Path] = ()) -> TrashItem:
    """Store the rows (parents first), move the files, then delete the rows (children first)."""
    item = TrashItem(kind=kind, title=title[:300], rows_json=[_dump(r) for r in rows])
    db.add(item)
    db.flush()
    moved = []
    try:
        for path in dict.fromkeys(files):
            if path.is_file():
                target = FOLDER / str(item.id) / path.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(path, target)
                moved.append((path, target))
        item.files_json = [{"from": str(a), "to": str(b)} for a, b in moved]
        for row in reversed(rows):
            db.delete(row)
            db.flush()
        db.commit()
    except BaseException:
        db.rollback()
        for a, b in moved:
            shutil.move(b, a)
        raise
    db.refresh(item)
    return item


def project_rows(db: Session, p: ProductionProject) -> list:
    """Everything that belongs only to this project. Library files and finished videos stay where they are."""
    versions = db.query(ScriptVersion).filter_by(project_id=p.id).all()
    claims = db.query(ScriptClaim).filter(ScriptClaim.script_version_id.in_([v.id for v in versions])).all() if versions else []
    rest = [r for m in (FootageCandidate, SeoPackage, RenderJob, PlatformVersion, VoiceTrack, Animation, ThumbnailDesign) for r in db.query(m).filter_by(project_id=p.id)]
    return [p, *versions, *claims, *rest]


def _value(column, value):
    if isinstance(value, str) and isinstance(column.type, DateTime):
        return datetime.fromisoformat(value)
    if isinstance(value, str) and isinstance(column.type, Date):
        return date.fromisoformat(value)
    return value


def restore(db: Session, item: TrashItem) -> dict:
    tables = {m.class_.__tablename__: m.class_ for m in Base.registry.mappers}
    for entry in item.rows_json:
        model = tables[entry["table"]]
        keys = [entry["values"][c.name] for c in model.__table__.primary_key.columns]
        if db.get(model, keys[0]):
            raise PermanentError("Something new already uses the place of this item, so it cannot be put back.")
    for f in item.files_json:
        if not Path(f["to"]).is_file():
            raise PermanentError(f"The stored file {Path(f['to']).name} is missing.")
    moved = []
    try:
        for entry in item.rows_json:
            model = tables[entry["table"]]
            columns = {c.name: c for c in model.__table__.columns}
            db.add(model(**{columns[k].key: _value(columns[k], v) for k, v in entry["values"].items() if k in columns}))
            db.flush()
        for f in item.files_json:
            Path(f["from"]).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(f["to"], f["from"])
            moved.append(f)
        kind, title = item.kind, item.title
        folder = FOLDER / str(item.id)
        db.delete(item)
        db.commit()
    except BaseException:
        db.rollback()
        for f in moved:
            shutil.move(f["from"], f["to"])
        raise
    shutil.rmtree(folder, ignore_errors=True)
    return {"restored": True, "kind": kind, "title": title}


def erase(db: Session, item: TrashItem) -> None:
    folder = FOLDER / str(item.id)
    db.delete(item)
    db.commit()
    shutil.rmtree(folder, ignore_errors=True)


def size_of(item: TrashItem) -> int:
    return sum(Path(f["to"]).stat().st_size for f in item.files_json if Path(f["to"]).is_file())


def view(item: TrashItem) -> dict:
    return {"id": item.id, "kind": item.kind, "title": item.title, "records": len(item.rows_json), "files": len(item.files_json), "bytes": size_of(item), "deleted_at": item.deleted_at.isoformat()}


def auto_empty() -> None:
    """Only when the owner chose a number of days."""
    days = app_settings.read("storage").trash_days
    if not days:
        return
    with SessionLocal() as db:
        for item in db.query(TrashItem).filter(TrashItem.deleted_at < datetime.now(timezone.utc) - timedelta(days=days)).all():
            erase(db, item)


def asset_files(db: Session, a: MediaAsset) -> list[Path]:
    """The asset's own file, when the app created it and nothing else uses it."""
    from app.production.service import OWNED
    try:
        path = storage_path(a.path, must_exist=False)
    except ValueError:
        return []
    shared = db.query(MediaAsset).filter(MediaAsset.path == a.path, MediaAsset.id != a.id).count()
    return [path] if path.name.startswith(OWNED) and not shared else []
