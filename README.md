# YouTube AI Studio 2.1

A local-first studio that takes a YouTube video from topic to upload and learns from the results. It runs on your own Windows computer, and nothing is published without your approval.

## Quick start

```powershell
.\scripts\install.ps1
.\scripts\start.ps1
```

The app opens at http://127.0.0.1:8000. Then open **AI providers** and connect a model. Ollama is free and runs on your graphics card.

## What it does

- **Research** with sources, word-for-word quotes and conflicts between sources
- **Ideas, scripts and fact-checks** written by agents and checked by code
- **Footage** from open archives, with licence records and your rights decision
- **Voice, video, thumbnails and metadata** made on your computer with FFmpeg
- **Upload** to YouTube after you approve the exact file
- **Analytics** that show missing figures as missing

The 20-stage workflow does all of this in order. It stops when an input is missing and continues where it left off.

## Documents

| File | Content |
|---|---|
| `INSTALLATION.md` | Installation, AI providers, Google sign-in, updates |
| `USER_GUIDE.md` | Making a video, step by step |
| `PROJECT_STATUS.md` | Every feature with its verification status, and readiness |
| `KNOWN_LIMITATIONS.md` | What it cannot do |
| `TEST_REPORT.md` | What was tested, and how |
| `ARCHITECTURE.md` | How it is built, and database migrations |
| `API_DOCUMENTATION.md` | HTTP endpoints |
| `AUDIT_REPORT.md` | What V2.0 RC really did |
