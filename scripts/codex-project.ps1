<#
.SYNOPSIS
Check this checkout's Codex preferences, or create a missing config with -Apply.
.EXAMPLE
.\scripts\codex-project.ps1 -Apply -PythonExecutable C:\Python311\python.exe

Requires Python 3.11+. Does not start Codex, run setup or touch the extractor.
#>
param(
    [switch]$Apply,
    [string]$PythonExecutable
)

$ErrorActionPreference = "Stop"
$Python = Join-Path (Split-Path -Parent $PSScriptRoot) ".venv\Scripts\python.exe"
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
    if (-not $Launcher) { throw "Pass -PythonExecutable for Python 3.11 or newer." }
    $Python = $Launcher.Source
    if ($Launcher.Name -in @("py", "py.exe")) { $Prefix = @("-3") }
}
$Arguments = @("-I", "-B", (Join-Path $PSScriptRoot "codex_project.py"))
if ($Apply) { $Arguments += "--apply" }
$Report = & $Python @Prefix @Arguments | Out-String
$Code = $LASTEXITCODE
if ($null -eq $Code -or ($Code -eq 0 -and [string]::IsNullOrWhiteSpace($Report))) {
    throw "No Codex settings report received. Run scripts/codex_project.py directly with Python 3.11+."
}
if ($Report) { $Report.TrimEnd() }
exit $Code
