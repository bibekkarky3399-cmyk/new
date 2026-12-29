# Test report, version 3.0

Run on 29 December 2026.

| Check | Where | Result |
|---|---|---|
| Uploaded V2.0 RC, before changes | Linux | 0 tests could be collected |
| Backend tests | Linux, Python 3.13 | 165 passed |
| Backend tests | Windows Server (GitHub), Python 3.12 | Run on every push. See the Actions tab for the result of a commit |
| `install.ps1`, including the dashboard build | Windows Server (GitHub) | Run on every push, with the same place for results |
| Start, health check, backup, stop, restore, start again | Windows Server (GitHub) | Run on every push, with the same place for results |
| Dashboard type check and build | Linux and Windows | Passed |
| Whole app in a real browser | Linux, Chromium | Passed |
| Live AI, Google, archive and voice services | | **Not run** |
| Windows 11 with an RTX 3070 | | **Not run** |

## What the backend tests cover

- **Agents and AI:** the three provider formats, schema checks, repair, cache, limits, cost, tool permissions
- **Workflow:** all 20 stages to completion, stops for rights and unsupported claims, retry, resume, restart, pause, cancel, redo
- **Jobs:** retry, checkpoint, cancel, recovery, and an interrupted upload that is never sent twice
- **Security:** sign-in, host and origin checks, private addresses, file paths, hidden keys
- **Data:** upgrade from the real V2.0 schema, full backup with moved folders, a restore that fails half-way, backup and restore, damaged backups
- **Media:** real FFmpeg renders in both shapes, thumbnails, final checks
- **Platforms:** scene cuts with matching narration, approval withdrawn after changes, limits, posting kit, rights withdrawn later, results
- **Content plan:** repeated topics, start limits, automatic start
- **Compliance:** all checks, thresholds before and after 1 February 2027, changed policy pages, blocked uploads
- **Studios:** voice tracks, picture edits, thumbnails, real 2D renders, SEO report, opportunities
- **Control:** search, notifications, trash, settings transfer without keys, costs, readiness, self-test
- **Workflow builder:** own steps, conditions, retries, approvals that cannot be removed, schedules
- **Publishing:** approvals, file hash, unknown outcome, failed sign-in

## What the browser check covered

All 28 pages were opened with data on desktop and at phone width. There were no page errors, failed requests or sideways scrolling. The new pages were used for real: recording and changing narration, drawing and rendering an animation, making and measuring a thumbnail, editing a picture, splitting a scene, a draft render, the SEO report, the strategy, a rights record, own workflows, trash, settings transfer, the self-test, search and notifications.

A workflow made in the builder ran from a topic to 22 of 22 steps. The upload could not be approved until the disclosure question was answered and each warning was ticked.

These browser scripts were one-time checks and are not part of the repository.

## 3D animation

The two 3D templates were rendered with real Blender 5.3 on a processor. This was a separate check, because the automatic tests do not install Blender.

## A fault that only Windows showed

FFmpeg 8 removed an option that joined narration. The Windows run found it. The app now chooses the right option for FFmpeg 6, 7 and 8, with a test.

## What was replaced by stand-ins

The model, web search and pages, archives, voices, picture services and YouTube. The database, worker, FFmpeg, file handling and HTTP were real. **These tests do not prove that the live services work.**

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
cd backend
..\.venv\Scripts\python.exe -m pytest -q -n 4
```

GitHub runs the same checks on Windows after every push (`.github/workflows/ci.yml`).
