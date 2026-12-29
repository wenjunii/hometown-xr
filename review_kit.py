"""Build and verify offline, review-only code ZIPs pinned to exact commits."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from credential_guard import is_sensitive_path, scan_content

MAX_CODE_FILES = 1000
MAX_CODE_BYTES = 16 * 1024**2
MAX_ZIP_BYTES = MAX_CODE_BYTES + 2 * 1024**2
_ROOT_FILES = {
    ".gitattributes", ".gitignore", "AGENTS.md", "HANDOFF.md", "LICENSE",
    "LOCAL_HANDOFF.md", "README.md", "pyproject.toml",
}
_EXTRA_FILES = {
    ".github/dependabot.yml", ".github/dependency-policy.json", "tests/fixtures/filter_cases.json",
}
_WINDOWS_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?")


def _git(root: Path, *arguments: str, request: bytes = b"") -> bytes:
    try:
        return subprocess.run(
            ["git", "--no-replace-objects", *arguments],
            cwd=root,
            env={**os.environ, "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1"},
            input=request,
            capture_output=True,
            check=True,
        ).stdout
    except subprocess.CalledProcessError:
        raise ValueError(f"Git {arguments[0]} failed; verify the pinned objects are available locally") from None


def _commit_id(value: str, lengths: tuple[int, ...] = (40, 64)) -> str:
    value = value.lower()
    if len(value) not in lengths or not re.fullmatch(r"[0-9a-f]+", value):
        raise ValueError("a full Git commit ID is required, not a branch, tag, or abbreviation")
    return value


def _commit(root: Path, value: str, length: int) -> str:
    value = _commit_id(value, (length,))
    if _git(root, "cat-file", "-t", value).strip() != b"commit":
        raise ValueError("the pinned object is not a Git commit")
    return value


def _selected(name: str) -> bool:
    path = PurePosixPath(name)
    parts = path.parts
    if name in _ROOT_FILES or name in _EXTRA_FILES:
        return True
    if len(parts) == 1:
        return path.suffix == ".py" or bool(re.fullmatch(r"requirements(?:-[a-z0-9]+)*\.txt", name))
    if len(parts) == 2:
        if parts[0] == "scripts":
            return path.suffix in {".ps1", ".py"}
        if parts[0] == "tests":
            return path.suffix == ".py"
        if parts[0] in {"4090", "5090"}:
            return path.suffix == ".py" or path.name in {".gitignore", "README.md", "requirements.txt"}
    return len(parts) == 3 and parts[:2] == (".github", "workflows") and path.suffix in {".yml", ".yaml"}


def _safe_path(name: str) -> bool:
    return bool(
        re.fullmatch(r"[A-Za-z0-9._/-]+", name) and not is_sensitive_path(name)
        and all(
            part not in {"", ".", ".."} and not part.endswith(".")
            and not _WINDOWS_RESERVED.fullmatch(part)
            for part in name.split("/")
        )
    )


def _check_code(name: str, content: bytes) -> None:
    if b"\0" in content or content.startswith(b"version https://git-lfs.github.com/spec/v1"):
        raise ValueError(f"non-source payload in review archive: {name}")
    if findings := scan_content(name, content):
        raise ValueError(f"credential scan blocked {name} [{findings[0].rule}]")


def _zip_prefix(commit: str) -> str:
    return f"hometown-xr-{commit[:8]}-review-only/"


def _inventory(root: Path, commit: str) -> dict[str, tuple[str, str, int]]:
    entries = {}
    seen = set()
    total = 0
    for row in _git(root, "ls-tree", "-rlz", "--full-tree", commit).split(b"\0"):
        if not row:
            continue
        metadata, raw_name = row.split(b"\t", 1)
        name = raw_name.decode("utf-8")
        if not _selected(name):
            continue
        mode, kind, oid, raw_size = metadata.decode("ascii").split()
        if (
            mode not in {"100644", "100755"} or kind != "blob"
            or not _safe_path(name) or name.casefold() in seen
        ):
            raise ValueError(f"unsafe or colliding review archive path: {name}")
        size = int(raw_size)
        seen.add(name.casefold())
        entries[name] = (mode, oid, size)
        total += size
        if len(entries) > MAX_CODE_FILES or total > MAX_CODE_BYTES:
            raise ValueError("review archive exceeds the code-only size limit")
    if not entries:
        raise ValueError("the pinned commit has no reviewable code")
    return entries


def _blob_id(content: bytes, object_format: str) -> str:
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.new(object_format, header + content).hexdigest()


def _build_zip(root: Path, commit: str, object_format: str, entries: dict) -> bytes:
    names = sorted(entries)
    request = "".join(f"{entries[name][1]}\n" for name in names).encode("ascii")
    objects = io.BytesIO(_git(root, "cat-file", "--batch", request=request))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.comment = commit.encode("ascii")
        for name in names:
            mode, oid, size = entries[name]
            if objects.readline() != f"{oid} blob {size}\n".encode("ascii"):
                raise ValueError(f"unexpected Git object for {name}")
            content = objects.read(size)
            if objects.read(1) != b"\n" or _blob_id(content, object_format) != oid:
                raise ValueError(f"Git blob could not be verified: {name}")
            _check_code(name, content)
            member = zipfile.ZipInfo(_zip_prefix(commit) + name)
            member.create_system = 3
            member.external_attr = int(mode, 8) << 16
            archive.writestr(member, content, compress_type=zipfile.ZIP_DEFLATED)
    if objects.read(1):
        raise ValueError("unexpected trailing Git object data")
    with zipfile.ZipFile(buffer) as archive:
        if archive.testzip() is not None:
            raise ValueError("review archive failed its CRC check")
    return buffer.getvalue()


def build_review_kit(
    root: Path, commit: str, destination: Path, *, require_ancestors: tuple[str, ...] = (),
) -> dict:
    root = root.resolve(strict=True)
    destination = destination.expanduser()
    if (
        not destination.is_absolute()
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*\.zip", destination.name, re.I)
        or _WINDOWS_RESERVED.fullmatch(destination.name)
    ):
        raise ValueError("provide an absolute path to a new ZIP")
    parent = destination.parent.resolve(strict=True)
    worktrees = _git(root, "worktree", "list", "--porcelain", "-z").split(b"\0")
    checkouts = {
        Path(item.removeprefix(b"worktree ").decode("utf-8")).resolve()
        for item in worktrees
        if item.startswith(b"worktree ")
    } | {root}
    if parent != destination.parent or not parent.is_dir() or any(
        checkout == parent or checkout in parent.parents for checkout in checkouts
    ):
        raise ValueError("choose an existing, unlinked folder outside the checkout and its linked worktrees")
    if destination.exists() or destination.is_symlink():
        raise ValueError("the review ZIP already exists")

    object_format = _git(root, "rev-parse", "--show-object-format").decode("ascii").strip()
    length = hashlib.new(object_format).digest_size * 2
    commit = _commit(root, commit, length)
    ancestors = tuple(dict.fromkeys(_commit(root, value, length) for value in require_ancestors))
    for ancestor in ancestors:
        try:
            _git(root, "merge-base", "--is-ancestor", ancestor, commit)
        except ValueError:
            raise ValueError(f"required commit is not a verified ancestor: {ancestor}") from None

    entries = _inventory(root, commit)
    content = _build_zip(root, commit, object_format, entries)
    handle = destination.open("xb")
    try:
        with handle:
            handle.write(content)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return {
        "schema_version": 1,
        "kind": "hometown-xr-code-review-zip",
        "review_only": True,
        "commit": commit,
        "verified_ancestors": list(ancestors),
        "archive": destination.name,
        "files": len(entries),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "contains_project_data": False,
    }


def _verify_entries(archive: zipfile.ZipFile, commit: str, git_root: Path | None) -> int:
    if archive.comment != commit.encode("ascii"):
        raise ValueError("recorded commit does not match the expected commit")
    entries = archive.infolist()
    if len(entries) > MAX_CODE_FILES * 2:
        raise ValueError("review ZIP has too many entries")

    prefix = _zip_prefix(commit)
    files = {}
    directories = set()
    seen = set()
    total = 0
    for member in entries:
        is_dir = member.is_dir()
        member_type = stat.S_IFMT(member.external_attr >> 16)
        expected_type = stat.S_IFDIR if is_dir else stat.S_IFREG
        if (
            not member.filename.startswith(prefix) or member.orig_filename != member.filename
            or member_type not in {0, expected_type} or member.external_attr & 0x400
            or (not is_dir and member.external_attr & 0x10)
            or member.flag_bits & 1
            or member.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
        ):
            raise ValueError("review ZIP has an unsafe or unsupported entry")
        name = member.filename[len(prefix):]
        if is_dir:
            name = name.removesuffix("/")
        key = name.casefold()
        if key in seen or (member.filename != prefix and not _safe_path(name)):
            raise ValueError("review ZIP has an unsafe or colliding path")
        seen.add(key)
        if is_dir:
            if member.file_size:
                raise ValueError("review ZIP directory contains data")
            directories.add(name)
        elif not _selected(name):
            raise ValueError("review ZIP contains a path outside the code-only allowlist")
        else:
            files[name] = member
            total += member.file_size
            if len(files) > MAX_CODE_FILES or total > MAX_CODE_BYTES:
                raise ValueError("review ZIP exceeds the code-only size limit")
    parents = {p.as_posix() for name in files for p in PurePosixPath(name).parents}
    if not files or not directories <= parents | {""}:
        raise ValueError("review ZIP contains no code or unexpected directories")

    expected = None
    if git_root is not None:
        object_format = _git(git_root, "rev-parse", "--show-object-format").decode("ascii").strip()
        _commit(git_root, commit, hashlib.new(object_format).digest_size * 2)
        expected = _inventory(git_root, commit)
        if files.keys() != expected.keys():
            raise ValueError("review ZIP file list differs from the pinned Git commit")

    # Reading by ZipInfo checks the member headers and CRC without extracting.
    for member in entries:
        payload = archive.read(member)
        if len(payload) != member.file_size:
            raise ValueError("review ZIP member length is invalid")
        if member.is_dir():
            continue
        name = member.filename[len(prefix):]
        _check_code(name, payload)
        if expected is not None:
            mode, oid, size = expected[name]
            if (
                member.external_attr >> 16 != int(mode, 8) or len(payload) != size
                or _blob_id(payload, object_format) != oid
            ):
                raise ValueError(f"review ZIP file differs from the pinned Git commit: {name}")
    return len(files)


def verify_review_kit(
    path: Path, commit: str, expected_sha256: str, *, git_root: Path | None = None,
) -> dict:
    """Check trusted pins offline, optionally checking the exact local Git inventory too."""
    commit = _commit_id(commit)
    expected_sha256 = expected_sha256.lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("a full expected SHA-256 is required")
    path = path.expanduser()
    if not path.is_file():
        raise ValueError("provide an existing review ZIP file")
    with path.open("rb") as stream:
        data = stream.read(MAX_ZIP_BYTES + 1)
    if len(data) > MAX_ZIP_BYTES:
        raise ValueError("review ZIP exceeds the archive size limit")
    sha256 = hashlib.sha256(data).hexdigest()
    if sha256 != expected_sha256:
        raise ValueError("review ZIP checksum does not match the expected SHA-256")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = _verify_entries(archive, commit, git_root)
    except (zipfile.BadZipFile, EOFError, NotImplementedError, zlib.error):
        raise ValueError("invalid or corrupt review ZIP") from None
    return {
        "schema_version": 1,
        "kind": "hometown-xr-code-review-zip-verification",
        "review_only": True,
        "verified": True,
        "git_files_verified": git_root is not None,
        "commit": commit,
        "archive": path.name,
        "files": files,
        "bytes": len(data),
        "sha256": sha256,
        "contains_project_data": False,
    }


def _private_review_status(directory: Path, source: Path) -> dict:
    """Report counts only. A local decision is never evidence of transfer or approval here."""
    directory = directory.resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("expected a private review directory")
    ledger = directory / "context-decisions.jsonl"
    annotations = directory / "annotations.jsonl"
    preview = directory / "review.json"
    paths = [ledger, annotations, preview]
    if not any(p.exists() for p in paths):
        raise ValueError("review directory contains no recognized review files")

    def metadata():
        result = []
        for path in paths:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError("unsafe review file")
            if path.exists():
                info = path.stat()
                if info.st_size > 32 * 1024**2:
                    raise ValueError("review file exceeds the 32 MiB limit")
                result.append((info.st_size, info.st_mtime_ns))
            else:
                result.append(None)
        return result

    initial = metadata()
    decisions = {}
    if ledger.exists():
        with ledger.open(encoding="utf-8") as handle:
            for line in handle:
                item = json.loads(line)
                if (not isinstance(item, dict) or item.get("kind") != "context-decision-v1"
                        or not isinstance(item.get("story_id"), str) or type(item.get("approved")) is not bool
                        or not isinstance(item.get("evidence_sha256"), str)):
                    raise ValueError("invalid local decision ledger")
                decisions[item["story_id"], item["evidence_sha256"]] = item["approved"]
    changed = None
    if annotations.exists():
        original = source / "data/evaluation/annotations.jsonl"
        changed = not original.is_file() or original.read_bytes() != annotations.read_bytes()
    candidates = None
    if preview.exists():
        report = json.loads(preview.read_bytes())
        if (not isinstance(report, dict) or report.get("read_only") is not True
                or report.get("generated_text") is not False or not isinstance(report.get("previews"), list)
                or not all(isinstance(item, dict) for item in report["previews"])):
            raise ValueError("invalid review.json")
        candidates = sum(item.get("status") == "review_candidate" for item in report["previews"])
    if initial != metadata():
        raise ValueError("private reviews changed during comparison; stop writers and retry")
    return {
        "annotations_differ": changed, "review_candidates": candidates,
        "approved_records": sum(decisions.values()), "withdrawn_records": len(decisions) - sum(decisions.values()),
        "needs_reconciliation": bool(decisions or changed or candidates),
    }


def compare_review_kit(
    root: Path, archive: Path, commit: str, expected_sha256: str, source: Path,
    validation_commit: str,
    *, review_directories: tuple[Path, ...] = (), snapshot_receipt: Path | None = None,
) -> dict:
    """Compare pinned code with local Git HEAD; do not authorize deployment or a transfer."""
    from portable_transfer import compare_local_checkpoint

    kit = verify_review_kit(archive, commit, expected_sha256, git_root=root)
    head = _commit_id(_git(root, "rev-parse", "--verify", "HEAD").decode().strip())
    pinned = kit["commit"]
    historical = _commit(root, validation_commit, len(head))
    current = _inventory(root, head)
    head_tree = _git(root, "rev-parse", "--verify", f"{head}^{{tree}}")

    def changes(base: str) -> dict:
        same_tree = base == head or _git(root, "rev-parse", "--verify", f"{base}^{{tree}}") == head_tree
        before = current if same_tree else _inventory(root, base)
        names = sorted(name for name in before.keys() | current.keys() if before.get(name) != current.get(name))
        return {
            "commit": base, "same_commit": base == head, "same_tree": same_tree,
            "changed_files": len(names),
            "changed_manifests": [
                name for name in names if name == "pyproject.toml" or name.endswith(".txt")
            ],
        }

    kit_changes = changes(pinned)
    private = [_private_review_status(path, source) for path in review_directories]
    production = (compare_local_checkpoint(source, snapshot_receipt=snapshot_receipt)
                  if snapshot_receipt else compare_local_checkpoint(source))
    changed_paths = set()
    for args in (("diff", "--name-only", "-z", head), ("ls-files", "--others", "--exclude-standard", "-z")):
        changed_paths.update(name for name in _git(root, *args).decode().split("\0") if name and _selected(name))
    result = {
        "action": "compare", "applied": False, "review_only": True,
        "local_committed_head": head, "kit": kit_changes,
        "validation_reference": changes(historical),
        "archive_checksum_verified": True, "git_files_verified": kit["git_files_verified"],
        "gpu_evidence_verified": False, "deployment_approved": False,
        "production": production, "uncommitted_code_files": len(changed_paths),
        "private_reviews": private, "transfer_approved": False,
        "attention": [reason for reason, needed in (
            ("review_zip_outdated", kit_changes["changed_files"] > 0),
            ("review_zip_pin_differs", pinned != head and not kit_changes["changed_files"]),
            ("uncommitted_code", bool(changed_paths)),
            ("validation_pin_differs", historical != head),
            ("production_code_changed_or_unknown", production.get("code_matches_checkpoint") is not True),
            ("production_data_changed_or_unknown", production.get("data_matches_checkpoint") is not True),
            ("snapshot_receipt_mismatch", production.get("receipt_matches_local_identity") is False),
            ("private_reviews_not_checked", not private),
            ("reconcile_private_reviews", any(p["needs_reconciliation"] for p in private)),
            ("full_store_check_required", True),
        ) if needed],
    }
    if _git(root, "rev-parse", "--verify", "HEAD").decode().strip() != head:
        raise ValueError("local commit changed during comparison")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("build", "verify", "compare"), default="build")
    parser.add_argument("--source", type=Path, help="Idle production project to compare with its local checkpoint")
    parser.add_argument("--validation-commit", help="Historical GPU evidence commit (not a deployment approval)")
    parser.add_argument("--review-directory", type=Path, action="append", default=[])
    parser.add_argument("--snapshot-receipt", type=Path, help="compare local snapshot identity only")
    parser.add_argument("--commit", required=True, help="Full expected Git commit ID")
    parser.add_argument("--archive", required=True, type=Path, help="Review ZIP path")
    parser.add_argument("--require-ancestor", action="append", default=[])
    parser.add_argument("--expected-sha256", help="Trusted code ZIP checksum for verification")
    parser.add_argument("--check-git", action="store_true", help="verify ZIP files against the local pinned Git commit")
    args = parser.parse_args()
    try:
        if args.check_git and args.action != "verify":
            parser.error("--check-git is only for verify; compare always checks Git")
        if args.action != "compare" and (
            args.source or args.validation_commit or args.review_directory or args.snapshot_receipt
        ):
            parser.error("source, validation commit, private reviews and snapshot receipt require compare")
        if args.action == "compare":
            if not (args.source and args.validation_commit and args.expected_sha256) or args.require_ancestor:
                parser.error("compare needs --source, --validation-commit, --expected-sha256 and no --require-ancestor")
            report = compare_review_kit(
                Path(__file__).resolve().parent, args.archive, args.commit, args.expected_sha256,
                args.source, args.validation_commit,
                review_directories=tuple(args.review_directory), snapshot_receipt=args.snapshot_receipt,
            )
        elif args.action == "verify":
            if args.expected_sha256 is None or args.require_ancestor:
                parser.error("verify requires --expected-sha256 and does not accept --require-ancestor")
            report = verify_review_kit(
                args.archive, args.commit, args.expected_sha256,
                git_root=Path(__file__).resolve().parent if args.check_git else None,
            )
        else:
            if args.expected_sha256 is not None:
                parser.error("--expected-sha256 is valid only for verify")
            report = build_review_kit(
                Path(__file__).resolve().parent, args.commit, args.archive,
                require_ancestors=tuple(args.require_ancestor),
            )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
