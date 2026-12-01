"""Build an offline, review-only code ZIP from pinned local Git objects."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

from credential_guard import is_sensitive_path, scan_content

MAX_CODE_FILES = 1000
MAX_CODE_BYTES = 16 * 1024**2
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


def _commit(root: Path, value: str, length: int) -> str:
    value = value.lower()
    if len(value) != length or not re.fullmatch(r"[0-9a-f]+", value):
        raise ValueError("a full Git commit ID is required, not a branch, tag, or abbreviation")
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
            mode not in {"100644", "100755"} or kind != "blob" or is_sensitive_path(name)
            or not re.fullmatch(r"[A-Za-z0-9._/-]+", name)
            or any(
                part in {"", ".", ".."} or part.endswith(".") or _WINDOWS_RESERVED.fullmatch(part)
                for part in name.split("/")
            )
            or name.casefold() in seen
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
            header = f"blob {size}\0".encode("ascii")
            if objects.read(1) != b"\n" or hashlib.new(object_format, header + content).hexdigest() != oid:
                raise ValueError(f"Git blob could not be verified: {name}")
            if b"\0" in content or content.startswith(b"version https://git-lfs.github.com/spec/v1"):
                raise ValueError(f"non-source payload in review archive: {name}")
            if findings := scan_content(name, content):
                raise ValueError(f"credential scan blocked {name} [{findings[0].rule}]")
            member = zipfile.ZipInfo(f"hometown-xr-{commit[:8]}-review-only/{name}")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="Full local Git commit ID")
    parser.add_argument("--archive", required=True, type=Path, help="New absolute ZIP path")
    parser.add_argument("--require-ancestor", action="append", default=[])
    args = parser.parse_args()
    try:
        report = build_review_kit(
            Path(__file__).resolve().parent, args.commit, args.archive,
            require_ancestors=tuple(args.require_ancestor),
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
