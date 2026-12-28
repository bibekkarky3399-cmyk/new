# Project status, version 2.2

## Meaning of the labels

- **VERIFIED WORKING:** run for real during development, and the result was checked. Nothing on the path was faked.
- **IMPLEMENTED BUT NOT LIVE-VERIFIED:** complete, and tested against a local stand-in. The real outside service was never contacted.
- **PARTIALLY IMPLEMENTED:** useful, but part of the request is missing.
- **NOT IMPLEMENTED:** does not exist, and the app does not pretend otherwise.

## Features

### Control and system

| Feature | Status |
|---|---|
| Dashboard with live state, costs and computer readings | VERIFIED WORKING |
| Job queue: retries, checkpoints, cancel, crash recovery | VERIFIED WORKING |
| Database migrations, including an upgrade from the real V2.0 schema | VERIFIED WORKING |
| Full backup and restore that follows moved folders and undoes a failed restore | VERIFIED WORKING |
| Backup, verify and restore in the app | VERIFIED WORKING |
| Automatic backups | VERIFIED WORKING |
| Owner sign-in, host and origin checks, rate limit, audit log | VERIFIED WORKING |
| Encrypted keys, and removal of keys from logs | VERIFIED WORKING |
| Install, start, stop, backup and restore scripts | VERIFIED WORKING on Windows Server (GitHub). Not yet run on your Windows 11 computer |
| Graphics card readings | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Content plan with many topics, dates and manual start | VERIFIED WORKING |
| Automatic start of planned videos, with limits | IMPLEMENTED BUT NOT LIVE-VERIFIED: tested with stand-in replies. Off until you turn it on |
| Managing several channels | PARTIALLY IMPLEMENTED: one connected channel and one profile at a time |

### AI

| Feature | Status |
|---|---|
| Ollama, OpenAI-compatible and Anthropic providers | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Spending and call limits, cache, retries, usage records | IMPLEMENTED BUT NOT LIVE-VERIFIED: tested with stand-in replies |
| Model choice by task difficulty and by agent | IMPLEMENTED BUT NOT LIVE-VERIFIED: tested with stand-in replies |
| All 12 agents | IMPLEMENTED BUT NOT LIVE-VERIFIED: every agent ran, but no real model has answered yet |
| 20-stage workflow | IMPLEMENTED BUT NOT LIVE-VERIFIED: all 20 stages completed with stand-ins for outside services |

### Creating

| Feature | Status |
|---|---|
| Source search and retrieval | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Quote checking, conflicts, research history | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Idea generation and ranking | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Audience demand and competition | PARTIALLY IMPLEMENTED: no search volume exists; competition needs a YouTube API key |
| Script editor, versions, restore | VERIFIED WORKING |
| Script drafting, scene rewriting, hook and retention review | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Fact-check with evidence and your decisions | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Footage search and download (4 archives) | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Media library, upload checks, rights records | VERIFIED WORKING |
| Timeline, landscape and vertical rendering, final checks | VERIFIED WORKING |
| NVIDIA encoding | IMPLEMENTED BUT NOT LIVE-VERIFIED: falls back to the processor |
| Voices: Edge, Piper, Windows | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Subtitles | PARTIALLY IMPLEMENTED: timing is estimated |
| Thumbnails from a frame or picture | VERIFIED WORKING |
| Multitrack editing, image generation, subtitle timing from audio | NOT IMPLEMENTED |

### Channel

| Feature | Status |
|---|---|
| Google sign-in, upload, thumbnail, playlists, scheduling | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Approval tied to the exact file, protection against double uploads | VERIFIED WORKING |
| Analytics sync, traffic sources, retention, revenue | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Platform versions: scenes, length, shape, subtitles, review and approval | VERIFIED WORKING |
| AI choice of scenes and text for a platform | IMPLEMENTED BUT NOT LIVE-VERIFIED |
| Posting kit for TikTok, Instagram, Facebook and X | VERIFIED WORKING: you post it by hand |
| Direct posting to TikTok, Instagram, Facebook and X | NOT IMPLEMENTED: each needs its own app review and your account |
| Views and earnings by platform | VERIFIED WORKING: you enter the figures |
| Platform limits | PARTIALLY IMPLEMENTED: only YouTube's come from official pages. You can correct all of them |
| Manual and CSV import, comparison, reports | VERIFIED WORKING |
| Business records and eligibility check | VERIFIED WORKING |
| Caption track upload, thumbnail A/B tests | NOT IMPLEMENTED |

## Production readiness

**Ready for one person to use locally, starting with private uploads. Not yet proven with live services.**

The parts that protect your data and channel are the best tested: approvals, upload safety, limits, backups and recovery. The open risk is outside the app, where real services can behave differently from the stand-ins.

Do these once before relying on it:

1. Install it and render the sample project.
2. Connect a model, then run one agent and read its result.
3. Run one workflow about a topic you know well. Check the facts yourself.
4. Connect YouTube and upload one short **private** video.
5. Fetch analytics, and compare the figures with YouTube Studio.
6. Make one TikTok or Shorts version, and watch it on a phone.
7. Restore a backup.

## Next steps

1. Fix what the live checks above reveal. Start with the impression metrics in `backend/app/analytics/routes.py`: the names are documented, but the combination with per-video results is untested.
2. Time subtitles from the narration audio.
3. Upload subtitles as a YouTube caption track.
4. Support several channel profiles.
5. Add direct posting for one more platform, after you have an approved developer app there. `backend/app/studio/versions.py` is the place: `to_youtube` shows the pattern.
