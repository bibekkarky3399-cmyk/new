# Known Limitations

## Product completeness

- The application is an integrated prototype/release candidate, not a fully autonomous production system.
- Scripts and Footage sidebar pages remain placeholders. Related research and asset records are available in Research and Production.
- Script drafting, automated claim-level fact checking, thumbnail generation and full SEO packaging are not complete integrated workspaces.
- The 20-stage workflow is a persistent state machine and audit trail. It does not autonomously invoke every stage.
- The 12 specialized agents are role contracts with input/output schemas, tool allowlists and memory scopes. Dispatch creates a prepared task packet only; no LLM provider is called and no autonomous agent work is claimed.

## Integrations

- Live web search requires a Brave Search API key.
- Competitor discovery requires a YouTube Data API key.
- Channel connection, upload and Analytics require Google Cloud OAuth credentials, API enablement and owner consent.
- Live OAuth, upload, playlist and Analytics tests have not been run in this build environment.
- Edge TTS is optional and requires provider-term review; generated audio is not rights-cleared automatically.

## Video production

- FFmpeg and FFprobe must be installed locally.
- Synthetic sample media is not real historical footage and should not be presented as such.
- Current transitions are basic; advanced cross-dissolves, multi-track editing, waveform controls, batch render and editor-grade timeline UI are not included.
- BackgroundTasks is not durable; process termination can interrupt render jobs.
- Rendering has only been tested in this Linux build environment; Windows codec/build differences remain to be verified.

## Analytics and machine learning

- Historical manual imports are user-supplied and not independently verified.
- API reports may omit metrics or return incompatible dimension/metric combinations.
- CTR/impressions/retention are not available for every report or video.
- Strategy analysis is descriptive and heuristic. It does not prove causality or run statistically rigorous randomized experiments.
- Weekly reports are generated on demand; no scheduler is included.

## Database and operations

- SQLite is the initial database. Alembic migrations are not included; back up before updates.
- No durable distributed queue or multi-user concurrency support.
- The local API has no general authentication/authorization middleware. Keep both services bound to loopback and do not expose them to LAN/public internet.
- The frontend production build was not verified because npm dependency installation timed out in the build environment.
- Windows Python 3.12 acceptance has not been performed by the owner.

## Rights and publishing

- Rights statuses and legal basis are owner-entered. The application cannot determine whether a source's terms grant reuse rights.
- Public upload is approval-gated; YouTube policy checks, monetization acceptance and rights compliance remain the owner's responsibility.
- An upload failure after YouTube has accepted the video may leave an ambiguous outcome. The app blocks blind retries and requires manual reconciliation.
