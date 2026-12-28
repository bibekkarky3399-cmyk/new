# YouTube AI Studio — Version 1.0

Local-first YouTube research and documentary production workspace for Windows. Initial niche: evidence-led U.S. military history and operations.

**Release classification: integrated prototype / release candidate, not fully accepted production v1.0.** Backend tests and synthetic sample renders pass in the build environment. Windows Python 3.12 acceptance, frontend build, real Google OAuth and live-channel operations remain unverified. Autonomous LLM agents and several editorial workspaces are not complete. See `PROJECT_STATUS.md`, `TEST_REPORT.md` and `KNOWN_LIMITATIONS.md`.

## Included modules

- FastAPI + SQLAlchemy + SQLite backend; React + TypeScript + Vite dashboard.
- Niche profile, official-source directory, research reports, source register, trend observations, competitor hooks and 100-idea scoring batches.
- Local media library, rights/attribution records, scene timelines, optional Edge TTS, subtitles, FFmpeg rendering, FFprobe validation and rights sidecars.
- Official Google OAuth / YouTube Data API integration, encrypted token persistence, approval-gated resumable uploads, playlists and monetization/business records.
- YouTube Analytics sync, historical imports, video comparisons, persistent findings and weekly/next-batch reports.
- Persistent 20-stage workflow, sequential gates, approval audit events, 12 specialized agent contracts and owner-entered studio memory.
- Windows startup, stop, health-check and backup scripts.

## Quick start

Follow `INSTALLATION.md`. In PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
cd frontend
npm install
cd ..
Copy-Item .env.example .env
```

Install FFmpeg and FFprobe and add them to PATH. Review `.env`, then run:

```powershell
.\scripts\start.ps1
```

Dashboard: `http://127.0.0.1:5173`  
API docs: `http://127.0.0.1:8000/docs`  
Readiness: `http://127.0.0.1:8000/api/system/readiness`

## Core safety controls

- Public YouTube uploads require explicit human approval, a matching SHA-256 and recent approval. Unknown outcomes block automatic retries.
- Rendering and upload media paths are confined to the configured storage directory.
- OAuth token JSON is encrypted at rest using a user-generated Fernet key.
- Rights and attribution are recorded per media asset and carried into render sidecars. Rights must be reviewed by the owner.
- Analytics findings are descriptive; small samples do not authorize strategy changes.
- The services bind to loopback. There is no general authentication layer; do not expose this application to a network.

## Workflow and agent harness

The Workflow workspace records 20 ordered stages from channel setup through learning. It enforces sequential progression, records stage events and requires explicit approval for rights clearance, QC and final release. Rendering and publishing completion must reference successful local records.

The Agents workspace exposes 12 specialized contracts: Audience, Trends, Research, Ideas, Scripts, Fact-check, Footage, Rights, Production, Analytics, Learning and Strategy. Each declares input/output contracts, permitted tools and memory namespaces. Dispatch prepares an auditable task packet; autonomous LLM execution is not enabled in this release. The central orchestrator coordinates stage progression.

## Tests

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend\app backend\tests
$env:PYTHONPATH = "backend"
python -m pytest backend\tests -q
cd frontend
npm run build
```

The current build-container test results are in `TEST_REPORT.md`. Backend tests ran under Python 3.13.5, not the target Windows Python 3.12 installation.

## Documentation

- `INSTALLATION.md` — Windows setup and integrations.
- `USER_GUIDE.md` — workflow instructions.
- `ARCHITECTURE.md` — module and data flow.
- `API_DOCUMENTATION.md` — endpoint index.
- `TEST_REPORT.md` — test evidence and unverified items.
- `PROJECT_STATUS.md` — implementation/operational/verified status.
- `KNOWN_LIMITATIONS.md` — outstanding limitations.
- `VERSION_1_0_COMPLETION_REPORT.md` — executive completion assessment and Version 2.0 roadmap.

## Backup

Run the backup script from the project root:

```powershell
.\scripts\backup.ps1
```

Backups may contain `.env`, OAuth encryption keys and private media. Store them securely.

## Version 2.0 roadmap

Provider-backed LLM agents, durable worker/queue, complete script and fact-check workspaces, automated thumbnail generation, SEO workspace, scheduled analytics/reporting, Alembic migrations, stronger authentication/CSRF, richer editing controls, PostgreSQL and optional cloud deployment. Preserve the approved local-first architecture and human release approvals.
