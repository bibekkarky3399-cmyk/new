# Find-Python returns the command that runs Python 3.12 or newer, or nothing.
# It runs each candidate, because Windows has a "python" shortcut that only opens the Store.
function Find-Python {
    $ErrorActionPreference = "Continue"
    foreach ($Candidate in @(@("py", "-3.12"), @("py", "-3.13"), @("python"))) {
        if (-not (Get-Command $Candidate[0] -ErrorAction SilentlyContinue)) { continue }
        $Options = @($Candidate | Select-Object -Skip 1) + @("-c", "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)")
        try { & $Candidate[0] $Options 2>&1 | Out-Null } catch { continue }
        if ($LASTEXITCODE -eq 0) { return ($Candidate -join " ") }
    }
}
