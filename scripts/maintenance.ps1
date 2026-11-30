<#
.SYNOPSIS
Build a read-only maintenance and model-migration plan.
.DESCRIPTION
Reports missing or older progress checkpoints without restoring or migrating
them. Use the full runtime pin and the exact evidence bundles from the
handoff. The report does not apply a plan or approve a runtime change.
.EXAMPLE
.\scripts\maintenance.ps1 -Profile 3080 @Bundles -PythonExecutable $CandidatePython

Plan maintenance from a code-only checkout using an existing project environment.
#>
param(
    [ValidateSet("auto", "3080", "4090", "5090")]
    [string]$Profile = "auto",

    [string]$ExpectedCommit,
    [string]$Evidence3080,
    [string]$Evidence4090,
    [string]$Evidence5090,

    [string]$PythonExecutable
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if ($PSBoundParameters.ContainsKey("PythonExecutable")) {
    if ([string]::IsNullOrWhiteSpace($PythonExecutable) -or
        -not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {
        throw "PythonExecutable must point to an existing project Python executable."
    }
    $Python = (Resolve-Path -LiteralPath $PythonExecutable).ProviderPath
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Virtual environment is missing. Pass -PythonExecutable from an existing project environment."
}
$Arguments = @("-B", (Join-Path $Root "main.py"), "maintenance", "plan", "--profile", $Profile)
if ($ExpectedCommit) { $Arguments += @("--expected-commit", $ExpectedCommit) }
foreach ($Gpu in @("3080", "4090", "5090")) {
    $Bundle = Get-Variable -Name "Evidence$Gpu" -ValueOnly
    if ($Bundle) { $Arguments += @("--evidence-$Gpu", $Bundle) }
}

$ExitCode = 1
Push-Location $Root
try {
    & $Python @Arguments
    $ExitCode = $LASTEXITCODE
}
finally {
    Pop-Location
}

exit $ExitCode
