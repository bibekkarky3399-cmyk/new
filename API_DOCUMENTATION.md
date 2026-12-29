# API

The dashboard uses this API. With the app running, http://127.0.0.1:8000/docs shows every field and lets you try calls.

- Errors have the form `{"detail": "..."}`, and every response carries `X-Request-ID`, which also appears in the log.
- If `YTAI_OWNER_API_KEY` is set, send `Authorization: Bearer <key>` or sign in at `/api/auth/login`.
- Slow work returns a job or run ID at once. Read its state from `/api/system/jobs/{id}` or `/api/orchestrator/agents/runs/{id}`.
- `agents/{id}/dispatch` only prepares a task packet. `agents/{id}/run` does the work.


## general

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health |
| GET | `/api/system/readiness` | System Readiness |
| GET | `/api/system/jobs` | List System Jobs |
| POST | `/api/system/jobs/{job_id}/retry` | Retry System Job |
| POST | `/api/system/jobs/{job_id}/cancel` | Cancel System Job |
| GET | `/api/dashboard/summary` | Dashboard Summary |
| GET | `/api/projects` | List Projects |
| POST | `/api/projects` | Create Project |
| DELETE | `/api/projects/{project_id}` | Delete Project |
| GET | `/api/tasks` | List Tasks |

## Audience & Research Intelligence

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
| PATCH | `/api/production/projects/{project_id}` | Edit Project |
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
| PATCH | `/api/production/assets/{asset_id}` | Complete the rights record of a file. A change that makes it unusable withdraws nothing silently: the reason is shown. |
| DELETE | `/api/production/assets/{asset_id}` | Delete Asset |
| POST | `/api/production/projects/{project_id}/duplicate` | Duplicate Project |
| POST | `/api/production/assets/{asset_id}/revoke` | Revoke Asset |
| GET | `/api/production/assets/{asset_id}/file` | Asset File |
| POST | `/api/production/tts/synthesize` | Synthesize |
| POST | `/api/production/thumbnails` | Create Thumbnail |

## publishing

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/publishing/status` | Publishing Status |
| GET | `/api/publishing/oauth/start` | Oauth Start |
| GET | `/api/publishing/oauth/callback` | Oauth Callback |
| POST | `/api/publishing/oauth/disconnect` | Sign out of the channel in use. Other saved channels keep their sign-in. |
| GET | `/api/publishing/channels` | Channels |
| GET | `/api/publishing/uploads` | List Uploads |
| POST | `/api/publishing/uploads` | Create Upload |
| PATCH | `/api/publishing/uploads/{upload_id}` | Edit Upload |
| DELETE | `/api/publishing/uploads/{upload_id}` | Delete Upload |
| POST | `/api/publishing/uploads/{upload_id}/approve` | Approve Upload |
| POST | `/api/publishing/uploads/{upload_id}/upload` | Upload Video |
| POST | `/api/publishing/uploads/{upload_id}/resume` | Continue the same YouTube upload session after an interruption. Nothing is sent twice. |
| GET | `/api/publishing/videos/{video_id}` | The current title, text and visibility of a video on the connected channel. |
| PUT | `/api/publishing/videos/{video_id}` | Edit Video |
| POST | `/api/publishing/channels/{channel_id}/select` | Select Channel |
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

## analytics-learning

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

## system

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/auth/status` | Auth Status |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |
| GET | `/api/settings/{name}` | Read Settings |
| PUT | `/api/settings/{name}` | Write Settings |
| GET | `/api/system/resources` | Resources |
| GET | `/api/system/jobs/{job_id}` | Job Detail |
| GET | `/api/system/audit` | Audit Log |
| GET | `/api/system/backups` | List Backups |
| POST | `/api/system/backups` | Create Backup |
| GET | `/api/system/backups/{name}/verify` | Verify Backup |
| GET | `/api/system/backups/{name}/download` | Download Backup |
| DELETE | `/api/system/backups/{name}` | Delete Backup |
| POST | `/api/system/backups/{name}/restore` | Restore Backup |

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

## compliance

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/compliance/ypp` | Ypp Tracker |
| POST | `/api/compliance/ypp/fetch` | Ypp Fetch |
| GET | `/api/compliance/policies` | List Policies |
| POST | `/api/compliance/policies/check` | Check Policies |
| POST | `/api/compliance/policies/{key}/confirm` | Confirm Policy |
| POST | `/api/compliance/preview` | Check a project before anything is rendered or queued. Nothing is stored. |
| GET | `/api/compliance/uploads/{upload_id}` | Upload Report |
| GET | `/api/compliance/reports` | Reports |

## growth

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/growth/opportunities` | List Opportunities |
| POST | `/api/growth/opportunities` | The owner's own idea. It has no evidence, and says so. |
| PATCH | `/api/growth/opportunities/{oid}` | Edit Opportunity |
| DELETE | `/api/growth/opportunities/{oid}` | Delete Opportunity |
| POST | `/api/growth/opportunities/{oid}/plan` | Plan Opportunity |
| GET | `/api/growth/opportunities/export` | Export Opportunities |
| POST | `/api/growth/seo/report` | Checks that can be measured from the text. This is not a ranking score; YouTube publishes none. |
| GET | `/api/growth/insights` | What the stored numbers show. Each statement carries its sample size; small samples are called small. |
| GET | `/api/growth/seo/{project_id}/latest` | Latest Seo |

## automation

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/automation/options` | Options |
| GET | `/api/automation/templates` | List Templates |
| POST | `/api/automation/templates` | Create Template |
| PUT | `/api/automation/templates/{template_id}` | Running workflows keep the steps they started with. |
| DELETE | `/api/automation/templates/{template_id}` | Delete Template |
| POST | `/api/automation/templates/{template_id}/duplicate` | Duplicate Template |
| POST | `/api/automation/templates/{template_id}/start` | Start Template |

## creative studios

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/create/services` | List Services |
| POST | `/api/create/services` | Add Service |
| PUT | `/api/create/services/{service_id}` | Edit Service |
| DELETE | `/api/create/services/{service_id}` | Delete Service |
| POST | `/api/create/services/{service_id}/test` | Test Service |
| GET | `/api/create/voice/voices` | List Voices |
| POST | `/api/create/voice/preview` | Preview Voice |
| GET | `/api/create/voice/tracks` | List Tracks |
| POST | `/api/create/voice/tracks` | Create Track |
| GET | `/api/create/voice/tracks/{track_id}` | Get Track |
| PATCH | `/api/create/voice/tracks/{track_id}` | Edit Track |
| DELETE | `/api/create/voice/tracks/{track_id}` | Delete Track |
| PUT | `/api/create/voice/tracks/{track_id}/lines` | The complete list in its new order. Recordings of unchanged lines are kept. |
| POST | `/api/create/voice/tracks/{track_id}/record` | Record Track |
| GET | `/api/create/voice/tracks/{track_id}/lines/{line_id}/audio` | Line Audio |
| POST | `/api/create/voice/tracks/{track_id}/apply` | Apply Track |
| POST | `/api/create/voice/tracks/{track_id}/duplicate` | Duplicate Track |
| GET | `/api/create/audio/{asset_id}/inspect` | Inspect Audio |
| POST | `/api/create/audio/{asset_id}/clean` | Clean Audio |
| GET | `/api/create/images/options` | Image Options |
| POST | `/api/create/images/generate` | Generate Images |
| POST | `/api/create/images/{asset_id}/edit` | Edit Image |
| GET | `/api/create/images/{asset_id}/history` | The versions this file came from and those made from it. |
| POST | `/api/create/thumbnails/starter` | Starter |
| POST | `/api/create/thumbnails/preview` | Preview Design |
| POST | `/api/create/thumbnails/analyse` | Analyse Design |
| GET | `/api/create/thumbnails` | List Designs |
| POST | `/api/create/thumbnails` | Create Design |
| PUT | `/api/create/thumbnails/{design_id}` | Update Design |
| DELETE | `/api/create/thumbnails/{design_id}` | Delete Design |
| POST | `/api/create/thumbnails/{design_id}/duplicate` | Duplicate Design |
| POST | `/api/create/thumbnails/{design_id}/render` | Render Design |
| GET | `/api/create/animations/options` | Animation Options |
| GET | `/api/create/animations` | List Animations |
| POST | `/api/create/animations` | Create Animation |
| PUT | `/api/create/animations/{animation_id}` | Update Animation |
| DELETE | `/api/create/animations/{animation_id}` | Delete Animation |
| POST | `/api/create/animations/preview` | Preview Animation |
| POST | `/api/create/animations/{animation_id}/render` | Render Animation |
| POST | `/api/create/animations/{animation_id}/cancel` | Cancel Animation |
| POST | `/api/create/animations/{animation_id}/duplicate` | Duplicate Animation |

## control centre

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/control/search` | Search |
| GET | `/api/control/notifications` | Notifications |
| DELETE | `/api/control/notifications` | Clear Notifications |
| POST | `/api/control/notifications/read` | Read Notifications |
| GET | `/api/control/trash` | List Trash |
| POST | `/api/control/trash/{item_id}/restore` | Restore Trash |
| DELETE | `/api/control/trash/{item_id}` | Erase Trash |
| GET | `/api/control/config` | Every setting in one file. API keys and sign-ins are never included. |
| POST | `/api/control/config` | Check a file and list what would change. With `apply`, change it after a database backup. |
| POST | `/api/control/settings/{name}/reset` | Put one group of settings back to its defaults. The old values are kept in the audit log. |
| GET | `/api/control/costs` | Costs |
| GET | `/api/control/costs/estimate` | What similar work used before. Nothing is guessed when there is no history. |
| GET | `/api/control/storage` | Storage View |
| POST | `/api/control/storage/clean` | Clean Storage |
| GET | `/api/control/readiness` | Readiness |
| POST | `/api/control/self-test` | Start Self Test |
