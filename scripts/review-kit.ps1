<#
.SYNOPSIS
Build, verify or compare a review-only code ZIP without transferring research data.
.EXAMPLE
.\scripts\review-kit.ps1 -Commit $Commit -Archive C:\Private\hometown-review-only.zip
.EXAMPLE
.\scripts\review-kit.ps1 -Action verify -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash

Verify a transferred code ZIP from a trusted copy of this script. The
verification mode does not need Git and does not extract any files.
.EXAMPLE
.\scripts\review-kit.ps1 -Action compare -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash -Source $Production -ValidationCommit $GpuPin

Compare local committed code, dependency manifests and the idle source's last
checkpoint. This needs the Git checkout but not the USB or GPU environment.
#>
param(
    [Parameter(Mandatory)]
    [string]$Commit,
    [Parameter(Mandatory)]
    [string]$Archive,
    [string[]]$RequireAncestor = @(),
    [ValidateSet("build", "verify", "compare")]
    [string]$Action = "build",
    [string]$ExpectedSha256,
    [string]$Source,
    [string]$ValidationCommit
)

$ErrorActionPreference = "Stop"
if ($Action -eq "compare") {
    if (-not $Source -or -not $ValidationCommit -or -not $ExpectedSha256 -or $RequireAncestor.Count) {
        throw "Compare requires Source, ValidationCommit and ExpectedSha256, without RequireAncestor."
    }
}
elseif ($Source -or $ValidationCommit) {
    throw "Source and ValidationCommit are valid only for compare."
}
elseif ($Action -eq "verify") {
    if (-not $ExpectedSha256 -or $RequireAncestor.Count) {
        throw "Verify requires ExpectedSha256 and does not accept RequireAncestor."
    }
}
elseif ($PSBoundParameters.ContainsKey("ExpectedSha256")) {
    throw "ExpectedSha256 is valid only for verify and compare."
}
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Prefix = @()
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $Python = "py"
        $Prefix = @("-3")
    }
    elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $Python = "python"
    }
    else {
        throw "Python 3.10+ is required. Git is needed only to build a code ZIP."
    }
}
$Arguments = @(
    "-B", (Join-Path $Root "review_kit.py"), "--action", $Action.ToLowerInvariant(),
    "--commit", $Commit, "--archive", $Archive
)
if ($ExpectedSha256) { $Arguments += @("--expected-sha256", $ExpectedSha256) }
if ($Action -eq "compare") {
    $Arguments += @("--source", $Source, "--validation-commit", $ValidationCommit)
}
foreach ($Ancestor in $RequireAncestor) {
    $Arguments += @("--require-ancestor", $Ancestor)
}
& $Python @Prefix @Arguments
exit $LASTEXITCODE
