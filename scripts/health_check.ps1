$ErrorActionPreference = "Stop"
Write-Host "Checking API health..."
try {
    $health = Invoke-RestMethod "http://127.0.0.1:8000/api/health"
    $health | Format-List
    $summary = Invoke-RestMethod "http://127.0.0.1:8000/api/dashboard/summary"
    $summary | Format-List
    $readiness = Invoke-RestMethod "http://127.0.0.1:8000/api/system/readiness"
    $readiness | Format-List
    Write-Host "Health check passed." -ForegroundColor Green
} catch {
    Write-Error "Health check failed. Confirm the backend is running. $($_.Exception.Message)"
    exit 1
}
