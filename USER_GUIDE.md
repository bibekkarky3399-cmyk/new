# User Guide

## Recommended end-to-end sequence

1. **Channel setup:** connect the intended YouTube channel in Publishing and verify the channel identity.
2. **Audience definition:** review the seeded U.S. military-history niche profile and update audience assumptions as evidence accumulates.
3. **Topic discovery:** use trend and competitor discovery. YouTube result counts are competing-content signals, not search-volume measurements.
4. **Research:** enter a research question, add primary URLs and optionally enable web search. Inspect retrieved sources and candidate claims; verify primary documents.
5. **Idea generation:** generate 100 ideas, inspect the scoring weights and manually select a candidate.
6. **Script and fact-check:** draft/review the script and keep a claim-to-source matrix. The full script editor and automated claim-verification workspace are not yet implemented.
7. **Footage and rights:** add media assets in Production. Record original URL, owner/agency, license or public-domain basis, restrictions and attribution. Never infer reuse rights from a search result.
8. **Production planning:** create a project, assign assets and scene durations, arrange scenes, add narration/music and review subtitles.
9. **Voice and rendering:** use optional Edge TTS or local narration. Review provider terms. Approve narration/audio and every scene before rendering.
10. **Thumbnail and SEO:** prepare thumbnail and metadata manually. AI thumbnail generation is not integrated in this release.
11. **Quality control:** watch the complete MP4; check audio, subtitles, claims, rights sidecar, title, thumbnail and description.
12. **Human approval:** complete the explicit workflow release gate and separately approve the YouTube upload request.
13. **Publishing:** create an upload request for an MP4 inside application storage. Approve using the exact confirmation phrase. If upload outcome is unknown, inspect YouTube Studio and reconcile; never retry blindly.
14. **Analytics:** sync supported reports or import historical Studio metrics. Review periods and unavailable metrics.
15. **Learning:** generate weekly and next-batch reports. Treat recommendations as hypotheses, not causal proof.

## Workflow tracker

The Workflow workspace persists 20 stages. Stages advance in order. Rights verification, quality control and human release approval require exact owner approval phrases. Video-render completion and YouTube-publish completion require linked successful render/upload record IDs.

This is an auditable workflow coordinator, not an autonomous agent pipeline.

## Agents

The Agents workspace exposes 12 specialized role contracts across Research, Content, Media and Business. Each contract defines inputs, outputs, tool permissions and memory namespaces. “Prepare task packet” stores an auditable request envelope; it does not call an LLM or claim the agent completed the task.

## Persistent memory

Use Memory to store durable channel preferences, editorial rules and reusable operating knowledge. Never store passwords, OAuth tokens or API keys here; use `.env`.

## Production samples

In Production, install the synthetic demo projects and render the landscape and vertical samples. These use locally generated synthetic media, not historical footage.

## Backup

Run the backup script from the project root:

```powershell
.\scripts\backup.ps1
```

Backups include the database, storage and `.env`; protect the archive because it may contain credentials and private media.
