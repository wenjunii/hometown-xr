<#
.SYNOPSIS
Inspect, enrich, export, or review stories from accepted source passages.
.DESCRIPTION
Quality reads existing structured exports and review decisions without
restoring story packs, changing labels, or rewriting source text. Serve uses
port 8771 by default. With -ContextReport, it compares a saved preview offline,
with normal review and export writes disabled. ApprovalDirectory opts into
separate private decisions and recovered exports. PythonExecutable can reuse
an existing project environment from a code-only checkout. Relative review
paths are resolved from the directory where you invoke this script.
Save reports and reading copies in an existing private folder outside Git.
.EXAMPLE
.\scripts\stories.ps1 -Action quality -Language en -Issue insufficient_context -Limit 20

Show a read-only queue for English excerpts with insufficient context.
.EXAMPLE
.\scripts\stories.ps1 -Action context-preview -Limit 35 -FetchLimit 5 -Report C:\Private\context-preview.json

Check five exact archived captures and write a new private review report.
Does not expand saved stories, run an LLM, or change filter decisions.
.EXAMPLE
.\scripts\stories.ps1 -Action context-preview -Limit 35 -ResumeReport C:\Private\first.json -FetchLimit $FailedIds.Count -FetchStoryId $FailedIds -FallbackLimit 1 -Report C:\Private\retry.json

Retry queued story IDs from a prior private report and allow one bounded
recorded WET scan. See the README for loading the IDs.
.EXAMPLE
.\scripts\stories.ps1 -Action serve -ContextReport 'C:\Private\context-preview.json' -OpenBrowser

Compare saved and recovered excerpts locally without downloading or saving reviews.
.EXAMPLE
.\scripts\stories.ps1 -Action context-preview -IncludeGaps -Limit 100 -ResumeReport C:\Private\first.json -FetchLimit 5 -AlternateCaptures -Report C:\Private\second.json

Resume checked rows and allow only other recorded dates of the identical URL.
.EXAMPLE
.\scripts\stories.ps1 -Action context-preview -IncludeGaps -Limit 100 -FullExport $Full -WarcDirectory $Warcs -Report C:\Private\review.json -ReadingCopy C:\Private\draft.md

Check local primary captures offline and write an unapproved reading copy.
Use a positive FetchLimit to allow missing ranges to be retrieved. Optional
RetryRounds 1 or 2 adds bounded foreground retries for transient failures.
.EXAMPLE
.\scripts\stories.ps1 -Action context-preview -IncludeGaps -Limit 100 -ResumeReport $Previous -Report $NewReport -ReadingCopy $Draft

Recheck a saved preview offline. Use the same story exports and queue options
as the original run, and new filenames for both outputs.
#>
param(
    [ValidateSet(
        "status",
        "plan",
        "enrich",
        "export",
        "stop",
        "failures",
        "retry",
        "report",
        "quality",
        "context-preview",
        "verify",
        "pack",
        "unpack",
        "pack-status",
        "serve",
        "curate",
        "review-export",
        "full-plan",
        "full-status",
        "full-recover",
        "full-export"
    )]
    [string]$Action = "status",

    [string[]]$Crawl,

    [string[]]$Source,

    [string[]]$Category,

    [string]$Month,

    [string]$Export,

    [string]$ShortExport,

    [string]$Reviews,

    [string]$Language,

    [string]$Issue,

    [ValidateRange(0, 10)]
    [int]$FetchLimit = 0,

    [string[]]$FetchStoryId,

    [ValidateRange(0, 2)]
    [int]$FallbackLimit = 0,

    [string]$Report,
    [ValidateNotNullOrEmpty()]
    [string]$ReadingCopy,

    [string[]]$ResumeReport,
    [ValidateNotNullOrEmpty()]
    [string]$FullExport,
    [ValidateNotNullOrEmpty()]
    [string]$WarcDirectory,
    [ValidateRange(0, 2)]
    [int]$RetryRounds = 0,
    [switch]$IncludeGaps,
    [switch]$AlternateCaptures,

    [ValidateNotNullOrEmpty()]
    [string]$ContextReport,

    [ValidateNotNullOrEmpty()]
    [string]$ApprovalDirectory,

    [ValidateRange(0, 2147483647)]
    [int]$Offset = 0,

    [ValidateRange(1, 1000000)]
    [int]$Limit = 10,

    [switch]$All,

    [switch]$Apply,

    [switch]$IncludeShort,

    [switch]$Replace,

    [string]$BindHost = "127.0.0.1",

    [ValidateRange(1, 65535)]
    [int]$Port = 8771,

    [switch]$OpenBrowser,

    [switch]$NoWorkstationGuard,

    [ValidateRange(0, 64)]
    [int]$NearDistance = 3,

    [ValidateScript({
        $ParsedWorkers = 0
        if (
            $_ -eq "auto" -or
            ([int]::TryParse($_, [ref]$ParsedWorkers) -and
                $ParsedWorkers -ge 1 -and
                $ParsedWorkers -le 16)
        ) {
            return $true
        }
        throw "Workers must be 'auto' or an integer from 1 through 16."
    })]
    [string]$Workers = "auto",

    [string]$PythonExecutable
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$LockPath = Join-Path $Root "data\.crawler.lock"
$StopPath = Join-Path $Root "data\.story-stop-request.json"
$ContextComparison = $Action -eq "serve" -and $ContextReport
if ($ApprovalDirectory -and -not $ContextComparison) {
    throw "ApprovalDirectory requires -Action serve with -ContextReport."
}
$ReadOnlyStoryAction = $Action -in @("quality", "context-preview") -or $ContextComparison
if ($ContextReport -and $Action -ne "serve") {
    throw "ContextReport is valid only with -Action serve."
}
if ($PSBoundParameters.ContainsKey("PythonExecutable")) {
    if (-not $ReadOnlyStoryAction) {
        throw "PythonExecutable is valid only with -Action quality, -Action context-preview, or -Action serve with -ContextReport."
    }
    if ([string]::IsNullOrWhiteSpace($PythonExecutable) -or
        -not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {
        throw "PythonExecutable must point to an existing project Python executable."
    }
    $Python = (Resolve-Path -LiteralPath $PythonExecutable).ProviderPath
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    if ($ReadOnlyStoryAction) {
        throw "Virtual environment is missing. Pass -PythonExecutable from an existing project environment."
    }
    throw "Virtual environment is missing. Run .\scripts\setup.ps1 first."
}
if ($Action -in @("enrich", "full-recover") -and -not $Apply) {
    throw "$Action downloads Common Crawl source data; pass -Apply after reviewing the plan."
}
if ($Apply -and $Action -notin @("enrich", "retry", "full-recover")) {
    throw "Apply is valid only with -Action enrich, retry, or full-recover."
}
if ($IncludeShort -and $Action -ne "export") {
    throw "IncludeShort is valid only with -Action export."
}
if ($Replace -and $Action -ne "unpack") {
    throw "Replace is valid only with -Action unpack."
}
if (
    (
        $PSBoundParameters.ContainsKey("BindHost") -or
        $PSBoundParameters.ContainsKey("Port") -or
        $OpenBrowser
    ) -and
    $Action -ne "serve"
) {
    throw "BindHost, Port, and OpenBrowser are valid only with -Action serve."
}
if ($PSBoundParameters.ContainsKey("Workers") -and $Action -notin @("enrich", "full-recover")) {
    throw "Workers is valid only with -Action enrich or full-recover."
}
if ($PSBoundParameters.ContainsKey("NearDistance") -and $Action -ne "curate") {
    throw "NearDistance is valid only with -Action curate."
}
if ($NoWorkstationGuard -and $Action -notin @("enrich", "full-recover")) {
    throw "NoWorkstationGuard is valid only with -Action enrich or full-recover."
}
if ($Category -and $Action -ne "retry") {
    throw "Category is valid only with -Action retry."
}
if (
    $PSBoundParameters.ContainsKey("Limit") -and
    $Action -notin @("status", "plan", "enrich", "failures", "quality", "context-preview", "full-plan", "full-status", "full-recover")
) {
    throw "Limit is not valid with Action $Action."
}
if (($Export -or $ShortExport -or $Reviews) -and -not $ReadOnlyStoryAction) {
    throw "Export, ShortExport, and Reviews require quality, context-preview, or serve with ContextReport."
}
if (($Language -or $PSBoundParameters.ContainsKey("Offset")) -and $Action -notin @("quality", "context-preview")) {
    throw "Language and Offset require quality or context-preview."
}
if ($Issue -and $Action -ne "quality") {
    throw "Issue is valid only with -Action quality."
}
if (
    ($PSBoundParameters.ContainsKey("FetchLimit") -or $FetchStoryId -or
        $PSBoundParameters.ContainsKey("FallbackLimit") -or $Report -or
        $ResumeReport -or $IncludeGaps -or $AlternateCaptures -or $FullExport -or
        $WarcDirectory -or $ReadingCopy -or $PSBoundParameters.ContainsKey("RetryRounds")) -and $Action -ne "context-preview"
) {
    throw "Fetch, fallback, report and recovery options require -Action context-preview."
}
if ($Action -eq "context-preview") {
    if ($FetchStoryId -and $FetchLimit -eq 0) {
        throw "FetchStoryId requires a positive FetchLimit."
    }
    if ($FallbackLimit -gt $FetchLimit) {
        throw "FallbackLimit cannot exceed FetchLimit."
    }
    if ($RetryRounds -and -not $FetchLimit) {
        throw "RetryRounds requires a positive FetchLimit."
    }
    if ($WarcDirectory -and -not $FullExport) {
        throw "WarcDirectory requires FullExport."
    }
    if ($FullExport -and ($AlternateCaptures -or $FallbackLimit)) {
        throw "FullExport checks primary WARC ranges only. Omit AlternateCaptures and FallbackLimit."
    }
    if ($ReadingCopy -and -not $Report) {
        throw "ReadingCopy requires Report in the same private directory outside Git."
    }
}
if ($All -and ($Crawl -or $Source)) {
    throw "All cannot be combined with Crawl or Source."
}
if (
    ($All -or $Crawl -or $Source) -and
    $Action -notin @("status", "plan", "enrich", "retry", "full-plan", "full-status", "full-recover")
) {
    throw "All, Crawl, and Source are not valid with Action $Action."
}
if (($Crawl -or $Source) -and $Action -like "full-*") {
    throw "Crawl and Source are not valid with full-source actions; use Month."
}
if ($Action -like "full-*" -and -not $Month) {
    throw "Month is required for full-source actions and must use YYYY-MM."
}
if ($Month -and $Action -notlike "full-*") {
    throw "Month is valid only with a full-source action."
}
if ($Action -eq "full-recover" -and $Workers -eq "auto") {
    throw "Full-source recovery Workers must be an integer from 1 through 8."
}
if ($Action -eq "full-recover" -and [int]$Workers -gt 8) {
    throw "Full-source recovery Workers must be an integer from 1 through 8."
}
if ($Action -eq "retry" -and -not ($All -or $Crawl -or $Source -or $Category)) {
    throw "Retry requires All, Crawl, Source, or Category."
}

if ($Action -in @("enrich", "full-recover") -and -not ("HometownXrStoryCtrlC" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.IO;

public static class HometownXrStoryCtrlC
{
    private static string stopPath;
    private static string runToken;
    private static bool installed;

    public static bool StopRequested { get; private set; }

    public static void Install(string requestPath, string currentRunToken)
    {
        stopPath = requestPath;
        runToken = currentRunToken;
        StopRequested = false;
        if (!installed)
        {
            Console.CancelKeyPress += Handle;
            installed = true;
        }
    }

    public static void Remove()
    {
        if (installed)
        {
            Console.CancelKeyPress -= Handle;
            installed = false;
        }
    }

    private static void Handle(object sender, ConsoleCancelEventArgs eventArgs)
    {
        eventArgs.Cancel = true;
        if (StopRequested)
        {
            Console.Error.WriteLine(
                "A graceful shutdown is already pending; please wait for the final summary."
            );
            return;
        }

        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(stopPath));
            File.WriteAllText(
                stopPath,
                "{\"run_token\":\"" + runToken + "\"}"
            );
            StopRequested = true;
            Console.Error.WriteLine(
                "Ctrl+C received. Graceful shutdown requested; waiting for active sources..."
            );
        }
        catch (Exception error)
        {
            Console.Error.WriteLine("Could not write the shutdown request: " + error.Message);
        }
    }
}
"@
}

# Resolve private paths before Push-Location. Reports and review ledgers may
# not exist yet, so Resolve-Path would reject legitimate new destinations.
if ($ReadOnlyStoryAction) {
    $Paths = $ExecutionContext.SessionState.Path
    if ($Export) { $Export = $Paths.GetUnresolvedProviderPathFromPSPath($Export) }
    if ($ShortExport) { $ShortExport = $Paths.GetUnresolvedProviderPathFromPSPath($ShortExport) }
    if ($Reviews) { $Reviews = $Paths.GetUnresolvedProviderPathFromPSPath($Reviews) }
    if ($Report) { $Report = $Paths.GetUnresolvedProviderPathFromPSPath($Report) }
    if ($ReadingCopy) { $ReadingCopy = $Paths.GetUnresolvedProviderPathFromPSPath($ReadingCopy) }
    if ($FullExport) { $FullExport = $Paths.GetUnresolvedProviderPathFromPSPath($FullExport) }
    if ($WarcDirectory) { $WarcDirectory = $Paths.GetUnresolvedProviderPathFromPSPath($WarcDirectory) }
    if ($ContextReport) { $ContextReport = $Paths.GetUnresolvedProviderPathFromPSPath($ContextReport) }
    if ($ApprovalDirectory) { $ApprovalDirectory = $Paths.GetUnresolvedProviderPathFromPSPath($ApprovalDirectory) }
    $ResumeReport = @(foreach ($Previous in $ResumeReport) {
        $Paths.GetUnresolvedProviderPathFromPSPath($Previous)
    })
}

$Arguments = @((Join-Path $Root "main.py"), "stories", $Action)
if ($Action -in @("status", "plan", "enrich")) {
    if ($All) {
        $Arguments += "--all"
    }
    else {
        $Arguments += @("--limit", $Limit)
    }
    foreach ($CrawlId in $Crawl) {
        $Arguments += @("--crawl", $CrawlId)
    }
    foreach ($SourceFile in $Source) {
        $Arguments += @("--source", $SourceFile)
    }
}
if ($Action -in @("full-plan", "full-status", "full-recover")) {
    $Arguments += @("--month", $Month)
    if ($All) {
        $Arguments += "--all"
    }
    else {
        $Arguments += @("--limit", $Limit)
    }
}
if ($Action -eq "full-export") {
    $Arguments += @("--month", $Month)
}
if ($Action -eq "failures") {
    $Arguments += @("--limit", $Limit)
}
if ($Action -eq "retry") {
    if ($All) {
        $Arguments += "--all"
    }
    foreach ($CrawlId in $Crawl) {
        $Arguments += @("--crawl", $CrawlId)
    }
    foreach ($SourceFile in $Source) {
        $Arguments += @("--source", $SourceFile)
    }
    foreach ($FailureCategory in $Category) {
        $Arguments += @("--category", $FailureCategory)
    }
    if ($Apply) {
        $Arguments += "--yes"
    }
}
if ($Action -eq "enrich") {
    $Arguments += @("--yes", "--workers", $Workers)
    if ($NoWorkstationGuard) {
        $Arguments += "--no-workstation-guard"
    }
}
if ($Action -eq "full-recover") {
    $Arguments += @("--yes", "--workers", $Workers)
    if ($NoWorkstationGuard) {
        $Arguments += "--no-workstation-guard"
    }
}
if ($IncludeShort) {
    $Arguments += "--include-short"
}
if ($Replace) {
    $Arguments += "--replace"
}
if ($Action -eq "serve") {
    $Arguments += @("--host", $BindHost, "--port", $Port)
    if ($OpenBrowser) {
        $Arguments += "--open-browser"
    }
    if ($ContextComparison) {
        $Arguments = @("-B") + $Arguments + @("--context-report", $ContextReport)
        if ($ApprovalDirectory) { $Arguments += @("--approval-dir", $ApprovalDirectory) }
        if ($Export) { $Arguments += @("--export", $Export) }
        if ($ShortExport) { $Arguments += @("--short-export", $ShortExport) }
        if ($Reviews) { $Arguments += @("--reviews", $Reviews) }
    }
}
if ($Action -eq "curate") {
    $Arguments += @("--near-distance", $NearDistance)
}
if ($Action -in @("quality", "context-preview")) {
    $Arguments = @("-B") + $Arguments + @("--limit", $Limit, "--offset", $Offset)
    foreach ($Item in @{
        export = $Export
        "short-export" = $ShortExport
        reviews = $Reviews
        language = $Language
        issue = $Issue
    }.GetEnumerator()) {
        if (-not [string]::IsNullOrWhiteSpace($Item.Value)) {
            $Arguments += @("--$($Item.Key)", $Item.Value)
        }
    }
    if ($Action -eq "context-preview") {
        $Arguments += @("--fetch-limit", $FetchLimit, "--fallback-limit", $FallbackLimit)
        foreach ($StoryId in $FetchStoryId) { $Arguments += @("--fetch-story-id", $StoryId) }
        if ($Report) { $Arguments += @("--report", $Report) }
        if ($ReadingCopy) { $Arguments += @("--reading-copy", $ReadingCopy) }
        foreach ($Previous in $ResumeReport) { $Arguments += @("--resume-report", $Previous) }
        if ($IncludeGaps) { $Arguments += "--include-gaps" }
        if ($AlternateCaptures) { $Arguments += "--alternate-captures" }
        if ($FullExport) { $Arguments += @("--full-export", $FullExport) }
        if ($WarcDirectory) { $Arguments += @("--warc-directory", $WarcDirectory) }
        if ($RetryRounds) { $Arguments += @("--retry-rounds", $RetryRounds) }
    }
}
Push-Location $Root
$ForwarderInstalled = $false
$RunTokenWasSet = $null -ne $env:HOMETOWN_XR_STORY_RUN_TOKEN
$PreviousRunToken = $env:HOMETOWN_XR_STORY_RUN_TOKEN
$ExitCode = 0
try {
    if ($Action -in @("enrich", "full-recover")) {
        $env:HOMETOWN_XR_STORY_RUN_TOKEN = [Guid]::NewGuid().ToString("N")
        [HometownXrStoryCtrlC]::Install($StopPath, $env:HOMETOWN_XR_STORY_RUN_TOKEN)
        $ForwarderInstalled = $true
    }
    if ($Action -in @("quality", "context-preview")) {
        $OutputReport = & $Python @Arguments | Out-String
        $ExitCode = $LASTEXITCODE
        if ($null -eq $ExitCode -or ($ExitCode -eq 0 -and [string]::IsNullOrWhiteSpace($OutputReport))) {
            throw "No $Action report received."
        }
        if ($OutputReport) { $OutputReport.TrimEnd() }
    }
    else {
        & $Python @Arguments
        $ExitCode = $LASTEXITCODE
    }
    if (
        $Action -in @("enrich", "full-recover") -and
        [HometownXrStoryCtrlC]::StopRequested -and
        (Test-Path -LiteralPath $LockPath)
    ) {
        Write-Host "Waiting for the story workers to release the checkpoint lock..."
        $WaitSeconds = 0
        while ((Test-Path -LiteralPath $LockPath) -and $WaitSeconds -lt 600) {
            Start-Sleep -Seconds 1
            $WaitSeconds += 1
            if ($WaitSeconds % 10 -eq 0) {
                Write-Host "Still stopping safely ($WaitSeconds seconds)..."
            }
        }
        if (Test-Path -LiteralPath $LockPath) {
            Write-Warning (
                "The crawler lock still exists after 10 minutes. " +
                "Run .\scripts\stories.ps1 -Action status before restarting."
            )
            $ExitCode = 1
        }
    }
}
finally {
    if ($ForwarderInstalled) {
        [HometownXrStoryCtrlC]::Remove()
    }
    if ($RunTokenWasSet) {
        $env:HOMETOWN_XR_STORY_RUN_TOKEN = $PreviousRunToken
    }
    else {
        [Environment]::SetEnvironmentVariable(
            "HOMETOWN_XR_STORY_RUN_TOKEN",
            $null,
            "Process"
        )
    }
    Pop-Location
}
exit $ExitCode
