# Test report, version 2.1

Run on 28 December 2026.

| Check | Where | Result |
|---|---|---|
| Uploaded V2.0 RC, before changes | Linux | 0 tests could be collected |
| Backend tests | Linux, Python 3.13 | 94 passed |
| Backend tests | Windows Server (GitHub), Python 3.12 | 94 passed |
| `install.ps1`, including the dashboard build | Windows Server (GitHub) | Passed |
| Start, health check, backup, stop, restore, start again | Windows Server (GitHub) | Passed |
| Dashboard type check and build | Linux and Windows | Passed |
| Whole app in a real browser | Linux, Chromium | Passed |
| Live AI, Google, archive and voice services | | **Not run** |
| Windows 11 with an RTX 3070 | | **Not run** |

## What the backend tests cover

- **Agents and AI:** the three provider formats, schema checks, repair, cache, limits, cost, tool permissions
- **Workflow:** all 20 stages to completion, stops for rights and unsupported claims, retry, resume, restart, pause, cancel, redo
- **Jobs:** retry, checkpoint, cancel, recovery, and an interrupted upload that is never sent twice
- **Security:** sign-in, host and origin checks, private addresses, file paths, hidden keys
- **Data:** upgrade from the original database, backup and restore, damaged backups
- **Media:** real FFmpeg renders in both shapes, thumbnails, final checks
- **Publishing:** approvals, file hash, unknown outcome, failed sign-in

## What the browser check covered

It opened every page empty and with data, on desktop and at phone width. It added and tested a provider, saved settings, and ran a workflow through every approval to 20 of 20 stages. It also restored a backup, rendered the sample project, imported analytics and signed in with an owner key. There were no page errors and no sideways scrolling. This check was a one-time script and is not part of the repository.

## What was replaced by stand-ins

The model, web search and pages, archives, voices and YouTube. The database, worker, FFmpeg, file handling and HTTP were real. **These tests do not prove that the live services work.**

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
cd backend
..\.venv\Scripts\python.exe -m pytest -q -n 4
```

GitHub runs the same checks on Windows after every push (`.github/workflows/ci.yml`).
