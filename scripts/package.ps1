# Makes the zip for users: the committed files plus the built dashboard, without developer files.
param([string]$OutDir = "")
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $Root "backups" }
if (-not (Test-Path (Join-Path $Root "frontend/dist/index.html"))) { throw "Build the dashboard first: .\scripts\install.ps1" }
$Version = (Get-Content (Join-Path $Root "frontend/package.json") -Raw | ConvertFrom-Json).version
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$Zip = Join-Path (Resolve-Path $OutDir).Path "YouTubeAIStudio-$Version.zip"
if (Test-Path $Zip) { Remove-Item $Zip }
Push-Location $Root
try {
    $Extra = Get-ChildItem frontend/dist -Recurse -File | ForEach-Object {
        $Folder = $_.DirectoryName.Substring($Root.Length + 1).Replace("\", "/")
        "--prefix=YouTubeAIStudio/$Folder/"; "--add-file=$($_.FullName)"
    }
    git archive --format=zip "--output=$Zip" $Extra --prefix=YouTubeAIStudio/ HEAD -- . ":(exclude).claude" ":(exclude).github" ":(exclude).mcp.json" ":(exclude).gitattributes"
    if ($LASTEXITCODE -ne 0) { throw "git archive failed." }
} finally { Pop-Location }
Write-Host "Package: $Zip"
