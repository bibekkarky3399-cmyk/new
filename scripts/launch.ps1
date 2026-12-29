# Used by START.bat: installs what is missing, then starts the app. Later starts skip the installation.
param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "find_python.ps1")

function Update-Path {
    # A program installed a moment ago is only in the saved PATH, not in this window's.
    $env:Path = (@($env:Path, [Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User")) | Where-Object { $_ }) -join ";"
}

function Install-Missing([string]$Name, [string]$Id, [string]$Why) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Write-Warning "$Name is missing. $Why Install it yourself, then start again."; return }
    $Answer = Read-Host "$Name is missing. $Why Install it now with winget and accept its licence? (Y/N)"
    if ($Answer -notmatch '^\s*[yY]') { return }
    winget install --exact --id $Id --source winget --accept-source-agreements --accept-package-agreements
    Update-Path
}

try {
    Update-Path
    $VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $VenvPython) -and -not (Find-Python)) {
        Install-Missing "Python 3.12" "Python.Python.3.12" "The app needs it to run."
        if (-not (Find-Python)) { throw "Python 3.12 is still missing. Install it from https://www.python.org/downloads/ and start again." }
    }
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Install-Missing "FFmpeg" "Gyan.FFmpeg" "The app needs it to make videos." }

    # Install again only when the list of packages has changed, for example after an update.
    $Stamp = Join-Path $Root ".venv\installed.txt"
    $Wanted = (Get-FileHash (Join-Path $Root "backend\requirements.txt")).Hash
    $Built = Test-Path (Join-Path $Root "frontend\dist\index.html")
    if (-not $Built -or -not (Test-Path $Stamp) -or (Get-Content $Stamp -Raw).Trim() -ne $Wanted) {
        Write-Host "Installing. The first time takes a few minutes and needs the internet." -ForegroundColor Cyan
        & (Join-Path $PSScriptRoot "install.ps1") -SkipFrontendBuild:$Built
        Set-Content $Stamp $Wanted
    }
    & (Join-Path $PSScriptRoot "start.ps1") -NoBrowser:$NoBrowser
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
