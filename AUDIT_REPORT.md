# Audit of V2.0 RC

What the uploaded code did before any change, found by reading every file and running it. The right-hand column says what V2.1 does.

## Result in one paragraph

The uploaded application could not start. The folder `backend/app/production/` was missing from the zip, although `main.py`, the tests and other modules import it. Because of that, 0 tests could be collected. The rest was a well-guarded record keeper with no working AI: the agents and the 20-stage workflow only stored status.

> The production module in V2.1 was rebuilt from the code that calls it, from the tests and from the sample media. The owner confirmed on 28 December 2026 that the rebuilt module is the one to use.

## 1. Broken

| Finding | V2.1 |
|---|---|
| `backend/app/production/` missing, so the app and all tests failed at import | Rebuilt: assets, timeline, FFmpeg rendering, subtitles, voice, thumbnails, quality checks |
| Jobs found after a crash were marked "recovered" but nothing ran them | A worker with heartbeats, checkpoints, retries and backoff |
| Setting the owner key locked the dashboard out of its own API | Sign-in page with a secure cookie |
| Google sign-in lost the PKCE verifier between two requests | Stored with the one-time state |
| Playlist and thumbnail calls lacked the permission they need | Permission is requested; missing permission is reported |
| Analytics asked for impression metrics by names YouTube does not have | Uses the documented names |
| `start.ps1` ran the development server | One process serves the built app |

## 2. Simulated or hardcoded

| Finding | V2.1 |
|---|---|
| Readiness returned fixed "verified" values | Each value is checked when asked |
| Dashboard showed fixed "LIVE", "Operational" and "Ready to build" labels, a fake channel and a fake user | Removed. All values come from the backend |
| Search box and notification bell did nothing | Removed |
| "AI" ideas came from title templates with constant scores | Real idea agent. Templates remain, labelled as templates |
| Next-batch report gave the same advice whatever the data said | Built from stored results, or says there is too little data |
| Military history was built into generic logic | Uses your channel profile. A list of military archives remains as an optional starting point under Research |
| Missing analytics figures were stored as 0 | Stored as unknown and shown as "Not available" |

## 3. Placeholder only

- 12 agents: one shared prompt with unchecked text output
- 20-stage workflow: a list of status fields changed by hand
- Script editor, fact-checking, footage discovery, thumbnails and SEO: no function

All of these now work. `PROJECT_STATUS.md` lists each one with how it was verified.

## 4. Partly working

- Research: fetched pages, but kept only short text and no evidence links
- Publishing: safe design, but blocked by the sign-in faults above
- Analytics: sync worked only for some metrics
- Job queue: saved jobs without running them
- Security: origin checks existed, but no host check, rate limit, audit log or login
- Backups: scripts only, with no restore of live data

## 5. Worked and was kept

Data entry and storage, approval phrases, rights approval, upload file hashing, duplicate-upload protection, the "unknown upload outcome" process, analytics import, private-address blocking for web fetches, encrypted Google tokens, and the synthetic sample media.

## 6. Unnecessary complexity

- One 86 KB frontend file held nearly every page. It is now one file per page with shared parts.
- Ten documents gave three different version numbers and contradicted the code. They were rewritten for V2.1.

## 7. Council review of V2.1

Six reviewers with separate topics read V2.1 on 28 December 2026. Each finding was checked against the code, and 33 were confirmed. All are fixed in V2.2. The most important ones:

| Finding in V2.1 | V2.2 |
|---|---|
| The same file could be uploaded twice through two requests | Refused unless you allow a second copy |
| Rights withdrawn after a render did not stop the upload | Checked again at approval and at upload |
| "Redo" of an AI stage returned the cached answer | Redo asks the model again |
| Failed and cancelled model calls were not counted toward limits | Counted |
| Models with an unknown price avoided the dollar limit | Refused unless you allow them |
| The backup scripts ignored folders moved in `.env` | They use the app's own settings |
| Reloading a page could overwrite unsaved timeline or script edits | Unsaved edits are kept |
| A page stopped refreshing after the same error twice | It keeps trying |
| The upgrade test did not use the real old schema | It uses the schema of the original upload |

## Order of work, by effect

1. Make it start and be testable. 2. Durable jobs, security and backups. 3. AI engine and agents. 4. Executable workflow. 5. Dashboard on real data. 6. Windows scripts, CI and documentation.
