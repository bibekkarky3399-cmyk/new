# Feature inventory, version 3.0

"In V2.2" is the state found by the audit before this version. No dummy button or invented figure was found in V2.2; its gaps were missing or partial functions.

Labels for V3.0:

- **VERIFIED WORKING:** run for real, and the result was checked. Nothing on the path was faked.
- **IMPLEMENTED BUT NOT LIVE-VERIFIED:** complete and tested with a local stand-in. The real outside service was never contacted.
- **PARTIALLY IMPLEMENTED:** useful, but part of the request is missing.
- **NOT IMPLEMENTED:** does not exist, and the app does not pretend otherwise.

## Control center

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| Dashboard, jobs, logs, activity history | Fully operational | VERIFIED WORKING |  |
| Global search | Missing | VERIFIED WORKING |  |
| Notifications | Missing | VERIFIED WORKING | Inside the app only |
| Module settings with reset | Partial | VERIFIED WORKING | Voice, brand, strategy, storage, compliance and more |
| Settings export and import | Missing | VERIFIED WORKING | Never contains keys. The database is backed up first |
| Advanced mode | Missing | VERIFIED WORKING | Every setting as text, validated |
| Trash with restore | Missing | VERIFIED WORKING | For studio items. Permanent deletion needs a second confirmation |
| Storage report and cleaning | Missing | VERIFIED WORKING | Unused files go to the trash first |
| Costs by project, service and month | Partial | VERIFIED WORKING | Uses the prices you enter |
| Cost estimate before a run | Missing | VERIFIED WORKING | From past use. Says so when there is none |
| Spending limits | Fully operational | VERIFIED WORKING | Now also for pictures and voices |
| Readiness page and self-test | Missing | VERIFIED WORKING |  |
| Backup and restore | Fully operational | VERIFIED WORKING |  |
| Windows install, start, stop, backup, restore | Fully operational | VERIFIED WORKING | On a Windows server. Not yet on your computer |
| Graphics card readings | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| User accounts and roles | Missing | NOT IMPLEMENTED | One owner. Sign-in key for remote access |
| Demo mode with invented data | Missing | NOT IMPLEMENTED | Two labelled sample projects instead |

## Research and strategy

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| Source search, quotes and conflicts | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Opportunities with evidence, dates, confidence and next action | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED | Sources and AI estimates are shown apart |
| Filters, comparison, notes and export | Missing | VERIFIED WORKING |  |
| Search volume | Missing | NOT IMPLEMENTED | No official source exists. The app says so |
| Community research | Missing | PARTIALLY IMPLEMENTED | Only through web search results |
| Content pillars, formats, series and frequency | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED | You can also write them yourself, which is verified |
| Content plan with dates and weekly limits | Fully operational | VERIFIED WORKING |  |

## Scripts and voice

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| Script editor, versions, restore | Fully operational | VERIFIED WORKING |  |
| Script writing, tone, language, scene rewriting | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Fact-check with evidence | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Sentence-by-sentence recording, joining and pauses | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED | Joining and timing are verified with real audio files |
| Pronunciation list | Missing | VERIFIED WORKING |  |
| Noise reduction, silence detection, loudness | Missing | VERIFIED WORKING |  |
| Edge, Piper, Windows, ElevenLabs, OpenAI-compatible voices | Partial | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Emotion and delivery | Missing | PARTIALLY IMPLEMENTED | Only where the voice service supports it |

## Pictures, animation and video

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| Picture generation (ComfyUI, WebUI, OpenAI-compatible) | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Picture editing with history | Missing | VERIFIED WORKING | Crop, colour, blur, turn, resize |
| Background removal | Missing | PARTIALLY IMPLEMENTED | Plain backgrounds are verified. The AI cut-out is an optional part and was not run |
| 2D animation: text, charts, timelines, characters, camera | Missing | VERIFIED WORKING |  |
| 3D animation with Blender | Missing | VERIFIED WORKING | Rendered with real Blender on a processor. Simple objects only |
| Timeline with overlays, sounds, music and narration | Partial | VERIFIED WORKING | Not a free multitrack editor |
| Trim, split, crop, colour, motion, transitions | Partial | VERIFIED WORKING |  |
| 16:9, 9:16 and 1:1 | Partial | VERIFIED WORKING |  |
| Resolution, frame rate, codec, quality, presets | Missing | VERIFIED WORKING |  |
| Live playback, dragging, waveform | Missing | NOT IMPLEMENTED | A quick draft render instead |
| Subtitles | Partial | VERIFIED WORKING | Measured with the Voice studio, otherwise estimated |
| NVIDIA encoding | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED | Falls back to the processor |
| Thumbnail studio with readability measurements | Partial | VERIFIED WORKING | No click-rate prediction |

## Compliance and SEO

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| Partner Program progress, both sets of thresholds | Partial | VERIFIED WORKING | With figures you enter. Reading them from YouTube is not live-verified |
| Dated policy library | Missing | VERIFIED WORKING | The rules are included. The automatic page check is not live-verified |
| Eight checks before an upload | Missing | VERIFIED WORKING | No override for blocked items |
| AI review of advertiser suitability | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Rights register | Partial | VERIFIED WORKING | Creator, licence, commercial use, expiry, proof |
| SEO quality report | Missing | VERIFIED WORKING | No ranking score |
| Title and thumbnail ideas | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |

## Publishing and analytics

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| Approval tied to the exact file | Fully operational | VERIFIED WORKING |  |
| Google sign-in, upload, schedule, thumbnail, playlist | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Resumable upload with progress | Partial | IMPLEMENTED BUT NOT LIVE-VERIFIED | An interrupted upload continues when you ask for it |
| Caption upload, editing a published video | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Several channels | Missing | IMPLEMENTED BUT NOT LIVE-VERIFIED | One active at a time |
| Platform versions and posting kits | Fully operational | VERIFIED WORKING | You post them yourself |
| Analytics sync | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED |  |
| Import, comparison, outliers and insights | Partial | VERIFIED WORKING | Tells you when there is too little data |
| Returning viewers | Missing | NOT IMPLEMENTED |  |

## Agents and automation

| Feature | In V2.2 | In V3.0 | Notes |
|---|---|---|---|
| 22 agents, with switch, model, test and history | 12 agents | IMPLEMENTED BUT NOT LIVE-VERIFIED | Cover all 17 requested roles |
| 20-stage workflow | Not live-tested | IMPLEMENTED BUT NOT LIVE-VERIFIED | Completed with stand-ins for outside services |
| Workflow builder | Missing | VERIFIED WORKING | A list of connected steps, in order. No branches |
| Conditions, retries, approvals, schedules | Missing | VERIFIED WORKING | Rights, quality, release and upload approvals cannot be removed when a workflow publishes |

## The 17 requested agents

| Requested | In the app |
|---|---|
| Research | Investigative researcher, audience researcher |
| Trend analysis | Trend analyst |
| Content strategist | Content strategist, idea strategist |
| Scriptwriting | Scriptwriter |
| Fact-checking | Fact checker |
| SEO | SEO specialist |
| Voice production | Voice director |
| Visual generation | Visual artist, footage researcher |
| Animation | Animator |
| Video editing | Video editor, production planner |
| Thumbnail | Thumbnail designer |
| Copyright | Rights specialist |
| Monetization compliance | Compliance officer |
| Publishing | Publishing manager |
| Analytics | Analytics analyst |
| Growth optimization | Strategy planner, learning analyst |
| Quality assurance | Quality inspector |

Agents never approve rights, releases or uploads.
