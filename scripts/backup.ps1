# Full backup for disaster recovery: database, media, settings and the encryption key. Works while the app runs.
# Folders that were moved in .env are found automatically.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "The app is not installed yet. Run .\scripts\install.ps1 first." }
Push-Location (Join-Path $Root "backend")
try {
    & $Python -m app.system.full_backup backup
    if ($LASTEXITCODE -ne 0) { throw "The backup failed. See the message above." }
} finally { Pop-Location }
Write-Warning "The backup contains your API keys, your YouTube access and private media. Store it securely and do not share it."
