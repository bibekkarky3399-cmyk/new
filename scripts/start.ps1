# Starts the app on http://127.0.0.1:8000. One process serves the dashboard, the API and the background worker.
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Url = "http://127.0.0.1:8000"
$Logs = Join-Path $Root "logs"
$PidFile = Join-Path $Logs "backend.pid"

function Test-App { try { (Invoke-RestMethod "$Url/api/health" -TimeoutSec 2).status -eq "ok" } catch { $false } }

if (-not (Test-Path $Python)) { throw "The app is not installed yet. Run .\scripts\install.ps1 first." }
if (-not (Test-Path (Join-Path $Root "frontend\dist\index.html"))) { throw "The dashboard is not built. Run .\scripts\install.ps1 first." }
if (Test-App) {
    Write-Host "The app is already running at $Url" -ForegroundColor Green
    if (-not $NoBrowser) { Start-Process $Url }
    exit 0
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Write-Warning "FFmpeg was not found. Rendering stays unavailable until it is installed." }

New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$ErrLog = Join-Path $Logs "backend.stderr.log"
$App = Start-Process -FilePath $Python -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory (Join-Path $Root "backend") -PassThru -RedirectStandardOutput (Join-Path $Logs "backend.stdout.log") -RedirectStandardError $ErrLog
Set-Content $PidFile $App.Id

for ($i = 0; $i -lt 45; $i++) {
    if (Test-App) {
        Write-Host "YouTube AI Studio is running at $Url" -ForegroundColor Green
        Write-Host "Stop it with .\scripts\stop.ps1. Logs are in $Logs"
        if (-not $NoBrowser) { Start-Process $Url }
        exit 0
    }
    if ($App.HasExited) { break }
    Start-Sleep -Seconds 1
}
if (Test-Path $ErrLog) { Get-Content $ErrLog -Tail 20 }
throw "The app did not start. See $ErrLog. If port 8000 is used by another program, close that program first."
