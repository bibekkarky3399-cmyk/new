$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Virtual environment not found. Follow INSTALLATION.md first." }
$PyVersion = & $Python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($PyVersion -ne "3.12") { throw "This release targets Python 3.12; detected $PyVersion. Recreate .venv with py -3.12 -m venv .venv." }
$NpmCmd = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } elseif (Get-Command npm -ErrorAction SilentlyContinue) { "npm" } else { throw "Node.js and npm are required. Install the current Node.js LTS release first." }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) { Write-Warning "FFmpeg/FFprobe not detected in PATH. Video rendering will be unavailable until installed." }
if (-not (Test-Path (Join-Path $Root ".env"))) { Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env"); Write-Warning "Created .env from .env.example. Review settings and add credentials before using integrations." }
if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location (Join-Path $Root "frontend")
    & $NpmCmd install
    Pop-Location
}

$Logs = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$BackendOut = Join-Path $Logs "backend.stdout.log"
$BackendErr = Join-Path $Logs "backend.stderr.log"
$FrontendOut = Join-Path $Logs "frontend.stdout.log"
$FrontendErr = Join-Path $Logs "frontend.stderr.log"

$Backend = Start-Process -FilePath $Python -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory (Join-Path $Root "backend") -PassThru -RedirectStandardOutput $BackendOut -RedirectStandardError $BackendErr
Set-Content (Join-Path $Logs "backend.pid") $Backend.Id
$Frontend = Start-Process -FilePath "cmd.exe" -ArgumentList "/c npm run dev -- --host 127.0.0.1" -WorkingDirectory (Join-Path $Root "frontend") -PassThru -RedirectStandardOutput $FrontendOut -RedirectStandardError $FrontendErr
Set-Content (Join-Path $Logs "frontend.pid") $Frontend.Id

$Ready = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    try { Invoke-RestMethod "http://127.0.0.1:8000/api/health" | Out-Null; $Ready = $true; break } catch {}
}
if (-not $Ready) { throw "Backend did not become healthy. Inspect logs\backend.stderr.log and logs\app.log." }
Start-Process "http://127.0.0.1:5173"
Write-Host "YouTube AI Studio backend: http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "Dashboard: http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "API documentation: http://127.0.0.1:8000/docs" -ForegroundColor Green
Write-Host "Logs: $Logs"
