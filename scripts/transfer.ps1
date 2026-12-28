<#
.SYNOPSIS
Prepare, verify, export, or restore a local workstation snapshot.
.DESCRIPTION
Wait for the Python report. A blocked prepare returns its reason and exit
code 1. If a report is missing, check the destination and store before
retrying any command that used -Apply.
.EXAMPLE
.\scripts\transfer.ps1 -Action source-check -Source C:\Projects\hometown-3080 -PythonExecutable $Python

Check a stopped source's portable inventory and SQLite without connecting the
store. This does not scan credentials or approve a snapshot. Run prepare with
the original store before transferring.
All actions accept an explicit Python 3.10+ path to bypass automatic discovery.
.EXAMPLE
.\scripts\transfer.ps1 -Action prepare -Source C:\Projects\hometown-3080 -Store E:\HometownXR-store

Scan the source and verify its current snapshot without publishing it. Exit
code 1 means the handoff is not ready, for example if the original store is
disconnected. Preparation never starts a transfer.
.EXAMPLE
.\scripts\transfer.ps1 -Action prepare -Store E:\HometownXR-store -SnapshotReceipt C:\Private\hometown-snapshot.json

Write a new private receipt only after the configured source and its original
store snapshot verify. The receipt is outside the project and snapshot store.
.EXAMPLE
.\scripts\transfer.ps1 -Action import -Store E:\HometownXR-store -Destination C:\Projects\hometown-resume -SnapshotReceipt C:\Private\hometown-snapshot.json

Preview restoration of the same store and snapshot verified in the receipt.
Only repeat with -Apply after approving the restore. -ExpectedSha256 remains
available for older handoffs; the two options are mutually exclusive.
#>
param(
    [ValidateSet("source-check", "prepare", "export", "import", "verify", "status", "check")]
    [string]$Action = "status",
    [string]$Store,
    [string]$Destination,
    [string]$Path,
    [string]$Source,
    [string]$ExpectedSha256,
    [string]$SnapshotReceipt,
    [switch]$Apply,
    [string]$PythonExecutable
)

$ErrorActionPreference = "Stop"
foreach ($Name in @("Store", "Destination", "Path", "Source", "ExpectedSha256", "SnapshotReceipt")) {
    if ($PSBoundParameters.ContainsKey($Name) -and [string]::IsNullOrWhiteSpace($PSBoundParameters[$Name])) {
        throw "$Name must not be blank."
    }
}
if ($Store -and $Action -notin @("prepare", "export", "import", "status")) {
    throw "Store is valid only with prepare, export, import, or status."
}
if ($Source -and $Action -notin @("prepare", "source-check")) {
    throw "Source is valid only with prepare or source-check."
}
if ($ExpectedSha256 -and $Action -ne "import") {
    throw "ExpectedSha256 is valid only with import."
}
if ($SnapshotReceipt -and $Action -notin @("prepare", "import")) {
    throw "SnapshotReceipt is valid only with prepare or import."
}
if ($SnapshotReceipt -and $ExpectedSha256) {
    throw "Choose SnapshotReceipt or ExpectedSha256, not both."
}
if ($ExpectedSha256 -and $ExpectedSha256 -cnotmatch '^[a-fA-F0-9]{64}$') {
    throw "ExpectedSha256 must contain exactly 64 hexadecimal digits."
}
if ($Destination -and $Action -ne "import") {
    throw "Destination is valid only with import."
}
if ($Path -and $Action -ne "verify") {
    throw "Path is valid only with verify."
}
if ($Action -eq "import" -and (-not $Store -or -not $Destination)) {
    throw "Import requires -Store and -Destination (a new, nonexistent directory)."
}
if ($Action -eq "verify" -and -not $Path) {
    throw "Verify requires -Path."
}
if ($Apply -and $Action -notin @("export", "import")) {
    throw "Apply is valid only with export or import."
}
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$PrefixArguments = @()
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
        throw "Pass -PythonExecutable for Python 3.10+. No GPU environment is required."
    }
    $Python = $Launcher.Source
    if ($Launcher.Name -in @("py", "py.exe")) { $PrefixArguments = @("-3") }
}
$Arguments = @("-B", "-s", "-E", (Join-Path $Root "portable_transfer.py"), "transfer", $Action)
if ($Store) { $Arguments += @("--store", $Store) }
if ($Destination) { $Arguments += @("--destination", $Destination) }
if ($Path) { $Arguments += @("--path", $Path) }
if ($Source) { $Arguments += @("--source", $Source) }
if ($ExpectedSha256) { $Arguments += @("--expected-sha256", $ExpectedSha256) }
if ($SnapshotReceipt) { $Arguments += @("--snapshot-receipt", $SnapshotReceipt) }
if ($Apply) { $Arguments += "--yes" }
Push-Location $Root
try {
    # Wait for native stdout without buffering the progress stream on stderr.
    $Report = & $Python @PrefixArguments @Arguments | Out-String
    $Code = $LASTEXITCODE
}
finally {
    Pop-Location
}
if ($null -eq $Code -or ($Code -eq 0 -and [string]::IsNullOrWhiteSpace($Report))) {
    throw "No transfer report received. Check the source and destination before retrying."
}
if ($Report) { $Report.TrimEnd() }
exit $Code
