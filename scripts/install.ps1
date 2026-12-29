# First-time setup and upgrades. Safe to run again: it never touches your database, media or .env.
param([switch]$SkipFrontendBuild, [switch]$Extras)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Python = Join-Path $Root ".venv\Scripts\python.exe"

function Invoke-Checked([string]$What, [scriptblock]$Command) {
    Write-Host $What -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE." }
}

if (-not (Test-Path $Python)) {
    . (Join-Path $PSScriptRoot "find_python.ps1")
    $Found = Find-Python
    if (-not $Found) { throw "Python 3.12 is required: winget install Python.Python.3.12" }
    $PythonCommand, $PythonOptions = $Found -split " "
    $PythonOptions = @($PythonOptions | Where-Object { $_ }) + @("-m", "venv", ".venv")
    Invoke-Checked "Creating the Python environment" { & $PythonCommand $PythonOptions }
}
& $Python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) { throw "Python 3.12 or newer is required. Install it, delete the .venv folder and run this script again." }
Invoke-Checked "Installing backend packages" { & $Python -m pip install --disable-pip-version-check -q -r (Join-Path $Root "backend\requirements.txt") }
if ($Extras) { Invoke-Checked "Installing the optional AI background cut-out" { & $Python -m pip install --disable-pip-version-check -q -r (Join-Path $Root "backend\requirements-extras.txt") } }

if (-not $SkipFrontendBuild) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js is required to build the dashboard: winget install OpenJS.NodeJS.LTS" }
    Push-Location (Join-Path $Root "frontend")
    try {
        Invoke-Checked "Installing dashboard packages" { npm ci --no-audit --no-fund }
        Invoke-Checked "Building the dashboard" { npm run build }
    } finally { Pop-Location }
}

if (-not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
    Write-Host "Created .env. Every key in it is optional."
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
    Write-Warning "FFmpeg was not found, so video cannot be rendered. Run: winget install Gyan.FFmpeg   Then open a new PowerShell window."
}
Write-Host "Installed. Start the app with: .\scripts\start.ps1" -ForegroundColor Green
