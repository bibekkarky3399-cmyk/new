# Architecture

## Approved deployment shape

YouTube AI Studio is a local-first Windows application. The browser dashboard talks to a loopback FastAPI service. FastAPI uses SQLAlchemy and SQLite; media and exports live under `storage/`. The architecture is modular and PostgreSQL migration is a future step, not a current capability.

```text
React + TypeScript + Vite (127.0.0.1:5173)
                 |
                 v
       FastAPI application (127.0.0.1:8000)
                 |
     +-----------+-------------+----------------+
     |           |             |                |
  Research   Production    Publishing       Analytics
     |           |             |                |
     +-----------+-------------+----------------+
                 |
        Orchestrator / Workflow
        - 20 persistent stages
        - sequential transitions
        - approval and audit events
        - 12 agent role contracts
        - persistent owner memory
                 |
       SQLAlchemy / SQLite database
                 |
        Local media / renders / logs
```

## Backend modules

- `app/api`: health, project and readiness endpoints.
- `app/intelligence`: niche, source retrieval, research reports, trend observations, competitor records and idea scoring.
- `app/production`: media library, rights records, timeline validation, TTS integration, FFmpeg rendering and FFprobe validation.
- `app/publishing`: OAuth, encrypted credentials, YouTube Data API operations, approval, monetization and business tracking.
- `app/analytics`: YouTube Analytics sync, historical import, comparison, strategy memory and reports.
- `app/orchestrator`: workflow state machine, approval gates, agent registry/task contracts and persistent memory.
- `app/models`: SQLAlchemy persistence models.

## Workflow and agent harness

The orchestrator persists the 20 ordered workflow stages. A stage cannot be started/completed while a preceding stage is incomplete. Rights clearance, QC and workflow release use exact approval phrases and actor/timestamp audit events. Rights, QC and release stages cannot be skipped. QC and release require an FFprobe-validated render record. Publishing and rendering stages require linked completed records. Reopening/blocking a stage invalidates downstream completion claims.

Twelve specialized role contracts map to the approved core responsibilities: Audience, Trends, Research, Ideas, Scripts, Fact-check, Footage, Rights, Production, Analytics, Learning and Strategy. The central orchestrator coordinates stage progression. Each role declares input/output contracts, tools and memory namespaces. Current dispatch stores a task packet with status `prepared`; it does not run an LLM autonomously.

## Persistence

SQLite is initialized using SQLAlchemy `create_all` at startup. There are no Alembic migrations yet. Back up before updating the application. For a clean new install the schema is created automatically; existing schema changes require an explicit migration or a backed-up database rebuild.

## Media and security boundaries

- Media path validation resolves paths and confines production and publishing assets to the configured storage directory.
- Rights basis and attribution are retained in the media records and render sidecars.
- OAuth token JSON is encrypted using Fernet before database persistence.
- Public upload requires exact phrase, file hash match and a 10-minute approval window.
- Upload result ambiguity is persisted as `unknown` and blocks automatic retry.
- Default services bind to loopback only. No authentication middleware exists; never expose the app to a network.

## External integrations

- FFmpeg / FFprobe are local command-line dependencies.
- Edge TTS is optional and requires separate review of provider terms.
- Brave Search and YouTube Data API keys are optional.
- YouTube OAuth, Data API and Analytics API require owner-created Google Cloud credentials and consent.

## Background work

Video rendering uses FastAPI `BackgroundTasks`. This is acceptable for a single-user local prototype but is not a durable queue: process termination can interrupt work. A database-backed worker/queue is required before production-scale autonomous operation.
