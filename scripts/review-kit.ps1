<#
.SYNOPSIS
Build, verify or compare a review-only code ZIP without transferring research data.
.DESCRIPTION
Wait for the Python report and return its exit code. Never open a ZIP on
exit code alone: require verified: true and the independently trusted pins.
.EXAMPLE
.\scripts\review-kit.ps1 -Commit $Commit -Archive C:\Private\hometown-review-only.zip
.EXAMPLE
.\scripts\review-kit.ps1 -Action verify -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash -PythonExecutable $Python

Verify a transferred code ZIP from a trusted copy of this script. The
verification mode does not need Git and does not extract any files.
All actions accept an explicit Python 3.10+ path to bypass automatic discovery.
.EXAMPLE
.\scripts\review-kit.ps1 -Action verify -CheckGit -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash

On the sender, verify the exact file set, modes and bytes against the pinned
local commit. Omit CheckGit for detached offline verification on the receiver.
.EXAMPLE
.\scripts\review-kit.ps1 -Action compare -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash -Source $Production -ValidationCommit $GpuPin -ReviewDirectory $Private -SnapshotReceipt $Receipt

ReviewDirectory and SnapshotReceipt are optional offline checks. Inspect
attention before switching PCs. Neither option verifies the live store.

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
    [string]$ValidationCommit,
    [ValidateNotNullOrEmpty()]
    [string[]]$ReviewDirectory,
    [ValidateNotNullOrEmpty()]
    [string]$SnapshotReceipt,
    [string]$PythonExecutable,
    [switch]$CheckGit
)

$ErrorActionPreference = "Stop"
if ($CheckGit -and $Action -ne "verify") {
    throw "CheckGit is only for verify. Compare always checks Git."
}
if ($Action -eq "compare") {
    if (-not $Source -or -not $ValidationCommit -or -not $ExpectedSha256 -or $RequireAncestor.Count) {
        throw "Compare requires Source, ValidationCommit and ExpectedSha256, without RequireAncestor."
    }
}
elseif ($Source -or $ValidationCommit -or $ReviewDirectory -or $SnapshotReceipt) {
    throw "Source, ValidationCommit, ReviewDirectory and SnapshotReceipt are valid only for compare."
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
if ($PSBoundParameters.ContainsKey("PythonExecutable")) {
    if ([string]::IsNullOrWhiteSpace($PythonExecutable) -or
        -not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {
        throw "PythonExecutable must point to an existing Python executable."
    }
    $Python = (Resolve-Path -LiteralPath $PythonExecutable).ProviderPath
}
elseif (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    $Launcher = Get-Command -Name py,python -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $Launcher) {
        throw "Pass -PythonExecutable for Python 3.10+. Building and comparing also require Git."
    }
    $Python = $Launcher.Source
    if ($Launcher.Name -in @("py", "py.exe")) { $Prefix = @("-3") }
}
$Arguments = @(
    "-B", "-s", "-E", (Join-Path $Root "review_kit.py"), "--action", $Action.ToLowerInvariant(),
    "--commit", $Commit, "--archive", $Archive
)
if ($ExpectedSha256) { $Arguments += @("--expected-sha256", $ExpectedSha256) }
if ($CheckGit) { $Arguments += "--check-git" }
if ($Action -eq "compare") {
    $Arguments += @("--source", $Source, "--validation-commit", $ValidationCommit)
    foreach ($Directory in $ReviewDirectory) { $Arguments += @("--review-directory", $Directory) }
    if ($SnapshotReceipt) { $Arguments += @("--snapshot-receipt", $SnapshotReceipt) }
}
foreach ($Ancestor in $RequireAncestor) {
    $Arguments += @("--require-ancestor", $Ancestor)
}
# Piping to a cmdlet makes PowerShell wait for Windows launchers before reading the exit code.
$Report = & $Python @Prefix @Arguments | Out-String
$Code = $LASTEXITCODE
if ($null -eq $Code -or ($Code -eq 0 -and [string]::IsNullOrWhiteSpace($Report))) {
    throw "No review kit report received. Check -PythonExecutable before continuing."
}
if ($Report) { $Report.TrimEnd() }
exit $Code
