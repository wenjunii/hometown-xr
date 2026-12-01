<#
.SYNOPSIS
Build a verified, review-only code ZIP without exporting a data snapshot.
.EXAMPLE
.\scripts\review-kit.ps1 -Commit $Commit -Archive C:\Private\hometown-review-only.zip
#>
param(
    [Parameter(Mandatory)]
    [string]$Commit,
    [Parameter(Mandatory)]
    [string]$Archive,
    [string[]]$RequireAncestor = @()
)

$ErrorActionPreference = "Stop"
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
        throw "Python 3.10+ and Git are required; no GPU environment is needed."
    }
}
$Arguments = @("-B", (Join-Path $Root "review_kit.py"), "--commit", $Commit, "--archive", $Archive)
foreach ($Ancestor in $RequireAncestor) {
    $Arguments += @("--require-ancestor", $Ancestor)
}
& $Python @Prefix @Arguments
exit $LASTEXITCODE
