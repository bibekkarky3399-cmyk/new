# Stops the app that start.ps1 started. Unfinished jobs resume, or are marked for review, at the next start.
$ErrorActionPreference = "Stop"
$PidFile = Join-Path (Split-Path -Parent $PSScriptRoot) "logs\backend.pid"
if (-not (Test-Path $PidFile)) { Write-Host "The app was not started by start.ps1."; exit 0 }
$Saved = (Get-Content $PidFile -Raw).Trim()
$Process = if ($Saved -match '^\d+$') { Get-Process -Id ([int]$Saved) -ErrorAction SilentlyContinue }
# Windows reuses process numbers, so only stop a Python process.
if ($Process -and $Process.ProcessName -like "python*") {
    if (Get-Command taskkill.exe -ErrorAction SilentlyContinue) { taskkill.exe /PID $Process.Id /T /F | Out-Null } else { Stop-Process -Id $Process.Id }
    Write-Host "Stopped."
} else { Write-Host "The app was not running." }
Remove-Item $PidFile -Force
