<#
.SYNOPSIS
Show or serve read-only project status and pinned GPU evidence.
.DESCRIPTION
Does not create, restore, or migrate the progress database. Run metrics
remain separate from verified evidence for the exact handoff runtime.
Pass -PythonExecutable to inspect a code-only checkout with an existing
project environment.
.EXAMPLE
.\scripts\operations.ps1 -Action status -Profile 3080 @Bundles

Check read-only status using the exact runtime commit and selected bundles.
#>
param(
    [ValidateSet("status", "serve")]
    [string]$Action = "status",

    [ValidateSet("auto", "3080", "4090", "5090")]
    [string]$Profile = "auto",

    [string]$HostName = "127.0.0.1",

    [ValidateRange(1, 65535)]
    [int]$Port = 8770,

    [string]$ExpectedCommit,
    [string]$Evidence3080,
    [string]$Evidence4090,
    [string]$Evidence5090,

    [switch]$OpenBrowser,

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
$Arguments = @(
    "-B",
    (Join-Path $Root "main.py"),
    "operations",
    $Action,
    "--profile",
    $Profile
)
if ($ExpectedCommit) { $Arguments += @("--expected-commit", $ExpectedCommit) }
foreach ($Gpu in @("3080", "4090", "5090")) {
    $Bundle = Get-Variable -Name "Evidence$Gpu" -ValueOnly
    if ($Bundle) { $Arguments += @("--evidence-$Gpu", $Bundle) }
}
if ($Action -eq "serve") {
    $Arguments += @("--host", $HostName, "--port", $Port)
    if ($OpenBrowser) {
        $Arguments += "--open-browser"
    }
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
