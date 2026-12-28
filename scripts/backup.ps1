# Full backup for disaster recovery: database, media, settings and the encryption key. Works while the app runs.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Db = Join-Path $Root "database\youtube_ai_studio.db"
$BackupDir = Join-Path $Root "backups"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Work = Join-Path $BackupDir "YouTubeAIStudio-$Stamp"
New-Item -ItemType Directory -Force -Path $Work | Out-Null
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
if (-not (Test-Path $Python)) { throw "Project virtual environment not found. Follow INSTALLATION.md." }
if (Test-Path $Db) {
    $BackupDb = Join-Path $Work "youtube_ai_studio.db"
    $Code = "import os, sqlite3; src=sqlite3.connect(os.environ['YTAI_SRC_DB']); dst=sqlite3.connect(os.environ['YTAI_DST_DB']); src.backup(dst); dst.close(); src.close()"
    $env:YTAI_SRC_DB = $Db
    $env:YTAI_DST_DB = $BackupDb
    try {
        & $Python -c $Code
        if ($LASTEXITCODE -ne 0) { throw "SQLite online backup failed." }
    } finally {
        Remove-Item Env:YTAI_SRC_DB, Env:YTAI_DST_DB -ErrorAction SilentlyContinue
    }
}
foreach ($Folder in @("storage","config")) {
    $Path = Join-Path $Root $Folder
    if (Test-Path $Path) { Copy-Item $Path (Join-Path $Work $Folder) -Recurse -Force }
}
foreach ($Name in @(".env")) {
    $Path = Join-Path $Root $Name
    if (Test-Path $Path) { Copy-Item $Path $Work -Force }
}
$Zip = Join-Path $BackupDir "YouTubeAIStudio-Backup-$Stamp.zip"
# Python writes the archive: Compress-Archive fails on files over 2 GB and skips hidden files.
& $Python -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" ($Zip -replace '\.zip$', '') $Work
if ($LASTEXITCODE -ne 0) { throw "Writing the archive failed. The copied files are in $Work" }
Remove-Item $Work -Recurse -Force
Write-Host "Backup created: $Zip" -ForegroundColor Green
Write-Warning "The backup contains your API keys, your YouTube access and private media. Store it securely and do not share it."
