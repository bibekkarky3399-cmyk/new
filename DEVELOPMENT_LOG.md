# Development Log

## 2026-12-25 — Phase 2 foundation generated
- Generated FastAPI backend, configuration, SQLAlchemy models and SQLite setup.
- Added health, dashboard summary, projects and tasks endpoints.
- Added React + TypeScript + Vite dashboard with all requested navigation sections.
- Added pytest API tests and Windows PowerShell helper scripts.
- Added README setup and verification instructions.
- Environment limitation: this generation environment cannot access the owner's Windows desktop, install into their local machine, or verify their browser.
- Windows acceptance results remain pending until the owner runs the documented commands.


### Audience & Research Intelligence
- Implemented initial US military history and operations niche profile and audience hypotheses.
- Added NARA, DVIDS, Army CMH, Naval History and Heritage Command, Air Force Historical Research Agency and Library of Congress starter source catalog.
- Added public HTTPS source retrieval, source provenance, candidate-claim extraction, report persistence and explicit human verification limitations.
- Added optional Brave web search and YouTube Data API competitor discovery; provider keys are optional and no metrics are fabricated when absent.
- Added persisted trend observations for dated external demand signals. Current and historical interest are explicitly unavailable until data is connected/imported.
- Added 100-idea generator with transparent 8-dimension weighted score, top-20 shortlist and top-five production candidates.
- Added Research and Ideas dashboard pages. Backend tests: 8 passed. Frontend build remains unverified because npm install timed out in the build environment.

## 2026-12-25 — FFmpeg production engine
- Added production project, media asset and render job models; production API and Pydantic schemas.
- Added FFmpeg/FFprobe render orchestration, scene normalization, aspect-ratio profiles, SRT subtitle muxing, narration/music mixing, fade-to-black, progress reporting, MP4 validation and rights manifests.
- Added optional Edge TTS provider; generated audio is registered as unverified until a human reviews applicable terms.
- Added Production dashboard for project creation, script approval, scene ordering/duration/replacement, asset rights registration, audio review, rendering and download.
- Added synthetic demo media and rendered 16:9 and vertical MP4 samples.
- Validation: backend compile passed; 12 pytest tests passed; both sample renders passed FFprobe validation. Frontend build and Windows verification remain pending.

## 2026-12-25 — YouTube Publishing & Monetization
- Added publishing data models and API routes for OAuth, encrypted channel tokens, uploads, human approval, upload reconciliation, playlists, quota guidance and YouTube Analytics revenue.
- Added monetization status snapshots, country-aware YPP tier checks, opportunity pipeline, revenue and cost ledgers, and business summary.
- Added Publishing dashboard with OAuth connection, upload approval queue, upload preparation, playlist controls, eligibility snapshots, revenue opportunities, revenue/cost records and Analytics query controls.
- Added safety rules: approval before all uploads; public approval expiry; file hash binding; idempotency key; no automatic retry after ambiguous upload outcome.
- Added tests for no assumed monetization, approval enforcement, duplicate request prevention, business tracking and Nepal expanded-tier exclusion.

### Analytics / Learning Engine

Added `/api/analytics` routes, `VideoPerformance`, `StrategyMemory` and `AnalyticsReport` persistence, dashboard Analytics workspace, manual import, official API sync, cross-video comparison, weekly report and next-batch recommendation report. Backend suite: 22 passed. Frontend build remains unverified because React and Lucide packages are not installed in the build container; install with `npm install` on Windows and rerun `npm run build`.

## 2026-12-25 — Version 1.0 integration audit

- Inspected the latest integrated repository archive and reran the backend suite.
- Added central workflow orchestrator with 20 persisted stages, sequential transition rules, audit events and non-skippable rights/render/QC/release/publish gates.
- Added 12 specialized agent contracts across Research, Content, Media and Business, including declared input/output contracts, tool allowlists and memory namespaces. Agent dispatch prepares a task packet only; no autonomous LLM runtime is claimed.
- Added persistent owner-entered studio memory and dashboard workspaces for Workflow, Agents and Memory.
- Hardened publishing file handling: media must remain under application storage and FFprobe must validate an MP4/MOV video stream before upload preparation. Bound OAuth callback flow to the persisted OAuth state.
- Added readiness endpoint, Windows startup checks, health check and SQLite online backup script.
- Added required release documentation: INSTALLATION, USER_GUIDE, ARCHITECTURE, API_DOCUMENTATION, TEST_REPORT, PROJECT_STATUS and KNOWN_LIMITATIONS.
- Final backend regression suite: 31 passed. Both synthetic landscape and vertical MP4 render tests passed and files decoded fully with FFmpeg.
- Frontend dependency installation timed out; Vite build remains unverified. Windows Python 3.12 and live Google integrations remain pending.

## 2026-12-28: Version 2.1

- Audited V2.0 RC (`AUDIT_REPORT.md`). Rebuilt the missing `backend/app/production` package from its callers and tests.
- Added the job worker, security middleware, encrypted keys, audit log, backups with restore, and automation.
- Added the AI gateway with three provider types, the 12 agents and the executable 20-stage workflow.
- Split the frontend into one file per page. Every page uses the backend's real state.
- The app now runs as one process on port 8000. Added `install.ps1` and live restore. CI installs and runs the app on Windows.
- A failed Google sign-in now returns to the app with a reason instead of a raw error page.

## 2026-12-28: Version 2.2

- A six-part council review of V2.1 confirmed 33 findings. All are fixed (`AUDIT_REPORT.md`, section 7), with regression tests in `test_safeguards.py`.
- Added platform versions, posting kits, results by platform and the content plan (`backend/app/studio`).
- Renders can fill a different shape with blurred edges or a crop, and use only some scenes with the matching narration.
- Full backup and restore moved from PowerShell into `app/system/full_backup.py`. The scripts call it.
- Added `START.bat`, `STOP.bat` and a package with the dashboard already built, made by `scripts/package.ps1`. CI unpacks and starts it on Windows.

## 2026-12-29: Version 3.0

- Added the compliance module: Partner Program progress with the thresholds from 1 February 2027, dated policies, and eight checks tied to the exact file.
- Added studios for voice, pictures, 2D and 3D animation and thumbnails, and a richer timeline with square video, overlays, sounds, colour and export settings.
- Added opportunities, strategy, SEO report, insights, ten agents and the workflow builder.
- Added search, notifications, trash, settings transfer, costs, storage and the readiness page.
- Uploads can be resumed, captions are uploaded, and published videos can be edited.
- Fixed joining narration with FFmpeg 8.
- Renamed `INSTALLATION.md` to `DEPLOYMENT_GUIDE.md` and `KNOWN_LIMITATIONS.md` to `KNOWN_ISSUES.md`. Service set-up moved to `API_INTEGRATIONS.md`.
