# Hometown XR Common Crawl Extractor

A resumable multilingual pipeline for finding first-person stories about home,
hometown, childhood, roots, migration, and belonging in Common Crawl data.

Canonical repository: [wenjunii/hometown-xr](https://github.com/wenjunii/hometown-xr)

This branch is the combined security/runtime and local-handoff candidate. Keep
it in an isolated checkout until the existing model-migration gate passes.
Green CI is not approval to replace a production environment or merge the
candidate without the required human evaluation and 4090/5090 measurements.

For existing extractions, [recover original gaps](#recover-original-gaps),
[reopen a private batch offline](#reopen-a-batch-offline), or start
[human filter evaluation](#evaluation). Use [the handoff comparison](#check-for-drift)
before taking a prepared kit to another PC. GitHub sync covers code, tests,
scripts and documentation only. Keep private reports and decisions outside Git.

## Prepared GPU Validation

**Historical kit only.** The December 28 dependency change removes Pillow
and upgrades Transformers. The November kit and `validate-gpu.ps1` still
point to the older runtime. The updated launcher permits preview but blocks
`-Apply` for this pin. Do not run old copies to install it. Preserve the
evidence and prepare a new pinned validation checkout for each GPU before
considering rollout.

The 2026-11-10 validation kit pins runtime commit
[`430a82aa`](https://github.com/wenjunii/hometown-xr/commit/430a82aa88a402df71b337b43ec5f68ac78921ef),
including boto3/botocore 1.43.126 and Ruff 0.17.4. The actual 3080 recheck
matches all 400 FP16 baseline scores and decisions exactly. The five-source,
seven-worker benchmark retains both historical matches with no failures or
restarts. Those November 10 measurements are the 3080 reference.

Actual RTX 5090 validation completed on November 11 at the same runtime pin,
with Python 3.11.9, driver 617.42, and all 56 installed pins matching. All four
live manifest audits passed without exceptions at that time. The 400-sample FP16 comparison
against the 3080 passes the unchanged limits: all threshold decisions agree,
399/400 concept labels agree, and maximum score drift is 0.00097656 (limit
0.005). The same five sources and seven configured workers process 244,996
records in 72.922 seconds, retain both matches and the identical output digest,
and have no failures or pool restarts. The 3080 reference took 131.563 seconds;
single runs with different profiles and network conditions are not an isolated
GPU speedup measurement. These results do not approve production rollout.

The prepared USB keeps the production-data snapshot separate from candidate
validation. Read `HANDOFF-2026-11-10.md` on that drive first. Restore research
data into a new folder; do not run the restored legacy 5090 setup or export a
validation checkout into the production store. The older `53140a01` kit and
evidence are retained as history, not relabeled as the new run.

Keep the original USB kit unchanged. Its reference is
`validation\3080-430a82aa-20261110\`. See the dated
[validation notes](docs/security-runtime-validation.md) and
[local handoff guide](LOCAL_HANDOFF.md). Genuine human/holdout and historical
review, fresh 3080/4090/5090 evidence, review of the combined results,
and owner approval remain required before merging or deploying the
draft candidate. There are still 0/100 human judgments, 0/20 labeled holdout
examples, and 176,012 unknown historical source signatures. Code-only
GitHub updates contain scripts, tests, and these summary measurements; raw
captures, evidence bundles, environments, and research data stay private.

## Prepare a 5090 Handoff

Before moving anything, use a separate code checkout with the maintained
transfer script. Point it at the **production source**, not the isolated GPU
validation checkout. With all writers stopped, check the source even if the
original USB is disconnected:

```powershell
.\scripts\transfer.ps1 -Action source-check -Source 'C:\Projects\hometown-3080'
```

This checks for a stable portable file inventory and runs SQLite `quick_check`
without accessing the store. It stops on an active lease or a pending SQLite
journal. Success does not scan credentials, verify a snapshot, or issue a receipt.
Reconnect the original store and run the full check before transferring:

```powershell
$Source = 'C:\Projects\hometown-3080'
$Store = 'E:\HometownXR-store'
$SnapshotReceipt = 'C:\Private\hometown-snapshot.json'
$Report = .\scripts\transfer.ps1 -Action prepare -Source $Source -Store $Store -SnapshotReceipt $SnapshotReceipt
$Code = $LASTEXITCODE
if (-not $Report) { throw 'No preparation report. Stop before transferring.' }
$Plan = ($Report | Out-String) | ConvertFrom-Json -ErrorAction Stop
if ($Code -ne 0 -or $Plan.ready -ne $true) { throw "Transfer blocked: $($Plan.blocker)" }
$Plan
```

This checks portable source files and SQLite, then verifies the current
archive against the source's recorded store and snapshot. It never exports,
restores, or takes ownership. If the original drive is disconnected, the
report can show a healthy source with `ready: false` (exit code 1). Reconnect
the original store; do not initialize a replacement at the same path.
The optional receipt is written only when `ready: true`. Choose a new file in
an existing private directory outside the project checkouts and store.

When ready to move, use the trusted snapshot receipt on the 5090. Use the
maintained script in a separate code checkout if the USB receiver predates
`-SnapshotReceipt`:

```powershell
$Store = 'E:\HometownXR-store' # Original drive on the 5090
$Destination = 'C:\Projects\hometown-5090-resume' # New directory
$SnapshotReceipt = 'C:\Private\hometown-snapshot.json'
.\scripts\transfer.ps1 -Action import -Store $Store -Destination $Destination -SnapshotReceipt $SnapshotReceipt
# After confirming the preview and approving the restore, repeat with the same receipt and -Apply.
```

If output is missing after `-Apply`, inspect the store and destination before
retrying. A missing report does not prove the operation made no changes.

The receipt pins the store, snapshot, precision, file count, and snapshot
archive SHA-256. An older handoff can still use `-ExpectedSha256` with
`snapshot.sha256` instead. Keep a combined code-only update and its ZIP hash
separate from the private data receipt; one code archive can include multiple
merged updates, but it is not a research snapshot.

Adjust `$Store` for the original drive's letter on the 5090. Preserve the
existing `430a82aa` checkout and evidence as history. Do not reinstall that
retired runtime. Data restore and code review do not approve runtime
replacement. Do not run legacy setup from the restored data snapshot
or use [draft #66](https://github.com/wenjunii/hometown-xr/pull/66) as an update
to the validated environment. See the [handoff guide](LOCAL_HANDOFF.md#prepare-without-transferring)
for readiness and ownership checks.

## Prepare A Code Review ZIP

To combine already committed updates for later review, use Git and Python
3.10+ in the maintained checkout. The builder uses local Git objects only,
so it does not need the backup drive, a GPU environment, or GitHub access.
Supply full commit IDs for the reviewed version and any earlier updates it
must include. Choose a new ZIP in an existing private folder outside the
checkout and the snapshot store:

```powershell
$Commit = '<full reviewed commit ID>'
$Earlier = @('<full commit ID for an earlier update>')
$Zip = 'C:\Private\hometown-review-only.zip'
.\scripts\review-kit.ps1 -Commit $Commit -RequireAncestor $Earlier -Archive $Zip
```

Omit `-RequireAncestor` when reviewing just one version. If a required commit
is missing or not an ancestor, the script stops without creating a ZIP.
The package contains supported source files, scripts, tests, and repository
configuration. It excludes the working tree, Git history, project data,
private evidence, and local environments. Every selected file is checked
against its Git blob and scanned for known credential patterns. Existing
ZIPs are never overwritten.

### Check The ZIP Against Git

On the sending PC, use the maintained checkout and the full commit and
SHA-256 recorded when building the ZIP. This compares the archive with
the pinned Git objects, even if the checkout has moved on.

```powershell
$TrustedHash = '<64 hexadecimal SHA-256 digits from the trusted build report>'
$Checked = .\scripts\review-kit.ps1 -Action verify -CheckGit -Commit $Commit `
  -Archive $Zip -ExpectedSha256 $TrustedHash | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$Checked.verified -or !$Checked.git_files_verified) {
    throw 'Review ZIP does not match the pinned Git files.'
}
$Checked | Select-Object commit, files, bytes, sha256
```

This checks the complete code-only file list, file modes and exact Git
bytes, not local edits or checkout line endings. It fails if the commit
is unavailable locally. It does not download missing objects, extract the
archive, update the ZIP or approve a transfer. Keep the existing ZIP and
trusted pins together as one version. Build a new ZIP to include later edits.

### Verify A Review ZIP Offline

Keep the full commit and SHA-256 from the sender's trusted preparation
record separately from the ZIP. On the receiving PC, start in a trusted
checkout or a separate trusted folder containing `review_kit.py`,
`credential_guard.py` and `scripts\review-kit.ps1`. Do not run a verifier
from the ZIP you are checking.

```powershell
$Commit = '<full commit from the trusted record>'
$TrustedHash = '<64 hexadecimal SHA-256 digits from the trusted record>'
$Zip = 'C:\Private\hometown-review-only.zip'
$Report = .\scripts\review-kit.ps1 -Action verify -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash
if ($LASTEXITCODE -ne 0 -or -not $Report) { throw 'Review ZIP verification failed.' }
$Result = ($Report | Out-String) | ConvertFrom-Json -ErrorAction Stop
if ($Result.verified -ne $true -or $Result.review_only -ne $true -or
    $Result.commit -ne $Commit -or $Result.sha256 -ne $TrustedHash) {
    throw 'Unexpected review report. Do not extract.'
}
$Result
```

If automatic Python selection stalls or finds the wrong installation, add
`-PythonExecutable 'C:\Python311\python.exe'` to the command, using the
actual path to a trusted Python 3.10+ on that PC. The option also works
for `build` and `compare`. For older wrappers or to bypass the launcher
entirely, run the same check directly with the two trusted Python files:

```powershell
$Python = 'C:\Python311\python.exe'  # Replace with the local interpreter path.
$Report = & $Python -B -s -E .\review_kit.py --action verify --commit $Commit `
    --archive $Zip --expected-sha256 $TrustedHash | Out-String
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($Report)) { throw 'Review ZIP verification failed.' }
$Report
```

Keep `| Out-String` on the direct Python command. On Windows this makes
PowerShell wait for the report before checking the exit code. Check the
same fields as above. Use one cumulative ZIP for updates already verified
as ancestors. A later GitHub push does not change a prepared ZIP or its hash.

Without `-CheckGit`, verification uses Python without Git or network access.
It reports `git_files_verified: false` (older detached verifiers omit this
field). It compares the checksum and recorded commit, checks paths and CRCs,
and writes no files. Require exit code zero and `"verified": true` before
opening the ZIP. A matching `Get-FileHash` alone does not check its contents.

Open the verified ZIP in a new review directory. Its checks do not prove
Git ancestry, validate a data snapshot, or approve a runtime. The archive is
**review-only** and must not replace an existing project or environment.

### Check For Drift

On the sending PC, use the maintained **Git checkout**, not the detached
verifier. With the source idle and the trusted ZIP pins above, compare to
the local committed `HEAD` and the commit recorded in the GPU evidence:

```powershell
.\scripts\review-kit.ps1 -Action compare -Commit $Commit -Archive $Zip -ExpectedSha256 $TrustedHash `
  -Source 'C:\Projects\hometown-3080' -ValidationCommit '<full historical GPU evidence commit>'
```

Compare automatically performs the sender's Git check, lists changed
dependency manifests, and compares production code and data to the last
local checkpoint. Interpret the `attention` list as follows:

- `review_zip_outdated`: the pinned and current commits differ in files
  included in the kit. Check `kit.changed_files` and `kit.changed_manifests`.
- `review_zip_pin_differs`: the commits differ, but the packaged files match.
  `kit.same_tree: true` means the entire committed tree is identical (for
  example, a feature commit and its merge). Otherwise only files outside
  the kit differ. Keep using the ZIP's actual commit for verification.
- `uncommitted_code`: the working checkout has unpublished changes in the
  kit's file set. Neither comparison includes those edits in the ZIP.

Even with identical files, a different commit does **not** satisfy an exact
GPU validation pin. Optional compare arguments:

- `-ReviewDirectory @('C:\Private\earlier','C:\Private\current')` checks
  `review.json` candidate counts, the last decision for each story/evidence
  pair in `context-decisions.jsonl`, and whether `annotations.jsonl` differs
  from production. The results follow argument order, without printing text.
  A ledger count does not verify that an approval still applies.
- `-SnapshotReceipt 'C:\Private\snapshot-receipt.json'` compares the recorded
  store, snapshot and precision identifiers against the local checkpoint.

This does not contact GitHub, inspect the actual GPU bundles, transfer private
reviews, or read the USB store. A matching receipt cannot prove the store is
intact or up to date. The [separate store check](LOCAL_HANDOFF.md#prepare-without-transferring)
is still required.

## Local-First Quick Start

GitHub is optional for workstation handoffs. Use a shared folder or external
SSD for verified snapshots; keep GitHub as an optional code mirror. Stop all
project/review writers before transferring, and use only one PC at a time.
In folder mode, `checkpoint.ps1` writes to the configured store, not GitHub.
GitHub may therefore have current code but older research data; receive the
latest verified USB/shared-folder snapshot when moving to another PC.

```powershell
# Current PC: preview, then export code and durable research state.
.\scripts\transfer.ps1 -Action export -Store E:\HometownXR-store
.\scripts\transfer.ps1 -Action export -Store E:\HometownXR-store -Apply

# Other PC: use the receiver shipped on the drive; restore into a NEW directory.
$Snapshot = (Get-Content E:\HometownXR-store\control.json -Raw | ConvertFrom-Json).snapshot_id
& "E:\HometownXR-store\tools\$Snapshot\scripts\transfer.ps1" -Action import -Store E:\HometownXR-store -Destination C:\Projects\hometown-resume -Apply
```

Existing destinations are never overwritten. Credentials, environments, models,
and machine settings stay local. Restored projects select folder ownership and
skip Git/Git LFS during setup. The existing Git-based workflow below remains
available for checkouts that have not opted in. Review the complete
[local handoff guide](LOCAL_HANDOFF.md), including bootstrap, backups, excluded
files, old Git ownership, and offline coordination limits, before switching.
No security exceptions or model-migration gates are relaxed by this mode.

## Optional Code Sync

USB/shared-folder handoffs and GitHub publishing are separate operations.
For an intentional code-only update, work on a `codex/` branch and stage an
explicit list of changed source, test, script, and documentation paths. For
example, for a change limited to these two files:

```powershell
git switch -c codex/my-code-update
git add -- README.md scripts/transfer.ps1
.\scripts\security-check.ps1 -Scope staged
git diff --cached --stat
git commit -m "docs: clarify local transfer workflow"
git push --set-upstream origin HEAD
```

`git push` publishes the selected branch, not the repository homepage. GitHub
shows the `main` README by default; draft-PR changes appear there only after a
reviewed merge. Keep the pending runtime candidate unmerged until its validation
gates pass. A standalone README-only change can use a separate maintenance PR,
without deploying that candidate.

Require a successful exit and a `Credential scan passed` report for the
staged files before committing.
The credential-check script uses the checkout's existing virtual environment,
or installed Python 3.10+ when no environment exists. A code-only checkout does
not need GPU setup or dependency installation just to run this check. The scan
is read-only and fails when findings are reported; do not continue
to commit or push after a failed scan.

Adjust that list to include every related code/test file. Never use `git add -A`
for a code-only sync: the legacy repository still tracks research products.
Do not stage `data/`, snapshot archives, credentials, local handoff settings,
virtual environments, or model caches. Inspect the commit before pushing and
open a pull request; do not bypass branch protection or required security checks.
Changing code after a local handoff requires a fresh verified snapshot before
resuming. Git commits themselves do not update the USB store.

Use `Get-Help .\scripts\security-check.ps1 -Full` for scan scopes and
`Get-Help .\scripts\handoff.ps1 -Full` for Git versus folder handoff examples.
Do not use the full-state handoff/checkpoint workflow for a code-only publish.

## Models

The extractor uses two local machine-learning models:

- `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, pinned to
  revision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, scores text against the
  English and native-language concepts in `concepts.py`.
- FastText `lid.176.bin` identifies language and records prediction confidence.

Neither model is a generative LLM. The crawler does not call OpenAI, Gemini,
Anthropic, or another hosted text-generation API.

Before either model sees text, `ftfy` repairs mojibake, decodes HTML entities,
and normalizes Unicode to NFC. Schema-5 output keeps `raw_paragraph` whenever
that cleanup changes the source and adds a bounded, role-labeled source-context
window, so matching improves without losing provenance.

A versioned local SQLite cache stores sentence embeddings, raw semantic scores,
and raw language predictions by normalized text hash. Model revision, precision,
and concept-anchor version are part of each cache namespace, so stale results
cannot cross a model change. `data/cache/` remains local to each workstation.

### Optional Codex Defaults

For coding work on Hometown XR, the preferred model is **GPT-6.3 Astra**
with **Extra High** reasoning (`xhigh`). This setting is for Codex only.
It does not change the extractor models, call an API, send stories to Codex,
or affect GPU profiles. Running the extractor does not require Codex.

From a trusted checkout on each PC, use Python 3.11+ to check the local
preference. Run the second command only if the status is `missing` and
you want to create it. No packages or GPU setup are required.

```powershell
python -I -B .\scripts\codex_project.py
python -I -B .\scripts\codex_project.py --apply
```

The equivalent PowerShell commands are `.\scripts\codex-project.ps1` and
`.\scripts\codex-project.ps1 -Apply`. Add `-PythonExecutable` with the path
to a trusted interpreter to bypass automatic selection.

The tool checks only `.codex/config.toml` in the checkout containing the
script. `matched` and `created` return 0. `missing` or `different` returns 1.
For `different`, review the existing file and set the two top-level keys
`model = "gpt-6.3-astra"` and `model_reasoning_effort = "xhigh"` manually.
Invalid or unsafe files return 2. Existing settings are never overwritten.
If PowerShell returns no report, run the direct Python check above.

Start a new Codex chat in the trusted checkout and confirm the selection.
The file check does not verify account access or override an explicit chat
selection. [Codex project settings](https://developers.openai.com/codex/config-basic/)
stay local: Git, review ZIPs and workstation snapshots exclude `.codex/`.

## Workstation Safety

The rest of this section describes the original Git mode, not USB mode.
In Git mode, the RTX 3080, RTX 4090, and RTX 5090 PCs share one Git checkpoint. Crawling and
story enrichment acquire an atomic repository-wide workstation lease, renew it
during long work, and retain ownership until a verified checkpoint is pushed.
The checkpoint script releases ownership after confirming the remote commit.
The lease is credential-free JSON in
`refs/notes/hometown-xr-workstation-owner`; it does not alter `main`, create a
CI run, or enter project files. A second PC is blocked while ownership is
active. Expired ownership with uncheckpointed work is still protected; use
`-ForceRecovery` only when that workstation's local work is permanently lost.

Before claiming ownership, the guard fetches the current upstream and requires
a clean, synchronized branch, an exact database/archive digest, and story
fragments that match their portable packs. Inspect this evidence without
changing ownership:

```powershell
.\scripts\workstation.ps1 -Action status -Profile 3080 -IncludePreflight
```

Git LFS stores `data/checkpoints/progress.db.gz`, a deterministic compressed
checkpoint. `data/progress.db` is restored locally by setup/handoff and is
never copied while live.

The original Git checkpoint contains committed durable state needed to resume the
project on another PC: source, tests, documentation, the compressed database
checkpoint, committed output and manifests, deterministic source-context story
packs and exports, human story reviews, bounded evaluation replay, annotations,
and run history. Virtual
environments, downloaded models, caches, live SQLite files, metrics, derived
Parquet datasets, hardware overrides, and credential-like files remain local
because they are unsafe to copy or can be recreated deterministically.
`scripts\checkpoint.ps1` scans staged filenames and contents before every
commit. Credential-like files are unstaged and the checkpoint stops, even if a
local ignore rule is accidentally removed.

Run the same guard at any time:

```powershell
.\scripts\security-check.ps1
```

The default scans tracked and non-ignored worktree files without printing
secret values. Use `-Scope staged` to inspect exactly what is staged or
`-Scope tracked` to inspect repository files. GitHub Actions repeats the tracked
scan on main pushes and pull requests. Keep credentials outside this repository;
the scanner is a final guard, not a password manager.

Before switching machines in the original Git mode:

1. Press `Ctrl+C` once and wait for the final summary.
2. Confirm `data/.crawler.lock` is gone.
3. Run `scripts\checkpoint.ps1` on the old PC to verify, compact, commit, and push.
4. Run `scripts\handoff.ps1 -Direction pull -Profile <GPU>` on the new PC.
5. Resume only after the receive command passes its environment and output checks.

See [HANDOFF.md](HANDOFF.md) for the exact commands.

The normal 3080 receive/run/send cycle is:

```powershell
.\scripts\handoff.ps1 -Direction pull -Profile 3080
.\scripts\run.ps1 -Profile 3080 run --all
# After stopping the crawler cleanly:
.\scripts\checkpoint.ps1 -Message "checkpoint: hand off crawler state"
```

Use `4090` or `5090` in the first two commands on the corresponding PC. The
receive command
requires a clean worktree, performs a fast-forward-only Git pull plus Git LFS
pull, then runs the strict full project-health check. The send command works
from the current non-detached branch, checks that the matching remote branch is
not ahead before checkpointing, and confirms the pushed commit against that
remote branch. Both PCs must use the same branch. Because `main` is protected,
use a shared working branch until its pull request is approved and merged.
Before staging, the send command refreshes the deterministic story exports,
human-selected export, quality report, provenance table, integrity catalog, and
64-file story pack checkpoint from the local source fragments. Use
`-SkipStoryRefresh` only for a code-only checkpoint where the story products
are intentionally unchanged.

## Architecture

One run has seven lightweight CPU parser processes and one inference owner:

```text
WET/ARC sources
    -> bounded CPU download/parse workers
    -> versioned entity/encoding normalization
    -> eligible-paragraph funnel counters
    -> multilingual keyword prefilter
       -> deterministic pre-keyword shadow sample
    -> bounded candidate queue
    -> hard-boilerplate prefilter
    -> versioned score/embedding cache
    -> one shared sentence-transformer on the GPU
    -> FastText language detection
    -> precise seed plus bounded source-context expansion
    -> source-scoped staged output
    -> atomic shard + manifest commit
    -> filter-signed SQLite checkpoint completion
```

The semantic model is loaded once, not once per worker. The process pool and
GPU service are reused across crawls. Queue backpressure keeps RAM bounded when
the CPU workers are faster than inference. Repeated text bypasses model encoding,
and hard navigation, policy, form, lyric, and repetitive-text negatives are
rejected before GPU work without changing which records can pass.

Each source has a SQLite lease. Interrupted sources return to `pending`, hard
crashes are recovered after the lease timeout, and failed sources retry with
exponential backoff plus deterministic jitter. Repeated 429/503 pressure opens
a parent-level circuit cooldown shared by all parser submissions. The parser
pool is recycled after a bounded amount of work or excessive worker RAM, while
attempt-exhausted sources remain quarantined for operator review. A terminated
process pool discards staged transactions, releases affected claims without
consuming an attempt, restarts, and retries them in the same run. Metrics sample
queue depth, active parsers, pending candidates, throttle limits, cooldowns, and
GPU-input idle/ready time so low utilization can be attributed to download,
parsing, batching, or inference pressure. Output becomes
visible only after an entire source is successfully parsed and filtered.

## Quick Start

Requirements:

- Windows 10 or 11
- 64-bit Python 3.11 or 3.12 (setup prefers 3.11)
- Git and Git LFS
- NVIDIA driver compatible with the profile's PyTorch CUDA runtime
- RTX 3080, RTX 4090, or RTX 5090 GPU

First-time setup on this RTX 3080 PC:

```powershell
git lfs install
git lfs pull
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1 -Profile 3080
```

Use `-Profile 4090` or `-Profile 5090` on the corresponding PC. The proposed
Windows runtime uses PyTorch `2.13.0+cu130`, Sentence Transformers `5.6.1`, and
Transformers `5.25.1` on all three GPUs. Both GPU lock files intentionally pin
the same versions, including transitive Windows runtime dependencies. Add
`-Tune` for a quick hardware benchmark or `-Dev` for the test toolchain.

**Migration candidate, not rollout approval:** the patched stack matched all
400 baseline samples in a local 3080 FP16 check. This is not a new three-GPU
evidence bundle. Human evaluation, historical review and fresh real-source
benchmarks on the same candidate commit are still required. Use a separate
checkout and environment until the existing migration gate passes. See
[runtime validation and rollout](docs/security-runtime-validation.md).
Do not upgrade the working environment just to clear GitHub alerts.

The text-only runtime does not need [Pillow](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9).
Removing it from the manifests does not remove it from an old environment.
Setup and installed-profile checks reject leftover Pillow; use a clean
`.venv` instead of modifying the working one. The
[Transformers fix](https://github.com/advisories/GHSA-p9cj-vqc4-6qf6) also
requires coordinated Hub, tokenizer and kernel dependencies. Use 64-bit
Python 3.11 or 3.12 and a CUDA 13.0 compatible driver.

Result-sensitive model packages remain excluded from automatic Dependabot
updates. CI checks the profile contract on Python 3.11 and 3.12 on Windows and
Linux. The advisory gate audits `requirements.txt`, both GPU locks, and
`requirements-test.txt`, not just direct model dependencies. The policy in
`.github/dependency-policy.json` has **no vulnerability exceptions**. A new
advisory or missing/skipped package coverage fails the build. Any future
exception must identify exact advisories and have an enforced review deadline;
an exception-free policy does not need an arbitrary expiry date.

The MiniLM model revision, concept anchors, thresholds, and raw-story extraction
are unchanged. Remote model code is disabled, Safetensors weights are required,
and eager attention preserves the previous scoring path. Operators must not
supply arbitrary models, checkpoints, tokenizers, or training configurations.
No generative LLM is introduced. GitHub alerts on the default branch remain
open until the validated changes are merged and GitHub rescans them.

Verify the environment and checkpoint:

```powershell
.\scripts\health.ps1 -Profile 3080 -Full -Strict
```

Start or resume one crawl:

```powershell
.\scripts\run.ps1 -Profile 3080 run --crawl CC-MAIN-2026-12
```

Resume every available crawl:

```powershell
.\scripts\run.ps1 -Profile 3080 run --all
```

The `4090\main.py` and `5090\main.py` commands are compatibility launchers.
They invoke the same root implementation and shared `data/` checkpoint.

## Hardware Profiles

These are the conservative settings tracked in Git:

| Profile | CPU workers | Candidate batch | Inference batch | Encoding batch | Precision |
| --- | ---: | ---: | ---: | ---: | --- |
| `3080` | 7 | 100 | 800 | 128 | FP32 |
| `4090` | 7 | 150 | 1600 | 256 | FP32 |
| `5090` | 7 | 200 | 2400 | 512 | FP32 |

`candidate_batch_size` controls worker-to-parent messages.
`inference_batch_size` combines candidates from multiple sources before one
semantic call. `encoding_batch_size` is the sentence-transformer CUDA batch.

Audit FP16 behavior on a fixed synthetic workload and write an ignored,
machine-local override:

```powershell
.\scripts\benchmark.ps1 -Profile 3080
```

Use `-Quick` for a shorter pass. The benchmark measures FP32 and FP16, checks
maximum score drift and concept agreement on a fixed audit set, and selects
FP16 only when drift stays within the safety bound and throughput improves by
at least five percent. Results are written to
`data/hardware-profile.local.json`; that file is intentionally not synchronized
because all three workstations should keep their own measured settings.

Worker-count tuning uses the same completed Common Crawl sources for every
trial, with cache and evaluation sampling disabled and all output isolated:

```powershell
.\scripts\benchmark.ps1 -Profile 3080 -Real -Crawl CC-MAIN-2014-15 `
  -Sources 5 -WorkerCount 1,4,7
```

The command reports files/hour, MB/s, peak worker RAM, peak VRAM, failures,
pool restarts, and a normalized output digest. It changes no setting by default.
Add `-Apply` only after every source completes and every trial produces the
same normalized match set; then only this PC's ignored worker override changes.

One-run overrides are also available:

```powershell
python main.py run --profile 3080 --workers 7 `
  --candidate-batch-size 100 --inference-batch-size 800 --encoding-batch-size 128 `
  --precision fp32
```

CUDA OOMs automatically halve the active encoding batch and retry. After eight
stable batches, the configured size is restored. Use `--no-adaptive-batching`
or `--no-cache` only for diagnosis.

## Filtering

Each paragraph passes through:

1. Versioned HTML-entity, encoding, and Unicode normalization.
2. A multilingual keyword prefilter from `keywords.py`.
3. A behavior-preserving hard-boilerplate/narrative prefilter.
4. Cached or fresh sentence-transformer similarity against home concepts.
5. A multilingual first-person narrative filter.

CJK, Japanese, Korean, and Thai keywords use substring matching where word
boundaries are unreliable. FastText predictions below the confidence threshold
are stored under `unknown/` with the original confidence.
The narrative ruleset is regression-tested for every language represented in
the keyword catalog. Adjacent Cyrillic markers no longer hide one another, and
the per-form cap permits Vietnamese narratives to reach the configured threshold
without removing the anti-repetition bound.

Every live candidate can contribute to a deterministic local evaluation sample.
Low-rate coverage samples are marked `benchmark` and retain their inclusion
probabilities; decision-boundary samples are marked `tuning`. A deterministic
subset of source files also contributes a small reservoir of paragraphs rejected
before the keyword gate. Those shadow rows make missed-keyword recall visible
without sending the full corpus through the GPU. At checkpoint time, local
candidates merge into the bounded `data/evaluation/replay.jsonl.gz` reservoir
shared by all PCs. Replay compaction preserves representative rows and reserves
space for active-learning rows. Human labels are never synthesized.
An additional bounded two-percent probe retains up to 20 tuning examples per
non-English detected language, improving minority-language review coverage
without changing population-weighted benchmark odds.

Every run records a filter signature over text normalization, the model
revision, thresholds, paragraph bounds, narrative rules, keywords, and concept
anchors. New output, manifests, progress rows, and run history carry the
signature and run ID.

Run metrics now include the full paragraph funnel, accepted-versus-committed
counts, categorized failures, worker peak RAM, GPU peak VRAM, pool restarts and
planned recycles, source cooldowns, throughput, and ETA. `python main.py metrics`
prints a concise operational view; use `--full`, `--history`, or
`--compare-profiles` for deeper inspection.

## Commands

PowerShell launchers provide the recommended workstation workflow and can
resolve the project root regardless of the caller's current directory:

| Script | Purpose |
| --- | --- |
| `.\scripts\codex-project.ps1` | Check optional coding preferences; `-Apply` creates a missing checkout config |
| `.\scripts\setup.ps1 -Profile 3080` | Create/update the runtime and run diagnostics |
| `.\scripts\setup.ps1 -Profile 3080 -Tune -Dev` | Also tune this PC and install development tools |
| `.\scripts\run.ps1 -Profile 3080 run --all` | Start or resume using the selected hardware profile |
| `.\scripts\workstation.ps1 -Action status -Profile 3080 -IncludePreflight` | Inspect shared ownership and prove this PC has current durable state |
| `.\scripts\health.ps1 -Profile 3080 -Full -Strict` | Check runtime, Git, checkpoint, dependencies, filters, evaluation, metrics, and output |
| `.\scripts\maintenance.ps1 -Profile 3080` | Print a read-only prioritized crawl, audit, evaluation, and migration plan |
| `.\scripts\operations.ps1 -Action serve -Profile 3080 -OpenBrowser` | Open the read-only local operations dashboard |
| `.\scripts\benchmark.ps1 -Profile 3080` | Audit FP16 safety and write this PC's local override |
| `.\scripts\benchmark.ps1 -Profile 3080 -Real -Sources 5 -WorkerCount 1,4,7` | Compare worker counts on identical isolated real sources |
| `.\scripts\handoff.ps1 -Direction pull -Profile 3080` | Fast-forward, pull LFS data, and verify the received checkpoint |
| `.\scripts\transfer.ps1 -Action prepare -Source PATH -Store PATH` | Check source and existing snapshot without transferring or taking ownership |
| `.\scripts\security-check.ps1` | Scan local Git candidates for credential paths and content |
| `.\scripts\filter-state.ps1` | Inspect current, stale, and unsigned completed work |
| `.\scripts\audit.ps1` | Plan a deterministic, isolated historical-source audit |
| `.\scripts\audit.ps1 -Action run -Profile 3080 -Apply` | Run the reviewed audit without changing historical state |
| `.\scripts\audit.ps1 -Action evidence -Report PATH` | Validate exactly which crawls an immutable audit report covers |
| `.\scripts\audit.ps1 -Action adopt -Report PATH -Apply` | Archive valid evidence and adopt only covered crawl signatures |
| `.\scripts\evaluation.ps1` | Show annotation balance and the next evaluation action |
| `.\scripts\evaluation.ps1 -Action plan` | Print balanced human-labeling queues without assigning labels |
| `.\scripts\evaluation.ps1 -Action campaign` | Show resumable required-label progress and blocked evidence queues |
| `.\scripts\evaluation.ps1 -Action refill` | Preview deterministic, label-free campaign queue refill |
| `.\scripts\evaluation.ps1 -Action refill -Apply` | Supply every campaign phase without assigning labels |
| `.\scripts\evaluation.ps1 -Action serve -OpenBrowser` | Open the local browser annotation workbench |
| `.\scripts\evaluation.ps1 -Action multilingual` | Report language evidence, anchor gaps, and keyword misses |
| `.\scripts\evaluation.ps1 -Action annotate -Prediction rejected -Limit 25` | Review a focused batch interactively |
| `.\scripts\retry.ps1 -All -Category http_503 -Limit 25 -Apply` | Reset one bounded failure batch after a dry-run report |
| `.\scripts\recovery.ps1 -Action plan -PerCategory 5` | Select a category-balanced failure replay without changing state |
| `.\scripts\recovery.ps1 -Action run -Profile 3080 -PerCategory 5 -Apply` | Replay exact failures in isolated storage and write evidence |
| `.\scripts\evidence.ps1 -Action status` | Show portable model and workload evidence for every GPU profile |
| `.\scripts\evidence.ps1 -Action export -Profile 3080` | Export a credential-free local profile evidence bundle |
| `.\scripts\stories.ps1 -Action plan -Limit 10` | Plan a bounded historical source-context backfill without downloading |
| `.\scripts\stories.ps1 -Action enrich -Limit 10 -Workers 3 -Apply` | Reopen matched sources with bounded parallel story expansion |
| `.\scripts\stories.ps1 -Action enrich -All -Workers auto -Apply` | Adapt story download concurrency to throughput and server pressure |
| `.\scripts\stories.ps1 -Action status -Limit 10` | Show coverage, active sources, throughput, ETA, cooldowns, and quarantines |
| `.\scripts\stories.ps1 -Action failures -Limit 20` | Inspect persistent story-enrichment failures |
| `.\scripts\stories.ps1 -Action retry -All` | Dry-run resetting story cooldowns and quarantines |
| `.\scripts\stories.ps1 -Action retry -Category missing_records -Apply` | Reset only legacy source-record misses after reviewing the dry run |
| `.\scripts\stories.ps1 -Action stop` | Request a graceful story-enrichment stop from another terminal |
| `.\scripts\stories.ps1 -Action export` | Export story-length verbatim source passages |
| `.\scripts\stories.ps1 -Action export -IncludeShort` | Include short source context for diagnostics |
| `.\scripts\stories.ps1 -Action report` | Rebuild the story research-quality report |
| `.\scripts\stories.ps1 -Action verify` | Build and verify the story-fragment checksum catalog |
| `.\scripts\stories.ps1 -Action serve -OpenBrowser` | Search, inspect, and human-review complete source stories locally |
| `.\scripts\stories.ps1 -Action quality -Limit 20` | Read the flagged review queue for saved complete and short excerpts without rebuilding them |
| `.\scripts\stories.ps1 -Action review-export` | Export only stories marked Selected without rewriting source text |
| `.\scripts\stories.ps1 -Action curate` | Rank and cluster exact-source stories without dropping or rewriting them |
| `.\scripts\stories.ps1 -Action pack-status` | Compare local source fragments with the synchronized story packs |
| `.\scripts\stories.ps1 -Action pack` | Rebuild and verify deterministic story packs |
| `.\scripts\stories.ps1 -Action unpack` | Restore missing local source fragments from synchronized packs |
| `.\scripts\stories.ps1 -Action full-plan -Month 2013-12 -All` | Dry-run complete captured-document recovery and show its HTTP-request ceiling |
| `.\scripts\stories.ps1 -Action full-recover -Month 2013-12 -Limit 10 -Workers 3 -Apply` | Recover a reviewed, resumable batch through the Common Crawl index |
| `.\scripts\stories.ps1 -Action full-export -Month 2013-12` | Export full-source narratives and portable structured checkpoints by month |
| `.\scripts\refresh-results.ps1` | Dry-run current filters and rebuild the local canonical dataset |
| `.\scripts\model-validation.ps1 -Action capture -Profile 4090` | Capture an ignored model candidate on that GPU |
| `.\scripts\model-validation.ps1 -Action compare -Profile 4090` | Compare that candidate with the tracked baseline |
| `.\scripts\model-migration.ps1 -Action plan` | Gate model-stack changes on labels, audits, snapshots, and three-GPU benchmarks |
| `.\scripts\dependency-audit.ps1` | Validate profile pins and audit all four pinned manifests |
| `.\scripts\validate-runtime.ps1 -Profile 3080` | Validate the candidate on the actual GPU and export portable evidence without changing tuning |
| `.\scripts\validate-gpu.ps1 -Store E:\HometownXR-store -Profile 4090` | Inspect the historical 430a82aa kit only; not the patched runtime |
| `.\scripts\checkpoint.ps1 -Message "checkpoint: hand off crawler state"` | Verify, compact, commit, push, and confirm a checkpoint |
| `.\scripts\test.ps1` | Run tests, lint, and compilation checks |

The underlying Python CLI remains available directly:

| Command | Purpose |
| --- | --- |
| `python main.py run --crawl ID` | Start or resume one crawl |
| `python main.py run --all` | Process every known crawl |
| `python main.py workstation status --profile 3080 --preflight` | Inspect remote ownership and local checkpoint freshness |
| `python main.py run --all --strategy round-robin --chunk-size 100` | Rotate bounded chunks across old and new crawls |
| `python main.py run --all --strategy yield-aware --chunk-size 100` | Prioritize smoothed high-yield crawls while retaining exploration and coverage |
| `python main.py run --limit 5` | Process at most five ready sources globally |
| `python main.py status` | Show checkpoint progress |
| `python main.py health --profile 3080 --full --strict` | Fail on unsafe runtime, Git, database, dependency, or output state |
| `python main.py maintenance plan --profile 3080` | Build a read-only evidence-based maintenance plan |
| `python main.py operations serve --profile 3080 --open-browser` | Serve the unified read-only operations dashboard |
| `python main.py metrics` | Show concise latest rates, funnel, failures, resources, and ETA |
| `python main.py metrics --history --limit 20` | Show compact recent run history |
| `python main.py metrics --compare-profiles` | Compare aggregate workstation throughput/resources |
| `python main.py doctor --profile 3080` | Check Python, PyTorch, CUDA, and profile |
| `python main.py benchmark --profile 3080` | Benchmark and tune this PC |
| `python main.py benchmark --profile 3080 --real --sources 5 --worker-count 1 --worker-count 7` | Benchmark identical real sources without changing settings |
| `python main.py cache stats` | Inspect the local inference cache |
| `python main.py cache clear` | Rebuild the local inference cache from empty |
| `python main.py retry --all --category http_503 --limit 25` | Retry a deterministic bounded failure category |
| `python main.py failures` | Group failures into HTTP, connection, worker, inference, and output categories |
| `python main.py recovery-campaign plan --per-category 5` | Select exact failed sources for isolated replay |
| `python main.py recovery-campaign evidence --report PATH` | Verify which recovered sources still match current failure state |
| `python main.py recovery-campaign adopt --report PATH --yes` | Archive evidence and reset only verified recovered sources |
| `python main.py recover --minutes 10` | Release expired source leases |
| `python main.py verify-output` | Verify committed shard checksums |
| `python main.py checkpoint` | Verify and compact state for handoff |
| `python main.py filters status` | Compare completed work with the current filter signature |
| `python main.py filters stamp-current --audit-report PATH --yes` | Adopt only crawls proven equivalent by that audit report |
| `python main.py filters reset-stale --crawl ID --limit 100 --yes` | Queue a bounded stale-source recrawl |
| `python main.py database restore` | Restore the local SQLite DB from the shared archive |
| `python main.py database check` | Confirm local SQLite state matches the shared archive |
| `python main.py parquet --dedupe exact` | Build partitioned Parquet output |
| `python main.py stories status --limit 10` | Show completed and pending story-context source fragments |
| `python main.py stories enrich --limit 10 --workers 3 --yes` | Backfill exact historical sources with bounded parallel workers |
| `python main.py stories enrich --all --workers auto --yes` | Use conservative adaptive story-source concurrency |
| `python main.py stories failures --limit 20` | Show durable failure attempts, categories, and retry state |
| `python main.py stories retry --category missing_records --yes` | Reset one reviewed story failure category |
| `python main.py stories stop` | Request a graceful story-enrichment stop from another terminal |
| `python main.py stories export` | Write story-length verbatim source passages |
| `python main.py stories export --include-short` | Include short context in diagnostic exports |
| `python main.py stories report` | Write coverage, quality, diversity, and integrity reports |
| `python main.py stories verify` | Build and verify the fragment checksum catalog |
| `python main.py stories serve --open-browser` | Serve the local searchable story review workbench |
| `python main.py stories review-export` | Export human-selected exact-source stories |
| `python main.py stories curate` | Write deterministic story quality ranks and duplicate clusters |
| `python main.py stories pack-status` | Check local fragment changes against synchronized packs |
| `python main.py stories pack` | Build deterministic synchronized packs |
| `python main.py stories unpack` | Restore missing local fragments from verified packs |
| `python main.py stories full-plan --month 2013-12 --all` | Plan full-source recovery without network access |
| `python main.py stories full-recover --month 2013-12 --limit 10 --workers 3 --yes` | Recover precise indexed WARC captures for one bounded batch |
| `python main.py stories full-export --month 2013-12` | Write full-source Markdown and structured monthly exports |
| `python main.py audit plan --per-crawl 2` | Select matched and zero-match completed sources without changing state |
| `python main.py audit run --per-crawl 2 --profile 3080 --yes` | Run the selection in an isolated database/output tree |
| `python main.py audit evidence --report PATH` | Dry-run evidence validation and eligible crawl adoption |
| `python main.py audit adopt --report PATH --yes` | Archive evidence and stamp only proven-equivalent crawl rows |
| `python main.py evaluation status` | Show sample balance, labels, readiness, and the next action |
| `python main.py evaluation plan` | Build balanced human-labeling steps without synthesizing labels |
| `python main.py evaluation campaign` | Show the guided baseline campaign and missing queues |
| `python main.py evaluation refill` | Preview a deterministic campaign refill without assigning labels |
| `python main.py evaluation refill --yes` | Apply queue roles with explicit selected-evidence provenance |
| `python main.py evaluation sample` | Build a real-text annotation sample |
| `python main.py evaluation annotate` | Label samples interactively |
| `python main.py evaluation annotate --split holdout --quick` | Label a balanced holdout queue with model categories accepted |
| `python main.py evaluation serve --open-browser` | Serve the protected local annotation workbench |
| `python main.py evaluation multilingual` | Write multilingual coverage and keyword-miss diagnostics |
| `python main.py evaluation undo --sample-id ID` | Restore the previous label and annotation metadata |
| `python main.py evaluation report` | Compute precision, recall, F1, and tuning |
| `python main.py model-migration plan` | Show every blocker to a shared model-stack upgrade |
| `python main.py model-migration validate --expected-commit COMMIT` | Exit nonzero until all migration evidence passes for the prepared runtime pin |
| `python main.py evaluation replay` | Compact local decisions into the shared replay reservoir |
| `python main.py model-validation capture --profile 3080` | Capture the tracked semantic-output baseline |
| `python main.py model-validation compare --candidate PATH` | Enforce model-output regression limits |
| `python main.py evidence status` | Inspect synchronized profile evidence completeness |
| `python main.py evidence compare --expected-commit COMMIT` | Compare the three pinned bundles without importing them or writing approval |
| `python main.py evidence import --path PATH --yes` | Validate and install one portable profile bundle |
| `python main.py reset` | Delete output, derivatives, and progress |

Use `recover --minutes 0` only after confirming no crawler is running.

## Operations And Portable Evidence

Open the unified local dashboard on the active workstation:

```powershell
.\scripts\operations.ps1 -Action serve -Profile 3080 -OpenBrowser
```

The dashboard binds to `127.0.0.1:8770` and refreshes crawl, failure,
evaluation, story, Git, and GPU-evidence state every 30 seconds. It does not
start workers, reset failures, or assign labels. Status, health, and planning
read SQLite without creating, restoring, or migrating the local checkpoint.
An older schema is shown as legacy; a missing or unreadable checkpoint is
shown as unavailable rather than as an empty completed crawl. Restore only
as a separate, deliberate operation. Use another `-Port` if 8770 is occupied.

Real workload and model evidence is produced locally, stripped of host names,
absolute paths, source paragraphs, and credentials, then validated before it
enters the synchronized checkpoint:

```powershell
.\scripts\benchmark.ps1 -Profile 3080 -Real -Sources 5 `
  -WorkerCount 1,7 -Apply
.\scripts\model-validation.ps1 -Action capture -Profile 3080
.\scripts\evidence.ps1 -Action export -Profile 3080
.\scripts\evidence.ps1 -Action import `
  -Path .\data\evidence-outbox\profile-evidence-3080.json -Apply
.\scripts\evidence.ps1 -Action status
```

Imported bundles live in
`data/checkpoints/profile-evidence/`, so normal checkpoint and Git handoff
brings the validated evidence to every PC. Content digests, model sample
digests, GPU profile, real-source mode, and output equivalence are checked on
import. Local outbox files stay ignored. These per-file checks and routine
run metrics do not establish that all three GPUs ran the same validation.

For migration evidence, run the prepared pinned validation on each actual
GPU and compare the returned JSON files before any import. Use the full
runtime commit in the handoff receipt, not the branch head. Set each evidence
path to the exact returned bundle or the verified 3080 reference:

```powershell
$Receipt = Get-Content -LiteralPath 'D:\hometown xr backup\PREPARATION-2026-11-10.json' -Raw | ConvertFrom-Json
$Bundles = @{
    ExpectedCommit = $Receipt.candidate.git_commit
    Evidence3080 = 'C:\HometownXR\evidence\profile-evidence-3080.json'
    Evidence4090 = 'C:\HometownXR\evidence\profile-evidence-4090.json'
    Evidence5090 = 'C:\HometownXR\evidence\profile-evidence-5090.json'
}
.\scripts\evidence.ps1 -Action compare @Bundles
.\scripts\maintenance.ps1 -Profile 3080 @Bundles
.\scripts\operations.ps1 -Action status -Profile 3080 @Bundles
```

Omit an evidence path only to use that profile's local checkpoint bundle.
In a code-only checkout without a local `.venv`, add
`-PythonExecutable $CandidatePython` to the compare, maintenance, or
operations command, where `$CandidatePython` is the full path to the Python
executable in an existing Python 3.11/3.12 project environment with the
required dependencies. The scripts use the checkout's own files, not the
checkpoint alongside the borrowed environment. There is no new GPU install.

Comparison verifies every bundle and component pin, the filter signature,
model identity and library versions, the 400-sample CUDA FP16 comparisons,
and the same five source files and output digest from one successful
seven-worker benchmark per GPU. A missing or mismatched bundle makes the
command exit nonzero, with per-profile reasons. Small score differences are
allowed within the existing limits; output digests must agree. This command
does not write checkpoints, evidence imports, or approval.
Operations and maintenance accept the same runtime pin and bundle paths.
Their run metrics are diagnostic; only the strict comparison for the intended
runtime and current filter counts toward verified GPU readiness. No pin or
missing bundles leave verification incomplete.

Use a recovery campaign before manually resetting recurring source failures:

```powershell
.\scripts\recovery.ps1 -Action plan -PerCategory 5
.\scripts\recovery.ps1 -Action run -Profile 3080 -PerCategory 5 -Apply
.\scripts\recovery.ps1 -Action evidence `
  -Report .\data\audits\recovery-campaigns\RUN_ID\recovery-report.json
.\scripts\recovery.ps1 -Action adopt `
  -Report .\data\audits\recovery-campaigns\RUN_ID\recovery-report.json -Apply
```

The replay uses isolated output and a temporary database. Adoption verifies
the current filter signature, original failure category, and error digest,
then returns only successfully replayed sources to `pending`. The recovery
report is archived under `data/checkpoints/recovery-evidence/` for cross-PC
review.

## JSONL Output

Output is gzip-compressed JSON Lines grouped by detected language:

```text
data/
  progress.db                         # local restored working database
  checkpoints/
    progress.db.gz                    # synchronized Git LFS checkpoint
  models/
    lid.176.bin
  output/
    _manifest-catalog.jsonl.gz
    _manifests/
      <new-source-hash>.json
    en/
      <source-hash>_<source-name>.jsonl.gz
    zh/
    unknown/
  stories/
    _catalog.json.gz
    _records/
      <source-hash>.jsonl.gz
    _state/
      failures.jsonl.gz
  exports/
    stories.jsonl.gz
    stories_complete.jsonl.gz
    stories_short.jsonl.gz
    stories_partial.jsonl.gz
    stories_provenance.jsonl.gz
    stories_<language>.md
    story_quality_report.json
    story_quality_report.md
  full_sources/
    _records/                         # ignored local recovery cache
  full_exports/
    2013-12/
      stories_full.jsonl.gz           # portable exact-text recovery checkpoint
      stories_<language>.md
```

Schema version 5 records add bounded story context while retaining versioned
normalized text and the raw source paragraph whenever it changed. Schema-2,
schema-3, and schema-4 records remain supported and do not need rewriting:

```json
{
  "schema_version": 5,
  "record_id": "<sha256>",
  "content_fingerprint": "<sha256>",
  "crawl_id": "CC-MAIN-2026-12",
  "source_file": "crawl-data/.../example.warc.wet.gz",
  "run_id": "20260714T120000Z-ab12cd34",
  "filter_signature": "<sha256>",
  "url": "https://example.org/story",
  "warc_date": "2026-03-01T12:00:00Z",
  "language": "en",
  "language_confidence": 0.9821,
  "paragraph": "I remember the home where I grew up...",
  "raw_paragraph": "I remember the home where I grew up&amp;...",
  "document_id": "<sha256>",
  "paragraph_index": 4,
  "context_before": "The paragraph immediately before...",
  "context_after": "The paragraph immediately after...",
  "matched_keywords": ["home", "grew up"],
  "semantic_score": 0.7312,
  "concept_match": "memories of childhood home",
  "narrative_score": 12,
  "story": {
    "expansion_version": "seed-window-v5",
    "selection_policy": "precise_seed_with_unfiltered_document_context",
    "source_text_mode": "verbatim_extracted_paragraphs",
    "story_length_ready": true,
    "paragraph_count": 5,
    "segment_count": 1,
    "sentence_count": 12,
    "paragraphs": [
      {"paragraph_index": 2, "role": "context_before", "text": "..."},
      {"paragraph_index": 4, "role": "seed", "text": "I remember..."},
      {"paragraph_index": 6, "role": "context_after", "text": "..."}
    ],
    "source_text_sha256": "<sha256>",
    "text": "..."
  }
}
```

Each source with output has a manifest recording shard paths, row counts, byte
sizes, and SHA-256 checksums. During crawling, changed sources write loose
manifests. `main.py checkpoint` merges them into one deterministic compressed
catalog; tombstones safely remove superseded catalog entries. Zero-match
completion remains represented in SQLite rather than hundreds of thousands of
empty manifests.

To apply a stricter filter to existing accepted output and rebuild manifests:

```powershell
python refilter_output.py
python main.py verify-output
```

The operation stages a complete replacement, atomically swaps it into place,
and updates SQLite counts in the same journaled operation.

## Source Story Expansion

The precise semantic, keyword, language, and narrative filters select the seed
paragraph that qualifies the source passage. That accepted paragraph remains
the sole selection authority and is displayed separately in Markdown exports.
Story expansion normally includes up to two preceding and three following
paragraphs from the same source document, bounded by headings, letter
salutations, dangling letter introductions, 12 selected paragraphs, and 12,000
characters. Context paragraphs remain role-labeled in structured data, but they
are not represented as independently passing the filters.

When an accepted paragraph explicitly refers to a relative's death, the
extractor can scan up to 64 earlier paragraphs for the nearest paragraph that
names the same relationship and the loss event. It selects that paragraph plus
up to four following narrative paragraphs, stopping before an embedded letter,
article, or heading. Any gap between that earlier event and the local seed
window is recorded as an omission and displayed explicitly. The excerpts stay
in source order and every selected paragraph remains verbatim source text.

The configured semantic reference is a comparison example used by the embedding
model. It is not a summary of the matched page, and its people, events, or
details must not be assumed to occur in the source. It never replaces, rejects,
or expands the accepted filter paragraph.

Matching and deduplication use normalized text. Human-facing story text instead
preserves the Common Crawl WET/ARC paragraph content and its internal line
breaks. Each paragraph and the combined passage carry a SHA-256 source-text
hash; normalized comparison text is retained separately only when it differs.
This is verbatim text from Common Crawl's extracted-text record, not a
reconstruction of the original webpage HTML. The structured gzip preserves the
exact extracted text; Markdown rendering repairs character encoding and HTML
entities for readability and removes invisible trailing spaces. Story
extraction uses only deterministic paragraph positions, literal relationship
and loss terms, and structural boundaries. No LLM or generative model writes,
selects, paraphrases, summarizes, or completes the story.

Story headings reference the corresponding number in
`matches_<language>.md`; they do not use an independent story sequence.
Repeated crawl captures of the same story are deduplicated, so one heading can
reference multiple matches, such as `Source Story for Matches 1, 2`. The next
story may then reference `Match 52` if that is its actual position in the match
export. Equal-score match ordering is deterministic by capture date and stable
record ID on every workstation.

`story_length_ready` means the source window contains at least 350 normalized
characters and three sentence endings. Normal exports include only these
passages. `-IncludeShort` retains shorter context for diagnostics; it is not
part of the normal story product. The threshold is useful for review, not a
claim that a narrative is artistically or factually complete.

### Full-source recovery for production research

The bounded window remains useful for discovery, but production episodes can
require the rest of the captured source. The separate full-source pass looks up
the exact URL in the named Common Crawl index, selects the capture nearest the
recorded capture timestamp, range-fetches that WARC record, and deterministically
extracts its visible text. It does not ask a model to invent, paraphrase, join,
or finish source material.

Run the read-only plan before downloading:

```powershell
.\scripts\stories.ps1 -Action full-plan -Month 2013-12 -All
```

The reported `network_request_ceiling` is exact for the selected batch: at most
one index lookup and one WARC range request per capture. Then recover in bounded,
resumable batches and export the reviewed month:

```powershell
.\scripts\stories.ps1 -Action full-recover -Month 2013-12 -Limit 10 -Workers 3 -Apply
.\scripts\stories.ps1 -Action full-status -Month 2013-12 -All
.\scripts\stories.ps1 -Action full-export -Month 2013-12
```

Every recovered document has a content hash and one or more seed-linked
narrative units. A unit is marked `likely_complete`, `unknown`, `start_missing`,
`end_missing`, `both_missing`, or `gated_or_preview`; these are conservative
structural findings, not claims about authorship or factual accuracy. Small
documents are preserved whole. Large documents are bounded only at detected
structural boundaries or explicit safety ceilings, and any such boundary is
recorded.

Local per-capture files under `data/full_sources/_records/` are rebuildable and
ignored. The compressed `data/full_exports/<month>/stories_full.jsonl.gz`
contains the exact recovered document, narrative units, hashes, and provenance,
so it is the portable cross-PC checkpoint. A fresh workstation recognizes those
records and does not download them again.

New schema-5 matches receive this context during crawling. Historical
schema-2/3/4 matches can be enriched without recrawling the full corpus:

```powershell
.\scripts\stories.ps1 -Action plan -Limit 10
.\scripts\stories.ps1 -Action enrich -Limit 10 -Apply
.\scripts\stories.ps1 -Action export
```

The backfill downloads only Common Crawl WET/ARC files already named by
accepted matches. Each source commits to its own fragment under
`data/stories/_records/`, so interruption is safe and the next invocation skips
current fragments. Expansion-version changes mark old fragments pending.
Canonical match shards and existing `matches_<language>.md` exports remain
unchanged. The final export deduplicates repeated crawl captures by normalized
story text while retaining every capture and source-text hash in provenance.

Open the local Story Explorer after export:

```powershell
.\scripts\stories.ps1 -Action serve -OpenBrowser
```

Story Explorer defaults to `127.0.0.1:8771`, separate from the Operations
Dashboard (`8770`) and filter evaluation workbench (`8765`). Use `-Port` if
needed. The workbench searches all complete stories by text, language, domain,
keyword, review state, and quality flag. Use **Quality > Needs review** with
**Review > Unreviewed**, or choose a specific issue. It displays the accepted
filter paragraph, semantic reference, exact role-labeled source paragraphs,
and explicit omission boundaries. Mark a
story `Selected`, `Rejected`, or `Unsure`; those human decisions are stored in
`data/stories/reviews.jsonl`. No model assigns review decisions. Export the
selected corpus with:

```powershell
.\scripts\stories.ps1 -Action review-export
```

`stories_reviewed.jsonl.gz` and `stories_reviewed.md` retain the exact extracted
story text plus review metadata. They never paraphrase or generate a story.
Reviewed Markdown marks omitted paragraphs just like the language exports.
Regular exports no longer delete other `stories_*.md` files. Use the returned
`markdown_paths` to identify the languages generated by the current run.

For an offline queue that also includes shorter excerpts, use:

```powershell
.\scripts\stories.ps1 -Action quality -Limit 20
.\scripts\stories.ps1 -Action quality -Language en -Issue insufficient_context -Limit 20 -Offset 20
```

The report reads `stories_complete.jsonl.gz`, the sibling
`stories_short.jsonl.gz` when present, and existing review decisions. Point
`-Export`, `-ShortExport`, and `-Reviews` at saved files to inspect a different
copy. In a code-only checkout, add `-PythonExecutable $CandidatePython` to
reuse an existing environment, as with evidence compare. The queue includes
flagged unreviewed and unsure stories, and shows the
accepted match alongside the verbatim source paragraph. It checks the
contiguous context around the match against the existing length and sentence
minimums, flags gaps of five or more omitted paragraphs, and surfaces likely
boilerplate, non-story content, and unconfirmed match correspondence. Flags
are triage, not judgments. The command never re-extracts, rewrites, removes,
or labels anything. The report can contain original source text; keep it local.

For a small context-recovery pilot, preview candidates before considering any
changes to the saved excerpts:

```powershell
.\scripts\stories.ps1 -Action context-preview -Limit 35
.\scripts\stories.ps1 -Action context-preview -Limit 35 -FetchLimit 5 `
  -Report 'C:\Private\hometown-context-preview.json'
```

The first command only builds the short-context queue. The second checks up
to five exact Common Crawl captures, sampling different crawls first. It
requires the original URL and capture timestamp, and exactly one occurrence
of the full accepted passage after extraction normalization. The proposed
window keeps whole adjoining source paragraphs as extracted, including any
original paragraph breaks within that match. It never selects a different
date or similar-looking passage. Unavailable, ambiguous, or still-short
captures stay unresolved. The report is private and review-only: it does not
replace stories, change filters, or count as human evaluation.
The `-Report` path must be a new file in an existing private directory
outside Git, even without `-ReadingCopy`. This is checked before archive
requests. Relative review paths resolve from the folder where you run
the PowerShell command. Console output can also contain original text.
Pass `-PythonExecutable`, `-Export`, and `-Reviews` as above to preview saved exports
from a separate code checkout.

Open a saved private report in Story Explorer without fetching again:

```powershell
.\scripts\stories.ps1 -Action serve -ContextReport 'C:\Private\hometown-context-preview.json' -OpenBrowser
```

Recovered gaps appear first, followed by other candidates. Compare the saved and recovered source
paragraphs, with the accepted passage highlighted and the exact capture date
and archive type shown. The view keeps failed and unchecked attempts visible;
if a report no longer matches the local story or its recovered text fails the
integrity checks, that excerpt is not displayed. The sibling short export is
included when present. From a separate code checkout, use `-PythonExecutable`,
`-Export`, and optionally `-ShortExport` and `-Reviews` to read the same files
used for the report. **Read full width** switches to the recovered text;
**Compare excerpts** restores the saved version alongside it. Jump to the
match or the first recovered paragraph. Search includes recovered text.
For example, run this from the updated code checkout and
substitute paths on the current PC:

```powershell
$StoryInputs = @{
    ContextReport = 'C:\Private\hometown-context-preview.json'
    Export = 'C:\HometownXR\production\data\exports\stories_complete.jsonl.gz'
    Reviews = 'C:\HometownXR\production\data\stories\reviews.jsonl'
    PythonExecutable = 'C:\HometownXR\validated\.venv\Scripts\python.exe'
}
.\scripts\stories.ps1 -Action serve @StoryInputs -OpenBrowser
```

Only open reports you generated or obtained from a trusted local source. The
comparison checks the saved report against the exports; it does not contact
Common Crawl to independently authenticate the report.

Comparison mode is localhost-only. It never downloads files, restores story
packs or changes saved stories. Without `-ApprovalDirectory` it is read-only.
Stop the server with Ctrl+C. Keep reports and research data off GitHub.

Transient index or range errors get at most one quick retry within the existing
request budget. With a positive `-FetchLimit`, optional `-RetryRounds 1` or
`2` allows additional foreground attempts after 5 and 15 seconds for transient
failures. A 429 or outstanding Retry-After pauses remaining remote work.
No background job is installed. To retry only specific unresolved stories, pass their IDs
from a private report with `-FetchStoryId`. Those IDs must still be in the
selected queue page and fit `-FetchLimit`. Reuse the exports, language, offset,
and limit from the previous preview. For a 35-row preview:

```powershell
$PreviousPath = 'C:\Private\hometown-context-preview.json'
$Previous = Get-Content -LiteralPath $PreviousPath -Raw -Encoding UTF8 | ConvertFrom-Json
$FailedIds = @($Previous.previews | Where-Object status -eq 'archive_unavailable' |
    Select-Object -First 4 -ExpandProperty story_id)
if (-not $FailedIds.Count) { throw 'No unavailable captures in the previous report.' }
.\scripts\stories.ps1 -Action context-preview -Limit 35 -ResumeReport $PreviousPath -FetchLimit $FailedIds.Count `
  -FetchStoryId $FailedIds -FallbackLimit 1 -Report 'C:\Private\context-retry.json'
```

`-FallbackLimit` is off by default. It allows up to two scans of recorded
Common Crawl WET files after an indexed response could not be retrieved.
Each scan needs the complete file within 256 MiB compressed, 1 GiB decoded,
and a 45-second scan budget with network timeouts. Partial, oversize, or
ambiguous files are not used. A WET result is labeled as archived plain text,
not original HTML. It must contain exactly one conversion record for the
same URL and capture time, and still meet the full-passage and contiguous
window checks above. No additional data download is attempted in a default
offline preview.

### Recover Original Gaps

Start with a local `stories_full.jsonl.gz` if available. Its normalized text is
**not** the source for a reading copy. It supplies a checked archive location
and payload hash for the exact primary capture. In an existing private folder
outside Git, use new output filenames for every run:

```powershell
$Exact = @{
    Action = 'context-preview'; IncludeGaps = $true; Limit = 100
    FullExport = '.\data\full_exports\2013-12\stories_full.jsonl.gz'
}
.\scripts\stories.ps1 @Exact -Report 'C:\Private\locations.json'
# Optional offline extraction from original .warc.gz files stored by filename:
.\scripts\stories.ps1 @Exact -WarcDirectory 'C:\Private\warcs' -Report 'C:\Private\offline.json'
# Or explicitly request up to four matching archive ranges:
.\scripts\stories.ps1 @Exact -FetchLimit 4 -Report 'C:\Private\review.json' `
  -ReadingCopy 'C:\Private\stories-for-review.md'
```

`-FullExport` skips unmatched references, bypasses index lookup and disallows
alternate dates and WET fallback. Local files take priority; a corrupt local
file is not silently replaced by a download. `-ReadingCopy` requires a new
`.md` beside `-Report`. It contains only rechecked candidates and is **not**
an approval or a change to the production exports.

With `-IncludeGaps`, a recovered gap requires one unique accepted passage
in the primary capture and **all** saved paragraphs aligned at their original
distances after normalization. The output uses whole extracted paragraphs,
in order, including the intervening text (at most 80 paragraphs and 48,000
characters total). Possible section breaks are flagged for review. Otherwise
the usual short window may still be offered. It stops at likely headings,
embedded documents, comment sections and sign-offs. These rules apply to
previews only; no LLM rewrites text or changes the acceptance filters.

### Resume Recovery And Review

To include every gap, even a single omitted paragraph, add `-IncludeGaps`.
Use the same export files and page for subsequent checks. Each private report
is a new file; keep the latest as the input to the next batch.

```powershell
$Batch = @{ Action = 'context-preview'; IncludeGaps = $true; Limit = 100 }
.\scripts\stories.ps1 @Batch -Report 'C:\Private\plan.json'
.\scripts\stories.ps1 @Batch -ResumeReport 'C:\Private\plan.json' -FetchLimit 5 `
  -Report 'C:\Private\first.json'
.\scripts\stories.ps1 @Batch -ResumeReport 'C:\Private\first.json' -FetchLimit 5 `
  -AlternateCaptures -FallbackLimit 1 -Report 'C:\Private\second.json'
```

Without `-FetchLimit`, no requests are made. A batch checks at most ten
stories remotely. `-ResumeReport` accepts one or more earlier reports in
priority order: the first verified candidate for each story wins. Put a new
same-capture gap report before older alternate-date reports.
It keeps verified candidates, skips attempted captures and refuses stale or
off-page checked stories. Use `-FetchStoryId` to deliberately retry unresolved
IDs. Only `-AlternateCaptures` permits a different date: the same story must
already list that exact URL and capture in the export. One capture per story
per batch is checked, with untried stories first. Alternate dates are shown
separately. Only an explicit recovered gap identifies restored paragraphs;
a longer match window by itself does **not** establish that.

### Reopen A Batch Offline

To read a saved batch, use `serve -ContextReport` directly. To create a new
Markdown draft from one or more reports, use the same exports, language,
offset, limit and gap settings as before. This example rechecks the
100-row batch above without downloading anything:

```powershell
$Private = 'C:\Private'
$Result = .\scripts\stories.ps1 -Action context-preview -IncludeGaps -Limit 100 `
  -ResumeReport "$Private\second.json" -Report "$Private\review.json" `
  -ReadingCopy "$Private\stories-for-review.md" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $null -eq $Result -or $Result.fetch_attempts -ne 0) {
    throw 'Check the offline preview before continuing.'
}
$Result | Select-Object reading_copy, reading_copy_stories, recovered_gaps, status_counts
.\scripts\stories.ps1 -Action serve -ContextReport $Result.report -OpenBrowser
```

`reading_copy_stories` counts verified candidates, not human approvals.
`recovered_gaps` counts stories with restored gaps, not the number of
paragraphs. Unresolved entries stay in the JSON report and Story Explorer.
For the optional handoff comparison, use the filename `review.json` in
each private review directory. Do not commit research files or decisions.

For explicit human decisions, opt in with an existing private directory
outside Git. The ordinary comparison stays read-only without this option.

```powershell
.\scripts\stories.ps1 -Action serve -ContextReport 'C:\Private\review.json' `
  -ApprovalDirectory 'C:\Private' -OpenBrowser
```

**Approve excerpt** and **Withdraw approval** append local decisions to
`context-decisions.jsonl`. **Export approved** creates a new timestamped
directory with `recovered.md` and `recovered.jsonl`. The latter preserves raw
paragraphs, both capture identities, original match numbers and text hashes.
For XR or podcast preparation, `collection.md` links to one UTF-8 plain text
file per approved excerpt (`story-0001.txt`, etc.), with no labels or markup.
The text files match the recorded source text hashes. Earlier exports remain
separate after a withdrawal; export again for the current selection.
Approval is tied to the displayed evidence. Changed inputs require reopening
the comparison. These decisions never replace stories, edit normal reviews,
or count toward filter evaluation. Keep reports and approvals off GitHub.

Build the deterministic review ranking with:

```powershell
.\scripts\stories.ps1 -Action curate
```

`stories_curated.jsonl.gz` retains every full exact-source row and adds only an
explainable `curation` object. Its score combines semantic and narrative
strength, source-window completeness, paragraph continuity, and boilerplate
risk. Exact and near duplicates point to the highest-ranked canonical story but
remain in the export with all capture provenance. The Story Explorer can sort
by this quality score. This is review prioritization, not generated text and not
an automatic human selection.

Story enrichment defaults to adaptive workers in `scripts\stories.ps1`. It
starts with three concurrent source workers and can rise to eight after repeated
successful sources. This phase is network, gzip, and CPU parsing work; it does
not load the semantic model or use the GPU. The controller reduces concurrency
after connection failures, timeouts, or HTTP 429/5xx pressure and responds to
source throughput and server health rather than total CPU utilization because
story enrichment is normally download-bound. `-Workers 1` restores serial
operation, while `-Workers 2` through `-Workers 16` sets a fixed bounded limit.
Pass `-Workers auto` explicitly when invoking `main.py` directly.

Each run atomically updates the ignored local
`data/stories/_state/run-state.json`. `-Action status` combines that state with
durable coverage and reports active sources, worker mode, current target,
sources/hour, ETA, records scanned, and run outcomes. The state is marked stale
if its process no longer exists.

Failed and partial sources are recorded in
`data/stories/_state/failures.jsonl.gz` with a stable category, attempt count,
exponential cooldown, last error, and missing match count. Four unsuccessful
attempts quarantine a source instead of retrying it forever. Review with
`-Action failures`; `-Action retry` is a dry-run unless `-Apply` is present and
can target `-All`, `-Crawl`, `-Source`, or `-Category`. Category filters combine
with crawl or source filters when both are supplied. Historical match shards
that preserve HTML entities are normalized during exact source recovery, so
their accepted paragraph can be paired with the decoded WET/ARC text without
changing either canonical matches or source story text.

After updating from a version without that compatibility normalization, review
and requeue only the affected failures:

```powershell
.\scripts\stories.ps1 -Action retry -Category missing_records
.\scripts\stories.ps1 -Action retry -Category missing_records -Apply
.\scripts\stories.ps1 -Action enrich -All -Apply
```

Press `Ctrl+C` once to request a graceful stop. The PowerShell wrapper records
the request for the actual Python worker process, even when the Windows virtual
environment launcher does not forward the console signal. It immediately prints
an acknowledgement while each active parser exits at the next archive-record
boundary. The run then reports `"interrupted": true`, releases the lock, and
leaves unresolved sources pending. No new sources are submitted after the
request. Wait for the JSON summary and PowerShell prompt before closing the
terminal.

If the original terminal cannot receive keyboard input, request the same safe
stop from a second PowerShell window:

```powershell
cd C:\Users\wenju\.gemini\antigravity\scratch\cc-home-extractor
.\scripts\stories.ps1 -Action stop
```

The stop request targets only the PID in the current story-enrichment lock, and
the `Ctrl+C` handler uses a unique token for the current invocation even before
that lock exists. A stale request therefore cannot stop a later run. Rerun the
original enrichment command to resume from committed source fragments.

Exports and integrity maintenance require the enrichment lock to be free. The
normal export writes five machine-readable products: the selected canonical
view, complete story-length passages, short valid context, partial or missing
source gaps, and a flattened provenance table. It also writes JSON and Markdown
quality reports covering source and match coverage, duplicates, languages,
domain concentration, failure state, and whitespace-normalized correspondence between the
accepted filter paragraph and the source seed.

Every product remains deterministic source extraction; no LLM generates,
summarizes, or rewrites story text. At checkpoint time, every story fragment is
parsed and `_catalog.json.gz` records its source identity, record IDs, byte
count, and SHA-256 checksum. Checkpointing stops if a fragment is malformed or
catalog verification fails. Full project health also reports story integrity,
so a damaged transfer is visible before another workstation resumes.

The per-source files under `data/stories/_records/` are ignored local working
state. Checkpointing packs their exact bytes into at most 64 Git LFS objects
under `data/stories/_packs/`, writes a checksum catalog, and verifies every
embedded fragment. Setup and handoff restore missing local fragments
automatically; existing changed or extra fragments block a pull until they are
checkpointed. `pack-status`, `pack`, and `unpack` expose those operations
directly.

Tracked gzip products are byte reproducible: writers use a zero timestamp,
omit temporary filenames from the gzip header, sort structured fields, and
replace files atomically. Rebuilding unchanged catalogs, packs, exports,
database archives, replay data, or metrics history therefore produces the same
compressed bytes.

After a bounded trial, use `-All` to finish every matched source on one
workstation:

```powershell
.\scripts\stories.ps1 -Action enrich -All -Apply
.\scripts\stories.ps1 -Action export
.\scripts\checkpoint.ps1 -Message "feat: expand matched passages into source stories"
```

The final checkpoint refreshes the story exports again, builds
`data/stories/_catalog.json.gz` and verified story packs, scans the complete
staged transfer for credentials, commits all non-ignored durable products,
pushes the current branch, verifies its remote commit, and releases the shared
workstation lease. It never adds downloaded models, the live database, caches,
Parquet files, hardware overrides, runtime telemetry, or credential-like paths.

## Parquet And Deduplication

Build a local analytical dataset:

```powershell
python main.py parquet --dedupe exact
python main.py parquet --dedupe near --near-distance 3
```

Dataset schema 5 contains four Zstandard-compressed tables partitioned by `crawl_id`
and `language`:

- `stories/` contains one canonical text with quality and diversity fields.
- `provenance/` maps every original crawl capture to its canonical `story_id`.
- `curated/` is a conservative default view of personal prose within the domain cap.
- `passages/` assembles adjacent accepted paragraphs without crossing a document
  or language boundary.

Exact canonicalization uses normalized text independently of URL. Near
deduplication uses 64-bit SimHash with an SQLite-backed band index, so memory
does not grow with the corpus. Nothing is discarded from provenance. Canonical
rows include domain rank and `within_domain_cap`, explainable boilerplate
signals, structural template fingerprints, concept-cluster IDs, document
context, and content categories (`personal_prose`, `lyrics`, `poetry`,
`commercial`, `genealogy`, and `adult_content`). Category flags never delete
records; sensitive and non-story material remains in `stories/` and
`provenance/`. Passage rows retain all component record/story IDs, paragraph
indices, and context. Their candidate place mentions, years, decades, temporal
phrases, and migration routes use the explainable `regex-v1` method with an
evidence confidence; they are research hints, not geocoded facts. The manifest
reports concentration and diversity diagnostics plus every file checksum.
Adjust the research-view limit with `--domain-story-cap`.

`data/parquet/` is ignored because it is reproducible and can be large.

## Refreshing Historical Results

Runtime tuning does not require a historical recrawl. Worker counts, inference
batches, adaptive batching, caching, and an audited FP16 profile change
throughput rather than the matching policy. Refresh the useful research view
from every accepted capture with:

```powershell
.\scripts\refresh-results.ps1
```

By default this command safely simulates the current semantic and narrative
rules without replacing tracked JSONL output, then rebuilds `data/parquet/`
with near deduplication (distance `3`) and a `100`-story per-domain research
cap. The full canonical table and provenance remain available; the domain cap
is represented by `within_domain_cap` rather than deleting rows.

Use `-SkipParquet` for only the filter simulation. `-Dedupe exact` disables
near-duplicate grouping. `-DomainStoryCap 200` changes only the research-view
flag. `-SemanticThreshold` and `-NarrativeThreshold` can audit proposed values.
Actual replacement of accepted JSONL output requires the explicit
`-ApplyRefilter` switch, a clean checkpoint, and should follow human evaluation;
applied output is verified again before the canonical dataset is rebuilt.

The July 14, 2026 baseline keeps all `3,416` accepted captures under the
semantic threshold `0.45` and narrative threshold `8`. Near deduplication
produces `1,356` canonical stories; `1,183` are within the default domain cap
and `1,098` are in the default curated view. The retained full table classifies
`29` poetry, `22` lyrics, `22` genealogy, and `12` adult-content stories.
Those results remain preserved. The newer narrative ruleset creates a new filter
signature, so historical rows are reported as stale or unknown until audited;
they are not silently relabeled and are not automatically queued for recrawl.
The current anchor catalog now includes one native-language narrative anchor for
all 20 keyword languages. That is a recall-affecting signature change: evaluate
it with the isolated audit path below before adopting or selectively recrawling
historical checkpoint rows.

Reprocess completed Common Crawl sources only after a recall-affecting change,
such as broader keywords or semantic-reference anchors, a lower threshold, a
new model revision, or different paragraph extraction. Rejected candidates were
not all retained, so those changes cannot be applied retrospectively to
accepted output alone. Before a full recrawl, compare a representative sample
of completed sources in an isolated audit. Do not use `reset` merely to refresh
results.

Plan first, then explicitly run the bounded audit:

```powershell
.\scripts\audit.ps1 -PerCrawl 2
.\scripts\audit.ps1 -Action run -Profile 3080 -PerCrawl 2 -Apply
```

Selection is deterministic and stratified by crawl plus historical yield: when
available, each crawl contributes both a source that previously matched and a
zero-match source. The audit writes its temporary database and output under
ignored `data/audits/`, leaves `data/progress.db` and `data/output/` untouched,
records local performance metrics, and contributes sampled reject decisions to
the normal evaluation reservoir. The maximum is ten sources per crawl.
A two-source audit is useful for a quick regression check. Signature adoption
requires at least five completed, equivalent sources in each crawl being
adopted.
Because audit sources are deliberately stratified, their decision and shadow
samples are tuning evidence, not population-weighted benchmark rows. Normal
crawls provide the low-rate representative samples used for end-to-end metrics.

The audit launcher accepts the same deliberate runtime overrides as a crawl:
`-Workers`, `-CandidateBatchSize`, `-InferenceBatchSize`,
`-EncodingBatchSize`, `-Precision`, `-NoAdaptiveBatching`, and `-NoCache`.
Normally, leave them unset so each of `-Profile 3080`, `-Profile 4090`, and
`-Profile 5090` uses its tracked defaults.

Use filter signatures to make that audit selective:

```powershell
.\scripts\filter-state.ps1
.\scripts\filter-state.ps1 -Action reset-stale `
  -Crawl CC-MAIN-2014-15 -Limit 100 -IncludeUnknown -Apply
```

Historical rows created before signatures are reported as `unknown`. Add
`-IncludeUnknown` only for a deliberate bounded recrawl. The PowerShell helper
requires `-Crawl`, a positive `-Limit`, and `-Apply` before changing checkpoint
state. It never stamps every unknown row from a bare confirmation flag.

To adopt compatible historical work, run at least five sources per crawl, then
pass the resulting immutable report as evidence:

```powershell
.\scripts\audit.ps1 -Action run -Profile 3080 -PerCrawl 5 -Apply
.\scripts\audit.ps1 -Action evidence `
  -Report .\data\audits\AUDIT_ID\report.json
.\scripts\audit.ps1 -Action adopt `
  -Report .\data\audits\AUDIT_ID\report.json -Apply
```

The report must match the current filter signature, prove unchanged normalized
match sets, show every selected source completed, and list the crawl as eligible.
The database records the audit ID and report SHA-256 for each adoption, and the
validated report is copied to `data/checkpoints/audit-evidence/` for the next Git
handoff. Existing output and checkpoint rows remain untouched when evidence is
missing or inconsistent.

The `evidence` action is read-only and prints the exact eligible crawls, source
counts, report digest, and guarded adoption command. The `adopt` action performs
the same validation again, archives the immutable report, and stamps all unknown
completed rows only within those proven-equivalent crawls.

## Model And Dependency Validation

`data/evaluation/model-baseline.json` is the tracked 400-sample semantic model
baseline. It contains stable sample IDs, scores, selected semantic-reference
anchors, and threshold decisions, but no source paragraphs. After changing PyTorch,
Transformers, Sentence Transformers, CUDA, model files, or precision behavior,
capture an ignored candidate on each workstation and compare it:

```powershell
.\scripts\model-validation.ps1 -Action capture -Profile 3080
.\scripts\model-validation.ps1 -Action compare -Profile 3080
.\scripts\model-migration.ps1 -Action plan
```

Repeat with `4090` and `5090` on those PCs. The comparison requires every sample
to be present, maximum score drift at most `0.005`, concept agreement at least
`0.99`, and identical threshold decisions. To deliberately replace the tracked
baseline after an approved migration, use:

```powershell
.\scripts\model-validation.ps1 -Action capture -Profile 3080 -AsBaseline
```

Review the diff and rerun all comparisons.

`model-migration plan` is the final gate. Pass the same `@Bundles` arguments
shown above to `-Action plan` or `-Action validate`; no explicit runtime pin
means the plan remains blocked. The gate requires the matching three-GPU
bundle comparison for the checkout's current filter signature. Raw model
snapshots and ordinary run metrics are diagnostic only. Genuine human labels
and blind holdout readiness, historical filter evidence, and the dependency
profile contract are still required. Use the existing annotation workbench
(`.\scripts\evaluation.ps1 -Action serve -OpenBrowser`) for human evaluation;
story-quality flags do not count as labels. Validation exits nonzero while
any requirement is missing. Only a fully passing plan can write portable
approval evidence with `-Action approve -Apply` after owner review. Updating
the shared locks remains a separate reviewed code change.

Run the dependency contract and advisory gate with:

```powershell
.\scripts\dependency-audit.ps1
```

The default audit checks every pinned entry in both Windows runtime locks,
including dependencies such as Transformers, filelock, and urllib3. CUDA wheel
versions are checked against their upstream Torch release (for example,
`2.13.0+cu130` against `2.13.0`); this is an advisory lookup, not a GPU install
or compatibility test. It does not resolve unpinned Linux-only CUDA packages
or transitive developer-tool dependencies. Use `python -m pip_audit` as an
additional installed-environment check. No audit guarantees absence of unknown
vulnerabilities. To select specific manifests:

```powershell
.\scripts\dependency-audit.ps1 -Requirements requirements-lock.txt,requirements-lock-5090.txt
```

If a future advisory needs a temporary exception, its review date is a deadline,
not a claim that the advisory is harmless. Missing audit coverage is never
silently allowed.

## Evaluation

Build an unlabeled sample from real committed records and sampled live rejects:

```powershell
.\scripts\evaluation.ps1
.\scripts\evaluation.ps1 -Action plan
.\scripts\evaluation.ps1 -Action campaign
.\scripts\evaluation.ps1 -Action check
.\scripts\evaluation.ps1 -Action refill
.\scripts\evaluation.ps1 -Action refill -Apply
.\scripts\evaluation.ps1 -Action sample -Size 400
.\scripts\evaluation.ps1 -Action annotate -Prediction rejected -Limit 25
.\scripts\evaluation.ps1 -Action annotate -Prediction accepted -Limit 75
.\scripts\evaluation.ps1 -Action annotate -Split holdout -Limit 25 -Quick
.\scripts\evaluation.ps1 -Action serve -OpenBrowser
.\scripts\evaluation.ps1 -Action multilingual
.\scripts\evaluation.ps1 -Action report
```

`.\scripts\evaluation.ps1` is always safe and explains whether more audit
samples or human labels are needed. Reports return a structured not-ready
result instead of a traceback when no labels exist. Sampling is deterministic
and language-stratified. Representative benchmark rows receive a stable 80/20
tuning/holdout split; uncertain rows are used only for tuning. Existing labels,
notes, annotator, timestamp, and label history are kept when a sample is rebuilt.
The plan action reserves balanced accepted/rejected tuning and holdout quotas,
reports missing queues, and never assigns a label; labels require human
judgment. The campaign action turns those quotas into one stable, resumable
queue and reports progress against the required 100 labels rather than all 400
samples. A phase remains visibly blocked when the crawl has not yet supplied
enough evidence rows. The refill action can add or reassign only unlabeled
reservoir rows, uses a stable hash split, records their former role and
selection reason, and never assigns a population weight or human label.
Selected blind holdout evidence remains separate from weighted end-to-end
benchmark evidence. Annotation queues rotate across prediction and language
strata. `-Language`,
`-Prediction`, `-Split`, `-SampleId`, `-Relabel`, and `-Quick` support focused
work, while `-Action undo` restores the previous label.

The browser workbench binds to `127.0.0.1:8765` by default, uses the same atomic
annotation file and bounded history as the terminal workflow, and supports
positive, negative, skip, undo, content taxonomy, reviewer identity, notes, and
queue filters. Labels save atomically and the campaign resumes from the shared
annotation file after a browser restart.
Representative holdout rows are blind in both browser and terminal. The
browser removes model and sampling metadata and mixes blind rows in stable
order. Prediction filters are for tuning only. Use `-Port` if needed.

From a separate code checkout, point at an existing private JSONL sample.
Use a working copy if production annotations must stay unchanged. Replace the
example paths with the interpreter and sample on this PC:

```powershell
$CandidatePython = 'C:\HometownXR\validated\.venv\Scripts\python.exe'
$Sample = @{ Annotations = 'C:\Private\annotations.jsonl'; PythonExecutable = $CandidatePython }
.\scripts\evaluation.ps1 -Action check @Sample
.\scripts\evaluation.ps1 -Action serve @Sample -OpenBrowser
```

The server binds to 127.0.0.1 and human decisions update that chosen sample.
Use one writer. The check is read-only and shows progress without sample
text. It withholds metrics and threshold suggestions until the human campaign
is complete, both classes are present in scored tuning rows and at least 20
scored blind holdouts cover both classes. It compares errors on the same
holdout rows and suggests reviewing a tuning candidate only if F1 improves
without increasing false positives. It never adjusts production filters.

The multilingual report compares keyword languages, native anchors, observed
candidate/annotation support, calibration readiness, shadow coverage, and
human-labeled positive keyword rejects. It never invents labels or activates
threshold changes.

Reports use only human labels and explicitly identify their metric scope:
descriptive active sample, weighted downstream filter, or weighted end-to-end
funnel. They include unweighted and sampling-weighted metrics, calibration bins,
per-language support warnings, content-category agreement, false-positive and
false-negative IDs, and a semantic/narrative threshold search performed without
holdout rows. Recommendations remain exploratory until at least 100 labels,
both classes, and at least 20 representative holdout labels with both classes
are present. Pre-keyword shadow labels are required before recall is described
as end-to-end, and those weighted recall rows must come from normal-crawl
probability sampling rather than a deliberately selected audit.

The original synthetic regression corpus remains available:

```powershell
python scripts\evaluate_filters.py
```

## Review And Export

```powershell
python review.py --limit 20
python export_md.py
```

Both commands stream data or use temporary SQLite storage instead of loading
the complete corpus into memory.

## Development

```powershell
.\scripts\setup.ps1 -Profile 3080 -Dev
.\scripts\test.ps1
```

The suite covers leases, retries, interruption, source transactions, stable
IDs, checksum rollback, compact manifest catalogs, inference caching,
multilingual filtering, real WET parsing, spawned Windows-compatible
orchestration, representative sampling weights, tuning/holdout isolation,
audit-gated signature adoption, cross-PC ownership races, guided campaigns,
pipeline starvation telemetry, model-migration gates, real-workload recommendations,
canonical/provenance deduplication, and Parquet export. GitHub
Actions validates dependency-profile pins and the dated vulnerability policy,
then runs lint, tests, compilation, CLI smoke checks, and PowerShell parsing on
both Windows and Ubuntu without downloading GPU models or Git LFS data.

### Task Cleanup

After a task has passed verification, coding agents automatically clean up its
known disposable artifacts under [AGENTS.md](AGENTS.md). Exact targets and shared
dependencies must be checked first; old timestamps alone are not enough.
This is a task-completion policy, not a background deletion schedule.

Preview the narrow project-cache helper, then apply only after verification and
after stopping project writers:

```powershell
.\scripts\cleanup.ps1
.\scripts\cleanup.ps1 -Apply -Verified
```

The helper handles only allowlisted Python, pytest, and Ruff cache directories
with recognized contents. It rejects tracked files, linked paths, unexpected
contents, and a crawler lock. Preview is read-only. Apply requests the Windows
Recycle Bin and has no permanent-delete fallback; Windows configuration controls
retention. The helper never empties the bin, and recycled files may still occupy
disk space until removed separately. Unsupported systems refuse apply.

Production and pending-validation environments, models, stories, checkpoints,
human labels, reference inputs, backups, all `data/` contents, and shared pip or
Hugging Face caches are outside this helper's scope. Broader cleanup, including
one-off scripts, completed installers, partial downloads, redundant task copies,
and exclusively retired models, requires per-target agent verification.
Keep active/shared dependencies and pending evidence. Code-only GitHub publishing
must stage explicit source/test/documentation paths, not data or credentials.

### Dependency Updates

Dependabot keeps AWS, HTTP, and developer-tool families in separate pull
requests. Other routine updates are grouped by dependency name across the
3080/4090 and 5090 profiles, so one package cannot silently drift between
workstations.

Result-sensitive model, language, numerical, and serialization packages are
excluded from automatic version updates. Upgrade those packages through the
model-migration workflow, then update `pyproject.toml`, `requirements.txt`,
`requirements-test.txt`, and both hardware lock files together. CI rejects
shared direct-pin drift and keeps security advisories visible through the
dated dependency policy and `pip-audit` checks.

## Project Structure

```text
main.py                 CLI and run orchestration
annotation_workbench.py localhost labeling UI and protected JSON API
operations_dashboard.py unified read-only crawl/evidence/story dashboard
audit.py                isolated comparison and signature-adoption evidence
recovery_campaign.py    isolated failed-source replay and exact-path adoption
pipeline.py             bounded CPU queue and shared GPU inference owner
progress.py             SQLite leases, retries, and checkpoint migration
output.py               source transactions, stable IDs, and manifests
inference_cache.py      versioned embedding, score, and language cache
checkpoint.py           integrity verification and handoff compaction
database_checkpoint.py  compressed SQLite archive, restore, and sync checks
processor.py            WET/ARC parsing, funnel counters, and shadow candidates
story_context.py        deterministic seed-to-source-context expansion
story_enrichment.py     resumable historical backfill and story exports
story_operations.py     adaptive workers, live telemetry, failures, and retries
story_products.py       integrity catalog, tiered exports, and quality reports
story_packing.py        deterministic 64-pack story checkpoint and exact restore
story_review.py         searchable story index, human decisions, and selected export
story_workbench.py      local story search and review UI
story_curation.py       explainable quality ranking and duplicate clustering
maintenance.py          read-only crawl, audit, evaluation, and migration plan
deterministic_gzip.py   reproducible gzip writer without timestamp or filename
text_normalization.py   versioned entity, encoding, and Unicode repair
matcher.py              keyword, semantic, and narrative filters
evaluation.py           weighted sampling, annotation history, tuning, and holdout
metrics.py              funnel, failures, resources, rates, history, and ETA
failure_analysis.py     stable operational failure categories
benchmark.py            synthetic precision and isolated real-source benchmarks
dependency_profiles.py  cross-profile lock and installed-package contract
dependency_audit.py     all-manifest vulnerability audit with fail-closed coverage
model_regression.py     semantic score/concept/threshold snapshots and comparison
model_migration.py      labels/audit/benchmark/candidate approval gate
evidence_bundle.py      credential-free cross-PC GPU evidence export/import
project_health.py       consolidated workstation and handoff readiness
workstation_guard.py    atomic remote ownership and checkpoint freshness proof
dedupe.py               disk-backed exact and SimHash duplicate index
parquet_export.py       staged partitioned analytical export
story_reconstruction.py adjacent passages and explainable place/time metadata
quality.py              boilerplate, template, domain, and diversity signals
scheduling.py           coverage-preserving yield-aware crawl ranking
signatures.py           filter contracts, run IDs, and Git provenance
refilter_output.py      transactional schema/filter migration
4090/                   RTX 4090 compatibility launchers
5090/                   RTX 5090 compatibility launchers
scripts/                setup, run, security, audit, evaluation, test, and handoff commands
tests/                  unit, regression, and integration tests
```

## License

MIT. See [LICENSE](LICENSE). Common Crawl data remains subject to the
[Common Crawl Terms of Use](https://commoncrawl.org/terms-of-use).

## Project Extensions

- [wenjunii/home-podcast](https://github.com/wenjunii/home-podcast)
- [wenjunii/td-imagefx-library](https://github.com/wenjunii/td-imagefx-library)
- [wenjunii/flexgpu-touchdesigner](https://github.com/wenjunii/flexgpu-touchdesigner)
- [wenjunii/voice-to-visual-sdtd](https://github.com/wenjunii/voice-to-visual-sdtd)
- [wenjunii/colab-sd](https://github.com/wenjunii/colab-sd)
- [wenjunii/gpu-unlock](https://github.com/wenjunii/gpu-unlock)
