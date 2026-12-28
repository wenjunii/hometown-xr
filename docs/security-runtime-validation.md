# Security Runtime Candidate

## December 28, 2026 Dependency Recheck

The candidate now uses Transformers 5.25.1 and removes Pillow from the
text-only installation. The two Windows locks have 58 pins each. A clean,
isolated 3080 FP16 check on the cached MiniLM revision matched the 400
tracked baseline scores and decisions (maximum recorded drift 0.0, concept
and threshold agreement 100%). The four manifest audits ran with no
exceptions. This local check is not migration evidence for another PC.
The November USB kit and measurements below are historical. Do not apply
that kit as the patched release or reuse its evidence for a different commit.

## Original Candidate

Status: **draft candidate, not approved for rollout**. Validation date: 2026-10-28.

The 2026-10-30 [consolidation recheck](security-consolidation.md) adds the
local-first handoff work and current advisory coverage. The original evidence
below is preserved with its original dates; it is not rewritten as a new run.

This change consolidates the outstanding dependency updates and removes the
expired advisory allowances. It does not change the production environment,
model revision, concept anchors, filtering thresholds, source stories, or
tracked model baseline. No credentials or local environment files are included.

## November 11 Actual 5090 Validation

The physical RTX 5090 passed validation at exact runtime commit
`430a82aa88a402df71b337b43ec5f68ac78921ef`, using 64-bit Python 3.11.9,
driver 617.42, Torch 2.13.0+cu130, and CUDA capability 12.0. All 56 installed
runtime pins and `pip check` pass. Live audits of all four manifests pass with
zero known vulnerabilities and no exceptions.

The 400-sample FP16 capture passes both the tracked baseline comparison and
the direct comparison with the prepared November 10 3080 evidence. Mean score
drift is 0.00012166, maximum drift is 0.00097656, concept agreement is 399/400
(99.75%), and threshold-decision agreement is 400/400. The unchanged limits
are 0.005 maximum drift, at least 99% concept agreement, and 100% threshold
agreement. Scores differ on 185 samples; the result is not bit-identical and
the one changed concept label is retained in the private comparison report.

The identical five sources, seven configured workers, FP16, and disabled cache
process 244,996 records in 72.922 seconds (246.839 files/hour, 6.862 MB/s).
Both historical matches are retained, with no failures or pool restarts and
unchanged normalized output digest
`59fa2022fb1c97423259873417cc290306138ed836075d1bd009589f1d168a0c`.
Peak allocated VRAM is 667.3 MB and peak worker RSS is 94.3 MB. The 3080
reference took 131.563 seconds with 632.8 MB VRAM and 79.7 MB worker RSS.
The profiles use different batch sizes and network conditions vary; these
single runs do not isolate a GPU speedup. No tuning recommendation was applied.

The corrected local launcher copied the successful bundle into a new USB
`validation/returns/` folder. Local and returned bundles are byte-identical,
and the reference receipt, bundle payload hashes, runtime, libraries, filter
signature, exact source list, and output digest were checked directly.
Raw captures and bundles remain private; this code update records only the
summary. Original USB kit files and the production archive are unchanged.
The original failed launch log and corrected run reports are retained.

The original USB launcher rejected a matching GPU because its native query
was piped through `Select-Object -First 1`, leaving `$LASTEXITCODE` unset in a
fresh PowerShell session. The maintained `scripts/validate-gpu.ps1` captures
the complete native output and exit status first, then selects the GPU. It
still refuses failed or unset status, empty output, wrong GPUs, existing
destinations, and destinations inside the USB store. Its store path is explicit
and its runtime pin and downstream validation commands are fixed. The original
USB launcher is preserved. The local fix passed guard tests under PowerShell
7.6.9 and Windows PowerShell 5.1; repository integration tests cover the guard
without a GPU, clone, environment installation, or network access.

PR #45 remains draft. Actual 4090 evidence is still missing. Human evaluation
has 0/100 judgments and 0/20 labeled blind holdout examples (both classes are
required); 176,012 completed source signatures remain unknown with no recorded
adoptions. Fresh 3080/5090 bundles still need reviewed consolidation with the
4090 result; the gate's registered 3080 evidence is older. No approval artifact
was written. After all gates and owner approval, reconcile the preserved 3080
source edits and prepare an FP16 production environment with a passing preflight.
The isolated benchmark checkout is test state, not the next production snapshot.

## November 10 Pinned Handoff Recheck

The current prepared validation kit pins runtime commit
`430a82aa88a402df71b337b43ec5f68ac78921ef`, including boto3/botocore 1.43.126
and Ruff 0.17.4. On the actual 3080, all 56 installed runtime pins match,
`pip check` passes, and live audits of all four manifests find no known
vulnerabilities without exceptions (17 direct runtime, 56 per GPU lock,
16 test pins).

The fresh 400-sample FP16 capture exactly matches baseline scores, concepts,
and threshold decisions, with zero drift. Five identical real sources process
244,996 records with seven configured workers in 131.563 seconds, no failures
or restarts, both historical matches retained, and unchanged output digest
`59fa2022fb1c97423259873417cc290306138ed836075d1bd009589f1d168a0c`.
The audit identifier is `20261110T190852Z-c6c5549d`. Timing is not a speedup claim.
The sanitized bundle is exported and dry-run imported locally, not applied as
migration approval or committed with raw source data.

The USB reference is under `validation/3080-430a82aa-20261110/`; its launcher
checks out the same pin in a new directory on each actual target GPU. The
older `53140a01` preparation and original October evidence below retain their
own dates and commit identities. Later documentation/help-only branch updates
do not change the pinned runtime. The production environment and verified
research-data archive are unchanged. Actual 4090/5090 evidence, genuine human
and holdout judgments, historical review, cross-PC agreement, and owner
approval remain required. Keep PR #45 draft.

## Candidate

| Component | Version |
| --- | --- |
| Python | 3.11 or 3.12; locally tested with 3.11.9 |
| Torch | 2.13.0+cu130, all Windows GPU profiles |
| Sentence Transformers | 5.6.1 |
| Transformers | 5.10.4 |
| Pillow / filelock / fsspec | 13.0.0 / 4.2.1 / 2026.6.0 |
| urllib3 | 2.8.0 |

Transformers 5.10.0 was rejected because PyPI marks it yanked. The replacement
5.10.4 is a non-yanked patch release. Model loading requires the existing
pinned Safetensors snapshot, disables remote code, and uses eager attention.
The 3080 and 4090 move from CUDA 12.1 to CUDA 13.0; do not reuse a Python 3.10
virtual environment or assume a driver on another PC is compatible.

## Local Evidence

[Machine-readable validation summary](security-runtime-validation.json).

On the RTX 3080 Ti Laptop GPU with driver 617.42:

- FP16: all 400 scores, concepts, and threshold decisions exactly match the
  tracked baseline and a fresh capture from the original environment.
- FP32: all 400 concepts and threshold decisions match a fresh FP32 old-stack
  capture. Maximum score drift is 0.00000012 (limit 0.005).
- Real-source benchmark: five `CC-MAIN-2014-15` files completed with seven
  workers in 142.422 seconds, with zero failures or process-pool restarts.
  Both historical matches were reproduced; none were added or removed.
  The end-to-end validation helper repeated this in 123.906 seconds with the
  identical output digest. These timings are two measurements, not a speedup
  claim against the old runtime. Portable evidence is tracked in
  `data/checkpoints/profile-evidence/3080.json`.
- All four manifests pass the live advisory audit with no exceptions: 11 direct
  runtime pins, 56 pins in each GPU lock, and 10 direct test pins.
- `pip check` passes. Unit tests, Ruff, and PowerShell parsing are checked
  separately in CI on Windows/Linux and Python 3.11/3.12.

The local tuning file uses FP16, but an isolated worktree defaults to FP32.
Comparing those two modes initially changed one threshold decision, even with
the old libraries. Repeating in matching precision reproduced the old baseline
exactly. Future snapshots now record device, actual precision, and encoding
batch size. No baseline was overwritten and no comparison tolerance was relaxed.

The lock audit normalizes the Torch CUDA suffix for the upstream advisory
lookup, without installing GPU packages in CI. It rejects missing/skipped
coverage and malformed reports. A plain installed-environment `pip-audit` skips
Torch's CUDA-local version even when it prints "No known vulnerabilities found";
review skipped entries and use the manifest audit for Torch coverage.
The Windows locks do not pin Linux-only CUDA packages. Direct developer pins
are audited; their full resolved closure is not promised by the lock audit.

## Historical Audit

The isolated FP16 audit covered 26 unique historical source files, processing
1,152,555 records without failures. All seven historical matches were retained;
five additional matches appeared in two sources. These differences are not
treated as proof of equivalent historical output.

| Crawl | Sources | Historical matches | Candidate matches | Adoption eligible |
| --- | --- | --- | --- | --- |
| CC-MAIN-2013-20 | 5 | 1 | 1 | Yes |
| CC-MAIN-2013-48 | 5 | 1 | 1 | Yes |
| CC-MAIN-2014-10 | 5 | 2 | 3 | No: changed match set |
| CC-MAIN-2014-15 | 5 | 2 | 2 | Yes |
| CC-MAIN-2014-23 | 5 | 1 | 5 | No: changed match set |
| CC-MAIN-2026-12 | 1 | 0 | 0 | No: below five-source minimum |

The immutable reports are archived under `data/checkpoints/audit-evidence/`.
Git preserves their raw bytes so Windows/Linux line endings cannot change
their audit-evidence hashes during sync.
This is sample-based evidence, not a full replay of all 176012 completed
sources. No production output or historical signatures were changed. The
changed source sets require review, and the one-source crawl cannot satisfy
the current minimum; neither gate was weakened.

An isolated control replay of the two changed sources used the original
Python 3.10 runtime, Torch 2.1.0+cu121, Sentence Transformers 2.7.0, Transformers
4.40.2, and legacy model loader with the current filter contract and FP16.
It reproduced the candidate's eight normalized matches exactly, including all
five additions. Thus the dependency update did not introduce these differences
in the tested sources. This does not resolve why the older historical output
differs or authorize rewriting it. See the
[old-runtime control comparison](security-runtime-control-3080.json).

## Finish Validation

Keep the candidate in a separate checkout with its own virtual environment.
Install Python 3.11 or 3.12 and a compatible NVIDIA driver, then run these
commands from the current code checkout, substituting the actual profile and
prepared USB path. The maintained launcher uses the branch only to fetch the
repository, then verifies the exact runtime pin before setup:

```powershell
.\scripts\validate-gpu.ps1 -Store E:\HometownXR-store -Profile 4090
.\scripts\validate-gpu.ps1 -Store E:\HometownXR-store -Profile 4090 -Apply
```

Use `-Profile 5090` on that PC, and run only one workstation at a time. The
validation helper checks the actual GPU, installed pins, and live advisories,
then captures/compares a model snapshot, benchmarks the same five sources with
seven workers, and exports and validates a credential-free evidence bundle.
It stops on a failed check or historical output mismatch. FP16 is explicit for validation
because the tracked baseline is FP16; local tuning files are not modified.

Do not copy credentials, caches, or the old virtual environment. A deliberate
precision change requires separate review, not a replacement baseline just to
make a check green. Lower-level `model-validation.ps1 -Action capture` and
`benchmark.ps1 -Real` also accept `-Precision fp16` or `-Precision fp32`.
Snapshots and workload evidence preserve the selected precision; workload
reports list the exact source files for cross-PC comparison.

The exported file is `data/evidence-outbox/profile-evidence-4090.json` (or
`profile-evidence-5090.json` in that folder). Bring that JSON back; do not
sync the virtual environment. Use the
[read-only bundle comparison](../README.md#operations-and-portable-evidence)
with the prepared 3080 reference, both returned paths, and the exact runtime
pin. Do not choose an older bundle merely because its GPU profile matches.

The 5090 run above is complete. Run the same real-source benchmark on the
actual 4090 and compare all three fresh bundles. Historical metrics do not
establish performance or
output identity for this new candidate. Finish the guided human-label and
blind-holdout campaign, and verify historical filter signatures using the isolated audit
workflow in the main README. Then check the existing final gate:

```powershell
.\scripts\model-migration.ps1 -Action validate @Bundles
```

At the November 11 gate inspection it remains blocked: no human labels or holdout
labels, 176012 unknown historical source signatures, and no 4090 candidate
snapshot or matching real-source measurement. The 3080/5090 measurements pass,
but evidence registration and three-PC consistency are not complete. The draft
PR must not be
merged/promoted until the required evidence is reviewed. No approval artifact
has been written.

The guided campaign has 100 queued judgments, including the blind holdout.
Start or resume it with `.\scripts\evaluation.ps1 -Action serve -OpenBrowser` in
the candidate environment. Human judgments are never synthesized by the
validation helper. The helper does not adopt audit signatures, replace
historical output, or approve the migration.

## Dependency PRs

This candidate includes or supersedes the updates proposed by #25, #26, #29,
#32, #35, #36, #37, #38, #39, #40, #41, #42, #43, and #44. The newer fixed
versions replace older proposals; migration-gated libraries remain manually
coordinated. Dependabot alerts will remain on the default branch until a
validated update is merged and GitHub rescans the manifests.

After approval, stop project processes, preserve the old environment under a
backup name, and use `setup.ps1` on each PC. Setup refuses Python 3.10, checks
the installed lock versions and `pip check`, and never deletes the old
environment. Keep source data and checkpoints intact.
