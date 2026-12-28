# Restores a zip made by backup.ps1. By default it only unpacks and verifies a test copy.
# With -Apply it replaces the live data. What was there before is moved to before-restore-<time> in the backup folder.
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupZip,
    [string]$TargetDir = "",
    [switch]$Force,
    [switch]$Apply
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "The app is not installed yet. Run .\scripts\install.ps1 first." }
if (-not (Test-Path $BackupZip)) { throw "Backup archive not found: $BackupZip" }
if ($Apply) {
    $Running = try { Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 2 } catch { $null }
    if ($Running) { throw "Stop the app first: .\scripts\stop.ps1" }
}
$Options = @("-m", "app.system.full_backup", "restore", (Resolve-Path $BackupZip).Path)
if ($TargetDir) { $Options += @("--target", $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($TargetDir)) }
if ($Force) { $Options += "--force" }
if ($Apply) { $Options += "--apply" }
Push-Location (Join-Path $Root "backend")
try {
    & $Python $Options
    if ($LASTEXITCODE -ne 0) { throw "The restore failed. See the message above." }
} finally { Pop-Location }
