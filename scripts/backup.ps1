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
$Storage = Join-Path $Root "storage"
if (Test-Path $Storage) { Copy-Item $Storage (Join-Path $Work "storage") -Recurse -Force }
foreach ($Name in @(".env","README.md","PROJECT_STATUS.md")) {
    $Path = Join-Path $Root $Name
    if (Test-Path $Path) { Copy-Item $Path $Work -Force }
}
$Zip = Join-Path $BackupDir "YouTubeAIStudio-Backup-$Stamp.zip"
Compress-Archive -Path (Join-Path $Work "*") -DestinationPath $Zip -CompressionLevel Optimal
Remove-Item $Work -Recurse -Force
Write-Host "Backup created: $Zip" -ForegroundColor Green
Write-Warning "The backup may contain OAuth secrets in .env and private media. Store it securely and do not share it."
