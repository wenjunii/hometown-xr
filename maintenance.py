"""Read-only operational plan for crawl, evaluation, and model-stack work."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from audit import build_audit_plan
from config import MODEL_BASELINE_PATH, get_hardware_profile
from dependency_profiles import validate_dependency_profiles
from evaluation import evaluation_plan
from gpu_evidence import REQUIRED_PROFILES
from metrics import compare_profiles
from model_migration import build_model_migration_plan
from progress import ProgressTracker
from signatures import build_filter_signature


def _failure_waves(failures: dict) -> list[dict]:
    waves = []
    for category, details in failures.get("categories", {}).items():
        count = int(details.get("count", 0))
        if not count:
            continue
        limit = min(count, 25 if category.startswith("http_") else 64)
        waves.append(
            {
                "category": category,
                "sources": count,
                "bounded_reset_limit": limit,
                "reset_command": (
                    ".\\scripts\\retry.ps1 -All "
                    f"-Category {category} -Limit {limit} -Apply"
                ),
                "requires_review": True,
            }
        )
    return waves


def assemble_maintenance_plan(
    *,
    profile_name: str,
    progress: dict,
    failures: dict,
    evaluation: dict,
    filters: dict,
    audit: dict,
    dependencies: dict,
    metrics: dict,
    model_baseline_exists: bool,
    migration: dict | None = None,
    progress_database: dict | None = None,
) -> dict:
    """Combine existing evidence into ordered actions without changing state."""
    total = int(progress.get("total_files", 0))
    completed = int(progress.get("completed", 0))
    pending = int(progress.get("pending", 0))
    retryable = int(failures.get("retryable_now", 0))
    measured_profiles = sorted(set(metrics.get("profiles", {})))
    evidence = (migration or {}).get("gpu_evidence") or {}
    pin = evidence.get("expected_commit")
    verification = {}
    for profile in REQUIRED_PROFILES:
        bundle = evidence.get("profiles", {}).get(profile, {})
        verified = bool(
            pin and bundle.get("valid")
            and bundle.get("runtime_commit") == pin
            and bundle.get("filter_signature") == filters.get("current_signature")
        )
        verification[profile] = {
            "verified": verified,
            "present": bool(bundle.get("present")),
            "runtime_commit": bundle.get("runtime_commit"),
        }
    verified_profiles = [name for name, row in verification.items() if row["verified"]]
    missing_profiles = [name for name in REQUIRED_PROFILES if name not in verified_profiles]
    database_available = progress_database is None or progress_database["available"]
    filters_ready = (
        int(filters.get("completed", 0)) > 0
        and int(filters.get("unknown", 0)) == 0
        and int(filters.get("stale", 0)) == 0
    )
    evaluation_ready = bool(evaluation.get("ready"))
    policy = dependencies.get("security_policy", {})
    migration_required = policy.get("status") == "migration_required"
    migration_blockers = []
    if not model_baseline_exists:
        migration_blockers.append("tracked model-regression baseline is missing")
    if not evaluation_ready:
        migration_blockers.append("human evaluation and holdout minimums are incomplete")
    if not filters_ready:
        migration_blockers.append("historical filter signatures are not fully audited")
    if missing_profiles:
        migration_blockers.append(
            "verified pinned evidence is missing for " + ", ".join(missing_profiles)
        )
    if migration is not None:
        migration_blockers.extend(
            f"{row['name']}: {row['detail']}" for row in migration["blockers"]
            if row["name"] not in {
                "baseline_snapshot", "human_evaluation", "historical_filter_evidence"
            }
        )

    actions = []
    if not database_available:
        actions.append(
            {
                "priority": 1,
                "area": "checkpoint",
                "action": "Verify the local progress checkpoint before planning crawl work.",
                "command": "python main.py database check",
            }
        )
    elif int(progress.get("processing", 0)):
        actions.append(
            {
                "priority": 1,
                "area": "crawl",
                "action": "Recover or finish active leases before maintenance.",
                "command": "python main.py recover",
            }
        )
    elif pending or retryable:
        actions.append(
            {
                "priority": 1,
                "area": "crawl",
                "action": "Resume the crawl; retryable failures are consumed automatically.",
                "command": (
                    f".\\scripts\\run.ps1 -Profile {profile_name} "
                    "run --all --strategy yield-aware --chunk-size 100"
                ),
            }
        )
    if database_available and not filters_ready:
        actions.append(
            {
                "priority": 2,
                "area": "filters",
                "action": "Run an isolated historical audit before adopting signatures.",
                "command": (
                    f".\\scripts\\audit.ps1 -Action run -Profile {profile_name} "
                    "-PerCrawl 5 -Apply"
                ),
            }
        )
    if not evaluation_ready:
        actions.append(
            {
                "priority": 3,
                "area": "evaluation",
                "action": "Collect the remaining human labels; do not auto-label samples.",
                "command": evaluation.get(
                    "browser_command",
                    "python main.py evaluation serve --open-browser",
                ),
            }
        )
    if missing_profiles and (migration_required or pin):
        actions.append(
            {
                "priority": 4,
                "area": "hardware",
                "action": (
                    "Verify pinned model and real-source bundles for " + ", ".join(missing_profiles)
                ),
                "command": (
                    "python main.py evidence compare --expected-commit "
                    + (pin or "FULL_RUNTIME_COMMIT")
                ),
            }
        )
    if migration_required:
        actions.append(
            {
                "priority": 5,
                "area": "dependencies",
                "action": (
                    "Migrate the model stack only after every validation blocker is cleared."
                ),
                "command": (
                    ".\\scripts\\model-migration.ps1 -Action plan"
                ),
            }
        )

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "profile": profile_name,
        "status": "action_required" if actions else "ready",
        "progress_database": progress_database,
        "crawl": {
            "total_sources": total,
            "completed_sources": completed,
            "pending_sources": pending,
            "completion_pct": round(completed / total * 100, 2) if total else 0.0,
            "failed_sources": int(failures.get("failed", 0)),
            "retryable_now": retryable,
            "attempts_exhausted": int(failures.get("attempts_exhausted", 0)),
            "failure_waves": _failure_waves(failures),
            "retry_policy": (
                "Normal crawl runs consume retryable failures. Use a bounded reset only "
                "after reviewing the category and underlying cause."
            ),
        },
        "filters": {
            **filters,
            "ready": filters_ready,
            "audit_sources": int(audit.get("total_sources", 0)),
            "audit_command": "python main.py audit plan --per-crawl 5",
        },
        "evaluation": {
            "ready": evaluation_ready,
            "requires_human_judgment": True,
            "automatic_labeling_allowed": False,
            "remaining_to_target": int(evaluation.get("remaining_to_target", 0)),
            "steps": evaluation.get("steps", []),
            "insufficient_queues": evaluation.get("insufficient_queues", []),
            "browser_command": evaluation.get("browser_command"),
        },
        "model_migration": {
            "required": migration_required,
            "review_by": policy.get("review_by"),
            "days_until_review": policy.get("days_until_review"),
            "tracked_baseline": model_baseline_exists,
            "expected_commit": pin,
            "measured_profiles": measured_profiles,
            "verified_profiles": verified_profiles,
            "missing_profiles": missing_profiles,
            "profile_verification": verification,
            "ready": bool(migration and migration["ready"] and not missing_profiles),
            "blockers": migration_blockers,
            "claim_policy": (
                "Do not claim migration readiness without human labels, an audited "
                "filter state, and verified bundles for the exact runtime on all three GPUs."
            ),
        },
        "actions": sorted(actions, key=lambda row: (row["priority"], row["area"])),
    }


def collect_maintenance_plan(
    profile_name: str = "auto",
    *,
    expected_commit: str | None = None,
    evidence_paths: dict[str, str] | None = None,
    tracker: ProgressTracker | None = None,
) -> dict:
    profile = get_hardware_profile(profile_name)
    tracker = tracker or ProgressTracker(read_only=True)
    signature = build_filter_signature()
    filters = tracker.get_filter_signature_summary(signature)
    dependencies = validate_dependency_profiles()
    migration = build_model_migration_plan(
        expected_commit=expected_commit,
        evidence_paths=evidence_paths,
        filters=filters,
        dependencies=dependencies,
    )
    return assemble_maintenance_plan(
        profile_name=profile.name,
        progress=tracker.get_summary(),
        failures=tracker.get_failure_summary(examples_per_category=0),
        evaluation=evaluation_plan(),
        filters=filters,
        audit=build_audit_plan(signature, per_crawl=5, tracker=tracker),
        dependencies=dependencies,
        metrics=compare_profiles(),
        model_baseline_exists=Path(MODEL_BASELINE_PATH).exists(),
        migration=migration,
        progress_database=tracker.database_status,
    )
