param(
    [string]$Requirements = "requirements.txt"
)

$ErrorActionPreference = "Stop"
# Collect both native exit codes even if the caller opts into native errors.
$PSNativeCommandUseErrorActionPreference = $false
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Virtual environment is missing. Run .\scripts\setup.ps1 -Dev first."
}

Push-Location $Root
try {
    & $Python (Join-Path $Root "dependency_profiles.py") --check
    $ProfileExit = $LASTEXITCODE
    & $Python (Join-Path $Root "dependency_audit.py") --requirements $Requirements
    $AuditExit = $LASTEXITCODE

    $Failures = @()
    if ($ProfileExit -ne 0) {
        $Failures += "Dependency profile validation failed with exit code $ProfileExit."
    }
    if ($AuditExit -ne 0) {
        $Failures += "Dependency vulnerability policy failed with exit code $AuditExit."
    }
    if ($Failures.Count) {
        throw ($Failures -join " ")
    }
}
finally {
    Pop-Location
}
