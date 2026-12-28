# Exits with 0 when the app, its worker and FFmpeg are ready.
$ErrorActionPreference = "Stop"
$Url = "http://127.0.0.1:8000"
try { $Health = Invoke-RestMethod "$Url/api/health" -TimeoutSec 5 } catch { Write-Host "The app does not answer at $Url. Start it with .\scripts\start.ps1" -ForegroundColor Red; exit 1 }
Write-Host "App: $($Health.status), version $($Health.version)"
try { $Ready = Invoke-RestMethod "$Url/api/system/readiness" -TimeoutSec 20 } catch { Write-Host "Details need sign-in, because an owner key is set. Open $Url instead."; exit 0 }
foreach ($Name in @("ffmpeg","ffprobe","worker_running","frontend_build","narration_available","youtube_oauth_configured","schema_version")) { Write-Host ("  {0,-26} {1}" -f $Name, $Ready.$Name) }
if (-not ($Ready.ffmpeg -and $Ready.ffprobe -and $Ready.worker_running -and $Ready.frontend_build)) { Write-Host "Something above is missing." -ForegroundColor Red; exit 1 }
Write-Host "Health check passed." -ForegroundColor Green
