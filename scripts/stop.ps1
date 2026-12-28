$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$Logs = Join-Path $Root "logs"
foreach ($Name in @("frontend","backend")) {
    $PidFile = Join-Path $Logs "$Name.pid"
    if (Test-Path $PidFile) {
        $RawPid = (Get-Content $PidFile -Raw).Trim()
        if ($RawPid -match '^\d+$') {
            $ProcessId = [int]$RawPid
            $Process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
            if ($Process) {
                # Kill entire process tree so cmd.exe/Vite/Node child processes do not linger.
                & taskkill.exe /PID $ProcessId /T /F 2>&1 | Out-Null
                Write-Host "Stopped $Name process tree (root PID $ProcessId)"
            }
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }
}
Write-Host "Shutdown complete."
