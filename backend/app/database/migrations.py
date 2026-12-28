from __future__ import annotations
import logging
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# Ordered, idempotent schema migrations tracked in schema_migrations.
MIGRATIONS: list[tuple[str, str, list[str]]] = [
    (
        "0001_initial_baseline",
        "Record baseline schema created by SQLAlchemy metadata.",
        [],
    ),
    (
        "0002_performance_indexes",
        "Add indexes on hot analytics, render, and orchestration lookup columns.",
        [
            "CREATE INDEX IF NOT EXISTS ix_render_jobs_project_status ON render_jobs (project_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_strategy_memory_status ON strategy_memory (status)",
            "CREATE INDEX IF NOT EXISTS ix_video_performance_vid_end ON video_performance (video_id, period_end)",
            "CREATE INDEX IF NOT EXISTS ix_upload_requests_status ON youtube_upload_requests (upload_status)",
        ],
    ),
    (
        "0003_durable_jobs_index",
        "Add composite status/created index on durable_jobs.",
        [
            "CREATE INDEX IF NOT EXISTS ix_durable_jobs_status_created ON durable_jobs (status, created_at)",
        ],
    ),
]


def run_migrations(engine: Engine) -> list[str]:
    applied_now: list[str] = []
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version TEXT PRIMARY KEY, "
                "description TEXT NOT NULL, "
                "applied_at TEXT NOT NULL)"
            )
        )
        existing = {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()}
        for version, description, statements in MIGRATIONS:
            if version in existing:
                continue
            for stmt in statements:
                conn.execute(text(stmt))
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, description, applied_at) "
                    "VALUES (:v, :d, :t)"
                ),
                {"v": version, "d": description, "t": datetime.now(timezone.utc).isoformat()},
            )
            applied_now.append(version)
            logger.info("Applied migration %s: %s", version, description)
    return applied_now


def get_schema_version(engine: Engine) -> dict:
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT version, description, applied_at FROM schema_migrations ORDER BY version")).fetchall()
        return {
            "current_version": rows[-1][0] if rows else "unversioned",
            "applied_count": len(rows),
            "migrations": [{"version": r[0], "description": r[1], "applied_at": r[2]} for r in rows],
        }
    except Exception:
        return {"current_version": "unversioned", "applied_count": 0, "migrations": []}
