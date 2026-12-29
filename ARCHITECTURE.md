# Architecture

One Python process on `127.0.0.1:8000` serves the dashboard, the API and the background worker. Data is one SQLite file plus a storage folder. There is no other server to run.

```
Browser (React) -> FastAPI -> services -> SQLite
                       |
                       +-> job queue -> worker threads -> FFmpeg, AI providers, YouTube, archives
```

## Backend, `backend/app`

| Folder | Responsibility |
|---|---|
| `core` | Security middleware, encrypted secrets, safe web access, job queue, audit, logging, settings |
| `ai` | Providers (Ollama, OpenAI-compatible, Anthropic) and the gateway for limits, cache, retries, validation and cost |
| `orchestrator` | `registry` (contracts), `agents` and `specialists` (the 22 agents), `pipeline` (the 20 stages), `builder` (your own workflows) |
| `intelligence` | Channel profile, search, source retrieval, ideas, trends |
| `content` | Script versions, claims, footage candidates, metadata, and `growth` (opportunities, SEO report, insights) |
| `production` | Assets, timeline, rendering, subtitles, voice tracks, pictures, thumbnails, animation (Pillow for 2D, Blender for 3D), outside picture and voice services, quality checks |
| `compliance` | Policy library, Partner Program progress, the checks before an upload |
| `publishing` | Google sign-in, uploads, playlists, business records |
| `studio` | Platform rules, platform versions and export, content plan and its automatic start |
| `analytics` | Sync, import, comparisons, reports |
| `system` | Backups (database only, and `full_backup` for the scripts), resource readings, automation, and `control` (search, notifications, trash, settings transfer, costs, storage, readiness) |
| `database` | Session handling and migrations |

## Frontend, `frontend/src`

`api.ts` is the only place that calls the backend. `ui.tsx` holds shared parts. `pages/` has one file per workspace.

## Main decisions

**Jobs.** Work is saved in `durable_jobs` before it starts. Five lanes (general, media, ai, workflow, upload) each run one job at a time, so two renders or two model calls never compete for memory. A running job writes a heartbeat. After a crash it is queued again and continues from its checkpoint. Temporary errors retry with growing delays. **Uploads are never retried automatically**: an interrupted upload becomes "unknown" and waits for the owner.

**AI calls.** Every call goes through the gateway in this order: limits, cache, request, schema check, one repair attempt, usage record. Code then checks what a schema cannot, such as whether a quote exists in the source.

**Agents.** Each has an input schema, an output schema and a list of allowed tools. Using another tool raises an error. Agents never approve rights, releases or uploads.

**Workflow.** A stage finishes only when its artifact exists. A missing input gives "blocked" with a reason. Approvals need the exact phrase and a name, and the upload approval is tied to the file's hash.

**Compliance.** The report belongs to one file hash and one set of texts, so any change needs a new report. Blocked items stop the approval and the upload, and no setting overrides them.

**Your own workflows.** A template is a list of steps. Starting it copies the steps, so later edits do not change a running workflow. Built-in stages keep their required approvals.

**Outside picture and voice services.** They share the AI spending limits. A service is used only when you choose it.

**Trash.** Deleting marks an item or moves a file. Only an explicit, confirmed action erases it, unless you set a number of days.

**Platform versions.** A version stores choices, not a copy of the video. Rendering takes a snapshot of them, and the version's state is worked out from that render, the approval and the post. A changed choice therefore shows as "render again" and withdraws the approval. YouTube versions become normal upload requests with their own approval.

**Security.** Loopback only by default. Remote requests are refused until an owner key is set. The app checks the host name, the request's origin and the request rate, and writes an audit log. Keys are encrypted with a key file in `config/` and removed from logs. Web fetches cannot reach private addresses. File access stays inside the storage folder, and programs are started without a shell.

## Database migrations

Migrations run at startup from `backend/app/database/migrations.py`. An existing database is backed up first. Applied versions are kept in the `schema_migrations` table and shown under **Settings**.

To change the schema: update the model, then **append** an entry to the list. Never edit a released entry. To go back, restore the backup made before the upgrade and use the previous program version.

There is no separate migration command. Start the app once to upgrade a database.
