# Installation on Windows 11

## Quick way

Unzip the package and double-click `START.bat`. It offers to install Python and FFmpeg, sets up the app and opens it. Then go to step 3.

Steps 1 and 2 are the manual way, and the way to install from a Git checkout. Node.js is only needed there.

## 1. Install the requirements

```powershell
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
winget install Gyan.FFmpeg
```

Open a **new** PowerShell window afterwards, so it finds them.

## 2. Install and start

In the project folder:

```powershell
.\scripts\install.ps1
```

```powershell
.\scripts\start.ps1
```

If Windows blocks scripts, run this first. It applies to the current window only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Other commands: `.\scripts\stop.ps1` and `.\scripts\health_check.ps1`.

## 3. Connect an AI model

Open **AI providers**, add a provider and press **Test connection**.

**Ollama (free, local).** Install it from https://ollama.com, then:

```powershell
ollama pull qwen3:8b
```

Add a provider of type Ollama with the model `qwen3:8b`. With 8 GB of video memory, stay at 7B to 8B models in 4-bit. The app runs one model call at a time and unloads the model after two minutes. Small models make more mistakes in long scripts and fact-checks. The app rejects invented quotes, but read the results.

**Anthropic Claude (paid).** Create a key at https://platform.claude.com. The default model is `claude-opus-5-6`, which needs 30-day data retention on your account. For lower cost, enter `claude-sonnet-5-6` or `claude-haiku-5-5`. If Claude declines a request, Anthropic may answer with a fallback Claude model.

**Other services (paid or local).** Choose "OpenAI-compatible" for OpenAI, OpenRouter, Groq or LM Studio. Enter the prices per million tokens, or spending limits cannot count these calls.

Default limits are $2 a day and $20 a month. Change them under **AI providers > Limits and models**.

## 4. Connect YouTube

You need your own Google Cloud OAuth client:

1. Open https://console.cloud.google.com and create a project.
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Set up the OAuth consent screen and add your own Google account as a test user.
4. Create an OAuth client of type **Web application** with this redirect address:
   `http://127.0.0.1:8000/api/publishing/oauth/callback`
5. Download its JSON file, and keep it outside the project folder.
6. In `.env`, set `GOOGLE_CLIENT_SECRETS_FILE` to the full path of that file. Restart the app.
7. Open **Publishing** and press **Connect YouTube**.

While the consent screen is in "Testing", Google ends the connection after seven days and you must connect again. YouTube also keeps videos **private** when they are uploaded through a project that has not passed its API audit.

## 5. Optional keys in `.env`

| Setting | Gives you |
|---|---|
| `BRAVE_SEARCH_API_KEY` | Full web search in research. Without it, Wikipedia is searched |
| `YOUTUBE_API_KEY` | Competing videos and their view counts |
| `PEXELS_API_KEY` | Pexels stock footage |
| `PIPER_VOICE_MODEL` | Offline narration with Piper |
| `YTAI_OWNER_API_KEY` | A sign-in key. Required for access from another computer |

Restart the app after changing `.env`. `.env.example` lists every setting.

## 6. Update

```powershell
.\scripts\backup.ps1
```

Stop the app, copy the new files over the old ones, and double-click `START.bat` (from a Git checkout, run `install.ps1` again). Your database, media, `.env` and `config` folder are not part of the download. The database is upgraded at the next start, after an automatic backup.

## 7. Backup and recovery

| | In the app (**Jobs & system > Backups**) | `scripts\backup.ps1` |
|---|---|---|
| Contains | Database | Database, media, `.env`, encryption key |
| Runs | Daily by default, last 14 kept | When you run it |
| Use for | Undoing a mistake | A new or broken computer |

To unpack and check a full backup without changing anything:

```powershell
.\scripts\restore.ps1 -BackupZip .\backups\YouTubeAIStudio-Backup-20260101-120000.zip
```

To replace your live data, stop the app and add `-Apply`. The previous data is moved to `backups\before-restore-<time>`, and it is put back if the restore fails half-way. Folders that you moved in `.env` are found automatically, and a restore keeps this computer's locations.

A full backup contains your keys. Keep it private. If the `config` folder is lost, saved API keys and the YouTube connection cannot be read, and you enter them again.

## Problems

- **The app did not start:** read `logs\backend.stderr.log`. Often another program uses port 8000.
- **FFmpeg not found:** open a new PowerShell window. Check with `ffmpeg -version`.
- **redirect_uri_mismatch from Google:** the address in Google Cloud must match step 4 exactly.
- **Ollama times out:** choose a smaller model, or raise the timeout in the provider's settings.
