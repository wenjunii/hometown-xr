# Local-First Workstation Handoffs

GitHub remains optional. This mode moves portable code and durable research
state through a shared folder, NAS, or one external SSD. It does not need Git,
Git LFS, a GitHub account, or a new server. Common Crawl access and initial
dependency/model downloads still need internet unless available locally.

On this candidate branch, the receiver needs only Python 3.10+, while the
patched runtime requires 64-bit Python 3.11 or 3.12. Do not apply the candidate
runtime to production before the separate migration gate passes.

## Keep Runtime Validation Separate

A production-data snapshot preserves the source PC's as-run code, which may
still use the legacy runtime while a newer candidate is under review. Receiving
that snapshot does not approve the candidate or make its legacy 5090 setup safe
to run. During migration preparation, preserve the restored data directory and
validate the candidate in a different checkout with its own environment.

Use the exact runtime commit named by the prepared validation kit, not a moving
branch head. Evidence from another commit remains historical evidence; do not
rename it or silently reuse it as a fresh run. The November USB validation
kit at `430a82aa` predates the Pillow removal and Transformers upgrade. Keep
it for reference only. The patched stack needs a new validation pin and fresh
GPU evidence; the production-data receiver is a separate workflow.

Never export the isolated validation checkout into the authoritative production
store: its benchmark checkpoint is test data, not the latest research state.
Return only the sanitized evidence bundles. A documentation-only GitHub update
does not require rebuilding the unchanged production-data snapshot.

For a separate [code review ZIP](README.md#prepare-a-code-review-zip), use
`scripts/review-kit.ps1` with full commit IDs from a local Git checkout.
On the sender, [check the ZIP against Git](README.md#check-the-zip-against-git)
with `-Action verify -CheckGit`. A matching file set does not replace the
actual ZIP commit or the GPU validation pin. Omit `-CheckGit` on a detached receiver.
Before opening a received ZIP, use the [offline verification command](README.md#verify-a-review-zip-offline)
with the separately trusted commit and code SHA-256. The ZIP and its checksum
report are not a data snapshot, an import receipt, or a deployment approval.
Do not use draft dependency locks from a review kit to replace an existing
runtime.

## Before Switching

Stop crawlers, enrichment, recovery jobs, and both human-review workbenches on
all PCs. Only one PC may write project state. If the old Git handoff mode owns
a lease, finish its verified checkpoint/release before changing modes; a local
Git owner token blocks the new export. Keep pending security branches and
their worktrees. This feature neither approves dependency migrations nor
changes their validation requirements.

Every participating PC must use this mode, the SAME store, and the newest
snapshot. Do not keep running an older Git-mode checkout. A copied store is a
separate authority: it cannot coordinate with the original. Do not use a
bidirectional cloud-sync folder as a distributed lock. A NAS must support
exclusive file creation and atomic rename. For USB, physically move the same
drive, stop the previous PC first, and keep it attached throughout a run.
Disconnected PCs cannot independently prove that another PC is stopped.

## First Export

From the current project, preview the transfer, then explicitly apply it:

```powershell
.\scripts\transfer.ps1 -Action export -Store E:\HometownXR-store
.\scripts\transfer.ps1 -Action export -Store E:\HometownXR-store -Apply
```

The store must be outside the checkout. This leaves original project data
unchanged and writes `data/handoff.local.json` to select folder mode locally.
No code is staged, committed, or pushed. No extraction or LLM is run. A fresh
SQLite backup and matching compressed database archive go into the snapshot.
File hashes, archive CRCs, database integrity, and known credential patterns
(including decoded gzip text and SQLite text) are checked before publication.
Accepted-output manifests are verified. Missing story fragments are hydrated
from verified packs, and updated fragments are repacked only inside staging;
source story text stays byte-for-byte unchanged. Stored LFS pointer files are
not mistaken for actual research data. Progress logs cover long database scans.
Source changes detected during export stop publication. Keep writers stopped.

## Prepare Without Transferring

Run the [read-only drift comparison](README.md#check-for-drift) from the code
checkout with the trusted review ZIP and validation commit. Include each
private review folder with `-ReviewDirectory` and, when available, the trusted
`-SnapshotReceipt`. Inspect `attention` for a stale ZIP, local code edits,
checkpoint differences and outstanding review material. Counts do not
authenticate approvals. The comparison never copies private reports or
decisions. Keep them outside Git and reconcile them separately before
switching workstations. A matching local receipt is not a live store check.

When the original store is disconnected, an idle source can be checked on its
own. Stop all writers and use the maintained script in a separate checkout:

```powershell
.\scripts\transfer.ps1 -Action source-check -Source 'C:\Projects\hometown-3080'
```

To bypass automatic Python selection, append `-PythonExecutable 'C:\Python311\python.exe'`
with the local path to a trusted Python 3.10+ executable. The current
`transfer.ps1` and `review-kit.ps1` accept it for every action. They resolve
the path before running and stop if it is missing. Older snapshot receivers
may not support this option; keep the original receiver with its snapshot.

The maintained PowerShell launchers wait for Python's report before
returning. A blank report is not confirmation. For `prepare`, require both
exit code zero and `ready: true`. A blocked preparation returns exit code 1
and a `blocker` in the JSON report. If an applied operation returned no
report, inspect the store and destination before retrying.

`source-check` reads the portable inventory and SQLite. It stops on an
active lease, a pending SQLite journal, or changes during the inventory check.
It does not read the store, scan credentials, issue a receipt, or
authorize transfer. Reconnect the original store and run `prepare` below for
the full check.

To check whether a previously prepared code ZIP still matches the committed
checkout, run [review-kit compare](README.md#check-for-drift) on the sender.
It also compares the historical GPU commit and local folder checkpoint.
New folder checkpoints have a data-only digest. With older checkpoints a
matching code digest allows the combined fingerprint to identify data changes;
otherwise `data_matches_checkpoint: null` means unknown, not a pass.
This is a diagnostic, not a transfer gate: use the verified snapshot and
actual GPU evidence before changing workstations or runtimes.

If a folder handoff is already configured, use the maintained script in the
production checkout or pass `-Source` from a separate code checkout. This
avoids changing the code fingerprint of the existing production snapshot:

```powershell
.\scripts\transfer.ps1 -Action prepare -Source C:\Projects\hometown-3080 -Store E:\HometownXR-store `
  -SnapshotReceipt C:\Private\hometown-snapshot.json
```

Stop writers before the check. Preparation reports source inventory and
integrity separately from snapshot readiness. `ready: true` means the store
is idle, agrees with the source's folder configuration, and its existing
archive passed verification. The report includes a snapshot ID, store ID,
file count, required precision, and SHA-256. A missing store, different
snapshot, or uncheckpointed change does not produce a ready receipt. The
command exits with code 1 when preparation is blocked. It does not write a
snapshot or change store ownership. Recheck immediately before the handoff;
the report is not a reservation or a deployment approval.

With `-SnapshotReceipt`, successful preparation also writes a small receipt
containing only the snapshot identity, precision, file count, and SHA-256.
It never overwrites a file or writes to the source checkout, receiver
checkout, or store. A blocked prepare creates no receipt. Keep it private
and separate from any code archive or source-check report.

If the source has uncheckpointed changes, review and export from that source
into the original store only when authorized. Preview the import into a new
destination and pass the same `-SnapshotReceipt` to both preview and apply.
If the store or snapshot changed, or the receipt metadata or hash disagree,
import stops before publishing a destination. The hash-only
`-ExpectedSha256` option still accepts `snapshot.sha256` from a ready report
instead of a receipt. Use the maintained receiver for either option; do not
overwrite the original USB receiver. Trust only a receipt obtained from the
source workstation, not one supplied alongside an unknown snapshot.

## Receive On Another PC

The store includes a receiver tool. On the destination PC, it needs only
Python 3.10+, not GitHub access or a GPU environment. Read the current snapshot
identifier and use its receiver to preview and restore into a NEW directory:

```powershell
$Snapshot = (Get-Content E:\HometownXR-store\control.json -Raw | ConvertFrom-Json).snapshot_id
$Receiver = "E:\HometownXR-store\tools\$Snapshot\scripts\transfer.ps1"
& $Receiver -Action status -Store E:\HometownXR-store
& $Receiver -Action import -Store E:\HometownXR-store -Destination C:\Projects\hometown-resume
& $Receiver -Action import -Store E:\HometownXR-store -Destination C:\Projects\hometown-resume -Apply
cd C:\Projects\hometown-resume
.\scripts\setup.ps1 -Profile 4090 -Dev
.\scripts\workstation.ps1 -Action preflight -Profile 4090
```

Substitute the real profile (3080, 4090, or 5090) and this PC's store drive
letter. The destination parent must exist, but the destination itself must not.
An existing checkout is NEVER overwritten, even if it looks clean. Restore is
staged and validated before the completed directory is renamed into place.
Do not adopt a snapshot from an untrusted source: hashes detect corruption,
not a malicious person who can replace both the files and their manifest.

Setup recognizes folder mode and skips Git/Git LFS network operations. It
still uses the selected dependency lock and does not bypass security or GPU
validation. Environments and model caches are not transferred. Create a fresh
environment per restored directory; model/cache reuse can be configured
separately outside the portable state. Existing environments remain intact.

The snapshot records its required precision, without copying GPU worker/batch
tuning or machine identity. If this PC's precision differs (for example, its
defaults are FP32 but the source used FP16), preflight blocks the run. Set the
matching precision in this PC's local hardware override and validate it with
the existing model-validation workflow. Do not replace a baseline merely to
make a mismatch disappear. Precision migrations remain separately reviewed.

The snapshot contains source files, not `.git` history. Keep the original Git
checkout for version history. A separately reviewed `git bundle` can back up
local commits without GitHub, but is NOT a substitute for these data snapshots:
LFS history contains pointers, and Git history may contain historical secrets.
Do not distribute a raw history bundle without reviewing it separately.

## Continue And Send Back

The usual crawl and story commands automatically select folder ownership from
the local configuration. No GitHub fetch, push, or lease renewal is used.
The same stopped-work procedure applies before the next export:

```powershell
.\scripts\transfer.ps1 -Action status
.\scripts\transfer.ps1 -Action export
.\scripts\transfer.ps1 -Action export -Apply
```

In folder mode `checkpoint.ps1` exports and verifies a local snapshot instead
of committing/pushing. `handoff.ps1 -Direction push -Apply` also exports;
`-Direction pull -Destination C:\Projects\next-resume -Apply` restores into a
new directory. Local handoffs without `-Apply` are previews.
Existing Git-mode commands keep their previous behavior until explicitly
switched. No remote, Git history, LFS files, or GitHub settings are removed.

Ownership is retained while unexported work exists. Other PCs are blocked even
after the old lease timestamp passes. There is deliberately no force-steal in
folder mode: recover and export the owning checkout, or preserve the entire
store and all checkouts before an explicitly reviewed disaster recovery.
If the store goes offline, operations fail closed; they do not silently fall
back to GitHub or independent local work. An interrupted `.transfer-lock`
requires confirming that its host/PID has stopped before manual recovery.

## Included And Excluded

Included: source/configuration, scripts, tests, documentation, database,
accepted output, exact story fragments and packs, story reviews, evaluation
labels/replay/candidate evidence, checkpoints, run history, portable evidence
outbox, audit/recovery reports, and Markdown/structured/full-source exports.
Only supported source/research file formats are selected; inspect the export
plan and manifest for coverage. Limits are 100,000 files and 64 GiB of stored
payload. This is not an arbitrary whole-disk backup.

Excluded: `.git`, `.codex/`, virtual environments, credentials and credential-like paths,
machine-local overrides/ownership tokens, models, inference caches, runtime
metrics, Parquet-derived datasets, `data/evidence-local`, logs, temporary files,
staging directories, and SQLite sidecars. Excluded research evidence should be
promoted into portable checkpoint/outbox files before handoff. Keep secrets
outside the project. Scanning is defense in depth, not a guarantee that every
possible secret format can be identified.

For coding on another PC, set [optional Codex defaults](README.md#optional-codex-defaults)
in its trusted code checkout. Do not copy a personal Codex folder, login or API
key with the project. Receiving a research snapshot does not require this step.

The rebuildable Common Crawl index cache at `data/full_sources/_index_cache/`
also stays local. This does not exclude recovered source records, the local
recovery-attempt ledger, or its portable copy under `data/full_exports/`.

Each export creates an immutable version; old snapshots are not auto-deleted.
Retain a second independent backup. Synchronization or an SSD alone is not a
backup against device failure. Existing GitHub LFS history is not purged by
switching modes and can continue consuming storage.

## Local Checks And Less CI

```powershell
.\scripts\transfer.ps1 -Action check
.\scripts\test.ps1
.\scripts\dependency-audit.ps1
.\scripts\evidence.ps1 -Action compare -ExpectedCommit $RuntimePin
.\scripts\model-migration.ps1 -Action validate -ExpectedCommit $RuntimePin
```

For the last two commands, use the full runtime pin from the handoff receipt
for `$RuntimePin` and the three exact returned bundles, either via
`-Evidence3080`, `-Evidence4090`, and `-Evidence5090` or the correct local
checkpoint bundles. See the [bundle comparison example](README.md#operations-and-portable-evidence).
The compare action never writes to the store or installs evidence.

Local checks do not trigger Actions. Live vulnerability auditing still needs
the advisory service; failure/offline status is not evidence of cleanliness.
Without GitHub, run tests on code changes and repeat dependency auditing
regularly yourself; no automatic Dependabot replacement is scheduled here.
The unchanged human-label and 3080/4090/5090 migration gates remain required.
The full test suite also exercises legacy Git mode and therefore needs Git
installed; the receiver and folder-mode runtime themselves do not.

Optional GitHub CI now runs on pull requests, main pushes, and manual dispatch,
not both a feature-branch push and its PR. Superseded runs are canceled.
Credential scanning, dependency audits, Windows/Linux tests, and required job
names are preserved. No data is removed from Git tracking automatically: first
verify restores and backups on every PC, then review a code-only repository
migration separately. That keeps the existing Git handoff compatible meanwhile.

Optional GitHub publishing is code-only and separate from `checkpoint.ps1` in
folder mode. Follow [Optional Code Sync](README.md#optional-code-sync), stage
only explicit source/test/documentation paths, and inspect the outgoing commit.
The credential-check script can use installed Python 3.10+ in a code-only Git
checkout with no virtual environment; it does not install GPU dependencies,
stage files, export data, or contact GitHub. Git is still required for that scan.
This repository still contains historical tracked data; do not use `git add -A`
or include new database archives, story packs, or USB settings in a code PR.
After changing working code, refresh the local snapshot before resuming.

## Validation

Checked locally on Windows with Python 3.10, plus the transfer/ownership tests
on Python 3.11. Tests cover corrupt archives, traversal and link entries,
case-colliding paths, embedded credentials, SQLite WAL changes, stale snapshots,
exclusive ownership, precision mismatches, and unchanged existing destinations.
The receiver is also exercised with Python's site packages disabled.

A copied-data roundtrip used the complete 340,510-row progress checkpoint,
accepted output, and story packs: 6,710 portable files, a 40,467,034-byte archive,
successful restore and ownership claim/release, and unchanged source inventory.
That initial test left production state unchanged. A subsequent on-device USB
activation verified 7,256 files, including 3,273 source-story fragments, 422
recovered full-source records, and full-source exports. The source PC retained
seven workers and FP16; the bundle excluded the rebuildable index cache without
weakening credential checks. Activation settings and paths remain local.
These are transfer checks, not new 4090/5090 GPU evidence. Existing extracted
text, environments, review labels, and pending security branches were preserved.
The existing dependency advisories and migration blockers remain separate work.
