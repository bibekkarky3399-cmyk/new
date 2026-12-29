# Deployment guide for Windows 11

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

## 3. Connect services

Rendering, 2D animation, thumbnails and the editor work without any account. For AI, voices, pictures and YouTube, follow `API_INTEGRATIONS.md`.

## 4. Optional parts

| Part | Gives you | How |
|---|---|---|
| Blender | 3D animation | Install it from https://www.blender.org. If the app does not find it, set `BLENDER_PATH` in `.env` to the full path of `blender.exe` |
| Background cut-out | Cuts people and objects out of pictures on your computer | `.\scripts\install.ps1 -Extras`. It is a large download, and it fetches its model at first use |

## 5. Check the installation

Open **Readiness** and press **Run the self-test**. It draws, renders and checks a short video on your computer and uses no paid service. Red entries must be fixed before you rely on the app.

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
- **redirect_uri_mismatch from Google:** the address in Google Cloud must match the one in `API_INTEGRATIONS.md` exactly.
- **3D animation is unavailable:** install Blender and reopen the Animation page.
- **Ollama times out:** choose a smaller model, or raise the timeout in the provider's settings.
