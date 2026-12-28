# API Documentation

Base URL: `http://127.0.0.1:8000`. Interactive OpenAPI documentation is at `/docs` when the backend is running. JSON request bodies are used unless noted. Database sessions are managed per request.

## System

- `GET /` — application name/version and docs URL.
- `GET /api/health` — backend health.
- `GET /api/system/readiness` — capabilities and explicitly unverified integrations.
- `GET /api/dashboard/summary` — basic project/task counts.
- `GET|POST /api/projects` — base project records.
- `GET /api/tasks` — base task list.

## Audience and research

- `GET|PUT /api/intelligence/niche` — niche profile.
- `GET /api/intelligence/sources/starter` — official-source starter directory.
- `GET /api/intelligence/search?query=...` — optional provider web search.
- `POST /api/intelligence/research` — research report, source retrieval and source register.
- `GET /api/intelligence/research/reports` and `GET /api/intelligence/research/reports/{id}` — saved reports.
- `POST /api/intelligence/ideas/generate` — ranked idea batch; accepts niche, topic seed, count and optional report ID.
- `GET /api/intelligence/ideas/batches[/{id}]` — saved idea batches.
- `GET /api/intelligence/trends/discover?query=...` — competing content and dated observations.
- `POST|GET /api/intelligence/trends/observations` — manual trend observations.
- `GET /api/intelligence/competitors/search` and `POST|GET /api/intelligence/competitors` — competitor research/import.

## Production

- `GET /api/production/capabilities` — FFmpeg, FFprobe and export profiles.
- `GET|POST /api/production/projects` and `GET /api/production/projects/{id}` — production projects.
- `PUT /api/production/projects/{id}/timeline` — persist scene timeline and approval flags.
- `GET|POST /api/production/assets` — local media library and rights metadata.
- `POST /api/production/assets/{id}/approve` — owner records a rights basis.
- `POST /api/production/tts/synthesize` — optional Edge TTS synthesis.
- `POST /api/production/projects/{id}/render` — queue local render after approval checks.
- `GET /api/production/renders/{id}` — progress and validation.
- `GET /api/production/renders/{id}/download` — completed MP4.
- `POST /api/production/samples/install` — install synthetic demo media/projects.

## Publishing and monetization

- `GET /api/publishing/status`, `GET /channels` — connection status and channel records.
- `GET /api/publishing/oauth/start`, `GET /oauth/callback`, `POST /oauth/disconnect` — Google OAuth.
- `POST|GET /api/publishing/uploads` — create/list upload requests.
- `POST /api/publishing/uploads/{id}/approve` — record explicit owner approval.
- `POST /api/publishing/uploads/{id}/upload` — upload the approved video.
- `POST /api/publishing/uploads/{id}/reconcile` — manually resolve unknown outcome after checking YouTube Studio.
- `GET /api/publishing/quota` — quota guidance; actual quota is in Google Cloud Console.
- `GET|POST /api/publishing/playlists` — list/create playlists.
- `POST /api/publishing/monetization/snapshot`, `GET /monetization/status` — owner-entered eligibility snapshot and verified-status distinction.
- `POST|GET /api/publishing/opportunities`, `/revenue`, `/costs` — business records.
- `GET /api/publishing/business-summary` — currency-grouped totals.
- `GET /api/publishing/analytics/revenue?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` — authorized estimated-revenue report.

## Analytics and learning

- `GET /api/analytics/status` — connection/data status.
- `POST /api/analytics/sync` — official Analytics API sync for supported video-level metrics.
- `POST /api/analytics/import` — manually import a video-period record.
- `GET /api/analytics/videos`, `GET /overview` — stored metrics and totals.
- `POST /api/analytics/strategy/analyze`, `GET /strategy/memory` — descriptive analysis and findings.
- `POST /api/analytics/reports/weekly`, `POST /reports/next-batch`, `GET /reports` — saved reports.
- `POST /api/analytics/traffic-sources/sync` — traffic source report.
- `POST /api/analytics/retention/sync` — retention curve for a video where available.

## Orchestrator, agents and memory

- `GET /api/orchestrator/agents` — role registry and execution status.
- `POST /api/orchestrator/workflows`, `GET /api/orchestrator/workflows`, `GET /workflows/{id}` — create/list/read workflow.
- `PATCH /api/orchestrator/workflows/{id}/stages/{stage_id}` — stage transition; approval fields required at gates.
- `GET /api/orchestrator/workflows/{id}/events` — audit events.
- `POST /api/orchestrator/agents/{agent_id}/dispatch` — prepare an auditable task packet (not LLM execution).
- `GET /api/orchestrator/agents/runs` — prepared task packet history.
- `POST|GET /api/orchestrator/memory` — persistent studio memory.

## Approval phrases

- Rights gate: `APPROVE RIGHTS CLEARANCE`.
- Quality gate: `APPROVE QUALITY CONTROL`.
- Workflow release gate: `APPROVE WORKFLOW RELEASE`.
- YouTube upload request: `APPROVE PUBLIC UPLOAD` for public, otherwise `APPROVE VIDEO UPLOAD`.

The upload API also checks the SHA-256 of the file against the approved request and requires public approval to be recent. Keep the service loopback-only; this release has no general user authentication layer.
