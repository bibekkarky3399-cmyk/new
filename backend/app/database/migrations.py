from __future__ import annotations
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from app.config import settings

logger = logging.getLogger(__name__)

# Ordered, idempotent schema migrations tracked in schema_migrations.
# A statement is SQL, or an ("add_column", table, column, ddl) tuple that is skipped when the
# column already exists (new databases get current columns from SQLAlchemy metadata).
# Never edit a released entry; append a new one.
MIGRATIONS: list[tuple[str, str, list]] = [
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
    (
        "0004_durable_worker",
        "Lanes, backoff, heartbeats, progress, checkpoints, idempotency and cancellation for jobs.",
        [
            ("add_column", "durable_jobs", "lane", "VARCHAR(20) NOT NULL DEFAULT 'general'"),
            ("add_column", "durable_jobs", "run_after", "DATETIME"),
            ("add_column", "durable_jobs", "heartbeat_at", "DATETIME"),
            ("add_column", "durable_jobs", "progress", "INTEGER"),
            ("add_column", "durable_jobs", "message", "TEXT NOT NULL DEFAULT ''"),
            ("add_column", "durable_jobs", "checkpoint_json", "JSON NOT NULL DEFAULT '{}'"),
            ("add_column", "durable_jobs", "idempotency_key", "VARCHAR(160)"),
            ("add_column", "durable_jobs", "cancel_requested", "BOOLEAN NOT NULL DEFAULT 0"),
            "UPDATE durable_jobs SET lane='media' WHERE job_type='production_render'",
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_durable_jobs_active_key ON durable_jobs (idempotency_key) "
            "WHERE idempotency_key IS NOT NULL AND status IN ('queued','running')",
        ],
    ),
    (
        "0005_agents_and_pipeline",
        "Executable workflow state, agent run accounting, full source text, research synthesis and OAuth PKCE.",
        [
            ("add_column", "workflow_projects", "config_json", "JSON NOT NULL DEFAULT '{}'"),
            ("add_column", "workflow_projects", "context_json", "JSON NOT NULL DEFAULT '{}'"),
            ("add_column", "workflow_projects", "run_state", "VARCHAR(20) NOT NULL DEFAULT 'idle'"),
            ("add_column", "agent_runs", "task", "VARCHAR(80) NOT NULL DEFAULT ''"),
            ("add_column", "agent_runs", "provider", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("add_column", "agent_runs", "model", "VARCHAR(160) NOT NULL DEFAULT ''"),
            ("add_column", "agent_runs", "input_tokens", "INTEGER NOT NULL DEFAULT 0"),
            ("add_column", "agent_runs", "output_tokens", "INTEGER NOT NULL DEFAULT 0"),
            ("add_column", "agent_runs", "cost_usd", "FLOAT"),
            ("add_column", "agent_runs", "tool_calls_json", "JSON NOT NULL DEFAULT '[]'"),
            ("add_column", "agent_runs", "started_at", "DATETIME"),
            ("add_column", "agent_runs", "completed_at", "DATETIME"),
            ("add_column", "research_sources", "content_text", "TEXT NOT NULL DEFAULT ''"),
            ("add_column", "research_reports", "synthesis_json", "JSON NOT NULL DEFAULT '{}'"),
            ("add_column", "video_performance", "measured_json", "TEXT NOT NULL DEFAULT ''"),
            ("add_column", "youtube_oauth_states", "code_verifier", "VARCHAR(160) NOT NULL DEFAULT ''"),
        ],
    ),
    (
        "0006_platforms_and_safeguards",
        "Duplicate-upload guard and per-platform video versions.",
        [
            ("add_column", "youtube_upload_requests", "allow_duplicate", "BOOLEAN NOT NULL DEFAULT 0"),
            ("add_column", "render_jobs", "version_id", "INTEGER"),
            ("add_column", "render_jobs", "options_json", "JSON NOT NULL DEFAULT '{}'"),
            ("add_column", "revenue_records", "platform", "VARCHAR(32) NOT NULL DEFAULT ''"),
        ],
    ),
    (
        "0007_full_studio",
        "Rights register fields, AI disclosure, resumable uploads, captions, monetization details and studio tables.",
        [
            ("add_column", "media_assets", "creator", "VARCHAR(300) NOT NULL DEFAULT ''"),
            ("add_column", "media_assets", "license", "VARCHAR(300) NOT NULL DEFAULT ''"),
            ("add_column", "media_assets", "license_expires", "DATE"),
            ("add_column", "media_assets", "commercial_use", "VARCHAR(10) NOT NULL DEFAULT 'unknown'"),
            ("add_column", "media_assets", "proof", "TEXT NOT NULL DEFAULT ''"),
            ("add_column", "media_assets", "ai_generated", "BOOLEAN NOT NULL DEFAULT 0"),
            ("add_column", "media_assets", "realistic", "BOOLEAN NOT NULL DEFAULT 0"),
            ("add_column", "media_assets", "parent_id", "INTEGER"),
            ("add_column", "media_assets", "meta_json", "JSON NOT NULL DEFAULT '{}'"),
            ("add_column", "youtube_upload_requests", "synthetic_media", "BOOLEAN"),
            ("add_column", "youtube_upload_requests", "made_for_kids", "BOOLEAN NOT NULL DEFAULT 0"),
            ("add_column", "youtube_upload_requests", "captions_path", "TEXT NOT NULL DEFAULT ''"),
            ("add_column", "youtube_upload_requests", "captions_language", "VARCHAR(12) NOT NULL DEFAULT 'en'"),
            ("add_column", "youtube_upload_requests", "resume_uri", "TEXT NOT NULL DEFAULT ''"),
            ("add_column", "monetization_snapshots", "details_json", "JSON NOT NULL DEFAULT '{}'"),
            # What the archives reported is copied into the register; the approvals themselves do not change.
            "UPDATE media_assets SET creator=(SELECT substr(creator,1,300) FROM footage_candidates f WHERE f.asset_id=media_assets.id), "
            "license=(SELECT license FROM footage_candidates f WHERE f.asset_id=media_assets.id) "
            "WHERE id IN (SELECT asset_id FROM footage_candidates WHERE asset_id IS NOT NULL)",
        ],
    ),
]


def _pending(engine: Engine) -> list[str]:
    tables = set(inspect(engine).get_table_names())
    if not tables:
        return []  # brand-new database, nothing to protect
    applied = set()
    if "schema_migrations" in tables:
        with engine.connect() as conn:
            applied = {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))}
    return [m[0] for m in MIGRATIONS if m[0] not in applied]


def backup_before_upgrade(engine: Engine) -> Path | None:
    """Snapshot an existing database before changing its schema."""
    if not _pending(engine) or "projects" not in inspect(engine).get_table_names():
        return None
    settings.backup_path.mkdir(parents=True, exist_ok=True)
    target = settings.backup_path / f"pre-migration-{datetime.now():%Y%m%d-%H%M%S}.db"
    with closing(sqlite3.connect(engine.url.database)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    logger.info("Saved pre-migration database snapshot to %s", target)
    return target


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
                if isinstance(stmt, tuple):
                    _, table, column, ddl = stmt
                    if column in {c["name"] for c in inspect(conn).get_columns(table)}:
                        continue
                    stmt = f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"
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
        logger.exception("Could not read schema version")
        return {"current_version": "unversioned", "applied_count": 0, "migrations": []}
