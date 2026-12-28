# API

The dashboard uses this API. With the app running, http://127.0.0.1:8000/docs shows every field and lets you try calls.

- Errors have the form `{"detail": "..."}`, and every response carries `X-Request-ID`, which also appears in the log.
- If `YTAI_OWNER_API_KEY` is set, send `Authorization: Bearer <key>` or sign in at `/api/auth/login`.
- Slow work returns a job or run ID at once. Read its state from `/api/system/jobs/{id}` or `/api/orchestrator/agents/runs/{id}`.
- `agents/{id}/dispatch` only prepares a task packet. `agents/{id}/run` does the work.

## health

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health |

## system

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/system/readiness` | System Readiness |
| GET | `/api/system/jobs` | List System Jobs |
| POST | `/api/system/jobs/{job_id}/retry` | Retry System Job |
| POST | `/api/system/jobs/{job_id}/cancel` | Cancel System Job |
| GET | `/api/system/resources` | Resources |
| GET | `/api/system/jobs/{job_id}` | Job Detail |
| GET | `/api/system/audit` | Audit Log |
| GET | `/api/system/backups` | List Backups |
| POST | `/api/system/backups` | Create Backup |
| GET | `/api/system/backups/{name}/verify` | Verify Backup |
| GET | `/api/system/backups/{name}/download` | Download Backup |
| DELETE | `/api/system/backups/{name}` | Delete Backup |
| POST | `/api/system/backups/{name}/restore` | Restore Backup |

## dashboard

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/dashboard/summary` | Dashboard Summary |

## projects

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/projects` | List Projects |
| POST | `/api/projects` | Create Project |
| DELETE | `/api/projects/{project_id}` | Delete Project |

## tasks

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/tasks` | List Tasks |

## intelligence

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/intelligence/niche` | Get Niche |
| PUT | `/api/intelligence/niche` | Update Niche |
| GET | `/api/intelligence/sources/starter` | Starter Sources |
| GET | `/api/intelligence/search` | Search Sources |
| POST | `/api/intelligence/research` | Research |
| GET | `/api/intelligence/research/reports` | List Reports |
| GET | `/api/intelligence/research/reports/{report_id}` | Report Detail |
| DELETE | `/api/intelligence/research/reports/{report_id}` | Delete Report |
| POST | `/api/intelligence/ideas/generate` | Generate Ideas |
| GET | `/api/intelligence/ideas/batches` | Idea Batches |
| GET | `/api/intelligence/ideas/batches/{batch_id}` | Idea Batch |
| DELETE | `/api/intelligence/ideas/batches/{batch_id}` | Delete Idea Batch |
| GET | `/api/intelligence/trends/discover` | Discover Trends |
| POST | `/api/intelligence/trends/observations` | Add Trend Observation |
| GET | `/api/intelligence/trends/observations` | List Trend Observations |
| GET | `/api/intelligence/competitors/search` | Competitor Search |
| POST | `/api/intelligence/competitors/import` | Import Competitor |
| GET | `/api/intelligence/competitors` | List Competitors |

## production

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/production/capabilities` | Capabilities |
| POST | `/api/production/samples/install` | Install Samples |
| GET | `/api/production/projects` | List Projects |
| POST | `/api/production/projects` | Create Project |
| GET | `/api/production/projects/{project_id}` | Get Project |
| DELETE | `/api/production/projects/{project_id}` | Delete Project |
| PUT | `/api/production/projects/{project_id}/timeline` | Save Timeline |
| POST | `/api/production/projects/{project_id}/render` | Start Render |
| POST | `/api/production/projects/{project_id}/subtitles/preview` | Preview Subtitles |
| GET | `/api/production/renders` | List Renders |
| GET | `/api/production/renders/{render_id}` | Get Render |
| POST | `/api/production/renders/{render_id}/retry` | Retry Render |
| POST | `/api/production/renders/{render_id}/cancel` | Cancel Render |
| GET | `/api/production/renders/{render_id}/download` | Download Render |
| GET | `/api/production/assets` | List Assets |
| POST | `/api/production/assets` | Create Asset |
| POST | `/api/production/assets/upload` | Upload Asset |
| POST | `/api/production/assets/{asset_id}/approve` | Approve Asset |
| POST | `/api/production/assets/{asset_id}/revoke` | Revoke Asset |
| DELETE | `/api/production/assets/{asset_id}` | Delete Asset |
| GET | `/api/production/assets/{asset_id}/file` | Asset File |
| POST | `/api/production/tts/synthesize` | Synthesize |
| POST | `/api/production/thumbnails` | Create Thumbnail |

## publishing

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/publishing/status` | Publishing Status |
| GET | `/api/publishing/oauth/start` | Oauth Start |
| GET | `/api/publishing/oauth/callback` | Oauth Callback |
| POST | `/api/publishing/oauth/disconnect` | Disconnect |
| GET | `/api/publishing/channels` | Channels |
| GET | `/api/publishing/uploads` | List Uploads |
| POST | `/api/publishing/uploads` | Create Upload |
| POST | `/api/publishing/uploads/{upload_id}/approve` | Approve Upload |
| POST | `/api/publishing/uploads/{upload_id}/upload` | Upload Video |
| DELETE | `/api/publishing/uploads/{upload_id}` | Delete Upload |
| POST | `/api/publishing/uploads/{upload_id}/reconcile` | Reconcile Upload |
| GET | `/api/publishing/quota` | Quota |
| GET | `/api/publishing/playlists` | Playlists |
| POST | `/api/publishing/playlists` | Create Playlist |
| POST | `/api/publishing/monetization/snapshot` | Save Snapshot |
| GET | `/api/publishing/monetization/status` | Monetization Status |
| GET | `/api/publishing/opportunities` | List Opportunities |
| POST | `/api/publishing/opportunities` | Add Opportunity |
| DELETE | `/api/publishing/opportunities/{opp_id}` | Delete Opportunity |
| GET | `/api/publishing/revenue` | List Revenue |
| POST | `/api/publishing/revenue` | Add Revenue |
| DELETE | `/api/publishing/revenue/{rev_id}` | Delete Revenue |
| GET | `/api/publishing/costs` | List Costs |
| POST | `/api/publishing/costs` | Add Cost |
| DELETE | `/api/publishing/costs/{cost_id}` | Delete Cost |
| GET | `/api/publishing/business-summary` | Business Summary |
| POST | `/api/publishing/preflight` | Preflight Check |
| GET | `/api/publishing/analytics/revenue` | Analytics Revenue |

## studio

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/studio/platforms` | Platforms |
| DELETE | `/api/studio/platforms/{platform}/limits` | Reset Limits |
| PUT | `/api/studio/platforms/{platform}/limits` | Set Limits |
| GET | `/api/studio/versions` | List Versions |
| POST | `/api/studio/versions` | Create Versions |
| PATCH | `/api/studio/versions/{version_id}` | Edit Version |
| DELETE | `/api/studio/versions/{version_id}` | Delete Version |
| POST | `/api/studio/versions/{version_id}/render` | Render Version |
| POST | `/api/studio/versions/{version_id}/approve` | Approve Version |
| GET | `/api/studio/versions/{version_id}/kit` | Download Kit |
| POST | `/api/studio/versions/{version_id}/youtube-upload` | Youtube Upload |
| POST | `/api/studio/versions/{version_id}/posted` | Posted |
| PUT | `/api/studio/versions/{version_id}/views` | Set Views |
| GET | `/api/studio/results` | Results |
| GET | `/api/studio/plan` | List Plan |
| POST | `/api/studio/plan` | Add To Plan |
| PATCH | `/api/studio/plan/{entry_id}` | Edit Plan |
| DELETE | `/api/studio/plan/{entry_id}` | Delete Plan |
| POST | `/api/studio/plan/{entry_id}/start` | Start Plan |

## analytics

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/analytics/status` | Status |
| POST | `/api/analytics/sync` | Sync |
| POST | `/api/analytics/import` | Import Performance |
| POST | `/api/analytics/import/csv` | Import Csv |
| GET | `/api/analytics/videos` | Videos |
| GET | `/api/analytics/overview` | Overview |
| POST | `/api/analytics/strategy/analyze` | Analyze Strategy |
| GET | `/api/analytics/strategy/memory` | Strategy Memory |
| POST | `/api/analytics/reports/weekly` | Weekly Report |
| POST | `/api/analytics/reports/next-batch` | Next Batch |
| GET | `/api/analytics/reports` | Reports |
| POST | `/api/analytics/traffic-sources/sync` | Sync Traffic Sources |
| POST | `/api/analytics/retention/sync` | Sync Video Retention |

## orchestrator

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/orchestrator/agents` | List Agents |
| PUT | `/api/orchestrator/agents/{agent_id}/config` | Configure Agent |
| GET | `/api/orchestrator/provider-status` | Get Provider Status |
| POST | `/api/orchestrator/agents/{agent_id}/run` | Queue a real run. Without a model provider the task is only recorded, and the reply says so. |
| GET | `/api/orchestrator/workflows` | List Workflows |
| POST | `/api/orchestrator/workflows` | Create Workflow |
| GET | `/api/orchestrator/workflows/{workflow_id}` | Get Workflow |
| DELETE | `/api/orchestrator/workflows/{workflow_id}` | Delete Workflow |
| PUT | `/api/orchestrator/workflows/{workflow_id}/config` | Update Workflow Config |
| POST | `/api/orchestrator/workflows/{workflow_id}/start` | Start, resume or retry: always continues from the first unfinished stage. |
| POST | `/api/orchestrator/workflows/{workflow_id}/pause` | Pause Workflow |
| POST | `/api/orchestrator/workflows/{workflow_id}/cancel` | Cancel Workflow |
| POST | `/api/orchestrator/workflows/{workflow_id}/decide` | Approve a reviewed stage and continue, or redo it. Phrase-protected gates are approved through the stage endpoint. |
| POST | `/api/orchestrator/workflows/{workflow_id}/thumbnail/{asset_id}` | Choose Thumbnail |
| PATCH | `/api/orchestrator/workflows/{workflow_id}/stages/{stage_id}` | Update Stage |
| GET | `/api/orchestrator/workflows/{workflow_id}/events` | Workflow Events |
| POST | `/api/orchestrator/agents/{agent_id}/dispatch` | Dispatch Agent |
| GET | `/api/orchestrator/agents/runs` | List Agent Runs |
| GET | `/api/orchestrator/agents/runs/{run_id}` | Get Agent Run |
| POST | `/api/orchestrator/memory` | Write Memory |
| GET | `/api/orchestrator/memory` | Read Memory |
| DELETE | `/api/orchestrator/memory/{entry_id}` | Delete Memory |

## ai

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/ai/status` | Ai Status |
| GET | `/api/ai/providers` | List Providers |
| POST | `/api/ai/providers` | Create Provider |
| PUT | `/api/ai/providers/{provider_id}` | Update Provider |
| DELETE | `/api/ai/providers/{provider_id}` | Delete Provider |
| POST | `/api/ai/providers/{provider_id}/test` | List the provider's models. Uses no tokens, and reports whether the chosen model exists. |
| POST | `/api/ai/providers/{provider_id}/unload` | Unload Model |
| GET | `/api/ai/usage` | Usage |
| DELETE | `/api/ai/cache` | Clear Cache |

## content

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/content/projects/{project_id}/scripts` | List Scripts |
| POST | `/api/content/projects/{project_id}/scripts` | Save Script |
| GET | `/api/content/scripts/{version_id}` | Get Script |
| POST | `/api/content/scripts/{version_id}/restore` | Restore Script |
| POST | `/api/content/scripts/{version_id}/timeline` | Build an editable timeline from a script. Scenes stay unapproved until the owner approves them. |
| GET | `/api/content/scripts/{version_id}/claims` | List Claims |
| PATCH | `/api/content/claims/{claim_id}` | Decide Claim |
| GET | `/api/content/footage/providers` | Footage Providers |
| POST | `/api/content/footage/search` | Search Footage |
| GET | `/api/content/footage` | List Footage |
| POST | `/api/content/footage/{candidate_id}/download` | Download Footage |
| POST | `/api/content/footage/{candidate_id}/clear` | Record the owner's own rights decision for an item the licence rules could not clear. |
| DELETE | `/api/content/footage/{candidate_id}` | Delete Footage |
| GET | `/api/content/projects/{project_id}/seo` | List Seo |
| POST | `/api/content/projects/{project_id}/seo` | Save Seo |

## auth

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/auth/status` | Auth Status |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |

## settings

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/settings/{name}` | Read Settings |
| PUT | `/api/settings/{name}` | Write Settings |
