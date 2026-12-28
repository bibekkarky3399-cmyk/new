# Restores a zip made by backup.ps1. By default it only unpacks and verifies a test copy.
# With -Apply it replaces the live data. What was there before is moved to backups\before-restore-<time>.
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupZip,
    [string]$TargetDir = "",
    [switch]$Force,
    [switch]$Apply
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $BackupZip)) { throw "Backup archive not found: $BackupZip" }
if (-not (Test-Path $Python)) { throw "Project virtual environment not found. Follow INSTALLATION.md first." }

if ($Apply) {
    $Running = try { Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 2 } catch { $null }
    if ($Running) { throw "Stop the app first: .\scripts\stop.ps1" }
}
if (-not $TargetDir) {
    $Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $TargetDir = Join-Path $Root "backups\restored-$Stamp"
    Write-Host "No -TargetDir specified; restoring safely into test copy: $TargetDir" -ForegroundColor Cyan
}

if ((Test-Path $TargetDir) -and -not $Force) {
    throw "Target directory already exists: $TargetDir. Pass -Force to overwrite."
}

New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
$Code = @"
import os, sqlite3, zipfile
from pathlib import Path

zip_path = Path(os.environ["YTAI_BKP_ZIP"])
dest = Path(os.environ["YTAI_RESTORE_DIR"])
with zipfile.ZipFile(zip_path, "r") as zf:
    bad = zf.testzip()
    if bad:
        raise RuntimeError(f"Corrupt archive entry: {bad}")
    zf.extractall(dest)

db = dest / "youtube_ai_studio.db"
if db.exists():
    conn = sqlite3.connect(str(db))
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    tables = len(conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())
    conn.close()
    if integrity != "ok":
        raise RuntimeError(f"SQLite integrity check failed: {integrity}")
    print(f"SQLite DB verified: {tables} tables, integrity={integrity}")
else:
    print("Note: backup archive did not contain youtube_ai_studio.db")
print(f"Restored successfully to: {dest}")
"@

$env:YTAI_BKP_ZIP = (Resolve-Path $BackupZip).Path
$env:YTAI_RESTORE_DIR = $TargetDir
try {
    $Code | & $Python -
    if ($LASTEXITCODE -ne 0) { throw "Restore failed." }
} finally {
    Remove-Item Env:YTAI_BKP_ZIP, Env:YTAI_RESTORE_DIR -ErrorAction SilentlyContinue
}
if (-not $Apply) {
    Write-Host "This was a test copy. Your live data is unchanged. To replace it, run this script again with -Apply." -ForegroundColor Yellow
    exit 0
}
if (-not (Test-Path (Join-Path $TargetDir "youtube_ai_studio.db"))) { throw "The archive has no database. Nothing was replaced." }
$Safety = Join-Path $Root "backups\before-restore-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
New-Item -ItemType Directory -Force -Path $Safety | Out-Null
$DbDir = Join-Path $Root "database"
Get-ChildItem $DbDir -Filter "youtube_ai_studio.db*" | Move-Item -Destination $Safety
Copy-Item (Join-Path $TargetDir "youtube_ai_studio.db") $DbDir
foreach ($Name in @("storage","config",".env")) {
    $New = Join-Path $TargetDir $Name
    $Live = Join-Path $Root $Name
    if (Test-Path $New) {
        if (Test-Path $Live) { Move-Item $Live (Join-Path $Safety $Name) }
        Copy-Item $New $Live -Recurse
    }
}
Write-Host "Restored. The previous data is in $Safety" -ForegroundColor Green
