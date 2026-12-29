# Implementation roadmap

## Phases of version 3.0

| Phase | State |
|---|---|
| 1. Audit | Done: `FEATURE_INVENTORY.md`. The audit of the first upload is in `AUDIT_REPORT.md` |
| 2. Database and reliability | Done: migration 0007, resumable uploads, trash |
| 3. Control center | Done |
| 4. Research and strategy | Done, not live-verified |
| 5. Scripts and voice | Done, voices not live-verified |
| 6. Pictures, animation, video | Done, except live playback and dragging |
| 7. SEO and thumbnails | Done |
| 8. YouTube and publishing | Done, not live-verified |
| 9. Monetization compliance | Done. Official pages are still to be confirmed by the owner |
| 10. Analytics | Done, not live-verified |
| 11. Agents | Done, not live-verified |
| 12. Workflow builder | Done, without branches |
| 13. Security and performance | Done. Performance on the owner's computer is not measured |
| 14. End-to-end test | Done with stand-ins for outside services |
| 15. Deployment and documents | Done |

## Next steps, in this order

1. **Fix what the first live checks reveal** (`PROJECT_STATUS.md`). Start with the impression metrics in `backend/app/analytics/routes.py`: the names are documented, but the combination with per-video results is untested.
2. **Confirm the policy pages** and correct `backend/app/compliance/policies.py` if a rule differs.
3. **After 1 February 2027,** remove the old thresholds from `backend/app/compliance/ypp.py`.
4. **Editor:** drag blocks on the timeline in `frontend/src/pages/ProductionWorkspace.tsx`, then add a waveform.
5. **Subtitles** measured from any audio file, with a local speech model.
6. **Several channel profiles,** so that each channel has its own niche and voice.
7. **Branches** in the workflow builder, `backend/app/orchestrator/builder.py`.
8. **Direct posting** to one more platform, once you have an approved developer app there. `to_youtube` in `backend/app/studio/versions.py` shows the pattern.
