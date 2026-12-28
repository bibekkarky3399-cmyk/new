from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings, PROJECT_ROOT

class Base(DeclarativeBase):
    pass

def _normalize_database_url(raw: str) -> str:
    if raw.startswith('sqlite:///'):
        raw_path = Path(raw[len('sqlite:///'):]).expanduser()
        if not raw_path.is_absolute(): raw_path = (PROJECT_ROOT / raw_path).resolve()
        return 'sqlite:///' + raw_path.as_posix()
    return raw

DATABASE_URL = _normalize_database_url(settings.database_url)
connect_args = {"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(connection, _record):
        # WAL lets the UI read while the worker writes; NORMAL is crash-safe with WAL.
        cursor = connection.cursor()
        for pragma in ("journal_mode=WAL", "synchronous=NORMAL", "busy_timeout=30000", "foreign_keys=ON"):
            cursor.execute(f"PRAGMA {pragma}")
        cursor.close()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def initialize_database() -> None:
    # Import models so SQLAlchemy registers their tables before create_all.
    from app import models  # noqa: F401
    from app.database.migrations import backup_before_upgrade, run_migrations
    if DATABASE_URL.startswith("sqlite"):
        Path(engine.url.database).parent.mkdir(parents=True, exist_ok=True)
        backup_before_upgrade(engine)
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
