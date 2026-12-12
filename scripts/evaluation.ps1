<#
.SYNOPSIS
Check filter evaluation progress or review a private sample.
.EXAMPLE
.\scripts\evaluation.ps1 -Action check -Annotations .\annotations.jsonl -PythonExecutable $CandidatePython

Read campaign counts without printing sample text or changing labels.
.EXAMPLE
.\scripts\evaluation.ps1 -Action serve -Annotations .\annotations.jsonl -PythonExecutable $CandidatePython -OpenBrowser

Human judgments update the specified sample. Use one writer and keep it
outside Git. Relative paths refer to the caller's current directory.
#>
param(
    [ValidateSet("status", "plan", "campaign", "check", "refill", "sample", "annotate", "report", "replay", "undo", "multilingual", "serve")]
    [string]$Action = "status",

    [ValidateNotNullOrEmpty()]
    [string]$Annotations,

    [ValidateNotNullOrEmpty()]
    [string]$PythonExecutable,

    [ValidateRange(1, 1000000)]
    [int]$Size = 400,

    [string]$Language,

    [Nullable[int]]$Limit = $null,

    [ValidateSet("accepted", "rejected")]
    [string]$Prediction,

    [ValidateSet("all", "tuning", "holdout")]
    [string]$Split,

    [string]$SampleId,

    [string]$Annotator,

    [switch]$Relabel,

    [switch]$Quick,

    [string]$HostName = "127.0.0.1",

    [ValidateRange(1, 65535)]
    [int]$Port = 8765,

    [switch]$OpenBrowser,

    [switch]$Apply
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if ($Action -notin @("check", "serve") -and ($PythonExecutable -or $Annotations)) {
    throw "Annotations and PythonExecutable are only supported for -Action check and serve."
}
if ($PythonExecutable) {
    $Python = (Resolve-Path -LiteralPath $PythonExecutable).ProviderPath
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Virtual environment is missing. Run .\scripts\setup.ps1 first."
}
if ($null -ne $Limit -and $Limit -le 0) {
    throw "Limit must be positive."
}

$Arguments = @("-B", (Join-Path $Root "main.py"), "evaluation", $Action)
if ($Annotations) {
    if (-not (Test-Path -LiteralPath $Annotations -PathType Leaf) -or
        [IO.Path]::GetExtension($Annotations) -cne ".jsonl") {
        throw "Annotations must point to an existing JSONL sample."
    }
    $Arguments += @("--annotations", (Resolve-Path -LiteralPath $Annotations).ProviderPath)
}
if ($Action -eq "sample") {
    $Arguments += @("--size", $Size)
}
elseif ($Action -eq "annotate") {
    if (-not [string]::IsNullOrWhiteSpace($Language)) {
        $Arguments += @("--language", $Language)
    }
    if ($null -ne $Limit) {
        $Arguments += @("--limit", $Limit)
    }
    if (-not [string]::IsNullOrWhiteSpace($Prediction)) {
        $Arguments += @("--prediction", $Prediction)
    }
    if (-not [string]::IsNullOrWhiteSpace($Split)) {
        $Arguments += @("--split", $Split)
    }
    if (-not [string]::IsNullOrWhiteSpace($SampleId)) {
        $Arguments += @("--sample-id", $SampleId)
    }
    if (-not [string]::IsNullOrWhiteSpace($Annotator)) {
        $Arguments += @("--annotator", $Annotator)
    }
    if ($Relabel) {
        $Arguments += "--relabel"
    }
    if ($Quick) {
        $Arguments += "--quick"
    }
}
elseif ($Action -eq "undo" -and -not [string]::IsNullOrWhiteSpace($SampleId)) {
    $Arguments += @("--sample-id", $SampleId)
}
elseif ($Action -eq "serve") {
    $Arguments += @("--host", $HostName, "--port", $Port)
    if ($OpenBrowser) {
        $Arguments += "--open-browser"
    }
}
elseif ($Action -eq "refill" -and $Apply) {
    $Arguments += "--yes"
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
